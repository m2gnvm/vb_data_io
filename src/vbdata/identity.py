"""Canonical identifiers (ADR-006).

Canonical IDs are minted in dbt by the ``canonical_id`` macro
(transformations/dbt_vbdata/macros/identity.sql)::

    <prefix>_ + first 12 hex chars of sha256("<source>:<entity>:<source_id>")

This function is the Python reference implementation. Tests check that the
SQL macro produces exactly the same IDs, so code on either side (dbt models,
future API or ML code) can compute an ID without a lookup.
"""

from __future__ import annotations

import hashlib

PREFIXES = {"team": "tm", "player": "pl", "match": "mt", "venue": "vn"}


def mint_id(entity_type: str, source_name: str, source_id: str | int) -> str:
    """Deterministic canonical ID for an entity first seen in ``source_name``."""
    digest = hashlib.sha256(f"{source_name}:{entity_type}:{source_id}".encode()).hexdigest()
    return f"{PREFIXES[entity_type]}_{digest[:12]}"
