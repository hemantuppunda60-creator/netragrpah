"""Sentence-level relation extraction R1–R8 and structured edge aggregation (spec §10.6)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.option_store import get_options
from app.core.settings_store import get_setting
from app.db.models.cases import CallRecord, Transaction
from app.pipeline.cleaning import parse_amount
from app.pipeline.extract.ner import get_spacy_nlp

_R1_VERBS = re.compile(r"\b(called|phoned|dialled|dialed|rang|contacted|messaged|texted)\b", re.I)
_R2_OUT_VERBS = re.compile(r"\b(transferred|paid|sent|remitted|deposited)\b", re.I)
_R2_IN_VERBS = re.compile(r"\b(credited|received\s+from)\b", re.I)
_R3_CUES = re.compile(
    r"\b(owned\s+by|registered\s+to|registered\s+owner|mobile|phone|acct|account)\b", re.I
)
_R4_CUES = re.compile(
    r"\b(brother|sister|father|mother|son|daughter|wife|husband|cousin|uncle|aunt|nephew|niece|s/o|d/o|w/o|related)\b",
    re.I,
)
_R5_CUES = re.compile(
    r"\b(accomplice|along\s+with|accompanied\s+by|together\s+with|gang|associate|friend|partner|co-accused|co\s+accused|aide)\b",
    re.I,
)
_R6_RESIDES = re.compile(r"\b(resides|lives|resident\s+of)\b", re.I)
_R6_SEEN = re.compile(r"\b(seen|spotted|found|arrived|traced|reported\s+at)\b", re.I)
_R7_EMPLOYED = re.compile(r"\b(works\s+at|employed\s+by|employee\s+of)\b", re.I)
_R7_MEMBER = re.compile(r"\b(member\s+of|belongs\s+to)\b", re.I)


def _match_pair_rule(
    a: dict[str, Any],
    b: dict[str, Any],
    sentence: str,
    amounts: list[float],
) -> tuple[str, float, float | None, bool] | None:
    """Return (rel_type, confidence, amount_sum, reverse_dir) for the first matching rule R1..R8."""
    ta, tb = a["type"], b["type"]

    # R1: called
    if {ta, tb} <= {"Phone", "Person"} and _R1_VERBS.search(sentence):
        return ("called", 0.80, None, False)

    # R2: transferred_money (requires Amount entity or currency amount in sentence)
    if {ta, tb} <= {"BankAccount", "Person"} and amounts:
        if _R2_OUT_VERBS.search(sentence):
            return ("transferred_money", 0.80, amounts[0], False)
        if _R2_IN_VERBS.search(sentence):
            return ("transferred_money", 0.80, amounts[0], True)

    # R3: Person with Phone, Vehicle or BankAccount
    if "Person" in (ta, tb) and ({"Phone", "Vehicle", "BankAccount"} & {ta, tb}):
        other_type = tb if ta == "Person" else ta
        rel = "uses" if other_type == "Phone" else "owns"
        reverse = ta != "Person"
        return (rel, 0.75, None, reverse)

    # R4: family
    if ta == "Person" and tb == "Person" and _R4_CUES.search(sentence):
        return ("family", 0.75, None, False)

    # R5: associated_with / co_accused
    if ta == "Person" and tb == "Person" and _R5_CUES.search(sentence):
        both_accused = a.get("role_hint") == "accused" and b.get("role_hint") == "accused"
        return ("co_accused" if both_accused else "associated_with", 0.70, None, False)

    # R6: seen_at / resides_at
    if "Location" in (ta, tb) and ("Person" in (ta, tb) or "Vehicle" in (ta, tb)):
        reverse = ta == "Location"
        if _R6_RESIDES.search(sentence):
            return ("resides_at", 0.65, None, reverse)
        if _R6_SEEN.search(sentence):
            return ("seen_at", 0.65, None, reverse)

    # R7: employed_by / member_of
    if "Person" in (ta, tb) and "Organization" in (ta, tb):
        reverse = ta == "Organization"
        if _R7_EMPLOYED.search(sentence):
            return ("employed_by", 0.70, None, reverse)
        if _R7_MEMBER.search(sentence):
            return ("member_of", 0.70, None, reverse)

    # R8: mentioned_with
    if "Person" in (ta, tb):
        return ("mentioned_with", 0.40, None, False)

    return None


def extract_relations(
    db: Session,
    *,
    pages: list[dict[str, Any]],
    entities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Extract R1–R8 sentence-level relations from entities (§10.6)."""
    min_conf = float(get_setting("ingest.entity_min_confidence", default=0.5, db=db) or 0.5)
    opts = get_options("relationship_type", db=db)
    active_rel_types = {o["value"] for o in opts if o.get("is_active", True)}

    nlp = get_spacy_nlp()
    by_page: dict[int, list[dict[str, Any]]] = {}
    for e in entities:
        by_page.setdefault(int(e["page"]), []).append(e)

    rels: list[dict[str, Any]] = []
    mentioned_with_rels: list[dict[str, Any]] = []

    for p in pages:
        page_no = int(p["page"])
        text = p.get("text") or ""
        page_ents = by_page.get(page_no, [])
        if len(page_ents) < 2:
            continue

        doc = nlp(text[:100_000])
        for s_idx, sent in enumerate(doc.sents, start=1):
            sent_ents = [e for e in page_ents if sent.start_char <= e["start"] < sent.end_char]
            if len(sent_ents) < 2:
                continue

            amounts: list[float] = []
            for e in sent_ents:
                if e["type"] == "Amount":
                    amt = parse_amount(e["normalized"])
                    if amt is not None:
                        amounts.append(float(amt))

            non_amount = [e for e in sent_ents if e["type"] != "Amount"]
            for i in range(len(non_amount)):
                for j in range(i + 1, len(non_amount)):
                    a, b = non_amount[i], non_amount[j]
                    matched = _match_pair_rule(a, b, sent.text, amounts)
                    if matched is None:
                        continue
                    rel_type, conf, amt_sum, reverse = matched
                    if active_rel_types and rel_type not in active_rel_types:
                        continue
                    if conf < min_conf and rel_type != "mentioned_with":
                        continue
                    if rel_type == "mentioned_with" and min_conf > 0.40:
                        continue

                    subj, obj = (b, a) if reverse else (a, b)
                    rel_obj = {
                        "id": f"r_{uuid.uuid4().hex[:12]}",
                        "subject_id": subj["id"],
                        "predicate": rel_type,
                        "object_id": obj["id"],
                        "confidence": conf,
                        "amount_sum": amt_sum,
                        "sentence": sent.text.strip(),
                        "page": page_no,
                        "source_ref": f"page {page_no}, sentence {s_idx}",
                        "_distance": abs(a["start"] - b["start"]),
                    }
                    if rel_type == "mentioned_with":
                        mentioned_with_rels.append(rel_obj)
                    else:
                        rels.append(rel_obj)

    # Cap mentioned_with at 200 per document (§10.6)
    mentioned_with_rels.sort(key=lambda r: (-r["confidence"], r["_distance"]))
    combined = rels + mentioned_with_rels[:200]
    for r in combined:
        r.pop("_distance", None)
    return combined


