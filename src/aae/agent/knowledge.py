"""User-confirmed business definitions: local metadata, never evidence."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from threading import Lock
from typing import Any

from aae.agent.semantics import SEMANTIC_UPDATE_SCHEMA, update_semantic_catalog

_IDENTITIES = {
    "fields": ("table", "column"),
    "metrics": ("table", "name"),
    "joins": ("left_table", "left_column", "right_table", "right_column"),
}


def valid_knowledge_scope(owner: str, scope: str) -> bool:
    return bool(
        re.fullmatch(r"[0-9a-f]{32}", owner)
        and re.fullmatch(r"[0-9a-f]{64}", scope)
    )


def normalize_definition(kind: str, raw: Any) -> dict[str, str]:
    if kind not in _IDENTITIES or not isinstance(raw, dict):
        raise ValueError("Unsupported knowledge definition.")
    schema = SEMANTIC_UPDATE_SCHEMA["properties"][kind]["items"]
    props = schema["properties"]
    if set(raw) - set(props) or not set(schema["required"]) <= set(raw):
        raise ValueError("Invalid definition fields.")
    result = {}
    for key, value in raw.items():
        rule = props[key]
        if (
            not isinstance(value, str) or not value.strip()
            or len(value) > rule.get("maxLength", 160)
            or ("enum" in rule and value not in rule["enum"])
        ):
            raise ValueError("Invalid definition value.")
        result[key] = value.strip()
    if kind == "metrics":
        if (result["aggregation"] == "ratio_of_sums") != ("denominator" in result):
            raise ValueError("Ratio definitions require exactly one denominator.")
    if kind == "joins" and (
        result["left_table"], result["left_column"]
    ) == (result["right_table"], result["right_column"]):
        raise ValueError("Join references must differ.")
    return result


class BusinessKnowledgeStore:
    """Bounded SQLite glossary; no expiry or silent eviction of confirmed entries."""

    def __init__(self, database_path: Path | None = None) -> None:
        self._lock = Lock()
        self._db: sqlite3.Connection | None = None
        self.durable = database_path is not None
        try:
            if database_path is not None:
                database_path.parent.mkdir(parents=True, exist_ok=True)
                database_path.touch(mode=0o600, exist_ok=True)
            db = sqlite3.connect(
                str(database_path) if database_path else ":memory:",
                timeout=0.5, check_same_thread=False,
            )
            try:
                db.execute("PRAGMA secure_delete = ON")
                with db:
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS business_knowledge_v1 ("
                        "owner TEXT NOT NULL, scope TEXT NOT NULL, id TEXT NOT NULL, "
                        "kind TEXT NOT NULL, definition TEXT NOT NULL, "
                        "updated REAL NOT NULL, PRIMARY KEY(owner, scope, id))"
                    )
            except sqlite3.Error:
                db.close()
                raise
            self._db = db
        except (OSError, sqlite3.Error):
            # Never claim durable confirmation succeeded if the store is broken.
            pass

    def _connection(self) -> sqlite3.Connection:
        if self._db is None:
            raise sqlite3.OperationalError("Business knowledge store unavailable.")
        return self._db

    def save(
        self, owner: str, scope: str, kind: str, raw: Any,
    ) -> dict[str, Any]:
        if not valid_knowledge_scope(owner, scope):
            raise ValueError("Invalid knowledge scope.")
        definition = normalize_definition(kind, raw)
        identity = [kind, *[definition[k] for k in _IDENTITIES[kind]]]
        entry_id = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]
        updated = time.time()
        with self._lock:
            db = self._connection()
            # Serialize count + insert across separate worker connections.
            db.execute("BEGIN IMMEDIATE")
            try:
                existing = db.execute(
                    "SELECT 1 FROM business_knowledge_v1 "
                    "WHERE owner=? AND scope=? AND id=?", (owner, scope, entry_id)
                ).fetchone()
                if not existing:
                    total = db.execute(
                        "SELECT COUNT(*) FROM business_knowledge_v1"
                    ).fetchone()[0]
                    count = db.execute(
                        "SELECT COUNT(*) FROM business_knowledge_v1 "
                        "WHERE owner=? AND scope=? AND kind=?", (owner, scope, kind)
                    ).fetchone()[0]
                    if total >= 512 or count >= 8:
                        raise ValueError("Knowledge limit reached; remove an entry.")
                db.execute(
                    "INSERT OR REPLACE INTO business_knowledge_v1 VALUES (?,?,?,?,?,?)",
                    (owner, scope, entry_id, kind,
                     json.dumps(definition, ensure_ascii=False), updated),
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
        return {"id": entry_id, "kind": kind, "definition": definition,
                "status": "user_confirmed_definition", "updated_at": updated}

    def list(self, owner: str, scope: str) -> list[dict[str, Any]]:
        if not valid_knowledge_scope(owner, scope):
            raise ValueError("Invalid knowledge scope.")
        with self._lock:
            rows = self._connection().execute(
                "SELECT id, kind, definition, updated FROM business_knowledge_v1 "
                "WHERE owner=? AND scope=? ORDER BY updated DESC, id LIMIT 24",
                (owner, scope),
            ).fetchall()
        return [
            {"id": eid, "kind": kind, "definition": json.loads(encoded),
             "status": "user_confirmed_definition", "updated_at": updated}
            for eid, kind, encoded, updated in rows
        ]

    def delete(self, owner: str, scope: str, entry_id: str) -> bool:
        if not valid_knowledge_scope(owner, scope) or not re.fullmatch(
            r"[0-9a-f]{24}", entry_id
        ):
            raise ValueError("Invalid knowledge entry.")
        with self._lock:
            db = self._connection()
            with db:
                count = db.execute(
                    "DELETE FROM business_knowledge_v1 "
                    "WHERE owner=? AND scope=? AND id=?",
                    (owner, scope, entry_id),
                ).rowcount
        return bool(count)

    def clear_owner(self, owner: str) -> None:
        if not re.fullmatch(r"[0-9a-f]{32}", owner):
            raise ValueError("Invalid conversation.")
        with self._lock:
            db = self._connection()
            with db:
                db.execute("DELETE FROM business_knowledge_v1 WHERE owner=?", (owner,))


def schema_bound_knowledge(
    entries: list[dict[str, Any]], schema: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Revalidate saved definitions against current schema before exposing to LLM."""
    catalog: dict[str, Any] = {}
    warnings = []
    for kind in _IDENTITIES:
        for entry in reversed(entries[:24]):
            if entry.get("kind") != kind:
                continue
            try:
                definition = normalize_definition(kind, entry["definition"])
            except (KeyError, ValueError):
                continue
            catalog, issues = update_semantic_catalog(
                catalog, {kind: [definition]}, schema
            )
            warnings.extend(issues)
    for items in catalog.values():
        for item in items:
            item["status"] = "user_confirmed_definition"
    if warnings:
        catalog["warnings"] = warnings[:12]
    return catalog
