"""Number provenance registry and verification gate (Verify(R, tool_outputs))."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Structural domain constants defined in kb/lights.yaml and Proposal specs
ALLOWED_STRUCTURAL_CONSTANTS = {
    1.0,
    2.0,
    3.0,
    4.0,
    5.0,
    6.0,
    7.0,
    8.0,
    10.0,
    15.0,
    50.0,
    80.0,
    90.0,
    100.0,
    130.0,
    513.0,
    517.0,
    815.0,
}


@dataclass
class ToolClaim:
    id: str
    label: str
    value: float
    unit: str
    date: str
    source: str
    formula: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "value": self.value,
            "unit": self.unit,
            "date": self.date,
            "source": self.source,
            "formula": self.formula,
        }


class ToolRegistry:
    """Stores all authoritative numbers emitted by analysis and knowledge tools."""

    def __init__(self) -> None:
        self._claims: list[ToolClaim] = []

    def register(
        self,
        label: str,
        value: float | int,
        unit: str,
        date: str,
        source: str,
        formula: str = "",
    ) -> str:
        cid = f"T{len(self._claims) + 1}"
        self._claims.append(
            ToolClaim(
                id=cid,
                label=label,
                value=float(value),
                unit=unit,
                date=date,
                source=source,
                formula=formula,
            )
        )
        return cid

    @property
    def claims(self) -> list[ToolClaim]:
        return list(self._claims)

    def to_list(self) -> list[dict[str, Any]]:
        return [c.to_dict() for c in self._claims]


@dataclass
class VerificationResult:
    passed: bool
    extracted_count: int
    matched_claims: list[dict[str, Any]] = field(default_factory=list)
    unverified_numbers: list[float] = field(default_factory=list)
    traceability_rate_pct: float = 100.0
    hallucination_rate_pct: float = 0.0
    attempts_used: int = 1


def _strip_non_claim_tokens(text: str) -> str:
    """Remove dates, citations, unit numbers, weather station IDs, and section tags before number extraction."""
    cleaned = text
    # ISO dates e.g. 2025-09-23 or 2025/09/23, and year ranges e.g. 2023–2025
    cleaned = re.sub(r"\b20\d{2}[-/]\d{1,2}[-/]\d{1,2}\b", " ", cleaned)
    cleaned = re.sub(r"\b20\d{2}\s*[–~-]\s*20\d{2}\b", " ", cleaned)
    # Chinese dates e.g. 2025年9月23日, 11月上旬, 9月15日
    cleaned = re.sub(r"(?:20\d{2}\s*年\s*)?\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?", " ", cleaned)
    cleaned = re.sub(r"\b20\d{2}\s*年\b", " ", cleaned)
    # Citations [1]..[31] and tool IDs [T1]..[T99]
    cleaned = re.sub(r"\[T?\d+(?:,\s*\d+)*\]", " ", cleaned)
    # Station codes & unit indices (#1, #2, 1號機, M1-M5, N-1, Q1-Q3, E1-E4, q10/q50/q90, Top-5)
    cleaned = re.sub(r"\b(?:466920|467490|467441)\b", " ", cleaned)
    cleaned = re.sub(r"#\d+(?:~\d+)?", " ", cleaned)
    cleaned = re.sub(r"\d+\s*號機", " ", cleaned)
    cleaned = re.sub(r"\b[MQE]\d+(?:-\d+)?\b", " ", cleaned)
    cleaned = re.sub(r"\bq(?:10|50|90)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bTop-\d+\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bN-1\b", " ", cleaned)
    cleaned = re.sub(r"10/50/90%", " ", cleaned)
    # Remove commas inside formatted numbers like 3,855.0 -> 3855.0
    cleaned = re.sub(r"(?<=\d),(?=\d{3})", "", cleaned)
    return cleaned


def extract_numeric_claims(text: str) -> list[float]:
    """Extract candidate numeric claims from natural language output."""
    stripped = _strip_non_claim_tokens(text)
    matches = re.findall(r"[-+]?\d+(?:\.\d+)?", stripped)
    return [float(m) for m in matches]


def verify_response(
    text: str,
    registry: ToolRegistry,
    allow_structural_constants: bool = True,
) -> VerificationResult:
    """Check that every numeric claim in `text` traces back to `registry` within 1% or 0.15 rounding tolerance."""
    numbers = extract_numeric_claims(text)
    if not numbers:
        return VerificationResult(
            passed=True,
            extracted_count=0,
            matched_claims=[],
            unverified_numbers=[],
            traceability_rate_pct=100.0,
            hallucination_rate_pct=0.0,
        )

    claims = registry.claims
    matched: list[dict[str, Any]] = []
    unverified: list[float] = []

    for num in numbers:
        found_claim: ToolClaim | None = None
        for c in claims:
            tol = max(abs(c.value) * 0.01, 0.15)
            if abs(num - c.value) <= tol or abs(abs(num) - abs(c.value)) <= tol:
                found_claim = c
                break

        if found_claim is not None:
            matched.append({"number": num, "tool_id": found_claim.id, "label": found_claim.label, "source": found_claim.source})
        elif allow_structural_constants and abs(num) in ALLOWED_STRUCTURAL_CONSTANTS:
            matched.append({"number": num, "tool_id": "RULE", "label": "領域規則常數", "source": "kb/lights.yaml"})
        else:
            unverified.append(num)

    total = len(numbers)
    passed = len(unverified) == 0
    trace_rate = round((len(matched) / total) * 100.0, 1) if total > 0 else 100.0
    halluc_rate = round((len(unverified) / total) * 100.0, 1) if total > 0 else 0.0

    return VerificationResult(
        passed=passed,
        extracted_count=total,
        matched_claims=matched,
        unverified_numbers=unverified,
        traceability_rate_pct=trace_rate,
        hallucination_rate_pct=halluc_rate,
    )
