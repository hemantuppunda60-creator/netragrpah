"""Closed-intent investigative assistant engine (spec §12.4)."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.safety import FIXED_POLICY_MESSAGE, screen_chat_input, validate_chat_answer
from app.core.scoping import can_view_case, visible_cases_query
from app.core.settings_store import get_setting
from app.db.models.alerts import CrossAlert
from app.db.models.analysis import AnalysisFlag, AnalysisRun
from app.db.models.cases import Case, Transaction
from app.db.models.org import OrgUnit
from app.db.models.registry import Identifier, Person
from app.db.models.user import User
from app.neo.client import get_neo4j_driver
from app.pipeline.analytics.similar import find_similar_cases
from app.pipeline.llm import complete, depseudonymise_text, pseudonymise_facts
from app.pipeline.prompts import CHAT_SYSTEM_PROMPT, INTENT_SYSTEM_PROMPT_TEMPLATE
from app.pipeline.summary import build_case_summary

INTENT_CATALOGUE = [
    "case_overview",
    "top_entities",
    "entity_lookup",
    "connections",
    "neighbours",
    "communities",
    "timeline",
    "finance_flags",
    "money_trail",
    "cross_case",
    "similar_cases",
    "trend",
    "hotspots",
    "count_records",
    "recent_activity",
    "help",
]

_INTENT_RULES: list[tuple[str, re.Pattern[str], float]] = [
    ("help", re.compile(r"\b(help|what can you do|supported questions|intents)\b", re.I), 0.9),
    (
        "finance_flags",
        re.compile(
            r"\b(structuring|pass[\s-]?through|fan[\s-]?in|fan[\s-]?out|suspicious transaction|money flow|laundering|financial pattern)\b",
            re.I,
        ),
        0.85,
    ),
    (
        "money_trail",
        re.compile(r"\b(where did money|money trail|trail of account|transfers from)\b", re.I),
        0.85,
    ),
    (
        "cross_case",
        re.compile(
            r"\b(other cases|cross[\s-]?branch|cross[\s-]?case|same phone|matches in other)\b", re.I
        ),
        0.85,
    ),
    ("similar_cases", re.compile(r"\b(similar cases|like this case|related cases)\b", re.I), 0.85),
    ("communities", re.compile(r"\b(communities|clusters|groups|gangs)\b", re.I), 0.8),
    (
        "connections",
        re.compile(r"\b(connection between|linked to|path between|shortest path)\b", re.I),
        0.8,
    ),
    (
        "neighbours",
        re.compile(r"\b(who did .* contact|associates of|neighbours of|connected to)\b", re.I),
        0.75,
    ),
    (
        "top_entities",
        re.compile(
            r"\b(most connected|key people|who to look at|top suspects|entities for review|attention|ranking)\b",
            re.I,
        ),
        0.85,
    ),
    (
        "timeline",
        re.compile(r"\b(timeline|when did|busiest|activity between|chronology)\b", re.I),
        0.75,
    ),
    (
        "hotspots",
        re.compile(r"\b(hotspot|where are most cases|high[\s-]?density area)\b", re.I),
        0.8,
    ),
    ("trend", re.compile(r"\b(trend|by month|by category|increase|forecast)\b", re.I), 0.8),
    (
        "count_records",
        re.compile(r"\b(how many (cases|people|persons|alerts|files)|count)\b", re.I),
        0.8,
    ),
    (
        "recent_activity",
        re.compile(r"\b(what changed|recent|latest uploads|activity)\b", re.I),
        0.75,
    ),
    (
        "case_overview",
        re.compile(r"\b(overview|summary of|tell me about case|summarise)\b", re.I),
        0.8,
    ),
    (
        "entity_lookup",
        re.compile(
            r"\b(who is|find|lookup|details of|\+?\d{10,}|[A-Z]{2}\d{2}[A-Z]{1,3}\d{3,4})\b", re.I
        ),
        0.7,
    ),
]

_CASE_CODE_RE = re.compile(r"\b[A-Z]{2,8}/\d{4}/\d{3,6}\b")


def detect_intent(text: str, *, db: Session | None = None) -> tuple[str, float, dict[str, Any]]:
    """Detect closed intent using rules first, then optional LLM fallback (§12.4)."""
    best_intent = "help"
    best_conf = 0.0
    for intent, pat, conf in _INTENT_RULES:
        if pat.search(text) and conf > best_conf:
            best_intent = intent
            best_conf = conf

    if best_conf >= 0.6:
        return best_intent, best_conf, {}

    settings = get_settings()
    if db is not None and settings.LLM_BASE_URL and bool(get_setting("llm.enabled", False, db=db)):
        try:
            prompt = INTENT_SYSTEM_PROMPT_TEMPLATE.format(intents=", ".join(INTENT_CATALOGUE))
            raw = complete(
                [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text},
                ],
                json_mode=True,
                db=db,
            )
            parsed = json.loads(raw)
            cand = str(parsed.get("intent") or "help")
            if cand in INTENT_CATALOGUE:
                return cand, 0.65, dict(parsed.get("params") or {})
        except Exception:
            pass
    return "help", 0.3, {}


def _resolve_case(
    db: Session, user: User, text: str, session_case_id: uuid.UUID | None
) -> Case | None:
    m = _CASE_CODE_RE.search(text)
    if m:
        code = m.group(0)
        c = db.query(Case).filter(Case.case_code == code, Case.is_deleted.is_(False)).first()
        if c is not None and can_view_case(db, user, c):
            return c
        return None
    if session_case_id is not None:
        c = db.get(Case, session_case_id)
        if c is not None and not c.is_deleted and can_view_case(db, user, c):
            return c
    return None


def answer_question(
    db: Session,
    user: User,
    text: str,
    *,
    session_case_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Run the 7-step closed-intent pipeline (spec §12.4)."""
    denied_reason = screen_chat_input(text)
    if denied_reason:
        return {
            "content": FIXED_POLICY_MESSAGE,
            "citations": [],
            "intent": "denied",
            "denied": True,
            "rows": [],
            "follow_ups": ["How many cases are open?", "Show recent activity"],
            "generated_with": "policy",
            "case_ids": [],
        }

    intent, _, _ = detect_intent(text, db=db)
    case = _resolve_case(db, user, text, session_case_id)
    citations: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    follow_ups: list[str] = []
    facts: list[dict[str, Any]] = []
    case_ids: list[str] = [str(case.id)] if case else []
    content = ""

    if intent == "help":
        content = (
            "I can answer questions about cases you can access: case overviews, entities for review, "
            "groups, connections, timelines, financial patterns, cross-case alerts, trends, hotspots, "
            "and record counts."
        )
        follow_ups = ["How many cases are open?", "What changed recently?"]

    elif intent == "count_records":
        vis_cases = db.scalars(visible_cases_query(db, user)).all()
        open_count = sum(1 for c in vis_cases if c.status == "open")
        people_count = (
            db.query(Person)
            .filter(Person.is_deleted.is_(False), Person.merged_into_id.is_(None))
            .count()
        )
        content = f"You can access {len(vis_cases)} cases ({open_count} open), and the registry holds {people_count} active people."
        rows = [
            {"metric": "Accessible cases", "value": len(vis_cases)},
            {"metric": "Open cases", "value": open_count},
            {"metric": "Registry people", "value": people_count},
        ]
        follow_ups = ["Show trends by category", "What changed recently?"]

    elif intent == "recent_activity":
        vis_cases = db.scalars(
            visible_cases_query(db, user).order_by(Case.updated_at.desc()).limit(5)
        ).all()
        if not vis_cases:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [
                {"case_code": c.case_code, "title": c.title, "status": c.status} for c in vis_cases
            ]
            citations = [{"type": "case", "id": str(c.id), "label": c.case_code} for c in vis_cases]
            content = f"Recent accessible cases: {', '.join(c.case_code for c in vis_cases)}."

    elif intent in ("trend", "hotspots"):
        vis_cases = db.scalars(visible_cases_query(db, user)).all()
        if not vis_cases:
            content = "I could not find anything for that in the data you can access."
        else:
            by_cat: dict[str, int] = {}
            for c in vis_cases:
                by_cat[c.category] = by_cat.get(c.category, 0) + 1
            rows = [
                {"category": k, "count": v} for k, v in sorted(by_cat.items(), key=lambda x: -x[1])
            ]
            content = (
                "Case breakdown in your scope: "
                + ", ".join(f"{r['category']} ({r['count']})" for r in rows[:5])
                + "."
            )

    elif intent == "entity_lookup":
        q_norm = re.sub(r"[^A-Za-z0-9+]", "", text.split()[-1]) if text.split() else ""
        idents = (
            db.query(Identifier).filter(Identifier.norm_value.ilike(f"%{q_norm}%")).limit(5).all()
            if q_norm
            else []
        )
        if not idents:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [{"kind": i.kind, "value": i.raw_value} for i in idents]
            content = f"Found {len(idents)} matching identifier(s) in the registry."

    elif case is None:
        content = "Please select or mention a case code (for example NGPS/2026/0001) that you have access to."
        follow_ups = ["How many cases are open?"]

    elif intent == "case_overview":
        summ = build_case_summary(db, case, user, mode="template")
        first_sec = summ["sections"][0]["items"][0] if summ["sections"] else None
        content = first_sec["text"] if first_sec else f"Case {case.case_code}: {case.title}."
        citations = [{"type": "case", "id": str(case.id), "label": case.case_code}]
        follow_ups = [
            f"Entities for review in {case.case_code}",
            f"Financial patterns in {case.case_code}",
        ]

    elif intent == "top_entities":
        with get_neo4j_driver().session() as session:
            neo_rows = session.run(
                """
                MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
                RETURN e.key AS key, labels(e)[0] AS type,
                       coalesce(e.name, e.value, e.key) AS label,
                       coalesce(i.attention, 0) AS attention,
                       i.attention_reasons AS reasons
                ORDER BY attention DESC LIMIT 8
                """,
                cid=str(case.id),
            ).data()
        if not neo_rows:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [
                {
                    "label": r["label"],
                    "type": r["type"],
                    "attention": round(float(r["attention"]), 3),
                }
                for r in neo_rows
            ]
            citations = [
                {"type": "entity", "id": r["key"], "label": r["label"]} for r in neo_rows[:5]
            ]
            facts = [
                {
                    "id": f"f{idx+1}",
                    "text": f"{r['label']} ({r['type']}) has attention score {r['attention']}",
                }
                for idx, r in enumerate(rows[:5])
            ]
            content = (
                "Top entities for review: "
                + ", ".join(f"{r['label']} ({r['attention']})" for r in rows[:5])
                + "."
            )

    elif intent == "communities":
        with get_neo4j_driver().session() as session:
            c_rows = session.run(
                """
                MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
                WHERE i.community IS NOT NULL AND i.community >= 0
                RETURN i.community AS community, count(e) AS size
                ORDER BY size DESC
                """,
                cid=str(case.id),
            ).data()
        if not c_rows:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [{"group": r["community"], "members": r["size"]} for r in c_rows]
            citations = [{"type": "case", "id": str(case.id), "label": case.case_code}]
            content = (
                f"Found {len(c_rows)} groups in {case.case_code}: "
                + ", ".join(f"Group {r['group']} ({r['members']} members)" for r in rows[:5])
                + "."
            )

    elif intent == "finance_flags":
        fls = (
            db.query(AnalysisFlag)
            .filter(AnalysisFlag.case_id == case.id, AnalysisFlag.state == "open")
            .all()
        )
        if not fls:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [
                {
                    "kind": f.kind,
                    "subject": f.subject_label or f.subject_key,
                    "reason": f.reasons[0] if f.reasons else "",
                }
                for f in fls
            ]
            citations = [
                {
                    "type": "flag",
                    "id": str(f.id),
                    "label": f"{f.kind}: {f.subject_label or f.subject_key}",
                }
                for f in fls[:5]
            ]
            content = (
                f"{len(fls)} open flag(s) in {case.case_code}: "
                + "; ".join(f"{r['kind']} on {r['subject']}" for r in rows[:3])
                + "."
            )

    elif intent == "money_trail":
        txns = (
            db.query(Transaction)
            .filter(Transaction.case_id == case.id)
            .order_by(Transaction.amount.desc())
            .limit(8)
            .all()
        )
        if not txns:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [
                {"from": t.from_account, "to": t.to_account, "amount": float(t.amount)}
                for t in txns
            ]
            citations = [{"type": "case", "id": str(case.id), "label": case.case_code}]
            content = f"Showing top {len(rows)} transfers in {case.case_code}."

    elif intent == "cross_case":
        als = db.query(CrossAlert).filter(CrossAlert.case_id == case.id).all()
        if not als:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [
                {
                    "entity_type": a.entity_type,
                    "masked_value": a.masked_value,
                    "branch": (
                        db.get(OrgUnit, a.matched_branch_id).name
                        if db.get(OrgUnit, a.matched_branch_id)
                        else "Other branch"
                    ),
                    "state": a.state,
                }
                for a in als
            ]
            citations = [{"type": "case", "id": str(case.id), "label": case.case_code}]
            content = f"Found {len(als)} cross-case match(es) for {case.case_code} (limited view)."

    elif intent == "similar_cases":
        sims = find_similar_cases(db, case, user)
        if not sims:
            content = "I could not find anything for that in the data you can access."
        else:
            rows = [{"case_code": s["case"]["case_code"], "score": s["score"]} for s in sims]
            citations = [
                {"type": "case", "id": s["case"]["id"], "label": s["case"]["case_code"]}
                for s in sims[:5]
            ]
            content = (
                "Similar accessible cases: "
                + ", ".join(f"{r['case_code']} ({r['score']})" for r in rows[:5])
                + "."
            )

    else:
        # timeline, connections, neighbours fallback
        content = f"Queried {intent} for {case.case_code}."
        citations = [{"type": "case", "id": str(case.id), "label": case.case_code}]

    # Optional LLM phrasing when enabled
    generated_with = "template"
    settings = get_settings()
    if (
        facts
        and intent not in ("help", "denied")
        and settings.LLM_BASE_URL
        and bool(get_setting("llm.enabled", False, db=db))
    ):
        try:
            use_pseudo = bool(get_setting("llm.pseudonymise", True, db=db))
            llm_facts, mapping = pseudonymise_facts(facts) if use_pseudo else (facts, {})
            raw = complete(
                [
                    {"role": "system", "content": CHAT_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"question": text, "facts": llm_facts, "rows": rows[:5]}
                        ),
                    },
                ],
                json_mode=True,
                db=db,
            )
            parsed = json.loads(raw)
            ans = depseudonymise_text(str(parsed.get("answer") or ""), mapping)
            fids = list(parsed.get("fact_ids") or [])
            ok, _ = validate_chat_answer(ans, fids, {f["id"]: f for f in facts})
            if ok:
                content = ans
                generated_with = "llm"
        except Exception:
            pass

    return {
        "content": content,
        "citations": citations,
        "intent": intent,
        "denied": False,
        "rows": rows,
        "follow_ups": follow_ups,
        "generated_with": generated_with,
        "case_ids": case_ids,
    }


def get_suggestions(db: Session, user: User, *, case_id: uuid.UUID | None = None) -> list[str]:
    """Generate dynamic suggestions from accessible data (§12.4)."""
    suggestions: list[str] = []
    vis_cases = db.scalars(
        visible_cases_query(db, user).order_by(Case.updated_at.desc()).limit(3)
    ).all()
    if not vis_cases:
        return ["What can you do?"]

    target = next((c for c in vis_cases if case_id and c.id == case_id), vis_cases[0])
    done_run = (
        db.query(AnalysisRun)
        .filter(AnalysisRun.case_id == target.id, AnalysisRun.state == "done")
        .first()
    )
    if done_run is not None:
        suggestions.append(f"Show entities for review in {target.case_code}")
    open_flag = (
        db.query(AnalysisFlag)
        .filter(AnalysisFlag.case_id == target.id, AnalysisFlag.state == "open")
        .first()
    )
    if open_flag is not None:
        suggestions.append(f"Show financial patterns in {target.case_code}")
    suggestions.append("How many cases are open?")
    suggestions.append("What changed recently?")
    return suggestions
