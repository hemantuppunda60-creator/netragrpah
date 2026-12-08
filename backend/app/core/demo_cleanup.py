"""Pre-deployment demo data cleanup and empty-database verification helpers."""

from __future__ import annotations

import contextlib
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import write_audit
from app.db.models.cases import Case
from app.db.models.user import User

DEFAULT_DEMO_OFFICER_IDS = ("DEMO_ANALYST", "DEMO_IO")
DEFAULT_DEMO_CASE_CODES = ("NGPS/2026/0003",)


def check_demo_data_present(
    db: Session,
    *,
    officer_ids: tuple[str, ...] = DEFAULT_DEMO_OFFICER_IDS,
    case_codes: tuple[str, ...] = DEFAULT_DEMO_CASE_CODES,
) -> dict[str, Any]:
    """Return any remaining demo users or demo cases."""
    demo_users = [
        u.officer_id for u in db.query(User).filter(User.officer_id.in_(officer_ids)).all()
    ]
    demo_cases = [c.case_code for c in db.query(Case).filter(Case.case_code.in_(case_codes)).all()]
    return {
        "clean": not demo_users and not demo_cases,
        "demo_users": demo_users,
        "demo_cases": demo_cases,
    }


def cleanup_demo_data(
    db: Session,
    *,
    officer_ids: tuple[str, ...] = DEFAULT_DEMO_OFFICER_IDS,
    case_codes: tuple[str, ...] = DEFAULT_DEMO_CASE_CODES,
    dry_run: bool = False,
    actor: str = "cli",
) -> dict[str, Any]:
    """Remove synthetic demo users, demo cases, and associated store artifacts."""
    user_rows = db.query(User).filter(User.officer_id.in_(officer_ids)).all()
    user_ids = [u.id for u in user_rows]

    case_rows = db.query(Case).filter(Case.case_code.in_(case_codes)).all()
    if user_ids:
        extra_cases = db.query(Case).filter(Case.created_by.in_(user_ids)).all()
        seen = {c.id for c in case_rows}
        for c in extra_cases:
            if c.id not in seen:
                case_rows.append(c)
                seen.add(c.id)
    case_ids = [c.id for c in case_rows]

    existing_tables = {
        r[0]
        for r in db.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).fetchall()
    }

    person_ids: list[uuid.UUID] = []
    if user_ids:
        rows = db.execute(
            text("SELECT id FROM persons WHERE created_by = ANY(:uids)"),
            {"uids": user_ids},
        ).fetchall()
        person_ids.extend(r[0] for r in rows)
    if case_ids and "case_people" in existing_tables:
        rows = db.execute(
            text("SELECT DISTINCT person_id FROM case_people WHERE case_id = ANY(:cids)"),
            {"cids": case_ids},
        ).fetchall()
        seen_p = set(person_ids)
        for r in rows:
            if r[0] not in seen_p:
                person_ids.append(r[0])
                seen_p.add(r[0])

    summary = {
        "dry_run": dry_run,
        "cases": [c.case_code for c in case_rows],
        "case_ids": [str(cid) for cid in case_ids],
        "users": [u.officer_id for u in user_rows],
        "person_count": len(person_ids),
        "mongo_deleted": 0,
        "neo4j_deleted": 0,
        "minio_deleted": 0,
    }
    if dry_run:
        return summary

    if case_ids:
        if "chat_messages" in existing_tables:
            db.execute(
                text(
                    "DELETE FROM chat_messages WHERE session_id IN "
                    "(SELECT id FROM chat_sessions WHERE case_id = ANY(:cids))"
                ),
                {"cids": case_ids},
            )
        for table in (
            "chat_sessions",
            "reports",
            "cross_alerts",
            "access_requests",
            "analysis_flags",
            "analysis_runs",
            "link_predictions",
            "location_events",
            "transactions",
            "call_records",
            "evidence",
            "case_notes",
            "case_people",
            "case_members",
            "change_events",
        ):
            if table not in existing_tables:
                continue
            if table == "cross_alerts":
                db.execute(
                    text(
                        "DELETE FROM cross_alerts WHERE case_id = ANY(:cids) "
                        "OR matched_case_id = ANY(:cids)"
                    ),
                    {"cids": case_ids},
                )
            else:
                db.execute(
                    text(f"DELETE FROM {table} WHERE case_id = ANY(:cids)"),
                    {"cids": case_ids},
                )
        db.execute(text("DELETE FROM cases WHERE id = ANY(:cids)"), {"cids": case_ids})

    if person_ids:
        if "duplicate_candidates" in existing_tables:
            db.execute(
                text(
                    "DELETE FROM duplicate_candidates "
                    "WHERE person_a = ANY(:pids) OR person_b = ANY(:pids)"
                ),
                {"pids": person_ids},
            )
        if "person_relations" in existing_tables:
            db.execute(
                text(
                    "DELETE FROM person_relations "
                    "WHERE person_a = ANY(:pids) OR person_b = ANY(:pids)"
                ),
                {"pids": person_ids},
            )
        if "person_merges" in existing_tables:
            db.execute(
                text(
                    "DELETE FROM person_merges "
                    "WHERE kept_person_id = ANY(:pids) OR merged_person_id = ANY(:pids)"
                ),
                {"pids": person_ids},
            )
        if "identifiers" in existing_tables:
            db.execute(
                text("DELETE FROM identifiers WHERE person_id = ANY(:pids)"),
                {"pids": person_ids},
            )
        db.execute(
            text("DELETE FROM persons WHERE id = ANY(:pids)"),
            {"pids": person_ids},
        )

    if user_ids:
        for table, col in (
            ("refresh_tokens", "user_id"),
            ("notifications", "user_id"),
            ("access_requests", "requester_id"),
            ("case_members", "user_id"),
            ("import_jobs", "created_by"),
        ):
            if table in existing_tables:
                db.execute(
                    text(f"DELETE FROM {table} WHERE {col} = ANY(:uids)"),
                    {"uids": user_ids},
                )
        db.execute(text("DELETE FROM users WHERE id = ANY(:uids)"), {"uids": user_ids})

    write_audit(
        db,
        action="cli.cleanup_demo",
        user_id=None,
        officer_id=actor,
        object_type="system",
        object_id="demo_cleanup",
        details={
            "removed_cases": summary["cases"],
            "removed_users": summary["users"],
            "removed_persons": summary["person_count"],
        },
    )
    db.commit()

    # Clean derived stores (MongoDB, Neo4j, MinIO) best-effort
    case_id_strs = [str(cid) for cid in case_ids]
    if case_id_strs:
        with contextlib.suppress(Exception):
            from app.db.mongo import get_mongo_db

            mdb = get_mongo_db()
            for cname in mdb.list_collection_names():
                res = mdb[cname].delete_many({"case_id": {"$in": case_id_strs}})
                summary["mongo_deleted"] += int(res.deleted_count)

        with contextlib.suppress(Exception):
            from app.neo.client import get_neo4j_driver

            drv = get_neo4j_driver()
            with drv.session() as ns:
                r1 = ns.run(
                    "MATCH (c:Case) WHERE c.case_id IN $cids DETACH DELETE c RETURN count(c) AS n",
                    cids=case_id_strs,
                ).single()
                summary["neo4j_deleted"] += int(r1["n"]) if r1 else 0
                ns.run("MATCH (e) WHERE NOT (e:Case) AND NOT ()-[:INCLUDES]->(e) DETACH DELETE e")

        with contextlib.suppress(Exception):
            from app.storage.minio_client import get_minio_client

            settings = get_settings()
            mc = get_minio_client()
            for bucket in (settings.MINIO_BUCKET_EVIDENCE, settings.MINIO_BUCKET_REPORTS):
                for cid in case_id_strs:
                    objs = mc.list_objects_v2(Bucket=bucket, Prefix=f"{cid}/")
                    for item in objs.get("Contents", []):
                        mc.delete_object(Bucket=bucket, Key=item["Key"])
                        summary["minio_deleted"] += 1

    return summary
