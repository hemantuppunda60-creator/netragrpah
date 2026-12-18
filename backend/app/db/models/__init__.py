"""SQLAlchemy ORM models for M-1 tables."""

from __future__ import annotations

from app.db.models.alerts import AccessRequest, CrossAlert, Notification  # noqa: F401
from app.db.models.analysis import AnalysisFlag, AnalysisRun, LinkPrediction  # noqa: F401
from app.db.models.audit import AuditLog, ChangeEvent  # noqa: F401
from app.db.models.cases import (  # noqa: F401
    CallRecord,
    Case,
    CaseMember,
    CaseNote,
    CasePerson,
    CaseTask,
    Evidence,
    LocationEvent,
    Transaction,
)
from app.db.models.chat_reports import ChatMessage, ChatSession, Report  # noqa: F401
from app.db.models.config import (  # noqa: F401
    CustomFieldDef,
    DashboardLayout,
    DictionaryTerm,
    ExtractionRule,
    ImportTemplate,
    OptionList,
    RolePermission,
    SystemSetting,
    SystemSettingHistory,
)
from app.db.models.imports import ImportJob  # noqa: F401
from app.db.models.org import OrgUnit  # noqa: F401
from app.db.models.registry import (  # noqa: F401
    DuplicateCandidate,
    Identifier,
    Person,
    PersonMerge,
    PersonRelation,
)
from app.db.models.user import RefreshToken, User  # noqa: F401