def extract_structured_edges(
    db: Session,
    *,
    case_id: uuid.UUID,
    evidence_id: uuid.UUID,
) -> list[dict[str, Any]]:
    """Build aggregated edges from call_records and transactions for one evidence file (§10.6)."""
    edges: list[dict[str, Any]] = []

    calls = (
        db.query(CallRecord)
        .filter(CallRecord.case_id == case_id, CallRecord.evidence_id == evidence_id)
        .all()
    )
    call_agg: dict[tuple[str, str], dict[str, Any]] = {}
    for c in calls:
        key = (c.caller, c.receiver)
        entry = call_agg.setdefault(
            key,
            {"weight": 0, "first_ts": c.started_at, "last_ts": c.started_at},
        )
        entry["weight"] += 1
        if c.started_at < entry["first_ts"]:
            entry["first_ts"] = c.started_at
        if c.started_at > entry["last_ts"]:
            entry["last_ts"] = c.started_at

    for (caller, receiver), agg in call_agg.items():
        edges.append(
            {
                "src_label": "Phone",
                "src_key": caller,
                "src_name": caller,
                "dst_label": "Phone",
                "dst_key": receiver,
                "dst_name": receiver,
                "rel_type": "called",
                "directed": True,
                "origin": "import",
                "weight": agg["weight"],
                "amount_sum": None,
                "first_ts": agg["first_ts"],
                "last_ts": agg["last_ts"],
                "confidence": 1.0,
                "source_ref": "call_records",
            }
        )

    txns = (
        db.query(Transaction)
        .filter(Transaction.case_id == case_id, Transaction.evidence_id == evidence_id)
        .all()
    )
    txn_agg: dict[tuple[str, str], dict[str, Any]] = {}
    for t in txns:
        fa = f"upi:{t.from_account}" if "@" in t.from_account else t.from_account
        ta = f"upi:{t.to_account}" if "@" in t.to_account else t.to_account
        key = (fa, ta)
        entry = txn_agg.setdefault(
            key,
            {
                "weight": 0,
                "amount_sum": 0.0,
                "first_ts": t.txn_time,
                "last_ts": t.txn_time,
                "from_name": t.from_name,
                "to_name": t.to_name,
            },
        )
        entry["weight"] += 1
        entry["amount_sum"] += float(t.amount)
        if t.txn_time < entry["first_ts"]:
            entry["first_ts"] = t.txn_time
        if t.txn_time > entry["last_ts"]:
            entry["last_ts"] = t.txn_time

    for (fa, ta), agg in txn_agg.items():
        edges.append(
            {
                "src_label": "BankAccount",
                "src_key": fa,
                "src_name": agg["from_name"] or fa,
                "dst_label": "BankAccount",
                "dst_key": ta,
                "dst_name": agg["to_name"] or ta,
                "rel_type": "transferred_money",
                "directed": True,
                "origin": "import",
                "weight": agg["weight"],
                "amount_sum": round(agg["amount_sum"], 2),
                "first_ts": agg["first_ts"],
                "last_ts": agg["last_ts"],
                "confidence": 1.0,
                "source_ref": "transactions",
            }
        )

    return edges
