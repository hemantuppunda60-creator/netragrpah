"""Transactional outbox: write_change_event and publish_live.  Implemented in M-2."""

from __future__ import annotations

from typing import Any


def write_change_event(
    db: object,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    """Write a row to change_events within the current transaction.  Implemented in M-2."""
    raise NotImplementedError("Implemented in M-2")


def publish_live(channel: str, message: dict[str, Any]) -> None:
    """Publish a message to a Redis pub/sub channel.  Implemented in M-2."""
    raise NotImplementedError("Implemented in M-2")
