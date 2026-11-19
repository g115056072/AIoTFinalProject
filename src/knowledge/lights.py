"""Power supply light classification rules (Algorithm 2: ClassifyLight)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LIGHTS_YAML_PATH = PROJECT_ROOT / "kb" / "lights.yaml"

DEFAULT_LIGHTS_CONFIG: dict[str, Any] = {
    "version": "1.0",
    "unit": "萬瓩",
    "absolute_thresholds": {
        "BLACK": {
            "label_zh": "黑燈",
            "status_zh": "限電準備",
            "description_zh": "備轉容量低於或等於 50 萬瓩，供電進入限電準備狀態。",
            "max_capacity_wan_kw": 50.0,
            "operator": "<=",
            "rule_type": "ABSOLUTE_CAPACITY",
        },
        "RED": {
            "label_zh": "紅燈",
            "status_zh": "限電警戒",
            "description_zh": "備轉容量低於或等於 90 萬瓩，供電面臨限電警戒。",
            "max_capacity_wan_kw": 90.0,
            "operator": "<=",
            "rule_type": "ABSOLUTE_CAPACITY",
        },
    },
    "ratio_thresholds": {
        "ORANGE": {
            "label_zh": "橘燈",
            "status_zh": "供電警戒",
            "description_zh": "備轉容量率低於或等於 6%，系統供電餘裕不足。",
            "max_rate_pct": 6.0,
            "operator": "<=",
            "rule_type": "RATIO_PERCENT",
        },
        "YELLOW": {
            "label_zh": "黃燈",
            "status_zh": "供電吃緊",
            "description_zh": "備轉容量率介於 6% 至 10%（不含 10%），系統供電吃緊。",
            "max_rate_pct": 10.0,
            "operator": "<",
            "rule_type": "RATIO_PERCENT",
        },
        "GREEN": {
            "label_zh": "綠燈",
            "status_zh": "供電充裕",
            "description_zh": "備轉容量率達 10% 以上，日間尖峰供電充裕。",
            "min_rate_pct": 10.0,
            "operator": ">=",
            "rule_type": "RATIO_PERCENT",
        },
    },
    "domain_indicators": {
        "max_single_unit_capacity_wan_kw": 130.0,
        "max_single_unit_name": "台中新1/2號機、興達新1/2/3號機（各 130 萬瓩）",
        "day_peak_target_pct": 10.0,
        "night_peak_target_pct": 7.0,
    },
    "data_coverage": {
        "start_date": "2023-01-01",
        "historical_end_date": "2026-08-31",
        "forecast_showcase_start": "2026-11-01",
        "forecast_showcase_end": "2026-12-21",
        "private_ipp_plants_excluded": [
            "國光電廠",
            "星元電廠",
            "森霸電廠",
            "嘉惠電廠",
            "長生電廠",
            "新桃電廠",
            "海湖電廠",
            "豐德電廠",
        ],
    },
}


def _parse_scalar(val: str) -> Any:
    val = val.strip()
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    try:
        if "." in val:
            return float(val)
        return int(val)
    except ValueError:
        return val


def _simple_yaml_load(text: str) -> dict[str, Any]:
    """Minimal indentation-based YAML loader for kb/lights.yaml when PyYAML is absent."""
    root: dict[str, Any] = {}
    stack: list[tuple[int, Any]] = [(-1, root)]

    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        raw = lines[idx]
        idx += 1
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()

        parent = stack[-1][1]
        if stripped.startswith("- "):
            item_val = _parse_scalar(stripped[2:])
            if isinstance(parent, list):
                parent.append(item_val)
            continue

        if ":" in stripped:
            key, rest = stripped.split(":", 1)
            key = key.strip()
            rest = rest.strip()
            if rest == "":
                # Peek next non-empty line to decide dict vs list
                next_is_list = False
                for look_idx in range(idx, len(lines)):
                    nxt = lines[look_idx].strip()
                    if not nxt or nxt.startswith("#"):
                        continue
                    next_is_list = nxt.startswith("- ")
                    break
                container: Any = [] if next_is_list else {}
                if isinstance(parent, dict):
                    parent[key] = container
                    stack.append((indent, container))
            else:
                if isinstance(parent, dict):
                    parent[key] = _parse_scalar(rest)
    return root


def load_lights_config(path: Path = LIGHTS_YAML_PATH) -> dict[str, Any]:
    """Load light rule configuration from kb/lights.yaml."""
    if not path.exists():
        return DEFAULT_LIGHTS_CONFIG
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(text)
        if isinstance(loaded, dict):
            return loaded
    except Exception:
        pass
    parsed = _simple_yaml_load(text)
    return parsed if parsed else DEFAULT_LIGHTS_CONFIG


def classify_light(reserve_capacity_wan_kw: float, reserve_rate_pct: float, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Implement Algorithm 2: ClassifyLight.

    Priority order:
      1. Absolute reserve capacity (<= 50 -> BLACK, <= 90 -> RED)
      2. Reserve margin ratio (<= 6% -> ORANGE, < 10% -> YELLOW, >= 10% -> GREEN)
    """
    cfg = config or load_lights_config()
    abs_cfg = cfg["absolute_thresholds"]
    ratio_cfg = cfg["ratio_thresholds"]
    max_unit_cap = float(cfg["domain_indicators"]["max_single_unit_capacity_wan_kw"])

    r_cap = float(reserve_capacity_wan_kw)
    r_pct = float(reserve_rate_pct)
    n1_ratio = round(r_cap / max_unit_cap, 2)

    if r_cap <= float(abs_cfg["BLACK"]["max_capacity_wan_kw"]):
        code = "BLACK"
        meta = abs_cfg["BLACK"]
        reason = f"備轉容量 {r_cap:.2f} 萬瓩 ≤ {abs_cfg['BLACK']['max_capacity_wan_kw']:.0f} 萬瓩（優先適用絕對值規則）"
    elif r_cap <= float(abs_cfg["RED"]["max_capacity_wan_kw"]):
        code = "RED"
        meta = abs_cfg["RED"]
        reason = f"備轉容量 {r_cap:.2f} 萬瓩 ≤ {abs_cfg['RED']['max_capacity_wan_kw']:.0f} 萬瓩（優先適用絕對值規則）"
    elif r_pct <= float(ratio_cfg["ORANGE"]["max_rate_pct"]):
        code = "ORANGE"
        meta = ratio_cfg["ORANGE"]
        reason = f"備轉容量 {r_cap:.2f} 萬瓩 > 90 萬瓩，且備轉容量率 {r_pct:.2f}% ≤ {ratio_cfg['ORANGE']['max_rate_pct']:.0f}%"
    elif r_pct < float(ratio_cfg["YELLOW"]["max_rate_pct"]):
        code = "YELLOW"
        meta = ratio_cfg["YELLOW"]
        reason = f"備轉容量 {r_cap:.2f} 萬瓩 > 90 萬瓩，且 6% < 備轉容量率 {r_pct:.2f}% < 10%"
    else:
        code = "GREEN"
        meta = ratio_cfg["GREEN"]
        reason = f"備轉容量 {r_cap:.2f} 萬瓩 > 90 萬瓩，且備轉容量率 {r_pct:.2f}% ≥ 10%"

    return {
        "code": code,
        "label_zh": meta["label_zh"],
        "status_zh": meta["status_zh"],
        "description_zh": meta["description_zh"],
        "rule_type": meta["rule_type"],
        "reason": reason,
        "reserve_capacity_wan_kw": round(r_cap, 2),
        "reserve_rate_pct": round(r_pct, 2),
        "n1_ratio": n1_ratio,
        "max_single_unit_wan_kw": max_unit_cap,
    }
