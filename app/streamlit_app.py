"""Streamlit interface for GridReserve Agent (Component 8 in DESIGN.md)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

try:
    import streamlit as st
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "Streamlit is not installed in this Python environment. "
        "Please run the standalone Demo Website server instead:\n"
        "  python -m app.web_server"
    ) from exc

from src.agent.planner import GridReserveAgent
from src.analytics.attribution import attribute_low_reserve, detect_low_reserve_days

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@st.cache_resource
def get_agent() -> GridReserveAgent:
    return GridReserveAgent()


def main() -> None:
    st.set_page_config(page_title="GridReserve Agent", page_icon="⚡", layout="wide")
    st.title("⚡ GridReserve Agent — 台灣電網備轉風險推演系統")
    st.caption("氣象驅動負載預測 × 機組情境推演 × 領域知識庫 × 數字溯源驗證關卡")

    agent = get_agent()
    tab_chat, tab_sim, tab_diag, tab_exp = st.tabs(["AI 問答與溯源", "N-1 停機模擬器", "低備轉日歸因", "E1–E4 實驗報告"])

    with tab_chat:
        presets = [
            "明天尖峰負載大約多少？",
            "若興達新2號機跳機，2025-09-18 備轉容量率會變成多少、亮什麼燈？",
            "2025年9月23日備轉為什麼那麼低？",
            "為什麼備轉容量率不能單獨代表缺電風險？",
            "明天夜尖峰安不安全？",
            "若國光電廠跳機，明天備轉率多少？",
        ]
        chosen = st.selectbox("快速範例問題", ["（自訂輸入）"] + presets)
        query = st.text_input("請輸入電網備轉風險問題", value="" if chosen == "（自訂輸入）" else chosen)
        if st.button("執行推演與驗證", type="primary") and query.strip():
            res = agent.run(query.strip())
            col1, col2 = st.columns([2, 1])
            with col1:
                st.markdown(res["explanation"])
            with col2:
                st.metric("執行狀態", res["status"])
                st.metric("辨識意圖", res["intent"])
                st.metric("溯源驗證", f"{res['verification']['traceability_rate_pct']}% (幻覺率 {res['verification']['hallucination_rate_pct']}%)")
            if res["evidence_trace"]:
                st.subheader("數字溯源依據表 (Tool Provenance)")
                st.dataframe(pd.DataFrame(res["evidence_trace"]), use_container_width=True)
            st.info("限制標註：\n" + "\n".join(f"- {l}" for l in res["limitations"]))

    with tab_sim:
        st.subheader("互動式 N-1 機組跳機與氣溫情境模擬")
        c1, c2, c3 = st.columns(3)
        target_date = c1.text_input("推演日期 (YYYY-MM-DD)", value="2025-09-18")
        temp_delta = c2.slider("氣溫擾動 (℃)", -4.0, 5.0, 0.0, 0.5)
        load_delta = c3.slider("負載誤差情境 (%)", -10.0, 10.0, 0.0, 0.5)
        unit_options = sorted(agent.unit_kb.df["unit_id"].tolist())
        selected_units = st.multiselect("選擇停機 / 跳機機組", unit_options, default=["興達新#2"])
        if st.button("執行情境試算"):
            sc = agent.scenario_engine.run_scenario(
                target_date=target_date,
                outage_units=selected_units,
                load_delta_pct=load_delta,
                temp_delta_c=temp_delta,
                supply_mode="pre_incident_weekday_median" if target_date <= "2026-08-31" else "auto",
            )
            st.json(sc)

    with tab_diag:
        low_days = detect_low_reserve_days(10.0)
        sel_date = st.selectbox("選擇歷史低備轉日 (<10%)", [d["date"] for d in low_days])
        if sel_date:
            diag = attribute_low_reserve(sel_date, top_k=8)
            st.write(diag["system_comparison"])
            st.dataframe(pd.DataFrame(diag["top_drops"]), use_container_width=True)
            st.warning(diag["caveat"])

    with tab_exp:
        res_dir = PROJECT_ROOT / "experiments" / "results"
        for fname, title in [
            ("e1_load_forecast.json", "E1 負載預測評估"),
            ("e2_incident_backtest.json", "E2 2025-09 事故回測"),
            ("e3_agent_eval.json", "E3 40題 Agent 評估"),
            ("e4_light_rules.json", "E4 燈號邊界規則測試"),
        ]:
            fpath = res_dir / fname
            if fpath.exists():
                st.subheader(title)
                st.json(json.loads(fpath.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
