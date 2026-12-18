"""Idempotent reference configuration seeding (spec §6.6 & §14.3).

Called at backend startup. Uses INSERT ... ON CONFLICT DO NOTHING so
administrator edits are never overwritten.
"""

from __future__ import annotations

import json
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.permissions import get_default_permissions

# ── System Settings (spec §6.6) ───────────────────────────────────────────────
# (key, default_value, value_type, group_name, label, min_value, max_value, description)

SYSTEM_SETTINGS_SEED: list[tuple[str, object, str, str, str, float | None, float | None, str]] = [
    (
        "general.org_name",
        "",
        "string",
        "general",
        "Organisation name",
        None,
        None,
        "Name shown in the top bar",
    ),
    (
        "general.default_timezone",
        "Asia/Kolkata",
        "string",
        "general",
        "Default time zone",
        None,
        None,
        "IANA time zone",
    ),
    (
        "general.default_language",
        "en",
        "string",
        "general",
        "Default language",
        None,
        None,
        "UI language code",
    ),
    (
        "general.login_notice",
        "",
        "string",
        "general",
        "Login notice",
        None,
        None,
        "Legal or usage notice shown on the sign-in screen",
    ),
    (
        "general.map_tile_url",
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "string",
        "general",
        "Map tile URL",
        None,
        None,
        "Map tiles URL; may point to an offline tile server",
    ),
    (
        "general.map_center",
        [20.5937, 78.9629],
        "json",
        "general",
        "Map centre",
        None,
        None,
        "Initial map view [lat, lng]",
    ),
    ("general.map_zoom", 5, "int", "general", "Map zoom", 2, 18, "Initial map zoom level"),
    (
        "security.password_min_length",
        12,
        "int",
        "security",
        "Minimum password length",
        8,
        64,
        "Minimum password length",
    ),
    (
        "security.max_failed_attempts",
        5,
        "int",
        "security",
        "Max failed login attempts",
        3,
        20,
        "Lock account after N failures",
    ),
    (
        "security.lockout_minutes",
        15,
        "int",
        "security",
        "Lockout duration (minutes)",
        1,
        1440,
        "Account lockout duration",
    ),
    (
        "security.idle_timeout_minutes",
        15,
        "int",
        "security",
        "Idle timeout (minutes)",
        5,
        120,
        "UI idle logout timeout",
    ),
    (
        "security.access_grant_days",
        7,
        "int",
        "security",
        "Default access grant days",
        1,
        90,
        "Default life of an approved access request",
    ),
    (
        "security.require_totp",
        False,
        "bool",
        "security",
        "Require one-time code",
        None,
        None,
        "Force TOTP for all users",
    ),
    (
        "security.photos_enabled",
        False,
        "bool",
        "security",
        "Enable person photos",
        None,
        None,
        "Allow person photos when legally authorised",
    ),
    (
        "security.mask_identifiers_in_alerts",
        True,
        "bool",
        "security",
        "Mask identifiers in alerts",
        None,
        None,
        "Mask values in cross-branch alerts",
    ),
    (
        "security.branch_wide_case_read",
        True,
        "bool",
        "security",
        "Branch-wide case read",
        None,
        None,
        "Allow officers in the same scope to view branch cases",
    ),
    (
        "ingest.max_upload_mb",
        25,
        "int",
        "ingest",
        "Max upload size (MB)",
        1,
        200,
        "Upload size limit per file",
    ),
    (
        "ingest.allowed_extensions",
        ["pdf", "docx", "txt", "csv", "xlsx", "json", "jpg", "jpeg", "png"],
        "json",
        "ingest",
        "Allowed file extensions",
        None,
        None,
        "Allowed evidence file extensions",
    ),
    (
        "ingest.ocr_enabled",
        True,
        "bool",
        "ingest",
        "Enable OCR",
        None,
        None,
        "Run OCR on scanned pages and images",
    ),
    (
        "ingest.entity_min_confidence",
        0.5,
        "number",
        "ingest",
        "Min entity confidence",
        0,
        1,
        "Drop extracted entities below this confidence",
    ),
    (
        "ingest.timeout_seconds",
        300,
        "int",
        "ingest",
        "Ingest timeout (seconds)",
        30,
        3600,
        "Per-file processing limit",
    ),
    (
        "dedupe.candidate_threshold",
        0.75,
        "number",
        "dedupe",
        "Duplicate candidate threshold",
        0.5,
        1,
        "Minimum score to queue a duplicate candidate",
    ),
    (
        "dedupe.weight_name",
        0.45,
        "number",
        "dedupe",
        "Duplicate weight: name",
        0,
        1,
        "Weight of name similarity in duplicate scoring",
    ),
    (
        "dedupe.weight_dob",
        0.20,
        "number",
        "dedupe",
        "Duplicate weight: DOB",
        0,
        1,
        "Weight of date of birth in duplicate scoring",
    ),
    (
        "dedupe.weight_identifier",
        0.25,
        "number",
        "dedupe",
        "Duplicate weight: identifier",
        0,
        1,
        "Weight of shared identifier in duplicate scoring",
    ),
    (
        "dedupe.weight_address",
        0.10,
        "number",
        "dedupe",
        "Duplicate weight: address",
        0,
        1,
        "Weight of address similarity in duplicate scoring",
    ),
    (
        "graph.initial_nodes",
        150,
        "int",
        "graph",
        "Initial nodes shown",
        20,
        500,
        "Nodes shown on initial graph load",
    ),
    (
        "graph.hard_limit_nodes",
        2000,
        "int",
        "graph",
        "Hard node limit",
        200,
        10000,
        "Maximum nodes returned by one request",
    ),
    (
        "graph.community_resolution",
        1.0,
        "number",
        "graph",
        "Community resolution",
        0.1,
        3,
        "Louvain community resolution",
    ),
    (
        "graph.prediction_min_score",
        0.35,
        "number",
        "graph",
        "Min link-prediction score",
        0,
        1,
        "Minimum link-prediction score to keep",
    ),
    (
        "graph.prediction_top_n",
        20,
        "int",
        "graph",
        "Max predictions per case",
        1,
        200,
        "Predictions kept per case",
    ),
    (
        "ranking.weight_pagerank",
        0.35,
        "number",
        "ranking",
        "Attention weight: PageRank",
        0,
        1,
        "PageRank weight in attention score",
    ),
    (
        "ranking.weight_betweenness",
        0.25,
        "number",
        "ranking",
        "Attention weight: betweenness",
        0,
        1,
        "Betweenness weight in attention score",
    ),
    (
        "ranking.weight_shared_cases",
        0.20,
        "number",
        "ranking",
        "Attention weight: shared cases",
        0,
        1,
        "Shared cases weight in attention score",
    ),
    (
        "ranking.weight_flags",
        0.20,
        "number",
        "ranking",
        "Attention weight: flags",
        0,
        1,
        "Flags weight in attention score",
    ),
    (
        "ranking.top_n",
        10,
        "int",
        "ranking",
        "Attention list size",
        3,
        100,
        "Entries in attention lists",
    ),
    (
        "finance.structuring_threshold",
        50000,
        "number",
        "finance",
        "Structuring threshold (INR)",
        1,
        None,
        "Reporting threshold in INR",
    ),
    (
        "finance.structuring_margin_pct",
        10,
        "number",
        "finance",
        "Structuring margin (%)",
        1,
        50,
        "Band below threshold counted as just under",
    ),
    (
        "finance.structuring_min_count",
        3,
        "int",
        "finance",
        "Structuring min transfers",
        2,
        50,
        "Transfers needed to flag structuring",
    ),
    (
        "finance.structuring_window_hours",
        72,
        "int",
        "finance",
        "Structuring window (hours)",
        1,
        720,
        "Time window for structuring detection",
    ),
    (
        "finance.pass_through_minutes",
        60,
        "int",
        "finance",
        "Pass-through gap (minutes)",
        1,
        1440,
        "Max gap between money in and out",
    ),
    (
        "finance.pass_through_ratio",
        0.9,
        "number",
        "finance",
        "Pass-through ratio",
        0.5,
        1,
        "Share of incoming amount passed on",
    ),
    (
        "finance.fan_min_counterparties",
        5,
        "int",
        "finance",
        "Fan-in/out min counterparties",
        3,
        100,
        "Minimum counterparties for fan-in or fan-out",
    ),
    (
        "finance.fan_window_days",
        7,
        "int",
        "finance",
        "Fan window (days)",
        1,
        90,
        "Time window for fan-in/out detection",
    ),
    (
        "finance.loop_max_hops",
        4,
        "int",
        "finance",
        "Max round-trip hops",
        2,
        8,
        "Longest round-trip cycle searched",
    ),
    ("similar.top_n", 5, "int", "similar", "Similar cases top N", 1, 20, "Similar-case list size"),
    (
        "similar.min_score",
        0.15,
        "number",
        "similar",
        "Similar cases min score",
        0,
        1,
        "Minimum similarity score",
    ),
    (
        "hotspots.grid_km",
        2,
        "number",
        "hotspots",
        "Hotspot grid size (km)",
        0.5,
        25,
        "Grid cell size in km",
    ),
    (
        "hotspots.window_days",
        90,
        "int",
        "hotspots",
        "Hotspot window (days)",
        7,
        730,
        "Recent window for rising-area comparison",
    ),
    (
        "hotspots.rising_ratio",
        1.5,
        "number",
        "hotspots",
        "Hotspot rising ratio",
        1.1,
        10,
        "Recent rate over earlier rate to call an area rising",
    ),
    (
        "llm.enabled",
        False,
        "bool",
        "llm",
        "Enable language model",
        None,
        None,
        "Use the language model for summaries and chat wording",
    ),
    (
        "llm.model",
        "",
        "string",
        "llm",
        "LLM model name",
        None,
        None,
        "Model name sent to the provider",
    ),
    ("llm.temperature", 0.2, "number", "llm", "LLM temperature", 0, 1, "Generation temperature"),
    ("llm.max_tokens", 800, "int", "llm", "LLM max tokens", 100, 4000, "Maximum generation tokens"),
    (
        "notifications.retention_days",
        90,
        "int",
        "notifications",
        "Notification retention (days)",
        7,
        3650,
        "Delete read notifications older than this",
    ),
]

