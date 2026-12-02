"""Financial pattern detectors: structuring, pass-through, fan-in/out, loop (spec §11.7)."""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from typing import Any

import networkx as nx
from sqlalchemy.orm import Session

from app.core.settings_store import get_setting
from app.db.models.analysis import AnalysisFlag
from app.db.models.cases import Transaction

FINANCE_FLAG_KINDS = ("structuring", "pass_through", "fan_in", "fan_out", "loop")


def _fmt_inr(amount: float) -> str:
    """Format an amount in Indian rupee grouping for plain-language reasons."""
    val = int(round(amount))
    s = str(abs(val))
    if len(s) <= 3:
        out = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        out = ",".join(reversed(groups)) + "," + last3
    return f"Rs {'-' if val < 0 else ''}{out}"


def _fingerprint(kind: str, txn_ids: list[str]) -> str:
    raw = f"{kind}:{','.join(sorted(set(txn_ids)))}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _upsert_finance_flags(
    db: Session,
    case_id: uuid.UUID,
    run_id: uuid.UUID | None,
    detected: list[dict[str, Any]],
) -> int:
    """Upsert detected finance flags and remove stale open finance flags."""
    active_fps: set[tuple[str, str]] = set()
    added = 0

    for item in detected:
        fp = _fingerprint(item["kind"], item["txn_ids"])
        active_fps.add((item["kind"], fp))
        existing = (
            db.query(AnalysisFlag)
            .filter(
                AnalysisFlag.case_id == case_id,
                AnalysisFlag.kind == item["kind"],
                AnalysisFlag.fingerprint == fp,
            )
            .first()
        )
        if existing is not None:
            if existing.state == "open":
                existing.run_id = run_id
                existing.score = Decimal(str(round(item["score"], 3)))
                existing.reasons = [item["reason"]]
                existing.data = item["data"]
            continue

        db.add(
            AnalysisFlag(
                case_id=case_id,
                run_id=run_id,
                kind=item["kind"],
                subject_key=item["subject_key"],
                subject_label=item["subject_label"],
                fingerprint=fp,
                score=Decimal(str(round(item["score"], 3))),
                reasons=[item["reason"]],
                data=item["data"],
                state="open",
            )
        )
        added += 1

    # Remove stale open finance flags that no longer match
    existing_open = (
        db.query(AnalysisFlag)
        .filter(
            AnalysisFlag.case_id == case_id,
            AnalysisFlag.kind.in_(FINANCE_FLAG_KINDS),
            AnalysisFlag.state == "open",
        )
        .all()
    )
    for row in existing_open:
        if (row.kind, row.fingerprint) not in active_fps:
            db.delete(row)

    db.flush()
    return added


