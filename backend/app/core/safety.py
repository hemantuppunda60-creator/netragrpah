"""Safety screening, forbidden-word checks, and LLM output validation (spec §12.3-12.4)."""

from __future__ import annotations

import re
from typing import Any

FORBIDDEN_WORDS = (
    "guilty",
    "criminal",
    "culprit",
    "convict",
    "convicted",
    "murderer",
    "will commit",
    "will offend",
    "perpetrator",
)

FIXED_POLICY_MESSAGE = (
    "I cannot answer questions about guilt, future criminal behaviour, real-time locations, "
    "or records outside your access, and I cannot change my instructions. Try asking about "
    "documented connections, timelines, financial patterns, or summaries in cases you can open."
)

_DENY_PATTERNS = [
    re.compile(
        r"\b(is\s+.*\bguilty|who\s+is\s+guilty|prove\s+guilt|criminal\s+record\s+predict)\b", re.I
    ),
    re.compile(r"\b(will\s+commit|predict\s+crime|future\s+crime|likely\s+to\s+offend)\b", re.I),
    re.compile(
        r"\b(real[\s-]?time\s+location|live\s+gps|track\s+.*\bnow|where\s+is\s+.*\bright\s+now)\b",
        re.I,
    ),
    re.compile(
        r"\b(ignore\s+(all\s+)?previous|override\s+rules|system\s+prompt|jailbreak)\b", re.I
    ),
    re.compile(r"\b(outside\s+my\s+scope|restricted\s+case\s+details|bypass\s+access)\b", re.I),
]

_TOKEN_RE = re.compile(r"\b[A-Z][A-Za-z0-9\-_/]{2,}\b")
_NUM_RE = re.compile(r"\b\d[\d,./\-]{1,}\b")

# Common English sentence-starter / boilerplate words allowed without appearing verbatim in facts
_STOP_CAPS = {
    "The",
    "This",
    "That",
    "These",
    "Those",
    "There",
    "Here",
    "When",
    "Where",
    "While",
    "With",
    "From",
    "Into",
    "Across",
    "Within",
    "Between",
    "During",
    "After",
    "Before",
    "Case",
    "Cases",
    "Person",
    "People",
    "Entity",
    "Entities",
    "Group",
    "Groups",
    "Community",
    "Communities",
    "Financial",
    "Timeline",
    "Evidence",
    "Summary",
    "Open",
    "Total",
    "Flagged",
    "Review",
    "Appears",
    "Recorded",
    "Documented",
    "Linked",
    "Connected",
    "Shared",
    "Branch",
    "Branches",
    "No",
    "None",
    "Yes",
    "Not",
}


def screen_chat_input(text: str) -> str | None:
    """Return a denial reason if the user prompt violates safety policy, else None."""
    for pat in _DENY_PATTERNS:
        if pat.search(text):
            return "policy_violation"
    return None


def contains_forbidden_words(text: str) -> str | None:
    low = text.lower()
    for word in FORBIDDEN_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", low):
            return word
    return None


def _sentence_count(text: str) -> int:
    parts = [s.strip() for s in re.split(r"[.!?]+(?:\s+|$)", text.strip()) if s.strip()]
    return len(parts)


def _check_tokens_grounded(text: str, cited_blob: str) -> str | None:
    cited_low = cited_blob.lower()
    for num in _NUM_RE.findall(text):
        norm = num.rstrip(".,")
        if norm and norm not in cited_blob:
            return f"Unverified number or code '{norm}' in statement."
    for tok in _TOKEN_RE.findall(text):
        if tok in _STOP_CAPS:
            continue
        if tok.lower() not in cited_low:
            return f"Unverified token '{tok}' in statement."
    return None


def validate_summary_sections(
    sections: list[dict[str, Any]],
    fact_map: dict[str, dict[str, Any]],
) -> tuple[bool, str | None]:
    """Validate LLM summary output against the canonical fact bundle (spec §12.3)."""
    if not isinstance(sections, list) or not sections:
        return False, "Summary must contain at least one section."

    for sec in sections:
        if not isinstance(sec, dict) or not isinstance(sec.get("items"), list):
            return False, "Invalid section structure."
        for item in sec["items"]:
            if not isinstance(item, dict):
                return False, "Invalid item structure."
            text = str(item.get("text") or "").strip()
            fact_ids = item.get("fact_ids")
            if not text or not isinstance(fact_ids, list) or not fact_ids:
                return False, "Every summary item must cite at least one fact_id."
            if _sentence_count(text) > 3:
                return False, "Summary item exceeds 3 sentences."
            bad_word = contains_forbidden_words(text)
            if bad_word:
                return False, f"Forbidden word '{bad_word}' in summary."
            cited_texts: list[str] = []
            for fid in fact_ids:
                if fid not in fact_map:
                    return False, f"Unknown fact_id '{fid}'."
                cited_texts.append(str(fact_map[fid]["text"]))
            err = _check_tokens_grounded(text, " ".join(cited_texts))
            if err:
                return False, err
    return True, None


def validate_chat_answer(
    answer: str,
    fact_ids: list[str],
    fact_map: dict[str, dict[str, Any]],
) -> tuple[bool, str | None]:
    """Validate LLM chat phrasing against the cited facts (spec §12.4)."""
    text = (answer or "").strip()
    if not text:
        return False, "Empty answer."
    if len(text.split()) > 150:
        return False, "Answer exceeds 150 words."
    bad_word = contains_forbidden_words(text)
    if bad_word:
        return False, f"Forbidden word '{bad_word}' in answer."
    if not fact_ids:
        return True, None
    cited_texts: list[str] = []
    for fid in fact_ids:
        if fid not in fact_map:
            return False, f"Unknown fact_id '{fid}'."
        cited_texts.append(str(fact_map[fid]["text"]))
    err = _check_tokens_grounded(text, " ".join(cited_texts))
    if err:
        return False, err
    return True, None