# ── Option Lists (spec §6.6) ──────────────────────────────────────────────────
# (list_key, value, label, is_system, meta)

OPTION_LISTS_SEED: list[tuple[str, str, str, bool, dict]] = [
    # case_status
    ("case_status", "open", "Open", True, {}),
    ("case_status", "under_investigation", "Under investigation", True, {}),
    ("case_status", "chargesheeted", "Chargesheeted", True, {}),
    ("case_status", "closed", "Closed", True, {}),
    # case_priority
    ("case_priority", "low", "Low", False, {}),
    ("case_priority", "medium", "Medium", False, {}),
    ("case_priority", "high", "High", False, {}),
    # case_role
    ("case_role", "complainant", "Complainant", False, {}),
    ("case_role", "victim", "Victim", False, {}),
    ("case_role", "witness", "Witness", False, {}),
    ("case_role", "suspect", "Suspect", False, {}),
    ("case_role", "accused", "Accused", False, {}),
    ("case_role", "other", "Other", False, {}),
    # gender
    ("gender", "male", "Male", False, {}),
    ("gender", "female", "Female", False, {}),
    ("gender", "other", "Other", False, {}),
    ("gender", "unknown", "Unknown", False, {}),
    # doc_type
    ("doc_type", "fir", "FIR", True, {}),
    ("doc_type", "complaint", "Complaint", True, {}),
    ("doc_type", "witness_statement", "Witness statement", True, {}),
    ("doc_type", "call_records", "Call records", True, {}),
    ("doc_type", "bank_statement", "Bank statement", True, {}),
    ("doc_type", "upi_statement", "UPI statement", True, {}),
    ("doc_type", "criminal_record_sheet", "Criminal record sheet", True, {}),
    ("doc_type", "evidence_image", "Evidence image", True, {}),
    ("doc_type", "other", "Other", True, {}),
    # crime_category
    ("crime_category", "theft", "Theft", False, {}),
    ("crime_category", "robbery", "Robbery", False, {}),
    ("crime_category", "burglary", "Burglary", False, {}),
    ("crime_category", "assault", "Assault", False, {}),
    ("crime_category", "murder", "Murder", False, {}),
    ("crime_category", "kidnapping", "Kidnapping", False, {}),
    ("crime_category", "fraud", "Fraud", False, {}),
    ("crime_category", "cybercrime", "Cybercrime", False, {}),
    ("crime_category", "narcotics", "Narcotics", False, {}),
    ("crime_category", "extortion", "Extortion", False, {}),
    ("crime_category", "domestic_violence", "Domestic violence", False, {}),
    ("crime_category", "other", "Other", False, {}),
    # txn_channel
    ("txn_channel", "upi", "UPI", False, {}),
    ("txn_channel", "neft", "NEFT", False, {}),
    ("txn_channel", "imps", "IMPS", False, {}),
    ("txn_channel", "rtgs", "RTGS", False, {}),
    ("txn_channel", "cash", "Cash", False, {}),
    ("txn_channel", "card", "Card", False, {}),
    ("txn_channel", "wallet", "Wallet", False, {}),
    ("txn_channel", "other", "Other", False, {}),
    # relationship_type
    ("relationship_type", "called", "Called", True, {"directed": True, "color": "--text-3"}),
    (
        "relationship_type",
        "transferred_money",
        "Transferred money",
        True,
        {"directed": True, "color": "--success"},
    ),
    ("relationship_type", "owns", "Owns", True, {"directed": True, "color": "--text-3"}),
    ("relationship_type", "uses", "Uses", True, {"directed": True, "color": "--text-3"}),
    (
        "relationship_type",
        "associated_with",
        "Associated with",
        True,
        {"directed": False, "color": "--text-3"},
    ),
    ("relationship_type", "family", "Family", False, {"directed": False, "color": "--text-3"}),
    (
        "relationship_type",
        "co_accused",
        "Co-accused",
        False,
        {"directed": False, "color": "--danger"},
    ),
    (
        "relationship_type",
        "witness_in",
        "Witness in",
        False,
        {"directed": True, "color": "--text-3"},
    ),
    (
        "relationship_type",
        "accused_in",
        "Accused in",
        False,
        {"directed": True, "color": "--danger"},
    ),
    (
        "relationship_type",
        "suspect_in",
        "Suspect in",
        False,
        {"directed": True, "color": "--warning"},
    ),
    (
        "relationship_type",
        "complainant_in",
        "Complainant in",
        False,
        {"directed": True, "color": "--text-3"},
    ),
    ("relationship_type", "victim_in", "Victim in", False, {"directed": True, "color": "--text-3"}),
    ("relationship_type", "seen_at", "Seen at", True, {"directed": True, "color": "--text-3"}),
    ("relationship_type", "member_of", "Member of", False, {"directed": True, "color": "--text-3"}),
    (
        "relationship_type",
        "employed_by",
        "Employed by",
        False,
        {"directed": True, "color": "--text-3"},
    ),
    (
        "relationship_type",
        "resides_at",
        "Resides at",
        False,
        {"directed": True, "color": "--text-3"},
    ),
    (
        "relationship_type",
        "mentioned_with",
        "Mentioned with",
        True,
        {"directed": False, "color": "--text-3"},
    ),
]

