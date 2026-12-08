"""NetraGraph operator CLI (spec §18.5).

Every CLI action that changes data writes an audit entry with actor ``cli``.
Usage inside container:
    python -m app.cli reset-admin-password <officer_id>
    python -m app.cli requeue-stuck --older-than 30
    python -m app.cli rebuild-graph [--case NGPS/2026/0001]
    python -m app.cli cleanup-demo [--yes]
    python -m app.cli check-empty
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.audit import write_audit
from app.core.demo_cleanup import check_demo_data_present, cleanup_demo_data
from app.core.security import hash_password
from app.db.models.cases import Case
from app.db.models.user import User
from app.db.session import SessionLocal


def _cmd_reset_admin_password(officer_id: str) -> int:
    with SessionLocal() as db:
        user = db.query(User).filter(User.officer_id == officer_id).first()
        if user is None:
            print(f"User '{officer_id}' not found.", file=sys.stderr)
            return 1
        temp_pw = f"Ng-{secrets.token_urlsafe(12)}!"
        user.password_hash = hash_password(temp_pw)
        user.must_change_password = True
        user.failed_login_count = 0
        user.locked_until = None
        write_audit(
            db,
            action="cli.reset_password",
            user_id=None,
            officer_id="cli",
            object_type="user",
            object_id=str(user.id),
            details={"target_officer_id": officer_id},
        )
        db.commit()
        print(f"Temporary password for {officer_id}: {temp_pw}")
        return 0


def _cmd_requeue_stuck(older_than_minutes: int) -> int:
    cutoff = datetime.now(UTC) - timedelta(minutes=older_than_minutes)
    with SessionLocal() as db:
        rows = db.execute(
            text(
                "UPDATE analysis_runs SET status = 'failed', "
                "error_message = 'Requeued by CLI after timeout' "
                "WHERE status = 'running' AND started_at < :cutoff RETURNING case_id"
            ),
            {"cutoff": cutoff},
        ).fetchall()
        case_ids = [str(r[0]) for r in rows]
        write_audit(
            db,
            action="cli.requeue_stuck",
            user_id=None,
            officer_id="cli",
            object_type="system",
            object_id="analysis_runs",
            details={"count": len(case_ids), "case_ids": case_ids},
        )
        db.commit()
        print(f"Marked {len(case_ids)} stuck run(s) as failed.")
        return 0


def _cmd_rebuild_graph(case_code: str | None) -> int:
    from app.db.models.cases import Evidence
    from app.pipeline.tasks import analyse_case, ingest_evidence

    with SessionLocal() as db:
        q = db.query(Case).filter(Case.is_deleted.is_(False))
        if case_code:
            q = q.filter(Case.case_code == case_code)
        cases = q.all()
        ev_queued = 0
        for c in cases:
            evs = (
                db.query(Evidence)
                .filter(Evidence.case_id == c.id, Evidence.is_deleted.is_(False))
                .all()
            )
            if evs:
                for ev in evs:
                    ingest_evidence.delay(str(ev.id))
                    ev_queued += 1
            else:
                analyse_case.delay(str(c.id), "full", "cli")
        write_audit(
            db,
            action="cli.rebuild_graph",
            user_id=None,
            officer_id="cli",
            object_type="system",
            object_id=case_code or "all",
            details={"queued_cases": len(cases), "queued_evidence": ev_queued},
        )
        db.commit()
        print(f"Queued graph/analysis rebuild for {len(cases)} case(s) ({ev_queued} evidence).")
        return 0


def _cmd_cleanup_demo(yes: bool) -> int:
    with SessionLocal() as db:
        result = cleanup_demo_data(db, dry_run=not yes, actor="cli")
        print(json.dumps(result, indent=2))
        if not yes:
            print("Dry run only. Re-run with --yes to delete demo users, case, and data.")
        return 0


def _cmd_check_empty() -> int:
    with SessionLocal() as db:
        demo = check_demo_data_present(db)
        counts = {
            t: int(db.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() or 0)
            for t in ("users", "org_units", "persons", "cases", "evidence")
        }
        out = {"counts": counts, "demo_check": demo}
        print(json.dumps(out, indent=2))
        return 0 if demo["clean"] else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="NetraGraph operator CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rst = sub.add_parser("reset-admin-password", help="Reset a user's password")
    p_rst.add_argument("officer_id")

    p_req = sub.add_parser("requeue-stuck", help="Mark stuck running analysis runs as failed")
    p_req.add_argument("--older-than", type=int, default=30, help="Age threshold in minutes")

    p_reb = sub.add_parser("rebuild-graph", help="Re-run analysis for one or all cases")
    p_reb.add_argument("--case", default=None, help="Optional case code (e.g. NGPS/2026/0001)")

    p_cln = sub.add_parser("cleanup-demo", help="Remove demo users, demo case, and demo data")
    p_cln.add_argument("--yes", action="store_true", help="Actually perform deletion")

    sub.add_parser("check-empty", help="Print table counts and check for demo data")

    args = parser.parse_args(argv)
    if args.cmd == "reset-admin-password":
        return _cmd_reset_admin_password(args.officer_id)
    if args.cmd == "requeue-stuck":
        return _cmd_requeue_stuck(args.older_than)
    if args.cmd == "rebuild-graph":
        return _cmd_rebuild_graph(args.case)
    if args.cmd == "cleanup-demo":
        return _cmd_cleanup_demo(args.yes)
    if args.cmd == "check-empty":
        return _cmd_check_empty()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
