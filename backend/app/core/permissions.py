"""Permission keys catalogue and enforcement helpers.

Permission keys are string constants; the default matrix maps each
role_code to the set of keys it holds by default (seeded into
role_permissions on first run).
"""

from __future__ import annotations

# ── Permission key constants ──────────────────────────────────────────────────

REGISTRY_READ = "registry.read"
REGISTRY_WRITE = "registry.write"
REGISTRY_IMPORT = "registry.import"
REGISTRY_SET_STATUS = "registry.set_status"
REGISTRY_VIEW_SENSITIVE = "registry.view_sensitive"

DUPLICATES_REVIEW = "duplicates.review"

CASE_CREATE = "case.create"
CASE_READ = "case.read"
CASE_WRITE = "case.write"
CASE_ASSIGN = "case.assign"
CASE_SHARE = "case.share"
CASE_CLOSE = "case.close"

TASK_CREATE = "task.create"
TASK_UPDATE = "task.update"
TASK_APPROVE = "task.approve"
TASK_STATS_VIEW = "task.stats_view"

EVIDENCE_UPLOAD = "evidence.upload"
EVIDENCE_READ = "evidence.read"
EVIDENCE_DELETE = "evidence.delete"

GRAPH_VIEW = "graph.view"

ANALYSIS_RUN = "analysis.run"
ANALYSIS_VIEW_ADVANCED = "analysis.view_advanced"

PREDICTION_REVIEW = "prediction.review"
FLAGS_REVIEW = "flags.review"

FINANCE_VIEW = "finance.view"
HOTSPOTS_VIEW = "hotspots.view"
TRENDS_VIEW = "trends.view"
SIMILAR_VIEW = "similar.view"
COMPARE_VIEW = "compare.view"

SUMMARY_GENERATE = "summary.generate"
CHAT_USE = "chat.use"
REPORT_EXPORT = "report.export"

ALERTS_VIEW = "alerts.view"
ACCESS_REQUEST = "access.request"
ACCESS_APPROVE = "access.approve"

AUDIT_VIEW = "audit.view"
AUDIT_EXPORT = "audit.export"

ADMIN_USERS = "admin.users"
ADMIN_ORG = "admin.org"
ADMIN_CONFIG = "admin.config"
ADMIN_PERMISSIONS = "admin.permissions"
ADMIN_IMPORT = "admin.import"
ADMIN_DASHBOARDS = "admin.dashboards"
ADMIN_HEALTH = "admin.health"

SEARCH_GLOBAL = "search.global"

# ── All keys (used by catalogue endpoint) ────────────────────────────────────

ALL_PERMISSIONS: list[str] = [
    REGISTRY_READ,
    REGISTRY_WRITE,
    REGISTRY_IMPORT,
    REGISTRY_SET_STATUS,
    REGISTRY_VIEW_SENSITIVE,
    DUPLICATES_REVIEW,
    CASE_CREATE,
    CASE_READ,
    CASE_WRITE,
    CASE_ASSIGN,
    CASE_SHARE,
    CASE_CLOSE,
    TASK_CREATE,
    TASK_UPDATE,
    TASK_APPROVE,
    TASK_STATS_VIEW,
    EVIDENCE_UPLOAD,
    EVIDENCE_READ,
    EVIDENCE_DELETE,
    GRAPH_VIEW,
    ANALYSIS_RUN,
    ANALYSIS_VIEW_ADVANCED,
    PREDICTION_REVIEW,
    FLAGS_REVIEW,
    FINANCE_VIEW,
    HOTSPOTS_VIEW,
    TRENDS_VIEW,
    SIMILAR_VIEW,
    COMPARE_VIEW,
    SUMMARY_GENERATE,
    CHAT_USE,
    REPORT_EXPORT,
    ALERTS_VIEW,
    ACCESS_REQUEST,
    ACCESS_APPROVE,
    AUDIT_VIEW,
    AUDIT_EXPORT,
    ADMIN_USERS,
    ADMIN_ORG,
    ADMIN_CONFIG,
    ADMIN_PERMISSIONS,
    ADMIN_IMPORT,
    ADMIN_DASHBOARDS,
    ADMIN_HEALTH,
    SEARCH_GLOBAL,
]

