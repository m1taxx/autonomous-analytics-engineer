"""Strict single-statement read-only SQL validation."""

import re

from aae.sql.models import SQLValidationError

FORBIDDEN_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "ATTACH",
        "DETACH",
        "CREATE",
        "REPLACE",
        "PRAGMA",
        "VACUUM",
        "COPY",
        "GRANT",
        "REVOKE",
        "TRUNCATE",
        "MERGE",
        "EXEC",
        "EXECUTE",
    }
)

_ALLOWED_START_KEYWORDS: frozenset[str] = frozenset({"SELECT", "WITH"})
_WORD_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\b")


def _strip_comments_and_strings(sql: str) -> str:
    """Scrub SQL comments and single-quoted string literals while keeping structure."""
    chars: list[str] = []
    i = 0
    length = len(sql)

    while i < length:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < length else ""

        # Line comment: -- ... \n
        if ch == "-" and nxt == "-":
            chars.append(" ")
            i += 2
            while i < length and sql[i] != "\n":
                i += 1
            continue

        # Block comment: /* ... */
        if ch == "/" and nxt == "*":
            chars.append(" ")
            i += 2
            while i + 1 < length and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            if i + 1 >= length:
                raise SQLValidationError("Unterminated block comment in SQL query.")
            i += 2
            continue

        # Single-quoted string literal: '...' (with '' escape)
        if ch == "'":
            chars.append(" ")
            i += 1
            while i < length:
                if sql[i] == "'":
                    if i + 1 < length and sql[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            else:
                raise SQLValidationError("Unterminated string literal in SQL query.")
            continue

        chars.append(ch)
        i += 1

    return "".join(chars)


def validate_read_only_sql(sql: str) -> str:
    """Validate that SQL is a single read-only SELECT or WITH statement."""
    if not isinstance(sql, str):
        raise SQLValidationError("SQL query must be a string.")

    cleaned = sql.strip()
    if not cleaned:
        raise SQLValidationError("SQL query must not be empty.")

    scrubbed = _strip_comments_and_strings(cleaned).strip()
    if not scrubbed:
        raise SQLValidationError("SQL query contains no executable statement.")

    # Allow at most one trailing semicolon on the statement itself.
    if scrubbed.endswith(";"):
        scrubbed = scrubbed[:-1].strip()
        if cleaned.endswith(";"):
            cleaned = cleaned[:-1].strip()

    if not scrubbed:
        raise SQLValidationError("SQL query contains no executable statement.")

    if ";" in scrubbed:
        raise SQLValidationError("Multiple SQL statements are not allowed.")

    words = [match.group(1).upper() for match in _WORD_RE.finditer(scrubbed)]
    if not words:
        raise SQLValidationError("SQL query contains no recognizable keywords.")

    if words[0] not in _ALLOWED_START_KEYWORDS:
        raise SQLValidationError(
            f"Only SELECT or WITH read-only queries are allowed (got '{words[0]}')."
        )

    for word in words:
        if word in FORBIDDEN_KEYWORDS:
            raise SQLValidationError(
                f"Forbidden keyword '{word}' detected in read-only SQL query."
            )

    return cleaned
