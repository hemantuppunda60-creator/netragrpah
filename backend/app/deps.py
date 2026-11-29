"""FastAPI dependencies: get_db, get_current_user, require_permission.

Stubs in M-0; filled in during M-1.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import SessionLocal


def get_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy session and close it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


DbDep = Annotated[Session, Depends(get_db)]


def get_current_user() -> None:
    """Return the authenticated user from the JWT access token.

    Stub – implemented in M-1.
    Raises HTTP 401 when the token is missing or invalid.
    """
    # M-0 stub: always raises 401 until auth is implemented.
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication not yet implemented (M-0 stub)",
    )


def require_permission(permission_key: str):  # noqa: ANN201
    """Return a FastAPI dependency that enforces a named permission.

    Stub – implemented in M-1.
    """

    def _check() -> None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Permission check not yet implemented (M-0 stub): {permission_key}",
        )

    return Depends(_check)
