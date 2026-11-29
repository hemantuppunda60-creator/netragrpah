"""Neo4j node labels, relationship types, and property names.

Defined once; used by all graph-related code.
Implemented in M-5 (spec §7.2).
"""

from __future__ import annotations

# Node labels (seven core entity types from spec §1.7)
PERSON = "Person"
PHONE = "Phone"
VEHICLE = "Vehicle"
BANK_ACCOUNT = "BankAccount"
LOCATION = "Location"
CASE = "Case"
ORGANIZATION = "Organization"
