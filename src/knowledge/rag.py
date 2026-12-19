"""Lightweight Domain Knowledge RAG Retriever over kb/domain_notes.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOMAIN_NOTES_PATH = PROJECT_ROOT / "kb" / "domain_notes.json"


class DomainRAG:
    """Retrieves Mental Models (M1-M5), Controversies (Q2), and Reference Citations."""

    def __init__(self, notes_path: Path = DOMAIN_NOTES_PATH) -> None:
        self.notes_path = notes_path
        data = json.loads(notes_path.read_text(encoding="utf-8"))
        self.mental_models: list[dict[str, Any]] = data.get("mental_models", [])
        self.controversies: list[dict[str, Any]] = data.get("controversies", [])
        self.references: dict[str, str] = data.get("references", {})

    def retrieve(self, intent: str, light_code: str = "GREEN", query: str = "", top_k: int = 3) -> dict[str, Any]:
        """Score and retrieve relevant mental models, controversies, and formatted citations."""
        scored_models: list[tuple[int, dict[str, Any]]] = []
        q_lower = query.lower()

        for mm in self.mental_models:
            score = 0
            tags = mm.get("tags", [])
            if intent in tags:
                score += 3
            if light_code in tags:
                score += 2
            text_blob = f"{mm['title']} {mm['meaning']} {mm['evidence']}".lower()
            for kw in ("夜尖峰", "快速", "品質", "保險", "單機", "n-1", "興達", "林口", "不確定", "分位數", "燈號", "10%", "6%"):
                if kw in q_lower and kw in text_blob:
                    score += 3
            scored_models.append((score, mm))

        scored_models.sort(key=lambda x: x[0], reverse=True)
        selected_models = [item[1] for item in scored_models[:top_k]]

        selected_controversies: list[dict[str, Any]] = []
        for c in self.controversies:
            blob = f"{c['question']} {c['view_a']} {c['view_b']} {c['consensus']}".lower()
            if any(w in q_lower for w in ("10%", "6%", "標準", "高估", "樂觀", "品質", "營運備轉", "爭議", "夜尖峰")):
                if any(w in blob and w in q_lower for w in ("10%", "6%", "標準", "高估", "品質", "樂觀", "夜尖峰")):
                    selected_controversies.append(c)
        if not selected_controversies and intent == "EXPLAIN":
            selected_controversies = self.controversies[:2]

        citation_ids: set[int] = set()
        for mm in selected_models:
            citation_ids.update(mm.get("citations", []))
        for c in selected_controversies:
            citation_ids.update(c.get("citations", []))
        if intent in ("WHATIF", "FORECAST", "EXPLAIN"):
            citation_ids.add(11)

        citations = [
            {"id": cid, "text": self.references.get(str(cid), "")}
            for cid in sorted(citation_ids)
            if str(cid) in self.references
        ]

        return {
            "mental_models": selected_models,
            "controversies": selected_controversies,
            "citations": citations,
        }
