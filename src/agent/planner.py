"""GridReserve Agent Planner implementing Algorithm 1 (Intent -> Coverage -> Tools -> Verify)."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from src.agent.scenario import ScenarioEngine
from src.agent.verify import ToolRegistry, extract_numeric_claims, verify_response
from src.analytics.attribution import attribute_low_reserve, detect_low_reserve_days
from src.analytics.load_model import ConformalQuantileLoadModel
from src.data.loaders import load_daily_grid_weather, load_future_2m_forecast, load_unit_generation
from src.knowledge.lights import classify_light, load_lights_config
from src.knowledge.rag import DomainRAG
from src.knowledge.unit_kb import UnitKnowledgeBase

DEFAULT_TODAY = "2026-11-18"
DEFAULT_TOMORROW = "2026-11-19"


def _extract_date_from_query(query: str, default_date: str = DEFAULT_TOMORROW) -> tuple[str | None, str | None]:
    """Extract YYYY-MM-DD from Chinese or ISO query text. Returns (date_str, out_of_range_reason)."""
    # 1. Explicit ISO YYYY-MM-DD or YYYY/MM/DD
    m_iso = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", query)
    if m_iso:
        y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        return f"{y:04d}-{m:02d}-{d:02d}", None

    # 2. Chinese YYYY年M月D日
    m_zh_full = re.search(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", query)
    if m_zh_full:
        y, m, d = int(m_zh_full.group(1)), int(m_zh_full.group(2)), int(m_zh_full.group(3))
        return f"{y:04d}-{m:02d}-{d:02d}", None

    # 3. Chinese YYYY年M月 (e.g. 2026年11月上旬 -> 11-05)
    m_zh_ym = re.search(r"(20\d{2})\s*年\s*(\d{1,2})\s*月", query)
    if m_zh_ym:
        y, m = int(m_zh_ym.group(1)), int(m_zh_ym.group(2))
        if "下旬" in query:
            d = 21
        elif "中旬" in query:
            d = 11
        else:
            d = 5
        return f"{y:04d}-{m:02d}-{d:02d}", None

    # 4. Month-day without year (assume 2025 if Sep/Aug/etc. or 2026 if Nov/Dec)
    m_md = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", query)
    if m_md:
        m, d = int(m_md.group(1)), int(m_md.group(2))
        y = 2026 if m in (11, 12) else 2025
        return f"{y:04d}-{m:02d}-{d:02d}", None

    if "明天" in query or "明日" in query:
        return DEFAULT_TOMORROW, None
    if "今天" in query or "今日" in query:
        return DEFAULT_TODAY, None

    return default_date, None


def _extract_units_from_query(query: str, unit_kb: UnitKnowledgeBase) -> list[str]:
    """Identify generator unit mentions in natural language query."""
    found: list[str] = []
    # Explicit unit patterns like 興達新2號機, 興達新#2, 林口2號機, 林口#2, 台中新1號機, 大潭8號機, 核三2號機
    patterns = [
        r"(興達新\s*#?\d+\s*號?機?)",
        r"(台中新\s*#?\d+\s*號?機?)",
        r"(興達CC\s*#?\d+\s*號?機?)",
        r"(林口\s*#?\d+\s*號?機?)",
        r"(台中\s*#?\d+\s*號?機?)",
        r"(大潭\s*#?\d+\s*號?機?)",
        r"(通霄\s*#?\d+\s*號?機?)",
        r"(大林\s*#?\d+\s*號?機?)",
        r"(興達\s*#?\d+\s*號?機?)",
        r"(核三\s*#?\d+\s*號?機?)",
        r"(協和\s*#?\d+\s*號?機?)",
    ]
    for pat in patterns:
        for m in re.findall(pat, query):
            tok = m.replace(" ", "")
            if tok not in found:
                found.append(tok)

    if "最大單機" in query or "最大機組" in query:
        if "台中新#1" not in found:
            found.append("台中新#1")

    # Plant-level fallback e.g. "通霄某部機組跳機"
    if not found:
        for plant in ("通霄", "興達新", "台中新", "林口", "大潭", "台中", "興達", "大林", "核三", "協和"):
            if plant in query:
                found.append(plant)
                break
    return found


class GridReserveAgent:
    """Domain AI Agent for Taiwan Power Grid Reserve Risk Assessment."""

    def __init__(self) -> None:
        self.config = load_lights_config()
        self.df_grid = load_daily_grid_weather()
        self.df_future = load_future_2m_forecast()
        self.df_unit_gen = load_unit_generation()
        self.unit_kb = UnitKnowledgeBase()
        self.rag = DomainRAG()
        self.load_model = ConformalQuantileLoadModel()
        train_df = self.df_grid[self.df_grid["date"] <= pd.Timestamp("2025-08-31")]
        self.load_model.fit(train_df)
        self.scenario_engine = ScenarioEngine(
            df_grid=self.df_grid,
            df_future=self.df_future,
            unit_kb=self.unit_kb,
            load_model=self.load_model,
        )

    def parse_query(self, query: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Parse intent I in {FORECAST, WHATIF, DIAGNOSE, EXPLAIN} and entities E."""
        params = params or {}
        q = query.strip()

        # Check explicit parameter overrides first
        date_str, _ = _extract_date_from_query(q, default_date=params.get("date", DEFAULT_TOMORROW))
        if params.get("date"):
            date_str = str(params["date"])
        has_explicit_date = bool(
            params.get("date")
            or re.search(r"20\d{2}[-/年]|\d{1,2}\s*月\s*\d{1,2}\s*日|明天|明日|今天|今日", q)
        )

        outage_units = list(params.get("outage_units", [])) or _extract_units_from_query(q, self.unit_kb)

        load_delta_pct = float(params.get("load_delta_pct", 0.0))
        if load_delta_pct == 0.0:
            m_ld = re.search(r"負載[^0-9+-]*([+-]?\d+(?:\.\d+)?)\s*%", q)
            if m_ld:
                prefix = q[max(0, m_ld.start()):m_ld.start() + 12]
                sign = -1.0 if ("低" in prefix or "少" in prefix or "降" in prefix) and not m_ld.group(1).startswith("-") else 1.0
                load_delta_pct = sign * float(m_ld.group(1))

        temp_delta_c = float(params.get("temp_delta_c", 0.0))
        if temp_delta_c == 0.0:
            m_td = re.search(r"(?:氣溫|溫度)[^0-9+-]*([+-]?\d+(?:\.\d+)?)\s*[度℃C]", q)
            if m_td:
                prefix = q[max(0, m_td.start()):m_td.start() + 12]
                sign = -1.0 if ("降" in prefix or "低" in prefix) and not m_td.group(1).startswith("-") else 1.0
                temp_delta_c = sign * float(m_td.group(1))

        # Intent classification
        if params.get("intent"):
            intent = str(params["intent"]).upper()
        elif any(w in q for w in ("規則", "定義", "什麼是", "為何不能", "不能單獨", "思維模式", "解釋", "為什麼不", "為什麼用", "差異", "爭論", "備轉品質")) and not has_explicit_date and not outage_units:
            intent = "EXPLAIN"
        elif any(w in q for w in ("跳機", "停機", "故障", "減少", "若", "假設", "情境", "what-if", "what if")) and (
            outage_units or load_delta_pct != 0.0 or temp_delta_c != 0.0 or "備轉" in q or "燈" in q
        ):
            if any(w in q for w in ("為什麼", "為何那麼低", "為何這麼低", "歸因", "原因", "哪幾部", "哪個機組")) and not any(w in q for w in ("若", "假設", "如果")):
                intent = "DIAGNOSE"
            else:
                intent = "WHATIF"
        elif has_explicit_date and any(w in q for w in ("為什麼", "為何那麼低", "為何這麼低", "為何偏低", "為何下滑", "歸因", "原因", "低備轉", "那麼低", "這麼低", "哪幾部", "出力變化", "下降", "減發")) and "負載預測" not in q:
            intent = "DIAGNOSE"
        elif any(w in q for w in ("歸因", "低備轉日", "哪幾部機組出力")):
            intent = "DIAGNOSE"
        elif any(w in q for w in ("燈號", "概念", "什麼是")) and not has_explicit_date and not outage_units:
            intent = "EXPLAIN"
        else:
            intent = "FORECAST"

        # Guardrail flags
        is_night_peak_query = any(w in q for w in ("夜尖峰", "晚上尖峰", "夜間尖峰", "夜間備轉", "晚上安不安全", "夜尖峰安不安全"))
        private_mentions = self.unit_kb.find_private_plant_mentions(q)
        is_powerflow_query = any(w in q.lower() for w in ("潮流分析", "ac opf", "匯流排", "busbar", "相位角", "短路電流"))

        return {
            "intent": intent,
            "date": date_str,
            "outage_units": outage_units,
            "load_delta_pct": load_delta_pct,
            "temp_delta_c": temp_delta_c,
            "is_night_peak_query": is_night_peak_query,
            "private_mentions": private_mentions,
            "is_powerflow_query": is_powerflow_query,
            "peak_type": "夜尖峰" if is_night_peak_query else "日間尖峰",
        }

    def check_coverage(self, parsed: dict[str, Any], raw_query: str) -> dict[str, Any] | None:
        """Return SafeRefusal payload if query asks for out-of-coverage data; else None."""
        intent = parsed["intent"]
        date_str = parsed["date"]

        # Pure conceptual EXPLAIN questions (e.g. "為什麼備轉容量率不能單獨代表風險") are valid even if mentioning 夜尖峰!
        if intent == "EXPLAIN" and not parsed["private_mentions"] and not parsed["is_powerflow_query"]:
            # Only refuse if it asks specifically for a date's night peak safety ("明天夜尖峰安不安全")
            if not any(w in raw_query for w in ("明天", "今日", "今天", "安全", "多少%", "幾%")):
                return None

        if parsed["is_night_peak_query"] and any(w in raw_query for w in ("明天", "今日", "今天", "安不安全", "備轉", "預測", "多少", "幾%", "202")):
            # Provide optional day-peak reference safely without fabricating night-peak reserve numbers
            return {
                "refusal_type": "NIGHT_PEAK_UNAVAILABLE",
                "reason": (
                    "台電公開的『過去電力供需資訊』與『近三年每日尖峰備轉容量率』僅包含【日間尖峰】備轉數據，"
                    "並不包含無太陽光電支撐的【夜尖峰】備轉容量率，因此無法直接預測或判定明日夜尖峰備轉是否安全 [4][15][30]。"
                ),
                "alternative": (
                    "建議改以【日間尖峰負載預測區間】搭配【太陽能下山後的抽蓄水力與快速機組裕度】評估夜間風險，"
                    "或查詢台電未來二個月日間尖峰情境推演。"
                ),
            }

        if parsed["private_mentions"]:
            plants = "、".join(parsed["private_mentions"])
            return {
                "refusal_type": "PRIVATE_IPP_OUT_OF_COVERAGE",
                "reason": (
                    f"查詢涉及未列管民營電廠（{plants}）。台電公開『水火力發電廠位置及機組設備』檔案（175 部機組，"
                    "最新商轉日 2023-06-27）及本系統補充庫（興達新#1–#3、台中新#1–#2）未完整收錄民營電廠逐機組容量與即時出力，"
                    "為避免幻覺與錯誤估算，系統對此安全拒答。"
                ),
                "alternative": "請改指定台電列管大型機組（如興達新#1–#3、台中新#1–#2、林口#1–#3、大潭#1–#8、通霄#1–#6 等）進行停機推演。",
            }

        if parsed["is_powerflow_query"]:
            return {
                "refusal_type": "POWER_FLOW_OUT_OF_SCOPE",
                "reason": "本系統專注於台灣公開營運資料之【供需負載預測與系統級備轉風險推演】，不包含交流電力潮流（AC Power Flow）或匯流排電壓求解模型。",
                "alternative": "若需評估單一機組跳機對備轉容量率與燈號之衝擊，請改問 N-1 機組跳機情境。",
            }

        if intent in ("FORECAST", "WHATIF", "DIAGNOSE") and date_str:
            try:
                dt = pd.Timestamp(date_str)
            except Exception:
                return {
                    "refusal_type": "INVALID_DATE",
                    "reason": f"無法解析查詢日期「{date_str}」，請使用 YYYY-MM-DD 格式。",
                    "alternative": "歷史資料涵蓋 2023-01-01 至 2026-08-31；未來展示涵蓋 2026-11-01 至 2026-12-21。",
                }

            in_hist = pd.Timestamp("2023-01-01") <= dt <= pd.Timestamp("2026-08-31")
            in_fut = pd.Timestamp("2026-11-01") <= dt <= pd.Timestamp("2026-12-21")

            if intent == "DIAGNOSE" and not (pd.Timestamp("2025-01-01") <= dt <= pd.Timestamp("2026-08-31")):
                return {
                    "refusal_type": "DIAGNOSE_DATE_OUT_OF_RANGE",
                    "reason": (
                        f"日期 {date_str} 超出逐日機組出力歸因資料範圍（主檔『過去電力供需資訊』僅涵蓋 2025-01-01 至 2026-08-31），"
                        "無法比較各機組與前 7 週同星期之出力變化。"
                    ),
                    "alternative": "請查詢 2025-02-20 至 2026-08-31 期間之低備轉日（例如 2025-09-18 或 2025-09-23）。",
                }

            if not (in_hist or in_fut):
                return {
                    "refusal_type": "DATE_OUT_OF_COVERAGE",
                    "reason": (
                        f"日期 {date_str} 超出資料涵蓋範圍（歷史資料：2023-01-01 至 2026-08-31；"
                        "官方未來二個月展示：2026-11-01 至 2026-12-21；2026-09 至 2026-10 屬資料空窗期，2027 年以後無資料）。"
                    ),
                    "alternative": "請改查詢 2023-01-01 至 2026-08-31 的歷史回測，或 2026-11-01 至 2026-12-21 的未來預測展示。",
                }

        return None

    def _compose_narrative(
        self,
        intent: str,
        tool_payload: dict[str, Any],
        notes: dict[str, Any],
        attempt: int = 1,
        inject_unverified: bool = False,
    ) -> str:
        """Compose grounded explanation strictly referencing ToolRegistry values."""
        if inject_unverified and attempt == 1:
            # Deliberately inject an ungrounded hallucinated number on attempt 1 when testing retry loop
            return "預估尖峰負載為 9876.5 萬瓩，備轉容量率為 44.44%，供電燈號為綠燈。"

        mm_titles = "、".join(f"[{m['id']}] {m['title']}" for m in notes.get("mental_models", []))
        cites_str = " ".join(f"[{c['id']}]" for c in notes.get("citations", []))

        if intent == "FORECAST":
            sc = tool_payload["scenario"]
            ld = sc["load"]
            sp = sc["supply"]
            base = sc["baseline"]
            light = base["light"]
            lines = [
                f"### 日間尖峰負載與供電風險預測（{sc['date']}｜{sc['peak_type']}）",
                f"- **尖峰負載中位數預測（q50）**：**{ld['q50_wan_kw']:.2f} 萬瓩**，Conformal 80% 預測區間（q10–q90）為 **{ld['q10_wan_kw']:.2f} ～ {ld['q90_wan_kw']:.2f} 萬瓩**（天氣來源：{ld['weather_source']}，三站平均最高溫 {ld['temp_max_mean3']:.2f}℃）。",
                f"- **參考淨尖峰供電能力**：**{sp['s_ref_wan_kw']:.1f} 萬瓩**（{sp['source']}）。",
                f"- **基準備轉推估**：備轉容量 **{base['reserve_capacity_wan_kw']:.2f} 萬瓩**、備轉容量率 **{base['reserve_rate_pct']:.2f}%**，對應供電燈號為 **{light['label_zh']}（{light['status_zh']}）**。",
                f"- **風險不確定度指標**：N-1 最大單機比（備轉 ÷ {light['max_single_unit_wan_kw']:.0f} 萬瓩）為 **{light['n1_ratio']:.2f} 倍**；依分位數區間估算，備轉率跌破 10% 黃燈門檻之機率為 **{sc['scenario']['prob_below_10pct']:.1f}%**。",
            ]
            if ld["actual_load_wan_kw"] is not None:
                lines.append(f"- **歷史實績對照**：該日實際尖峰負載為 **{ld['actual_load_wan_kw']:.1f} 萬瓩**。")
            lines.append(f"- **領域知識依據**：{mm_titles} {cites_str}")
            lines.append("- **限制標註**：本結果為【日間尖峰】口徑；歷史氣象採用觀測值（屬預報完美上限），實際備轉受調度與再生能源波動影響。")
            return "\n".join(lines)

        if intent == "WHATIF":
            sc = tool_payload["scenario"]
            ld = sc["load"]
            sp = sc["supply"]
            base = sc["baseline"]
            post = sc["scenario"]
            light = post["light"]
            units_desc = "、".join(f"{u['unit_id']}（{u['capacity_wan_kw']:.1f} 萬瓩/{u['ramp_class']}）" for u in sc["outage_units"]) or "無指定停機機組"
            lines = [
                f"### 機組停機與負荷情境推演（{sc['date']}｜{sc['peak_type']}）",
                f"- **情境設定**：停機機組為 {units_desc}，合計減少供電容量 **{sp['total_outage_wan_kw']:.2f} 萬瓩**；負載調整 **{ld['load_delta_pct']:.1f}%**、氣溫擾動 **{ld['temp_delta_c']:.1f}℃**。",
                f"- **供電與負載計算**：參考供電能力由 **{sp['s_ref_wan_kw']:.1f} 萬瓩** 降至 **{sp['s_adj_wan_kw']:.2f} 萬瓩**；預估尖峰負載（q50）為 **{ld['q50_wan_kw']:.2f} 萬瓩**（80% 區間 {ld['q10_wan_kw']:.2f} ～ {ld['q90_wan_kw']:.2f} 萬瓩）。",
                f"- **備轉與燈號變化**：",
                f"  - 情境前基準：備轉容量 **{base['reserve_capacity_wan_kw']:.2f} 萬瓩**（**{base['reserve_rate_pct']:.2f}%**，**{base['light']['label_zh']}**）",
                f"  - 情境後推演：備轉容量 **{post['reserve_capacity_wan_kw']:.2f} 萬瓩**（**{post['reserve_rate_pct']:.2f}%**），燈號判定為 **{light['label_zh']}（{light['status_zh']}）** —— {light['reason']}。",
                f"- **最壞情境（負載取 q90 上界）**：備轉容量降至 **{post['worst_case_reserve_wan_kw']:.2f} 萬瓩**（**{post['worst_case_rate_pct']:.2f}%**，**{post['worst_case_light']['label_zh']}**）；跌破 10% 機率為 **{post['prob_below_10pct']:.1f}%**、跌破 6% 機率為 **{post['prob_below_6pct']:.1f}%**。",
                f"- **N-1 承受度**：備轉容量約為最大單機（130 萬瓩）之 **{post['n1_ratio']:.2f} 倍**。{mm_titles} {cites_str}",
                "- **限制標註**：推演採日間尖峰口徑，且將停機容量直接自淨尖峰供電能力扣除（未計入臨時緊備機組調度或夜尖峰光電退場差異）。",
            ]
            return "\n".join(lines)

        if intent == "DIAGNOSE":
            diag = tool_payload["diagnosis"]
            sys_cmp = diag["system_comparison"]
            drops = diag["top_drops"]
            drop_lines = "\n".join(
                f"  {idx}. **{d['unit_group']}**：當日出力 **{d['actual_wan_kw']:.1f} 萬瓩**，較前 7 週同星期平均 **{d['baseline_7w_mean_wan_kw']:.1f} 萬瓩** 減少 **{abs(d['delta_wan_kw']):.1f} 萬瓩**（變化 {d['delta_pct']:.1f}%）。"
                for idx, d in enumerate(drops, start=1)
            )
            lines = [
                f"### 低備轉日事故歸因診斷（{diag['date']}｜日間尖峰）",
                f"- **系統供需對照（vs 前 7 週同星期平均）**：",
                f"  - 實際備轉容量 **{sys_cmp['actual_reserve_capacity_wan_kw']:.1f} 萬瓩**（備轉率 **{sys_cmp['actual_reserve_rate_pct']:.2f}%**，燈號 **{diag['light']['label_zh']}**），低於 7 週基準平均 **{sys_cmp['baseline_reserve_rate_pct']:.2f}%**。",
                f"  - 淨尖峰供電能力 **{sys_cmp['actual_net_supply_wan_kw']:.1f} 萬瓩**（較基準變化 **{sys_cmp['supply_delta_wan_kw']:.1f} 萬瓩**）；尖峰負載 **{sys_cmp['actual_peak_load_wan_kw']:.1f} 萬瓩**（較基準變化 **{sys_cmp['load_delta_wan_kw']:.1f} 萬瓩**）。",
                "- **出力下降最顯著之機組群組（Top-5）**：",
                drop_lines,
                f"- **領域解讀與限制**：{diag['caveat']} {mm_titles} {cites_str}",
            ]
            return "\n".join(lines)

        # EXPLAIN intent
        mm_lines = "\n".join(
            f"- **[{m['id']}] {m['title']}**：{m['meaning']}（證據：{m['evidence']}）"
            for m in notes.get("mental_models", [])
        )
        controv_lines = ""
        if notes.get("controversies"):
            controv_lines = "\n\n**專業爭論重點**：\n" + "\n".join(
                f"- **{c['id']} {c['question']}**：共識為「{c['consensus']}」；未解問題為「{c['unresolved']}」。"
                for c in notes["controversies"]
            )
        return (
            "### 台灣電網備轉領域知識與規則說明\n"
            "- **台電供電五級燈號判定順序（Algorithm 2）**：\n"
            "  1. 先判絕對備轉容量：≤ 50 萬瓩為**黑燈**（限電準備）；≤ 90 萬瓩為**紅燈**（限電警戒）。\n"
            "  2. 再判備轉容量率：≤ 6% 為**橘燈**（供電警戒）；< 10% 為**黃燈**（供電吃緊）；≥ 10% 為**綠燈**（供電充裕）[11]。\n"
            "- **核心領域思維**：\n"
            f"{mm_lines}{controv_lines}\n"
            f"- **參考依據**：{cites_str}"
        )

    def run(
        self,
        query: str,
        params: dict[str, Any] | None = None,
        ablation_disable_verify: bool = False,
        inject_unverified_first_attempt: bool = False,
    ) -> dict[str, Any]:
        """Execute Algorithm 1 end-to-end and return grounded structured output."""
        parsed = self.parse_query(query, params=params)
        refusal = self.check_coverage(parsed, query)

        if refusal is not None:
            notes = self.rag.retrieve("REFUSAL", "YELLOW", query)
            return {
                "status": "SAFE_REFUSAL",
                "intent": parsed["intent"],
                "entities": parsed,
                "refusal": refusal,
                "explanation": (
                    f"### 安全拒答通知（超出資料涵蓋範圍）\n"
                    f"- **拒答原因**：{refusal['reason']}\n"
                    f"- **替代建議**：{refusal['alternative']}"
                ),
                "evidence_trace": [],
                "domain_notes": notes,
                "verification": {
                    "passed": True,
                    "extracted_count": 0,
                    "unverified_numbers": [],
                    "traceability_rate_pct": 100.0,
                    "hallucination_rate_pct": 0.0,
                    "attempts_used": 1,
                },
                "limitations": [refusal["reason"]],
            }

        intent = parsed["intent"]
        registry = ToolRegistry()
        tool_payload: dict[str, Any] = {}
        light_code = "GREEN"
        target_date = parsed["date"] or DEFAULT_TOMORROW

        if intent in ("FORECAST", "WHATIF"):
            sc = self.scenario_engine.run_scenario(
                target_date=target_date,
                outage_units=parsed["outage_units"] if intent == "WHATIF" else [],
                load_delta_pct=parsed["load_delta_pct"] if intent == "WHATIF" else 0.0,
                temp_delta_c=parsed["temp_delta_c"] if intent == "WHATIF" else 0.0,
                supply_mode="pre_incident_weekday_median" if (intent == "WHATIF" and target_date <= "2026-08-31") else "auto",
            )
            tool_payload["scenario"] = sc
            light_code = sc["scenario"]["light"]["code"] if intent == "WHATIF" else sc["baseline"]["light"]["code"]

            # Register every single number emitted by the tools
            ld = sc["load"]
            sp = sc["supply"]
            base = sc["baseline"]
            post = sc["scenario"]
            registry.register("尖峰負載 q50 預測", ld["q50_wan_kw"], "萬瓩", target_date, "ForecastLoad", "GBR Quantile q50")
            registry.register("尖峰負載 q10 下界", ld["q10_wan_kw"], "萬瓩", target_date, "ForecastLoad", "GBR q10 - conformal_offset")
            registry.register("尖峰負載 q90 上界", ld["q90_wan_kw"], "萬瓩", target_date, "ForecastLoad", "GBR q90 + conformal_offset")
            registry.register("三站平均最高氣溫", ld["temp_max_mean3"], "℃", target_date, "WeatherTool", ld["weather_source"])
            if ld["actual_load_wan_kw"] is not None:
                registry.register("歷史實際尖峰負載", ld["actual_load_wan_kw"], "萬瓩", target_date, "HistoricalGridData", "實績值")

            registry.register("參考淨尖峰供電能力", sp["s_ref_wan_kw"], "萬瓩", target_date, "RefSupply", sp["source"])
            registry.register("基準備轉容量", base["reserve_capacity_wan_kw"], "萬瓩", target_date, "ScenarioCalc", "S_ref - L_q50")
            registry.register("基準備轉容量率", base["reserve_rate_pct"], "%", target_date, "ScenarioCalc", "R_base / L_q50 * 100")
            registry.register("基準 N-1 最大單機比", base["light"]["n1_ratio"], "倍", target_date, "ClassifyLight", "R_base / 130")

            if intent == "WHATIF":
                for u in sc["outage_units"]:
                    registry.register(f"停機機組 {u['unit_id']} 容量", u["capacity_wan_kw"], "萬瓩", target_date, "UnitKB", "kb/units.csv")
                registry.register("情境停機總容量", sp["total_outage_wan_kw"], "萬瓩", target_date, "UnitKB", "sum(outage_units)")
                registry.register("情境調整後供電能力", sp["s_adj_wan_kw"], "萬瓩", target_date, "ScenarioCalc", "S_ref - outage")
                registry.register("負載情境調整幅", ld["load_delta_pct"], "%", target_date, "ScenarioParams", "user_param")
                registry.register("氣溫情境擾動", ld["temp_delta_c"], "℃", target_date, "ScenarioParams", "user_param")
                registry.register("情境後備轉容量", post["reserve_capacity_wan_kw"], "萬瓩", target_date, "ScenarioCalc", "S_adj - L_hat")
                registry.register("情境後備轉容量率", post["reserve_rate_pct"], "%", target_date, "ScenarioCalc", "R_cap / L_hat * 100")
                registry.register("最壞情境(q90)備轉容量", post["worst_case_reserve_wan_kw"], "萬瓩", target_date, "ScenarioCalc", "S_adj - L_q90")
                registry.register("最壞情境(q90)備轉率", post["worst_case_rate_pct"], "%", target_date, "ScenarioCalc", "R_worst / L_q90 * 100")
                registry.register("情境後 N-1 最大單機比", post["n1_ratio"], "倍", target_date, "ClassifyLight", "R_cap / 130")
                registry.register("跌破10%黃燈機率", post["prob_below_10pct"], "%", target_date, "ProbCDF", "P(r < 10%)")
                registry.register("跌破6%橘燈機率", post["prob_below_6pct"], "%", target_date, "ProbCDF", "P(r <= 6%)")
            else:
                registry.register("跌破10%黃燈機率", post["prob_below_10pct"], "%", target_date, "ProbCDF", "P(r < 10%)")

        elif intent == "DIAGNOSE":
            try:
                diag = attribute_low_reserve(target_date, top_k=5, df_unit_gen=self.df_unit_gen)
            except ValueError as exc:
                return {
                    "status": "SAFE_REFUSAL",
                    "intent": intent,
                    "entities": parsed,
                    "refusal": {"refusal_type": "INSUFFICIENT_BASELINE", "reason": str(exc), "alternative": "請改查 2025-02-20 至 2026-08-31 期間之日期。"},
                    "explanation": f"### 安全拒答通知\n- {exc}",
                    "evidence_trace": [],
                    "domain_notes": self.rag.retrieve("DIAGNOSE", "YELLOW", query),
                    "verification": {"passed": True, "extracted_count": 0, "unverified_numbers": [], "traceability_rate_pct": 100.0, "hallucination_rate_pct": 0.0, "attempts_used": 1},
                    "limitations": [str(exc)],
                }

            tool_payload["diagnosis"] = diag
            light_code = diag["light"]["code"]
            sc_cmp = diag["system_comparison"]
            registry.register("實際淨尖峰供電能力", sc_cmp["actual_net_supply_wan_kw"], "萬瓩", target_date, "PastSupplyDemand", "實績值")
            registry.register("7週同星期平均供電能力", sc_cmp["baseline_net_supply_wan_kw"], "萬瓩", target_date, "Attribute", "mean(last 7 same weekday)")
            registry.register("供電能力變化量", sc_cmp["supply_delta_wan_kw"], "萬瓩", target_date, "Attribute", "actual - baseline")
            registry.register("實際尖峰負載", sc_cmp["actual_peak_load_wan_kw"], "萬瓩", target_date, "PastSupplyDemand", "實績值")
            registry.register("7週同星期平均負載", sc_cmp["baseline_peak_load_wan_kw"], "萬瓩", target_date, "Attribute", "mean(last 7 same weekday)")
            registry.register("負載變化量", sc_cmp["load_delta_wan_kw"], "萬瓩", target_date, "Attribute", "actual - baseline")
            registry.register("實際備轉容量", sc_cmp["actual_reserve_capacity_wan_kw"], "萬瓩", target_date, "PastSupplyDemand", "實績值")
            registry.register("實際備轉容量率", sc_cmp["actual_reserve_rate_pct"], "%", target_date, "PastSupplyDemand", "重算公式")
            registry.register("7週基準平均備轉率", sc_cmp["baseline_reserve_rate_pct"], "%", target_date, "Attribute", "mean(last 7 same weekday)")

            for d in diag["top_drops"]:
                grp = d["unit_group"]
                registry.register(f"{grp} 當日出力", d["actual_wan_kw"], "萬瓩", target_date, "Attribute", "unit generation")
                registry.register(f"{grp} 7週平均出力", d["baseline_7w_mean_wan_kw"], "萬瓩", target_date, "Attribute", "7-week baseline")
                registry.register(f"{grp} 出力變化", d["delta_wan_kw"], "萬瓩", target_date, "Attribute", "actual - baseline")
                registry.register(f"{grp} 出力變化率", d["delta_pct"], "%", target_date, "Attribute", "delta / baseline * 100")

        notes = self.rag.retrieve(intent, light_code, query)

        if intent == "EXPLAIN":
            for mm in notes.get("mental_models", []):
                cites = ",".join(str(c) for c in mm.get("citations", []))
                for val in extract_numeric_claims(f"{mm.get('meaning', '')} {mm.get('evidence', '')}"):
                    registry.register(f"知識庫 {mm['id']} 引述數值", val, "領域引述", "KB", f"RetrieveKB [{cites}]", mm["title"])
            for c in notes.get("controversies", []):
                cites = ",".join(str(x) for x in c.get("citations", []))
                for val in extract_numeric_claims(f"{c.get('view_a', '')} {c.get('view_b', '')} {c.get('consensus', '')}"):
                    registry.register(f"爭論 {c['id']} 引述數值", val, "領域引述", "KB", f"RetrieveKB [{cites}]", c["question"])

        # Verification Gate loop (up to 3 attempts per Algorithm 1)
        explanation = ""
        ver_result = None
        for attempt in range(1, 4):
            candidate = self._compose_narrative(
                intent,
                tool_payload,
                notes,
                attempt=attempt,
                inject_unverified=inject_unverified_first_attempt,
            )
            if ablation_disable_verify:
                explanation = candidate
                ver_result = verify_response(candidate, registry)
                ver_result.attempts_used = attempt
                break

            ver_result = verify_response(candidate, registry)
            ver_result.attempts_used = attempt
            if ver_result.passed:
                explanation = candidate
                break

        if not ablation_disable_verify and (ver_result is None or not ver_result.passed):
            return {
                "status": "SAFE_FAILURE",
                "intent": intent,
                "entities": parsed,
                "explanation": "### 安全失敗（驗證關卡未通過）\n系統偵測到輸出數字無法完全追溯至工具結果，已依安全準則中止輸出。",
                "evidence_trace": registry.to_list(),
                "domain_notes": notes,
                "verification": {
                    "passed": False,
                    "extracted_count": ver_result.extracted_count if ver_result else 0,
                    "unverified_numbers": ver_result.unverified_numbers if ver_result else [],
                    "traceability_rate_pct": ver_result.traceability_rate_pct if ver_result else 0.0,
                    "hallucination_rate_pct": ver_result.hallucination_rate_pct if ver_result else 100.0,
                    "attempts_used": 3,
                },
                "limitations": ["驗證關卡超過重試上限（2 次）仍無法通過溯源檢查。"],
            }

        limitations = [
            "所有數值均屬【日間尖峰】口徑，不含無太陽光電支撐之夜尖峰備轉率。",
            "台電水火力機組清單（175 部）與補充新機組不包含部分民營電廠細部機組。",
        ]
        if intent == "DIAGNOSE":
            limitations.append("歸因使用「發電出力變化」，出力不等於可用裝置容量。")
        elif intent in ("FORECAST", "WHATIF"):
            limitations.append("歷史日期天氣特徵使用觀測日資料（代表預報完全準確上限）。")

        return {
            "status": "SUCCESS",
            "intent": intent,
            "entities": parsed,
            "payload": tool_payload,
            "explanation": explanation,
            "evidence_trace": registry.to_list(),
            "domain_notes": notes,
            "verification": {
                "passed": ver_result.passed if ver_result else True,
                "extracted_count": ver_result.extracted_count if ver_result else 0,
                "unverified_numbers": ver_result.unverified_numbers if ver_result else [],
                "traceability_rate_pct": ver_result.traceability_rate_pct if ver_result else 100.0,
                "hallucination_rate_pct": ver_result.hallucination_rate_pct if ver_result else 0.0,
                "attempts_used": ver_result.attempts_used if ver_result else 1,
            },
            "limitations": limitations,
        }
