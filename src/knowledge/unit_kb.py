"""Power plant unit knowledge base loader and fuzzy resolver."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
UNITS_KB_PATH = PROJECT_ROOT / "kb" / "units.csv"

# Private IPP plants excluded from Taipower's own 175-unit registry (beyond 麥寮/和平 partial series)
UNLISTED_PRIVATE_PLANTS = (
    "國光",
    "星元",
    "森霸",
    "嘉惠",
    "長生",
    "新桃",
    "海湖",
    "豐德",
    "民營電廠",
)


def _normalize_unit_token(text: str) -> str:
    """Normalize unit naming variants such as '興達新2號機' -> '興達新#2'."""
    t = text.strip().upper()
    t = t.replace("電廠", "").replace("機組", "").replace("號機", "")
    t = t.replace("CC", "複循環").replace("複循環", "CC")
    t = t.replace(" ", "").replace("-", "").replace("第", "")
    # Convert trailing digits or #digits uniformly
    t = re.sub(r"#?(\d+)$", r"#\1", t)
    return t


class UnitKnowledgeBase:
    """In-memory query interface over kb/units.csv."""

    def __init__(self, kb_path: Path = UNITS_KB_PATH) -> None:
        self.kb_path = kb_path
        if not kb_path.exists():
            raise FileNotFoundError(f"Unit KB not found at {kb_path}. Run python -m src.data.cleaning first.")
        self.df = pd.read_csv(kb_path)
        self.df["norm_id"] = self.df["unit_id"].astype(str).map(_normalize_unit_token)

    def summary(self) -> dict[str, Any]:
        legacy = self.df[~self.df["is_new_unit"]]
        new_units = self.df[self.df["is_new_unit"]]
        fast = self.df[self.df["ramp_class"] == "FAST"]
        slow = self.df[self.df["ramp_class"] == "SLOW"]
        return {
            "total_units": int(len(self.df)),
            "legacy_units": int(len(legacy)),
            "legacy_capacity_wan_kw": round(float(legacy["capacity_wan_kw"].sum()), 2),
            "new_units": int(len(new_units)),
            "new_capacity_wan_kw": round(float(new_units["capacity_wan_kw"].sum()), 2),
            "total_capacity_wan_kw": round(float(self.df["capacity_wan_kw"].sum()), 2),
            "fast_capacity_wan_kw": round(float(fast["capacity_wan_kw"].sum()), 2),
            "slow_capacity_wan_kw": round(float(slow["capacity_wan_kw"].sum()), 2),
            "max_single_unit_wan_kw": round(float(self.df["capacity_wan_kw"].max()), 2),
        }

    def find_private_plant_mentions(self, query: str) -> list[str]:
        return [kw for kw in UNLISTED_PRIVATE_PLANTS if kw in query]

    def resolve_units(self, queries: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
        """Match natural language unit mentions to kb/units.csv rows."""
        matched: list[dict[str, Any]] = []
        unresolved: list[str] = []
        seen_ids: set[str] = set()

        for raw_q in queries:
            q = raw_q.strip()
            if not q:
                continue
            norm_q = _normalize_unit_token(q)
            exact = self.df[(self.df["unit_id"] == q) | (self.df["norm_id"] == norm_q)]

            if exact.empty:
                # Handle plant-level reference like "通霄某部機組" -> pick representative active unit
                plant_candidates = self.df[self.df["plant_name"].astype(str).apply(lambda p: p in q or q in p)]
                if not plant_candidates.empty:
                    # Prefer largest active unit if user says "某部機組", else first match
                    cand = plant_candidates.sort_values("capacity_wan_kw", ascending=False).iloc[[0]]
                    exact = cand
                else:
                    # Substring match against unit_id
                    sub = self.df[self.df["norm_id"].str.contains(re.escape(norm_q.replace("#", "")), na=False)]
                    if not sub.empty:
                        exact = sub.sort_values("capacity_wan_kw", ascending=False).iloc[[0]]

            if exact.empty:
                unresolved.append(q)
                continue

            for _, row in exact.iterrows():
                uid = str(row["unit_id"])
                if uid in seen_ids:
                    continue
                seen_ids.add(uid)
                matched.append(
                    {
                        "unit_id": uid,
                        "plant_name": str(row["plant_name"]),
                        "fuel_type": str(row["fuel_type"]),
                        "capacity_wan_kw": float(row["capacity_wan_kw"]),
                        "ramp_class": str(row["ramp_class"]),
                        "is_new_unit": bool(row["is_new_unit"]),
                        "status_note": str(row["status_note"]),
                    }
                )

        return matched, unresolved