# ── Extraction Rules (spec §6.6) ──────────────────────────────────────────────

EXTRACTION_RULES_SEED: list[tuple[str, str, str, str, str, float]] = [
    (
        "phone_in",
        "Phone",
        "regex",
        r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)",
        "phone_e164",
        0.90,
    ),
    ("phone_intl", "Phone", "regex", r"(?<!\d)\+\d{1,3}[\s-]?\d{6,12}(?!\d)", "phone_e164", 0.80),
    (
        "vehicle_in",
        "Vehicle",
        "regex",
        r"\b[A-Z]{2}[\s-]?\d{1,2}[\s-]?[A-Z]{1,3}[\s-]?\d{4}\b",
        "vehicle",
        0.90,
    ),
    (
        "bank_account_ctx",
        "BankAccount",
        "regex",
        r"(?i)(?:a/c|acct?|account)(?:\s*(?:no\.?|number|#))?\s*[:\-]?\s*(\d{9,18})",
        "digits",
        0.85,
    ),
    ("ifsc", "Ifsc", "regex", r"\b[A-Z]{4}0[A-Z0-9]{6}\b", "none", 0.90),
    ("email", "Email", "regex", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "lower", 0.90),
    ("upi_id", "BankAccount", "regex", r"\b[A-Za-z0-9.\-_]{2,}@[A-Za-z]{2,}\b", "lower", 0.80),
    (
        "amount_inr",
        "Amount",
        "regex",
        r"(?i)(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{1,2})?)",
        "none",
        0.90,
    ),
]

