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

    def put(
        self, key: str, value: dict[str, Any], *, ttl_s: float = 300
    ) -> None:
        try:
            encoded = json.dumps(value, allow_nan=False, ensure_ascii=False)
        except (TypeError, ValueError):
            return
        if len(encoded.encode("utf-8")) > 262_144:
            return
        with self._lock:
            self._items[key] = (time.monotonic() + ttl_s, encoded)
            self._items.move_to_end(key)
            while len(self._items) > 64:
                self._items.popitem(last=False)

    def recent(self, prefix: str, *, limit: int = 6) -> list[dict[str, Any]]:
        """Read a bounded set of live entries without renewing their lifetime."""
        now = time.monotonic()
        with self._lock:
            encoded = [
                item[1]
                for key, item in reversed(self._items.items())
                if key.startswith(prefix) and item[0] > now
            ][:limit]
        return [json.loads(item) for item in encoded]


@dataclass(frozen=True)
class MemoryScope:
    cache: AnalysisCache
    namespace: str

    def key(self, tool: str, params: dict[str, Any], context: list[bool]) -> str:
        return json.dumps([self.namespace, tool, params, context], sort_keys=True)

    @property
    def scope_id(self) -> str:
        return hashlib.sha256(self.namespace.encode()).hexdigest()

    def bind_dataset(self, fingerprint: str) -> "MemoryScope":
        return MemoryScope(
            self.cache, json.dumps([self.namespace, fingerprint])
        )

    def _research_prefix(self) -> str:
        return f"research-result:{self.scope_id}:"

    def research_key(self, tool: str, params: dict[str, Any]) -> str:
        signature = json.dumps([tool, params], sort_keys=True)
        return self._research_prefix() + hashlib.sha256(
            signature.encode()
        ).hexdigest()

    def remember_result(
        self,
        tool: str,
        params: dict[str, Any],
        *,
        ctx: dict[str, Any],
        summary: str,
        goal: str,
        facts: list[dict[str, Any]],
        execution_id: str,
        step_id: str,
    ) -> None:
        """Called only after independent tool/evidence validation."""
        self.cache.put(
            self.research_key(tool, params),
            {
                "validated": True,
                "ctx": ctx,
                "summary": summary,
                "hint": {
                    "tool": tool,
                    "params": params,
                    "previous_goal": goal[:300],
                    "summary": summary[:400],
                    "facts": facts[:6],
                },
                "execution_id": execution_id,
                "step_id": step_id,
            },
            ttl_s=1800,
        )

    def remember_query(
        self, sql: str, *, max_rows: int, goal: str, summary: str
    ) -> None:
        """Keep a local replay hint, never SQL result rows or raw cell values."""
        params = {"sql": sql, "max_rows": max_rows}
        self.cache.put(
            self.research_key("sql_query", params),
            {
                "validated": True,
                "hint": {
                    "tool": "sql_query",
                    "params": params,
                    "previous_goal": goal[:300],
                    "summary": summary[:400],
                    "reexecute": True,
                },
            },
            ttl_s=1800,
        )

    def previous_results(self) -> list[dict[str, Any]]:
        """Planning hints only: no raw result rows or previous evidence IDs."""
        return [
            entry["hint"]
            for entry in self.cache.recent(self._research_prefix())
            if entry.get("validated") is True
            and isinstance(entry.get("hint"), dict)
        ]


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
