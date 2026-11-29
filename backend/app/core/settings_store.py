"""Runtime settings store – reads system_settings from the database.

Stubs in M-0; full implementation in M-2.
"""

from __future__ import annotations

from typing import Any


def get_setting(key: str, default: Any = None) -> Any:
    """Return the current value of a system setting.  Implemented in M-2."""
    return default


def set_setting(db: object, key: str, value: Any, actor_id: str) -> None:
    """Update a system setting and record a history row.  Implemented in M-2."""
    raise NotImplementedError("Implemented in M-2")
