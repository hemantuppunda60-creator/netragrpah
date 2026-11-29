"""Branch and case scope helpers.  Implemented in M-1."""

from __future__ import annotations


def get_visible_branch_ids(user: object, db: object) -> list[str]:
    """Return branch IDs the user may see.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")


def can_view_case(user: object, case: object, db: object) -> bool:
    """Return True if the user may view the given case.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")
