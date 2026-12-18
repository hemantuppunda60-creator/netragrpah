"""Permission matrix scaffold tests."""

from __future__ import annotations

import pytest

from app.core.permissions import (
    ADMIN_PERMISSIONS,
    ALL_PERMISSIONS,
    CASE_READ,
    GRAPH_VIEW,
    REGISTRY_READ,
    get_default_permissions,
    has_permission,
)


class TestPermissionMatrix:
    @pytest.mark.parametrize("perm", ALL_PERMISSIONS)
    def test_all_permissions_are_strings(self, perm):
        assert isinstance(perm, str)
        assert "." in perm

    def test_registry_read_all_roles(self):
        """registry.read must be granted to all four roles by default."""
        for role in ("station_operator", "investigating_officer", "crime_analyst"):
            assert has_permission(role, REGISTRY_READ), f"{role} should have registry.read"

    def test_administrator_cannot_read_cases(self):
        """Administrators should NOT have case.read, graph.view, or registry.read by default."""
        assert not has_permission("administrator", CASE_READ)
        assert not has_permission("administrator", GRAPH_VIEW)
        assert not has_permission("administrator", REGISTRY_READ)

    def test_admin_permissions_key_always_in_admin(self):
        """admin.permissions must always be in administrator's set."""
        assert has_permission("administrator", ADMIN_PERMISSIONS)

    def test_station_operator_cannot_create_cases(self):
        from app.core.permissions import CASE_CREATE

        assert not has_permission("station_operator", CASE_CREATE)

    def test_crime_analyst_can_review_duplicates(self):
        from app.core.permissions import DUPLICATES_REVIEW

        assert has_permission("crime_analyst", DUPLICATES_REVIEW)

    def test_all_roles_have_search_global(self):
        from app.core.permissions import SEARCH_GLOBAL

        for role in ("station_operator", "investigating_officer", "crime_analyst", "administrator"):
            assert has_permission(role, SEARCH_GLOBAL)

    def test_get_default_permissions_returns_set(self):
        for role in ("station_operator", "investigating_officer", "crime_analyst", "administrator"):
            perms = get_default_permissions(role)
            assert isinstance(perms, set)
            assert len(perms) > 0

    def test_unknown_role_returns_empty(self):
        perms = get_default_permissions("unknown_role")
        assert perms == set()

    def test_has_permission_with_granted_keys(self):
        """When granted_keys is supplied, it overrides defaults."""
        granted = {"registry.read", "case.create"}
        assert has_permission("station_operator", "case.create", granted_keys=granted)
        assert not has_permission("station_operator", "admin.users", granted_keys=granted)
