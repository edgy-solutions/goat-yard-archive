"""Names of the two Weaviate collections the backend reads.

Unset means the old names, so a site without the settings behaves as before.
A set value is used exactly as given or refused (no strip, no case change), so
a new text can be loaded into a new collection beside the old one and the site
switched by a setting, and switched back.

Standard library only; nothing is read from os.environ at import time.
"""
from __future__ import annotations

import re
from typing import Mapping, Tuple

CHUNK_ENV = "GYA_CHUNK_COLLECTION"
ENTITY_ENV = "GYA_ENTITY_COLLECTION"
DEFAULT_CHUNK = "CommentaryChunk"
DEFAULT_ENTITY = "TheologicalEntity"

RULE = "^[A-Z][A-Za-z0-9_]{0,99}$"
# fullmatch, not match/$: "$" would accept a trailing newline.
_NAME = re.compile(r"[A-Z][A-Za-z0-9_]{0,99}")


class CollectionSettingError(ValueError):
    """A collection setting is refused (bad value, same name twice, or a
    named collection that does not exist). Start-up must not swallow it."""


def _one(env: Mapping[str, str], var: str, default: str) -> str:
    if var not in env:
        return default
    value = env[var]
    if not isinstance(value, str) or _NAME.fullmatch(value) is None:
        raise CollectionSettingError(
            "%s=%r refused: a collection name must match %s "
            "(a capital letter, then letters, digits or underscore, at most "
            "100 characters in all)" % (var, value, RULE))
    return value


def collection_names(env: Mapping[str, str]) -> Tuple[str, str]:
    """Return (chunk_name, entity_name) from env, or raise CollectionSettingError."""
    chunk = _one(env, CHUNK_ENV, DEFAULT_CHUNK)
    entity = _one(env, ENTITY_ENV, DEFAULT_ENTITY)
    if chunk == entity:
        raise CollectionSettingError(
            "%s and %s must differ; both are %r" % (CHUNK_ENV, ENTITY_ENV, chunk))
    return chunk, entity