# ── Default matrix (Y in spec §8.3) ──────────────────────────────────────────

_ROLE_DEFAULTS: dict[str, set[str]] = {
    "station_operator": {
        REGISTRY_READ,
        REGISTRY_WRITE,
        REGISTRY_IMPORT,
        REGISTRY_VIEW_SENSITIVE,
        TASK_UPDATE,
        SEARCH_GLOBAL,
    },
    "investigating_officer": {
        REGISTRY_READ,
        REGISTRY_WRITE,
        REGISTRY_SET_STATUS,
        REGISTRY_VIEW_SENSITIVE,
        CASE_CREATE,
        CASE_READ,
        CASE_WRITE,
        CASE_ASSIGN,
        CASE_SHARE,
        CASE_CLOSE,
        TASK_CREATE,
        TASK_UPDATE,
        TASK_APPROVE,
        EVIDENCE_UPLOAD,
        EVIDENCE_READ,
        EVIDENCE_DELETE,
        GRAPH_VIEW,
        ANALYSIS_RUN,
        ANALYSIS_VIEW_ADVANCED,
        FLAGS_REVIEW,
        FINANCE_VIEW,
        HOTSPOTS_VIEW,
        TRENDS_VIEW,
        SIMILAR_VIEW,
        COMPARE_VIEW,
        SUMMARY_GENERATE,
        CHAT_USE,
        REPORT_EXPORT,
        ALERTS_VIEW,
        ACCESS_REQUEST,
        SEARCH_GLOBAL,
    },
    "crime_analyst": {
        REGISTRY_READ,
        REGISTRY_SET_STATUS,
        REGISTRY_VIEW_SENSITIVE,
        DUPLICATES_REVIEW,
        CASE_READ,
        CASE_SHARE,
        TASK_UPDATE,
        EVIDENCE_READ,
        GRAPH_VIEW,
        ANALYSIS_RUN,
        ANALYSIS_VIEW_ADVANCED,
        PREDICTION_REVIEW,
        FLAGS_REVIEW,
        FINANCE_VIEW,
        HOTSPOTS_VIEW,
        TRENDS_VIEW,
        SIMILAR_VIEW,
        COMPARE_VIEW,
        SUMMARY_GENERATE,
        CHAT_USE,
        REPORT_EXPORT,
        ALERTS_VIEW,
        ACCESS_REQUEST,
        ACCESS_APPROVE,
        SEARCH_GLOBAL,
    },
    "administrator": {
        HOTSPOTS_VIEW,
        TRENDS_VIEW,
        ACCESS_APPROVE,
        AUDIT_VIEW,
        AUDIT_EXPORT,
        ADMIN_USERS,
        ADMIN_ORG,
        ADMIN_CONFIG,
        ADMIN_PERMISSIONS,
        ADMIN_IMPORT,
        ADMIN_DASHBOARDS,
        ADMIN_HEALTH,
        TASK_STATS_VIEW,
        SEARCH_GLOBAL,
    },
}


def get_default_permissions(role: str) -> set[str]:
    """Return the default set of permission keys for a role."""
    return _ROLE_DEFAULTS.get(role, set())


def has_permission(role: str, permission_key: str, granted_keys: set[str] | None = None) -> bool:
    """Return True if the role holds the given permission.

    When granted_keys is supplied (loaded from role_permissions table),
    it takes precedence over the in-memory defaults.
    """
    if granted_keys is not None:
        return permission_key in granted_keys
    return permission_key in _ROLE_DEFAULTS.get(role, set())


def get_user_permissions(role: str, granted_keys: set[str] | None = None) -> list[str]:
    """Return all permission keys the user holds."""
    if granted_keys is not None:
        return sorted(granted_keys)
    return sorted(_ROLE_DEFAULTS.get(role, set()))
