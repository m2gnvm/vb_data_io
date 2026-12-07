"""Canonical identifiers and the source -> canonical crosswalk.

Canonical IDs are *minted deterministically* from the source identifier the
first time an entity is seen (``tm_`` + 12 hex chars of a hash). Rebuilding
Silver from scratch therefore reproduces the same IDs.

The crosswalk (``silver.source_id_map``) is the authority: when a second
source (e.g. CEV) describes an existing team, a mapping row pointing its CEV
ID at the existing canonical ID is added, and the resolver uses it instead of
minting a new ID. See ADR-006 (identity resolution).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

from vbdata.models import SourceIdMapping

PREFIXES = {"team": "tm", "player": "pl", "match": "mt", "venue": "vn"}

Key = tuple[str, str, str]  # (entity_type, source_name, source_id)


def mint_id(entity_type: str, source_name: str, source_id: str | int) -> str:
    """Deterministic canonical ID for an entity first seen in ``source_name``."""
    digest = hashlib.sha256(f"{source_name}:{entity_type}:{source_id}".encode()).hexdigest()
    return f"{PREFIXES[entity_type]}_{digest[:12]}"


class IdentityResolver:
    """Resolves source IDs to canonical IDs, recording new mappings."""

    def __init__(self, existing: Iterable[SourceIdMapping] = ()) -> None:
        self._known: dict[Key, str] = {
            (m.entity_type, m.source_name, m.source_id): m.canonical_id for m in existing
        }
        self._new: dict[Key, SourceIdMapping] = {}

    def resolve(
        self, entity_type: str, source_name: str, source_id: str | int, label: str | None = None
    ) -> str:
        key: Key = (entity_type, source_name, str(source_id))
        known = self._known.get(key)
        if known is not None:
            return known
        canonical_id = mint_id(entity_type, source_name, source_id)
        self._known[key] = canonical_id
        self._new[key] = SourceIdMapping(
            entity_type=entity_type,
            source_name=source_name,
            source_id=str(source_id),
            canonical_id=canonical_id,
            source_label=label or None,
        )
        return canonical_id

    @property
    def new_mappings(self) -> list[SourceIdMapping]:
        """Mappings created since this resolver was built (to append to the crosswalk)."""
        return list(self._new.values())
