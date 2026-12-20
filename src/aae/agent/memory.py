"""Bounded process-local cache of validated analytical aggregates."""

import hashlib
import json
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any


class AnalysisCache:
    def __init__(self) -> None:
        self._items: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._lock = Lock()

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            if item[0] <= time.monotonic():
                del self._items[key]
                return None
            self._items.move_to_end(key)
        return json.loads(item[1])

    def put(self, key: str, value: dict[str, Any]) -> None:
        try:
            encoded = json.dumps(value, allow_nan=False, ensure_ascii=False)
        except (TypeError, ValueError):
            return
        if len(encoded.encode("utf-8")) > 262_144:
            return
        with self._lock:
            self._items[key] = (time.monotonic() + 300, encoded)
            self._items.move_to_end(key)
            while len(self._items) > 64:
                self._items.popitem(last=False)


@dataclass(frozen=True)
class MemoryScope:
    cache: AnalysisCache
    namespace: str

    def key(self, tool: str, params: dict[str, Any], context: list[bool]) -> str:
        return json.dumps([self.namespace, tool, params, context], sort_keys=True)


def upload_scope(
    cache: AnalysisCache, conversation_id: str | None, path: Path,
    sheet: str | None,
) -> MemoryScope | None:
    if conversation_id is None:
        return None
    if not re.fullmatch(r"[0-9a-f]{32}", conversation_id):
        raise ValueError("Invalid conversation_id.")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return MemoryScope(
        cache, json.dumps([conversation_id, digest, path.suffix.lower(), sheet])
    )