# ── Default Dashboard Layouts (spec §14.3) ────────────────────────────────────

DEFAULT_DASHBOARD_LAYOUTS: dict[str, list[dict]] = {
    "station_operator": [
        {"key": "kpi_registry", "size": "sm", "props": {}},
        {"key": "kpi_cases", "size": "sm", "props": {}},
        {"key": "my_tasks", "size": "md", "props": {}},
        {"key": "ingest_queue", "size": "md", "props": {}},
        {"key": "my_cases", "size": "md", "props": {}},
        {"key": "recent_activity", "size": "md", "props": {}},
    ],
    "investigating_officer": [
        {"key": "kpi_cases", "size": "sm", "props": {}},
        {"key": "kpi_alerts", "size": "sm", "props": {}},
        {"key": "my_tasks", "size": "md", "props": {}},
        {"key": "my_cases", "size": "md", "props": {}},
        {"key": "attention_people", "size": "md", "props": {}},
        {"key": "flagged_patterns", "size": "md", "props": {}},
        {"key": "recent_activity", "size": "md", "props": {}},
        {"key": "crime_types", "size": "md", "props": {}},
        {"key": "assistant_shortcut", "size": "md", "props": {}},
    ],
    "crime_analyst": [
        {"key": "kpi_cases", "size": "sm", "props": {}},
        {"key": "kpi_alerts", "size": "sm", "props": {}},
        {"key": "my_tasks", "size": "md", "props": {}},
        {"key": "crimes_over_time", "size": "md", "props": {"range_months": 12}},
        {"key": "crime_types", "size": "md", "props": {}},
        {"key": "hotspot_mini", "size": "md", "props": {}},
        {"key": "attention_people", "size": "md", "props": {}},
        {"key": "flagged_patterns", "size": "md", "props": {}},
        {"key": "cases_by_status", "size": "md", "props": {}},
    ],
    "administrator": [
        {"key": "onboarding_checklist", "size": "lg", "props": {}},
        {"key": "kpi_registry", "size": "sm", "props": {}},
        {"key": "kpi_cases", "size": "sm", "props": {}},
        {"key": "task_status_counts", "size": "md", "props": {}},
        {"key": "import_jobs", "size": "md", "props": {}},
        {"key": "system_health", "size": "md", "props": {}},
        {"key": "audit_recent", "size": "md", "props": {}},
        {"key": "cases_by_status", "size": "md", "props": {}},
    ],
}


