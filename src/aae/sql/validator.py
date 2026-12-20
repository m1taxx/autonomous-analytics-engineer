"""Lexical validation for single-statement read-only SQL queries.

This is a defense-in-depth guard, not a substitute for database permissions,
read-only transactions, or a dialect-aware SQL parser.
"""

import re

from aae.sql.models import SQLValidationError

FORBIDDEN_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "ATTACH", "DETACH",
        "CREATE", "REPLACE", "PRAGMA", "VACUUM", "COPY", "GRANT", "REVOKE",
        "TRUNCATE", "MERGE", "EXEC", "EXECUTE", "INSTALL", "LOAD", "EXPORT",
        "IMPORT", "CALL", "RESET",
    }
)

# Functions with side effects, filesystem access, connection changes, or
# deliberately expensive behavior. This is intentionally a denylist layered
# on top of database-level read-only permissions.
FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset(
    {
        "LOAD_EXTENSION",
        "READFILE",
        "WRITEFILE",
        "PG_READ_FILE",
        "PG_READ_BINARY_FILE",
        "PG_LS_DIR",
        "PG_LS_LOGDIR",
        "PG_STAT_FILE",
        "PG_SLEEP_FOR",
        "PG_SLEEP_UNTIL",
        "LO_IMPORT",
        "LO_EXPORT",
        "SET_CONFIG",
        "CURRENT_SETTING",
        "DBLINK",
        "DBLINK_CONNECT",
        "PG_SLEEP",
        "READ_CSV",
        "READ_CSV_AUTO",
        "READ_PARQUET",
        "READ_JSON",
        "READ_JSON_AUTO",
        "READ_TEXT",
        "READ_BLOB",
        "GLOB",
        "DUCKDB_SETTINGS",
        "DUCKDB_EXTENSIONS",
        "DUCKDB_SECRETS",
        "HTTP_GET",
        "HTTP_POST",
    }
)

_ALLOWED_START_KEYWORDS: frozenset[str] = frozenset({"SELECT", "WITH"})
_WORD_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\b")
_DOLLAR_QUOTE_RE = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")


def _blank(chars: list[str], start: int, end: int) -> None:
    """Replace a source range with spaces while preserving newlines."""
    for index in range(start, end):
        if chars[index] not in "\r\n":
            chars[index] = " "


def _consume_quoted(
    sql: str,
    start: int,
    quote: str,
    *,
    backslash_escapes: bool = False,
) -> int:
    """Return the index after a quoted token or raise on an unterminated token."""
    i = start + 1
    while i < len(sql):
        if backslash_escapes and sql[i] == "\\":
            i += 2
            continue
        if sql[i] == quote:
            if i + 1 < len(sql) and sql[i + 1] == quote:
                i += 2
                continue
            return i + 1
        i += 1
    raise SQLValidationError("Unterminated quoted token in SQL query.")


def _is_forbidden_function(name: str) -> bool:
    """Match explicitly denied functions and the dblink function family."""
    return name in FORBIDDEN_FUNCTIONS or name.startswith("DBLINK_")


def _is_function_call(sql: str, end: int) -> bool:
    """Return whether a quoted identifier is followed by an opening parenthesis."""
    while end < len(sql):
        if sql[end].isspace():
            end += 1
            continue
        if sql.startswith("--", end):
            newline = sql.find("\n", end + 2)
            end = len(sql) if newline == -1 else newline + 1
            continue
        if sql.startswith("/*", end):
            depth = 1
            end += 2
            while end < len(sql) and depth:
                if sql.startswith("/*", end):
                    depth += 1
                    end += 2
                elif sql.startswith("*/", end):
                    depth -= 1
                    end += 2
                else:
                    end += 1
            continue
        break
    return end < len(sql) and sql[end] == "("


def _strip_comments_and_strings(sql: str) -> str:
    """Mask comments, literals, and quoted identifiers without shifting offsets."""
    chars = list(sql)
    i = 0
    length = len(sql)

    while i < length:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < length else ""

        if ch == "-" and nxt == "-":
            end = sql.find("\n", i + 2)
            end = length if end == -1 else end
            _blank(chars, i, end)
            i = end
            continue

        if ch == "/" and nxt == "*":
            start = i
            i += 2
            depth = 1
            while i < length and depth:
                if sql.startswith("/*", i):
                    depth += 1
                    i += 2
                elif sql.startswith("*/", i):
                    depth -= 1
                    i += 2
                else:
                    i += 1
            if depth:
                raise SQLValidationError("Unterminated block comment in SQL query.")
            _blank(chars, start, i)
            continue

        # PostgreSQL escape strings: E'...' and e'...'.
        if (
            ch in "eE"
            and nxt == "'"
            and (i == 0 or not (sql[i - 1].isalnum() or sql[i - 1] == "_"))
        ):
            end = _consume_quoted(sql, i + 1, "'", backslash_escapes=True)
            _blank(chars, i, end)
            i = end
            continue

        if ch == "'":
            end = _consume_quoted(sql, i, "'")
            _blank(chars, i, end)
            i = end
            continue

        # PostgreSQL dollar-quoted strings.
        if ch == "$":
            match = _DOLLAR_QUOTE_RE.match(sql, i)
            if match:
                delimiter = match.group(0)
                close = sql.find(delimiter, match.end())
                if close == -1:
                    raise SQLValidationError(
                        "Unterminated dollar-quoted string in SQL query."
                    )
                end = close + len(delimiter)
                _blank(chars, i, end)
                i = end
                continue

        # Quoted identifiers in PostgreSQL, MySQL, and SQLite.
        if ch in '"`':
            end = _consume_quoted(sql, i, ch)
            identifier = sql[i + 1 : end - 1].replace(ch * 2, ch).upper()
            if _is_forbidden_function(identifier) and _is_function_call(sql, end):
                raise SQLValidationError(
                    f"Forbidden function '{identifier.lower()}' "
                    "in read-only SQL query."
                )
            _blank(chars, i, end)
            i = end
            continue

        if ch == "[":
            close = i + 1
            while close < length:
                if sql[close] == "]":
                    if close + 1 < length and sql[close + 1] == "]":
                        close += 2
                        continue
                    break
                close += 1
            if close >= length:
                raise SQLValidationError(
                    "Unterminated quoted identifier in SQL query."
                )
            identifier = sql[i + 1 : close].replace("]]", "]").upper()
            if (
                _is_forbidden_function(identifier)
                and _is_function_call(sql, close + 1)
            ):
                raise SQLValidationError(
                    f"Forbidden function '{identifier.lower()}' in read-only SQL query."
                )
            _blank(chars, i, close + 1)
            i = close + 1
            continue

        i += 1

    return "".join(chars)


def validate_read_only_sql(sql: str) -> str:
    """Validate a single SELECT/WITH query using conservative lexical checks."""
    if not isinstance(sql, str):
        raise SQLValidationError("SQL query must be a string.")

    cleaned = sql.strip()
    if not cleaned:
        raise SQLValidationError("SQL query must not be empty.")

    scrubbed = _strip_comments_and_strings(cleaned).strip()
    if not scrubbed:
        raise SQLValidationError("SQL query contains no executable statement.")

    if scrubbed.endswith(";"):
        scrubbed = scrubbed[:-1].strip()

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

    for match in _WORD_RE.finditer(scrubbed):
        function_name = match.group(1).upper()
        if (
            _is_forbidden_function(function_name)
            and scrubbed[match.end() :].lstrip().startswith("(")
        ):
            raise SQLValidationError(
                f"Forbidden function '{function_name.lower()}' in read-only SQL query."
            )

    return cleaned
