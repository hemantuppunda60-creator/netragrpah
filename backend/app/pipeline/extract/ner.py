"""Statistical + rule/dictionary entity extraction and confidence scoring (spec §10.5)."""

from __future__ import annotations

import re
import uuid
from functools import lru_cache
from typing import Any

import spacy
from sqlalchemy.orm import Session

from app.core.settings_store import get_setting
from app.db.models.registry import Person
from app.db.mongo import get_mongo_db
from app.pipeline.cleaning import normalize_name
from app.pipeline.extract.rules import (
    extract_dictionary_entities,
    extract_rule_entities,
    load_dictionary_map,
    load_dictionary_set,
)

_ROLE_CUE_RX = re.compile(
    r"\b(accused|suspect|suspected|charged|arrested|complainant|informant|lodged by|"
    r"victim|deceased|injured|witness|eyewitness|s/o|d/o|w/o|mr\.?|mrs\.?|smt\.?|shri)\b",
    re.IGNORECASE,
)

_TITLE_CASE_NAME_RX = re.compile(r"\b([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){1,3})\b")
_ROLE_SINGLE_NAME_RX = re.compile(
    r"(?i)\b(?:accused|suspect|complainant|victim|witness|arrested|mr\.?|mrs\.?|smt\.?|shri)"
    r"\s+([A-Z][a-z]{2,20}(?:\s+[A-Z][a-z]{2,20}){0,2})\b"
)

_SOURCE_PRIORITY = {"rule": 3, "dictionary": 2, "spacy": 1}


@lru_cache(maxsize=1)
def get_spacy_nlp():
    """Load en_core_web_sm when installed; fall back to blank English sentencizer."""
    try:
        return spacy.load("en_core_web_sm")
    except Exception:
        nlp = spacy.blank("en")
        if "sentencizer" not in nlp.pipe_names:
            nlp.add_pipe("sentencizer")
        return nlp


def _infer_role_hint(prefix_window: str) -> str:
    w = prefix_window.lower()
    if any(k in w for k in ("accused", "arrested", "charged")):
        return "accused"
    if any(k in w for k in ("suspect", "suspected")):
        return "suspect"
    if any(k in w for k in ("complainant", "informant", "lodged by")):
        return "complainant"
    if any(k in w for k in ("victim", "deceased", "injured")):
        return "victim"
    if any(k in w for k in ("witness", "eyewitness")):
        return "witness"
    return "other"


def _sentence_for_offset(text: str, start: int, end: int, nlp: Any) -> str:
    # Fast sentence extraction around [start, end]
    doc = nlp(text[:100_000])
    for sent in doc.sents:
        if sent.start_char <= start <= sent.end_char:
            return sent.text.strip()
    lo = max(0, text.rfind(".", 0, start) + 1)
    hi = text.find(".", end)
    if hi == -1:
        hi = len(text)
    return text[lo : hi + 1].strip()


def _spacy_entities_for_pages(pages: list[dict[str, Any]], nlp: Any) -> list[dict[str, Any]]:
    has_ner = "ner" in nlp.pipe_names
    out: list[dict[str, Any]] = []
    label_map = {
        "PERSON": ("Person", 0.60),
        "GPE": ("Location", 0.55),
        "LOC": ("Location", 0.55),
        "FAC": ("Location", 0.55),
        "ORG": ("Organization", 0.60),
    }

    for p in pages:
        page_no = int(p["page"])
        text = p.get("text") or ""
        for chunk_start in range(0, len(text), 100_000):
            chunk = text[chunk_start : chunk_start + 100_000]
            if has_ner:
                doc = nlp(chunk)
                for ent in doc.ents:
                    if ent.label_ not in label_map:
                        continue
                    etype, base_conf = label_map[ent.label_]
                    out.append(
                        {
                            "type": etype,
                            "text": ent.text.strip(),
                            "normalized": ent.text.strip().lower(),
                            "confidence": base_conf,
                            "source": "spacy",
                            "rule": f"spacy:{ent.label_}",
                            "page": page_no,
                            "start": chunk_start + ent.start_char,
                            "end": chunk_start + ent.end_char,
                        }
                    )
            else:
                # Fallback when en_core_web_sm is unavailable: role-prefixed & Title-Case names
                seen_spans: set[tuple[int, int]] = set()
                for rx in (_ROLE_SINGLE_NAME_RX, _TITLE_CASE_NAME_RX):
                    for m in rx.finditer(chunk):
                        s, e = chunk_start + m.start(1), chunk_start + m.end(1)
                        if (s, e) in seen_spans:
                            continue
                        seen_spans.add((s, e))
                        raw_txt = m.group(1).strip()
                        out.append(
                            {
                                "type": "Person",
                                "text": raw_txt,
                                "normalized": raw_txt.lower(),
                                "confidence": 0.60,
                                "source": "spacy",
                                "rule": "spacy:fallback_person",
                                "page": page_no,
                                "start": s,
                                "end": e,
                            }
                        )
    return out


