"""Audit log writer.  Implemented in M-1."""

from __future__ import annotations

from typing import Any


def write_audit(
    db: object,
    actor_id: str,
    action: str,
    object_type: str,
    object_id: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Write an append-only audit row.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")
