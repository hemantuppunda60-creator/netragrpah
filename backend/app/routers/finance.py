"""Case finance summary, transactions ledger, and money-flow trail endpoints (spec §9.8)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import func

from app.core.errors import AppError
from app.core.permissions import FINANCE_VIEW
from app.core.scoping import can_view_case
from app.core.settings_store import get_setting
from app.db.models.analysis import AnalysisFlag
from app.db.models.cases import Case, Transaction
from app.deps import CurrentUser, DbDep, require_permission
from app.pipeline.analytics.finance import FINANCE_FLAG_KINDS

router = APIRouter(prefix="/cases/{case_id}/finance", tags=["finance"])


def _resolve_case(db: DbDep, case_id: str, user: CurrentUser) -> Case:
    try:
        cid = uuid.UUID(case_id)
    except ValueError as exc:
        raise AppError(404, "NOT_FOUND", "Case not found.") from exc
    case = db.get(Case, cid)
    if case is None or case.is_deleted or not can_view_case(db, user, case):
        raise AppError(404, "NOT_FOUND", "Case not found.")
    return case


def _txn_flag_map(db: DbDep, case_id: uuid.UUID) -> tuple[dict[str, list[str]], list[AnalysisFlag]]:
    flags = (
        db.query(AnalysisFlag)
        .filter(AnalysisFlag.case_id == case_id, AnalysisFlag.kind.in_(FINANCE_FLAG_KINDS))
        .all()
    )
    txn_to_flags: dict[str, list[str]] = defaultdict(list)
    for fl in flags:
        for tid in fl.data.get("txn_ids", []) if isinstance(fl.data, dict) else []:
            txn_to_flags[str(tid)].append(str(fl.id))
    return txn_to_flags, flags


@router.get("/summary", dependencies=[require_permission(FINANCE_VIEW)])
def get_finance_summary(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
) -> dict[str, Any]:
    case = _resolve_case(db, case_id, current_user)
    txns = db.query(Transaction).filter(Transaction.case_id == case.id).all()
    txn_to_flags, flags = _txn_flag_map(db, case.id)

    total_volume = sum(float(t.amount) for t in txns)
    accounts: set[str] = set()
    by_channel_map: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"channel": "", "count": 0, "volume": 0.0}
    )
    monthly_map: dict[str, float] = defaultdict(float)

    for t in txns:
        if t.from_account:
            accounts.add(t.from_account)
        if t.to_account:
            accounts.add(t.to_account)
        ch = t.channel or "OTHER"
        by_channel_map[ch]["channel"] = ch
        by_channel_map[ch]["count"] += 1
        by_channel_map[ch]["volume"] += float(t.amount)
        if t.txn_time:
            mkey = t.txn_time.strftime("%Y-%m")
            monthly_map[mkey] += float(t.amount)

    by_kind: dict[str, int] = defaultdict(int)
    for fl in flags:
        if fl.state != "dismissed":
            by_kind[fl.kind] += 1

    rules_in_use = {
        "structuring_threshold": get_setting("finance.structuring_threshold", 50000, db=db),
        "structuring_margin_pct": get_setting("finance.structuring_margin_pct", 15, db=db),
        "structuring_window_hours": get_setting("finance.structuring_window_hours", 72, db=db),
        "structuring_min_count": get_setting("finance.structuring_min_count", 3, db=db),
        "pass_through_min_amount": get_setting("finance.pass_through_min_amount", 50000, db=db),
        "pass_through_minutes": get_setting("finance.pass_through_minutes", 60, db=db),
        "pass_through_ratio": get_setting("finance.pass_through_ratio", 0.85, db=db),
        "fan_min_counterparties": get_setting("finance.fan_min_counterparties", 5, db=db),
        "fan_window_days": get_setting("finance.fan_window_days", 7, db=db),
        "loop_max_hops": get_setting("finance.loop_max_hops", 5, db=db),
        "loop_window_days": get_setting("finance.loop_window_days", 10, db=db),
    }

    return {
        "total_volume": total_volume,
        "txn_count": len(txns),
        "account_count": len(accounts),
        "flagged_count": len([tid for tid, fids in txn_to_flags.items() if fids]),
        "by_kind": dict(by_kind),
        "by_channel": list(by_channel_map.values()),
        "monthly": [{"month": m, "volume": monthly_map[m]} for m in sorted(monthly_map.keys())],
        "rules_in_use": rules_in_use,
    }


@router.get("/transactions", dependencies=[require_permission(FINANCE_VIEW)])
def list_finance_transactions(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    flagged: bool | None = Query(None),
    account: str | None = Query(None),
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    min_amount: float | None = Query(None),
    max_amount: float | None = Query(None),
    channel: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    case = _resolve_case(db, case_id, current_user)
    txn_to_flags, _ = _txn_flag_map(db, case.id)

    q = db.query(Transaction).filter(Transaction.case_id == case.id)
    if account:
        q = q.filter((Transaction.from_account == account) | (Transaction.to_account == account))
    if from_ts:
        q = q.filter(Transaction.txn_time >= from_ts)
    if to_ts:
        q = q.filter(Transaction.txn_time <= to_ts)
    if min_amount is not None:
        q = q.filter(Transaction.amount >= min_amount)
    if max_amount is not None:
        q = q.filter(Transaction.amount <= max_amount)
    if channel:
        q = q.filter(func.lower(Transaction.channel) == channel.lower())

    rows = q.order_by(Transaction.txn_time.desc()).all()
    if flagged is True:
        rows = [r for r in rows if txn_to_flags.get(str(r.id))]
    elif flagged is False:
        rows = [r for r in rows if not txn_to_flags.get(str(r.id))]

    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]

    return {
        "items": [
            {
                "id": str(r.id),
                "evidence_id": str(r.evidence_id) if r.evidence_id else None,
                "txn_ref": r.txn_ref,
                "from_account": r.from_account,
                "to_account": r.to_account,
                "amount": float(r.amount),
                "currency": getattr(r, "currency", None) or "INR",
                "txn_time": r.txn_time.isoformat(),
                "channel": r.channel,
                "description": r.description,
                "flag_ids": txn_to_flags.get(str(r.id), []),
            }
            for r in page_rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/trail", dependencies=[require_permission(FINANCE_VIEW)])
def get_finance_trail(
    case_id: str,
    current_user: CurrentUser,
    db: DbDep,
    account: str | None = Query(None),
    flag_id: str | None = Query(None),
    depth: int = Query(3, ge=1, le=5),
) -> dict[str, Any]:
    """Return aggregated account money-flow graph in Node/Edge shape (top 30 flows)."""
    case = _resolve_case(db, case_id, current_user)
    txns = db.query(Transaction).filter(Transaction.case_id == case.id).all()

    seed_accounts: set[str] = set()
    highlight_txns: set[str] = set()
    if account:
        seed_accounts.add(account)
    if flag_id:
        try:
            fl = db.get(AnalysisFlag, uuid.UUID(flag_id))
            if fl and fl.case_id == case.id and isinstance(fl.data, dict):
                seed_accounts.update(str(a) for a in fl.data.get("accounts", []))
                highlight_txns.update(str(t) for t in fl.data.get("txn_ids", []))
        except ValueError:
            pass

    agg: dict[tuple[str, str], dict[str, Any]] = {}
    adj: dict[str, set[str]] = defaultdict(set)
    for t in txns:
        src = t.from_account or "EXTERNAL"
        dst = t.to_account or "EXTERNAL"
        adj[src].add(dst)
        adj[dst].add(src)
        pair = (src, dst)
        if pair not in agg:
            agg[pair] = {"source": src, "target": dst, "amount": 0.0, "count": 0, "flagged": False}
        agg[pair]["amount"] += float(t.amount)
        agg[pair]["count"] += 1
        if str(t.id) in highlight_txns:
            agg[pair]["flagged"] = True

    allowed_accounts: set[str] | None = None
    if seed_accounts:
        allowed_accounts = set(seed_accounts)
        frontier = set(seed_accounts)
        for _ in range(depth):
            nxt: set[str] = set()
            for a in frontier:
                nxt.update(adj.get(a, set()))
            nxt -= allowed_accounts
            if not nxt:
                break
            allowed_accounts |= nxt
            frontier = nxt

    flows = list(agg.values())
    if allowed_accounts is not None:
        flows = [
            f for f in flows if f["source"] in allowed_accounts and f["target"] in allowed_accounts
        ]

    flows.sort(key=lambda f: -f["amount"])
    truncated = len(flows) > 30
    top_flows = flows[:30]

    node_set: set[str] = set()
    for f in top_flows:
        node_set.add(f["source"])
        node_set.add(f["target"])

    nodes = [
        {
            "key": f"A:{acct}",
            "type": "BankAccount",
            "label": acct,
            "is_seed": acct in seed_accounts,
        }
        for acct in sorted(node_set)
    ]
    edges = [
        {
            "id": f"flow:{f['source']}->{f['target']}",
            "source": f"A:{f['source']}",
            "target": f"A:{f['target']}",
            "rel_type": "SENT_TO",
            "amount": f["amount"],
            "count": f["count"],
            "flagged": f["flagged"],
            "verified": True,
        }
        for f in top_flows
    ]
    return {"nodes": nodes, "edges": edges, "truncated": truncated, "total_flows": len(flows)}