def extract_entities(
    db: Session,
    *,
    case_id: uuid.UUID,
    pages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Run full §10.5 entity extraction pipeline and return filtered entities."""
    default_cc = str(get_setting("general.default_country_code", default="91", db=db))
    min_conf = float(get_setting("ingest.entity_min_confidence", default=0.5, db=db) or 0.5)

    honorifics = load_dictionary_set(db, "honorifics") or {"mr", "mrs", "ms", "dr", "shri", "smt"}
    name_variants = load_dictionary_map(db, "name_variants") or {
        "md": "mohammed",
        "mohd": "mohammed",
    }
    stopwords_person = load_dictionary_set(db, "stopwords_person")

    # Registry normalized names for +0.15 confidence boost
    reg_names = {
        str(r[0])
        for r in db.query(Person.normalized_name).filter(Person.is_deleted.is_(False)).all()
        if r[0]
    }

    nlp = get_spacy_nlp()
    raw_candidates = (
        extract_rule_entities(db, pages, default_cc=default_cc)
        + extract_dictionary_entities(db, pages)
        + _spacy_entities_for_pages(pages, nlp)
    )

    page_text_map = {int(p["page"]): (p.get("text") or "") for p in pages}

    # Adjust Person confidence & normalise names
    for ent in raw_candidates:
        ptext = page_text_map.get(ent["page"], "")
        prefix = ptext[max(0, ent["start"] - 60) : ent["start"]]
        if ent["type"] == "Person":
            norm = normalize_name(ent["text"], honorifics=honorifics, name_variants=name_variants)
            ent["normalized"] = norm or ent["text"].strip().lower()
            conf = float(ent["confidence"])
            if _ROLE_CUE_RX.search(prefix):
                conf += 0.20
            if ent["normalized"] in reg_names:
                conf += 0.15
            tokens = ent["normalized"].split()
            if len(tokens) <= 1:
                conf -= 0.20
            if (tokens and all(t in stopwords_person for t in tokens)) or any(
                ch.isdigit() for ch in ent["text"]
            ):
                conf -= 0.30
            ent["confidence"] = round(max(0.0, min(1.0, conf)), 3)
            ent["role_hint"] = _infer_role_hint(prefix)

    # Resolve overlapping spans on same page: rule > dictionary > spacy, then confidence
    raw_candidates.sort(
        key=lambda x: (
            x["page"],
            -_SOURCE_PRIORITY.get(x["source"], 0),
            -x["confidence"],
            -(x["end"] - x["start"]),
        )
    )
    kept: list[dict[str, Any]] = []
    for cand in raw_candidates:
        overlaps = False
        for k in kept:
            if k["page"] == cand["page"] and not (
                cand["end"] <= k["start"] or cand["start"] >= k["end"]
            ):
                overlaps = True
                break
        if not overlaps:
            kept.append(cand)

    # Load Mongo entity_corrections for learning & case-level overrides (§10.5 step 6 & §10.6)
    case_corrections: dict[str, dict[str, Any]] = {}
    global_reject_counts: dict[str, set[str]] = {}
    try:
        mdb = get_mongo_db()
        for corr in mdb.entity_corrections.find({"case_id": str(case_id)}):
            case_corrections[str(corr.get("normalized", "")).lower()] = corr
        for corr in mdb.entity_corrections.find({"action": "reject"}):
            norm_k = str(corr.get("normalized", "")).lower()
            if norm_k:
                global_reject_counts.setdefault(norm_k, set()).add(str(corr.get("user_id", "")))
    except Exception:
        pass

    final_entities: list[dict[str, Any]] = []
    for ent in kept:
        norm_k = str(ent["normalized"]).lower()
        corr = case_corrections.get(norm_k)
        if corr:
            act = corr.get("action")
            if act == "reject":
                ent["confidence"] = round(max(0.0, ent["confidence"] - 0.40), 3)
            elif act == "retype" and corr.get("new_type"):
                ent["type"] = corr["new_type"]
            elif act == "link_person" and corr.get("person_code"):
                ent["linked_person_code"] = corr["person_code"]

        if len(global_reject_counts.get(norm_k, set())) >= 3:
            ent["confidence"] = round(max(0.0, ent["confidence"] - 0.20), 3)

        if ent["confidence"] < min_conf:
            continue

        ptext = page_text_map.get(ent["page"], "")
        ent["id"] = f"e_{uuid.uuid4().hex[:12]}"
        ent["sentence"] = _sentence_for_offset(ptext, ent["start"], ent["end"], nlp)
        final_entities.append(ent)

    return final_entities
