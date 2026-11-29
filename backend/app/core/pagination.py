"""Pagination helpers.

Pagination parameters: ?page=1&page_size=25 (max 100).
Responses include: total, page, page_size, items.

As specified in spec §0.3.
"""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginationParams(BaseModel):
    """Standard query parameters for paginated endpoints."""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class Page[T](BaseModel):
    """Standard paginated response envelope."""

    total: int
    page: int
    page_size: int
    items: list[Any]  # typed as T in callers