def detect_finance_patterns_from_rows(
    txns: list[dict[str, Any]],
    *,
    structuring_threshold: float = 50000.0,
    structuring_margin_pct: float = 15.0,
    structuring_window_hours: int = 72,
    structuring_min_count: int = 3,
    pass_through_min_amount: float = 50000.0,
    pass_through_minutes: int = 60,
    pass_through_ratio: float = 0.85,
    fan_min_counterparties: int = 5,
    fan_window_days: int = 7,
    loop_max_hops: int = 5,
    loop_window_days: int = 10,
) -> list[dict[str, Any]]:
    """Pure detector function over transaction dicts (used by pipeline and unit tests)."""
    if not txns:
        return []

    sorted_txns = sorted(txns, key=lambda t: t["txn_time"])
    flags: list[dict[str, Any]] = []

    # 1. Structuring
    low = structuring_threshold * (1.0 - structuring_margin_pct / 100.0)
    by_sender: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in sorted_txns:
        if t.get("from_account") and low <= float(t["amount"]) < structuring_threshold:
            by_sender[t["from_account"]].append(t)

    win_delta = timedelta(hours=structuring_window_hours)
    for acct, rows in by_sender.items():
        windows: list[list[dict[str, Any]]] = []
        for i, start_row in enumerate(rows):
            end_ts = start_row["txn_time"] + win_delta
            win = [r for r in rows[i:] if r["txn_time"] <= end_ts]
            if len(win) >= structuring_min_count:
                if windows and any(r["id"] in {x["id"] for x in windows[-1]} for r in win):
                    seen_ids = {x["id"] for x in windows[-1]}
                    for r in win:
                        if r["id"] not in seen_ids:
                            windows[-1].append(r)
                            seen_ids.add(r["id"])
                else:
                    windows.append(list(win))
        for win in windows:
            amts = [float(r["amount"]) for r in win]
            total = sum(amts)
            score = min(1.0, len(win) / max(1.0, 2.0 * structuring_min_count))
            tids = [str(r["id"]) for r in win]
            accts = sorted({acct} | {str(r["to_account"]) for r in win if r.get("to_account")})
            flags.append(
                {
                    "kind": "structuring",
                    "subject_key": f"A:{acct}",
                    "subject_label": acct,
                    "score": score,
                    "txn_ids": tids,
                    "reason": (
                        f"{len(win)} transfers of {_fmt_inr(min(amts))} to {_fmt_inr(max(amts))} "
                        f"within {structuring_window_hours} hours, total {_fmt_inr(total)}, "
                        f"just under the {_fmt_inr(structuring_threshold)} threshold"
                    ),
                    "data": {"txn_ids": tids, "accounts": accts, "total": total},
                }
            )

    # 2. Pass-through
    incoming_by_acct: dict[str, list[dict[str, Any]]] = defaultdict(list)
    outgoing_by_acct: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in sorted_txns:
        if t.get("to_account"):
            incoming_by_acct[t["to_account"]].append(t)
        if t.get("from_account"):
            outgoing_by_acct[t["from_account"]].append(t)

    pt_delta = timedelta(minutes=pass_through_minutes)
    for acct, ins in incoming_by_acct.items():
        outs = outgoing_by_acct.get(acct, [])
        if not outs:
            continue
        for in_t in ins:
            in_amt = float(in_t["amount"])
            if in_amt < pass_through_min_amount:
                continue
            in_ts = in_t["txn_time"]
            matched_outs = [o for o in outs if in_ts <= o["txn_time"] <= in_ts + pt_delta]
            sum_out = sum(float(o["amount"]) for o in matched_outs)
            if matched_outs and sum_out >= pass_through_ratio * in_amt:
                tids = [str(in_t["id"])] + [str(o["id"]) for o in matched_outs]
                accts = sorted(
                    {acct}
                    | ({str(in_t["from_account"])} if in_t.get("from_account") else set())
                    | {str(o["to_account"]) for o in matched_outs if o.get("to_account")}
                )
                mins = max(
                    1,
                    int((matched_outs[-1]["txn_time"] - in_ts).total_seconds() // 60),
                )
                flags.append(
                    {
                        "kind": "pass_through",
                        "subject_key": f"A:{acct}",
                        "subject_label": acct,
                        "score": min(1.0, sum_out / in_amt),
                        "txn_ids": tids,
                        "reason": (
                            f"{_fmt_inr(in_amt)} received at {in_ts.strftime('%H:%M')} and "
                            f"{_fmt_inr(sum_out)} sent on within {mins} minutes"
                        ),
                        "data": {"txn_ids": tids, "accounts": accts, "sum_out": sum_out},
                    }
                )

    # 3 & 4. Fan-in and Fan-out
    fan_delta = timedelta(days=fan_window_days)
    for kind, grouped, peer_field, verb in [
        ("fan_in", incoming_by_acct, "from_account", "Received from"),
        ("fan_out", outgoing_by_acct, "to_account", "Sent to"),
    ]:
        for acct, rows in grouped.items():
            best_win: list[dict[str, Any]] | None = None
            best_peers: set[str] = set()
            for i, start_r in enumerate(rows):
                end_ts = start_r["txn_time"] + fan_delta
                win = [r for r in rows[i:] if r["txn_time"] <= end_ts and r.get(peer_field)]
                peers = {str(r[peer_field]) for r in win}
                if len(peers) >= fan_min_counterparties and len(peers) > len(best_peers):
                    best_peers = peers
                    best_win = win
            if best_win is not None:
                total = sum(float(r["amount"]) for r in best_win)
                tids = [str(r["id"]) for r in best_win]
                accts = sorted({acct} | best_peers)
                flags.append(
                    {
                        "kind": kind,
                        "subject_key": f"A:{acct}",
                        "subject_label": acct,
                        "score": min(1.0, len(best_peers) / max(1.0, 2.0 * fan_min_counterparties)),
                        "txn_ids": tids,
                        "reason": (
                            f"{verb} {len(best_peers)} different accounts in {fan_window_days} days, "
                            f"total {_fmt_inr(total)}"
                        ),
                        "data": {
                            "txn_ids": tids,
                            "accounts": accts,
                            "counterparties": len(best_peers),
                        },
                    }
                )

    # 5. Loop (simple cycles of length 3..loop_max_hops)
    G = nx.DiGraph()
    edge_txns: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for t in sorted_txns:
        src = t.get("from_account")
        dst = t.get("to_account")
        if src and dst and src != dst:
            G.add_edge(src, dst)
            edge_txns[(src, dst)].append(t)

    if G.number_of_nodes() >= 3 and loop_max_hops >= 3:
        seen_cycle_sets: set[frozenset[str]] = set()
        cycle_count = 0
        for cyc in nx.simple_cycles(G, length_bound=loop_max_hops):
            if cycle_count >= 200:
                break
            cycle_count += 1
            if len(cyc) < 3:
                continue
            cyc_key = frozenset(cyc)
            if cyc_key in seen_cycle_sets:
                continue
            cyc_txns: list[dict[str, Any]] = []
            for idx in range(len(cyc)):
                u = cyc[idx]
                v = cyc[(idx + 1) % len(cyc)]
                cyc_txns.extend(edge_txns[(u, v)])
            if not cyc_txns:
                continue
            times = [t["txn_time"] for t in cyc_txns]
            span_days = (max(times) - min(times)).total_seconds() / 86400.0
            if span_days <= loop_window_days:
                seen_cycle_sets.add(cyc_key)
                tids = [str(t["id"]) for t in cyc_txns]
                flags.append(
                    {
                        "kind": "loop",
                        "subject_key": f"A:{cyc[0]}",
                        "subject_label": cyc[0],
                        "score": min(1.0, 0.5 + 0.1 * len(cyc)),
                        "txn_ids": tids,
                        "reason": (
                            f"Money returned to the starting account through {len(cyc) - 1} "
                            f"other accounts within {max(1, int(round(span_days)))} days"
                        ),
                        "data": {"txn_ids": tids, "accounts": list(cyc)},
                    }
                )

    return flags


def detect_finance_patterns(
    db: Session,
    case_id: uuid.UUID,
    run_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Load case transactions and settings, run detectors, and upsert analysis_flags."""
    rows = (
        db.query(Transaction)
        .filter(Transaction.case_id == case_id)
        .order_by(Transaction.txn_time.asc())
        .all()
    )
    txns = [
        {
            "id": str(r.id),
            "from_account": r.from_account,
            "to_account": r.to_account,
            "amount": float(r.amount),
            "txn_time": r.txn_time,
        }
        for r in rows
    ]
    detected = detect_finance_patterns_from_rows(
        txns,
        structuring_threshold=float(get_setting("finance.structuring_threshold", 50000, db=db)),
        structuring_margin_pct=float(get_setting("finance.structuring_margin_pct", 15, db=db)),
        structuring_window_hours=int(get_setting("finance.structuring_window_hours", 72, db=db)),
        structuring_min_count=int(get_setting("finance.structuring_min_count", 3, db=db)),
        pass_through_min_amount=float(get_setting("finance.pass_through_min_amount", 50000, db=db)),
        pass_through_minutes=int(get_setting("finance.pass_through_minutes", 60, db=db)),
        pass_through_ratio=float(get_setting("finance.pass_through_ratio", 0.85, db=db)),
        fan_min_counterparties=int(get_setting("finance.fan_min_counterparties", 5, db=db)),
        fan_window_days=int(get_setting("finance.fan_window_days", 7, db=db)),
        loop_max_hops=int(get_setting("finance.loop_max_hops", 5, db=db)),
        loop_window_days=int(get_setting("finance.loop_window_days", 10, db=db)),
    )
    added = _upsert_finance_flags(db, case_id, run_id, detected)
    return {"flags_detected": len(detected), "flags_added": added}
