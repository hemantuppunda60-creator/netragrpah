"""Permission keys catalogue and permission helpers.

The full catalogue and enforcement are implemented in M-1.
"""

from __future__ import annotations

# Permission key constants will be added in M-1.
# Example structure:
#   REGISTRY_READ = "registry.read"
#   REGISTRY_WRITE = "registry.write"
#   ...


def has_permission(user: object, permission_key: str) -> bool:
    """Return True if the user holds the given permission.

    Implemented in M-1.
    """
    raise NotImplementedError("Implemented in M-1")