def seed_reference_config(db: Session) -> None:
    """Idempotently seed all reference configuration tables (§6.6 & §14.3)."""
    settings = get_settings()

    # 1. system_settings
    for key, default, vtype, group, label, minv, maxv, desc in SYSTEM_SETTINGS_SEED:
        val = settings.DEFAULT_TIMEZONE if key == "general.default_timezone" else default
        db.execute(
            text("""
                INSERT INTO system_settings
                    (key, value, value_type, min_value, max_value, group_name, label, description)
                VALUES
                    (:key, :value, :vtype, :minv, :maxv, :group, :label, :desc)
                ON CONFLICT (key) DO NOTHING
                """),
            {
                "key": key,
                "value": json.dumps(val),
                "vtype": vtype,
                "minv": minv,
                "maxv": maxv,
                "group": group,
                "label": label,
                "desc": desc,
            },
        )

    # 2. option_lists
    sort_counters: dict[str, int] = {}
    for list_key, value, label, is_system, meta in OPTION_LISTS_SEED:
        idx = sort_counters.get(list_key, 0) + 1
        sort_counters[list_key] = idx
        db.execute(
            text("""
                INSERT INTO option_lists
                    (id, list_key, value, label, sort_order, is_active, is_system, meta)
                VALUES
                    (:id, :list_key, :value, :label, :sort_order, true, :is_system, :meta)
                ON CONFLICT (list_key, value) DO NOTHING
                """),
            {
                "id": str(uuid.uuid4()),
                "list_key": list_key,
                "value": value,
                "label": label,
                "sort_order": idx * 10,
                "is_system": is_system,
                "meta": json.dumps(meta),
            },
        )

    # 3. extraction_rules (idempotent by name)
    existing_rules = {
        r[0] for r in db.execute(text("SELECT name FROM extraction_rules")).fetchall()
    }
    for name, entity_type, kind, pattern, normaliser, confidence in EXTRACTION_RULES_SEED:
        if name not in existing_rules:
            db.execute(
                text("""
                    INSERT INTO extraction_rules
                        (id, name, entity_type, kind, pattern, normaliser, confidence, is_active, is_system)
                    VALUES
                        (:id, :name, :entity_type, :kind, :pattern, :normaliser, :confidence, true, true)
                    """),
                {
                    "id": str(uuid.uuid4()),
                    "name": name,
                    "entity_type": entity_type,
                    "kind": kind,
                    "pattern": pattern,
                    "normaliser": normaliser,
                    "confidence": confidence,
                },
            )

    # 4. role_permissions (seed only if table is empty so admin removals stay removed)
    perm_count = db.execute(text("SELECT COUNT(*) FROM role_permissions")).scalar() or 0
    if perm_count == 0:
        for role in (
            "station_operator",
            "investigating_officer",
            "crime_analyst",
            "administrator",
        ):
            for perm_key in get_default_permissions(role):
                db.execute(
                    text("""
                        INSERT INTO role_permissions (role, permission_key)
                        VALUES (:role, :perm)
                        ON CONFLICT (role, permission_key) DO NOTHING
                        """),
                    {"role": role, "perm": perm_key},
                )

    # 5. dashboard_layouts
    for role, widgets in DEFAULT_DASHBOARD_LAYOUTS.items():
        db.execute(
            text("""
                INSERT INTO dashboard_layouts (role, widgets)
                VALUES (:role, :widgets)
                ON CONFLICT (role) DO NOTHING
                """),
            {"role": role, "widgets": json.dumps(widgets)},
        )

    db.commit()
