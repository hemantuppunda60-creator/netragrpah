"""Canonical fact bundle and case summary builder (spec §12.2 & §12.3)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.safety import validate_summary_sections
from app.core.scoping import can_view_case
from app.core.settings_store import get_setting
from app.db.models.alerts import CrossAlert
from app.db.models.analysis import AnalysisFlag, LinkPrediction
from app.db.models.cases import CallRecord, Case, Evidence, LocationEvent, Transaction
from app.db.models.org import OrgUnit
from app.db.models.user import User
from app.neo.client import get_neo4j_driver
from app.pipeline.llm import complete, depseudonymise_text, pseudonymise_facts
from app.pipeline.prompts import SUMMARY_SYSTEM_PROMPT

SUMMARY_DISCLAIMER = (
    "Generated from recorded documents to support investigators. "
    "It is not evidence and not a finding of guilt. Check source documents."
)


def build_fact_bundle(db: Session, case: Case, user: User) -> dict[str, Any]:
    """Build canonical, cited facts across all 8 summary sections (spec §12.2-12.3)."""
    facts: list[dict[str, Any]] = []
    person_names: list[str] = []
    seq = 0

    def _add(section: str, kind: str, text: str, refs: list[dict[str, Any]]) -> None:
        nonlocal seq
        seq += 1
        facts.append(
            {
                "id": f"f{seq}",
                "section": section,
                "kind": kind,
                "text": text,
                "refs": refs,
            }
        )

    branch = db.get(OrgUnit, case.branch_id)
    branch_name = branch.name if branch else "Unknown branch"

    evs = (
        db.query(Evidence).filter(Evidence.case_id == case.id, Evidence.is_deleted.is_(False)).all()
    )
    calls = db.query(CallRecord).filter(CallRecord.case_id == case.id).all()
    txns = db.query(Transaction).filter(Transaction.case_id == case.id).all()
    locs = db.query(LocationEvent).filter(LocationEvent.case_id == case.id).all()
    flags = db.query(AnalysisFlag).filter(AnalysisFlag.case_id == case.id).all()
    preds = db.query(LinkPrediction).filter(LinkPrediction.case_id == case.id).all()
    alerts = db.query(CrossAlert).filter(CrossAlert.case_id == case.id).all()

    neo_nodes: list[dict[str, Any]] = []
    neo_edges: list[dict[str, Any]] = []
    try:
        with get_neo4j_driver().session() as session:
            neo_nodes = session.run(
                """
                MATCH (c:Case {case_id: $cid})-[i:INCLUDES]->(e)
                RETURN e.key AS key, labels(e)[0] AS type,
                       coalesce(e.name, e.value, e.plate, e.account_no, e.vpa, e.key) AS label,
                       e.status AS status, i.attention AS attention,
                       i.attention_reasons AS reasons, i.community AS community,
                       i.mentions AS mentions, i.role AS role
                ORDER BY coalesce(i.attention, 0) DESC, coalesce(i.mentions, 0) DESC
                """,
                cid=str(case.id),
            ).data()
            neo_edges = session.run(
                """
                MATCH (a)-[r:LINK {case_id: $cid}]->(b)
                RETURN coalesce(a.name, a.value, a.key) AS src_label,
                       coalesce(b.name, b.value, b.key) AS dst_label,
                       r.rel_type AS rel_type, coalesce(r.weight, 1) AS weight,
                       r.ts AS ts
                ORDER BY weight DESC LIMIT 10
                """,
                cid=str(case.id),
            ).data()
    except Exception:
        pass

    case_ref = {"type": "case", "id": str(case.id), "label": case.case_code}

    # 1. Case at a glance
    occ = case.occurred_at.strftime("%Y-%m-%d") if case.occurred_at else "not recorded"
    last_ana = (
        case.analysis_updated_at.strftime("%Y-%m-%d %H:%M UTC")
        if case.analysis_updated_at
        else "not yet run"
    )
    _add(
        "Case at a glance",
        "overview",
        (
            f"Case {case.case_code} ({case.title}) is a {case.category} case in {branch_name}, "
            f"status {case.status}, priority {case.priority}, occurred {occ}. "
            f"It contains {len(evs)} evidence files, {len(neo_nodes)} graph entities, and "
            f"last analysis ran {last_ana}."
        ),
        [case_ref],
    )

    # 2. People and entities for review
    top_n = int(get_setting("ranking.top_n", 10, db=db) or 10)
    for n in neo_nodes[:top_n]:
        lbl = str(n.get("label") or n.get("key"))
        if n.get("type") == "Person":
            person_names.append(lbl)
        reasons = "; ".join(n.get("reasons") or []) or "recorded in case evidence"
        att = round(float(n.get("attention") or 0.0), 3)
        _add(
            "People and entities for review",
            "entity",
            (
                f"{lbl} ({n.get('type')}, status {n.get('status') or 'recorded'}) "
                f"has attention score {att}: {reasons}."
            ),
            [{"type": "entity", "id": str(n["key"]), "label": lbl}],
        )

    # 3. Groups
    comm_members: dict[int, list[str]] = {}
    for n in neo_nodes:
        cid_num = n.get("community")
        if cid_num is not None and int(cid_num) >= 0:
            comm_members.setdefault(int(cid_num), []).append(str(n.get("label") or n["key"]))
    for cid_num, members in sorted(comm_members.items()):
        if len(members) >= 3:
            _add(
                "Groups",
                "community",
                f"Group {cid_num} has {len(members)} members, led by {', '.join(members[:3])}.",
                [case_ref],
            )

    # 4. Key relationships and timeline
    for e in neo_edges[:10]:
        _add(
            "Key relationships and timeline",
            "relationship",
            f"{e['src_label']} is linked via {e['rel_type']} to {e['dst_label']} (weight {e['weight']}).",
            [case_ref],
        )

    dated_ts = (
        [c.started_at for c in calls if c.started_at]
        + [t.txn_time for t in txns if t.txn_time]
        + [loc.occurred_at for loc in locs if loc.occurred_at]
    )
    if dated_ts:
        _add(
            "Key relationships and timeline",
            "timeline",
            (
                f"Recorded activity spans from {min(dated_ts).strftime('%Y-%m-%d')} "
                f"to {max(dated_ts).strftime('%Y-%m-%d')} across {len(calls)} calls, "
                f"{len(txns)} transactions, and {len(locs)} location events."
            ),
            [case_ref],
        )

    # 5. Financial patterns
    open_fin = [
        f
        for f in flags
        if f.state == "open"
        and f.kind in {"structuring", "pass_through", "fan_in", "fan_out", "loop"}
    ]
    for fl in open_fin:
        reason = fl.reasons[0] if fl.reasons else fl.kind
        _add(
            "Financial patterns",
            "flag",
            f"Flagged {fl.kind} on {fl.subject_label or fl.subject_key}: {reason}.",
            [
                {
                    "type": "flag",
                    "id": str(fl.id),
                    "label": f"{fl.kind}: {fl.subject_label or fl.subject_key}",
                }
            ],
        )

    # 6. Connections to other cases
    visible_other = 0
    restricted_other = 0
    for al in alerts:
        mc = db.get(Case, al.matched_case_id)
        if mc is not None and not mc.is_deleted and can_view_case(db, user, mc):
            visible_other += 1
        else:
            restricted_other += 1
    if visible_other or restricted_other:
        _add(
            "Connections to other cases",
            "cross_case",
            (
                f"{visible_other} shared entity matches appear in other visible cases, "
                f"and {restricted_other} further matches exist in restricted cases."
            ),
            [case_ref],
        )

    # 7. Open items
    pending_preds = [p for p in preds if p.state == "pending"]
    failed_evs = [e for e in evs if e.ingest_status == "failed"]
    pending_evs = [e for e in evs if e.ingest_status in ("queued", "running")]
    is_stale = case.analysis_state == "stale"
    if pending_preds or failed_evs or pending_evs or is_stale:
        _add(
            "Open items",
            "open_items",
            (
                f"Open items: {len(pending_preds)} predicted links awaiting review, "
                f"{len(failed_evs)} failed files, {len(pending_evs)} files in progress, "
                f"analysis stale={is_stale}."
            ),
            [case_ref],
        )

    # 8. Data gaps
    if not calls:
        _add("Data gaps", "gap", "No call records uploaded for this case.", [case_ref])
    if not txns:
        _add("Data gaps", "gap", "No financial transactions uploaded for this case.", [case_ref])
    if not locs:
        _add("Data gaps", "gap", "No location events recorded for this case.", [case_ref])

    return {"facts": facts, "person_names": person_names}


def _template_sections(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered_titles = [
        "Case at a glance",
        "People and entities for review",
        "Groups",
        "Key relationships and timeline",
        "Financial patterns",
        "Connections to other cases",
        "Open items",
        "Data gaps",
    ]
    by_sec: dict[str, list[dict[str, Any]]] = {t: [] for t in ordered_titles}
    for f in facts:
        by_sec.setdefault(f["section"], []).append({"text": f["text"], "citations": f["refs"]})
    return [{"title": t, "items": by_sec[t]} for t in ordered_titles if by_sec.get(t)]


def build_case_summary(
    db: Session,
    case: Case,
    user: User,
    *,
    mode: str = "auto",
) -> dict[str, Any]:
    """Build case summary using deterministic templates or validated LLM wording (§12.3)."""
    bundle = build_fact_bundle(db, case, user)
    facts = bundle["facts"]
    fact_map = {f["id"]: f for f in facts}

    settings = get_settings()
    llm_active = bool(
        mode == "auto" and settings.LLM_BASE_URL and bool(get_setting("llm.enabled", False, db=db))
    )

    generated_with = "template"
    sections = _template_sections(facts)

    if llm_active and facts:
        use_pseudo = bool(get_setting("llm.pseudonymise", True, db=db))
        if use_pseudo:
            llm_facts, mapping = pseudonymise_facts(facts, person_names=bundle["person_names"])
        else:
            llm_facts, mapping = facts, {}

        user_msg = json.dumps(
            {
                "facts": [
                    {"id": f["id"], "section": f["section"], "text": f["text"]} for f in llm_facts
                ]
            }
        )
        messages = [
            {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]

        for attempt in range(2):
            try:
                raw = complete(messages, json_mode=True, db=db)
                parsed = json.loads(raw)
                cand_sections = parsed.get("sections") or []
                restored_sections = []
                for sec in cand_sections:
                    restored_items = []
                    for it in sec.get("items", []):
                        txt = depseudonymise_text(str(it.get("text") or ""), mapping)
                        restored_items.append(
                            {"text": txt, "fact_ids": list(it.get("fact_ids") or [])}
                        )
                    restored_sections.append(
                        {"title": str(sec.get("title") or "Summary"), "items": restored_items}
                    )

                ok, err = validate_summary_sections(restored_sections, fact_map)
                if ok:
                    final_sections = []
                    for sec in restored_sections:
                        items_out = []
                        for it in sec["items"]:
                            cits: list[dict[str, Any]] = []
                            for fid in it["fact_ids"]:
                                cits.extend(fact_map[fid]["refs"])
                            items_out.append({"text": it["text"], "citations": cits})
                        final_sections.append({"title": sec["title"], "items": items_out})
                    sections = final_sections
                    generated_with = "llm"
                    break
                if attempt == 0:
                    messages.append({"role": "assistant", "content": raw})
                    messages.append(
                        {
                            "role": "user",
                            "content": f"Validation error: {err}. Fix and return valid JSON.",
                        }
                    )
            except Exception as exc:
                if attempt == 0:
                    messages.append(
                        {
                            "role": "user",
                            "content": f"Error: {exc}. Return valid JSON matching schema.",
                        }
                    )

    return {
        "generated_with": generated_with,
        "generated_at": datetime.now(UTC).isoformat(),
        "case_updated_at": case.updated_at.isoformat() if case.updated_at else None,
        "sections": sections,
        "disclaimer": SUMMARY_DISCLAIMER,
    }
