"""Bounded local cache with optional durable validated research memory."""

import hashlib
import json
import logging
import re
import sqlite3
import time
from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

from aae.agent.knowledge import BusinessKnowledgeStore

_LOG = logging.getLogger(__name__)
_DURABLE_TTL_S = 7 * 24 * 60 * 60
_MAX_DURABLE_ENTRIES = 256


class AnalysisCache:
    def __init__(self, database_path: Path | None = None) -> None:
        self._items: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._owners: dict[str, str] = {}
        self._lock = Lock()
        self._database_path = database_path
        self.knowledge = BusinessKnowledgeStore(database_path)
        if database_path is not None:
            try:
                database_path.parent.mkdir(parents=True, exist_ok=True)
                database_path.touch(mode=0o600, exist_ok=True)
                with closing(self._connect()) as db, db:
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS research_memory_v1 ("
                        "key TEXT PRIMARY KEY, owner TEXT NOT NULL, "
                        "expires REAL NOT NULL, updated REAL NOT NULL, "
                        "payload TEXT NOT NULL)"
                    )
                    db.execute(
                        "DELETE FROM research_memory_v1 WHERE expires <= ?",
                        (time.time(),),
                    )
            except (OSError, sqlite3.Error):
                _LOG.warning("Research memory unavailable; using process-local cache.")

    def _connect(self) -> sqlite3.Connection:
        if self._database_path is None:
            raise sqlite3.OperationalError("Durable memory disabled")
        db = sqlite3.connect(self._database_path, timeout=0.5)
        db.execute("PRAGMA secure_delete = ON")
        return db

    def _read_durable(self, key: str) -> dict[str, Any] | None:
        if self._database_path is None:
            return None
        try:
            with closing(self._connect()) as db:
                row = db.execute(
                    "SELECT payload FROM research_memory_v1 "
                    "WHERE key = ? AND expires > ?", (key, time.time()),
                ).fetchone()
            value = json.loads(row[0]) if row else None
            return value if isinstance(value, dict) else None
        except (OSError, sqlite3.Error, ValueError):
            return None

    def _write_durable(self, key: str, owner: str, encoded: str) -> None:
        if self._database_path is None:
            return
        now = time.time()
        try:
            with closing(self._connect()) as db, db:
                db.execute(
                    "INSERT OR REPLACE INTO research_memory_v1 "
                    "(key, owner, expires, updated, payload) VALUES (?, ?, ?, ?, ?)",
                    (key, owner, now + _DURABLE_TTL_S, now, encoded),
                )
                db.execute(
                    "DELETE FROM research_memory_v1 WHERE expires <= ?", (now,)
                )
                db.execute(
                    "DELETE FROM research_memory_v1 WHERE key IN "
                    "(SELECT key FROM research_memory_v1 ORDER BY updated DESC "
                    "LIMIT -1 OFFSET ?)", (_MAX_DURABLE_ENTRIES,),
                )
        except (OSError, sqlite3.Error):
            _LOG.warning("Research memory write failed; result retained in memory.")

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._items.get(key)
            if item is not None and item[0] > time.monotonic():
                self._items.move_to_end(key)
                return json.loads(item[1])
            if item is not None:
                del self._items[key]
                self._owners.pop(key, None)
            return self._read_durable(key)

    def put(
        self, key: str, value: dict[str, Any], *, ttl_s: float = 300,
        durable: bool = False, owner: str | None = None,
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
            if owner:
                self._owners[key] = owner
            while len(self._items) > 64:
                evicted, _ = self._items.popitem(last=False)
                self._owners.pop(evicted, None)
            if durable and owner and value.get("validated") is True:
                self._write_durable(key, owner, encoded)

    def recent(self, prefix: str, *, limit: int = 6) -> list[dict[str, Any]]:
        """Read bounded live entries without renewing their lifetime."""
        now = time.monotonic()
        with self._lock:
            entries = {
                key: item[1]
                for key, item in reversed(self._items.items())
                if key.startswith(prefix) and item[0] > now
            }
            if self._database_path is not None and len(entries) < limit:
                try:
                    with closing(self._connect()) as db:
                        rows = db.execute(
                            "SELECT key, payload FROM research_memory_v1 "
                            "WHERE substr(key, 1, ?) = ? AND expires > ? "
                            "ORDER BY updated DESC LIMIT ?",
                            (len(prefix), prefix, time.time(), limit),
                        ).fetchall()
                    for key, encoded in rows:
                        entries.setdefault(key, encoded)
                except (OSError, sqlite3.Error):
                    pass
        results = []
        for encoded in list(entries.values())[:limit]:
            try:
                value = json.loads(encoded)
                if isinstance(value, dict):
                    results.append(value)
            except ValueError:
                continue
        return results

    def clear_conversation(self, owner: str) -> bool:
        """Delete only the requested conversation's cached and durable memory."""
        try:
            if re.fullmatch(r"[0-9a-f]{32}", owner):
                self.knowledge.clear_owner(owner)
        except (ValueError, sqlite3.Error):
            return False
        with self._lock:
            keys = [key for key, value in self._owners.items() if value == owner]
            for key in keys:
                self._items.pop(key, None)
                self._owners.pop(key, None)
            if self._database_path is None:
                return True
            try:
                with closing(self._connect()) as db, db:
                    db.execute(
                        "DELETE FROM research_memory_v1 WHERE owner = ?", (owner,)
                    )
                return True
            except (OSError, sqlite3.Error):
                return False


@dataclass(frozen=True)
class MemoryScope:
    cache: AnalysisCache
    namespace: str
    conversation_id: str | None = None

    def key(self, tool: str, params: dict[str, Any], context: list[bool]) -> str:
        return json.dumps([self.namespace, tool, params, context], sort_keys=True)

    @property
    def scope_id(self) -> str:
        return hashlib.sha256(self.namespace.encode()).hexdigest()

    def bind_dataset(self, fingerprint: str) -> "MemoryScope":
        return MemoryScope(
            self.cache, json.dumps([self.namespace, fingerprint]),
            self.conversation_id,
        )

    def _research_prefix(self) -> str:
        return f"research-result-v1:{self.scope_id}:"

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
            ttl_s=1800, durable=True, owner=self.conversation_id,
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
            ttl_s=1800, owner=self.conversation_id,
        )

    def remember_hypothesis(self, hypothesis: dict[str, Any]) -> None:
        """Retain historical criterion outcome, not old evidence IDs."""
        if hypothesis.get("status") not in {"criterion_met", "criterion_not_met"}:
            return
        criterion = hypothesis.get("criterion")
        if not isinstance(criterion, dict):
            return
        hint = {
            "text": str(hypothesis.get("text", ""))[:300],
            "criterion": criterion,
            "status": hypothesis["status"],
        }
        key = hashlib.sha256(
            json.dumps([hint["text"], criterion], sort_keys=True).encode()
        ).hexdigest()
        self.cache.put(
            f"research-hypothesis-v1:{self.scope_id}:{key}",
            {"validated": True, "hint": hint}, ttl_s=1800,
            durable=True, owner=self.conversation_id,
        )

    def previous_hypotheses(self) -> list[dict[str, Any]]:
        return [
            entry["hint"]
            for entry in self.cache.recent(f"research-hypothesis-v1:{self.scope_id}:")
            if entry.get("validated") is True and isinstance(entry.get("hint"), dict)
        ]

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
        cache, json.dumps([conversation_id, digest, path.suffix.lower(), sheet]),
        conversation_id,
    )
