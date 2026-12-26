"""Text-to-DuckDB SQL generation with strict read-only guard and self-correction."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from aae.agent.schema import build_warehouse_schema_metadata
from aae.analytics import AnalyticsTable
from aae.llm import LLMProvider
from aae.llm.models import LLMRequest
from aae.sql.models import SQLValidationError
from aae.sql.validator import validate_read_only_sql
from aae.warehouse import WarehouseQueryResult, WarehouseSession, WarehouseTimeoutError

_CODE_FENCE_RE = re.compile(r"```(?:sql|json)?\s*([\s\S]*?)```", re.IGNORECASE)

_TEXT_TO_SQL_PROMPT = (
    "You are an expert DuckDB SQL analyst. "
    "Generate a single safe, read-only SELECT or WITH query answering the user's "
    "question using ONLY the table aliases and column names from the provided schema. "
    "Join hints compare nonempty text keys and do not prove business meaning. "
    "Avoid multiplying measures. Pre-aggregate where needed and check missing keys. "
    "Never use filesystem, network, DDL, DML, COPY, ATTACH, INSTALL, or LOAD. "
    'Return ONLY the SQL query (or JSON {"sql": "..."}), with no explanation.'
)


@dataclass
class TextToSQLResult:
    """Outcome of a Text-to-SQL generation and execution attempt."""

    ok: bool
    sql: str | None = None
    query_result: WarehouseQueryResult | None = None
    attempts: int = 0
    errors: list[str] = field(default_factory=list)
    engine: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": self.ok,
            "sql": self.sql,
            "attempts": self.attempts,
            "errors": list(self.errors),
            "engine": self.engine,
        }
        if self.query_result is not None:
            payload["result"] = self.query_result.to_dict()
        return payload


def extract_sql_text(raw_text: str) -> str:
    """Extract a SQL query string from raw LLM text or fenced code blocks."""
    text = raw_text.strip()
    if not text:
        return ""
    fenced = _CODE_FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict) and isinstance(parsed.get("sql"), str):
                return parsed["sql"].strip().rstrip(";").strip()
        except json.JSONDecodeError:
            pass
    return text.rstrip(";").strip()


def run_text_to_sql(
    provider: LLMProvider,
    *,
    question: str,
    tables: dict[str, AnalyticsTable],
    relationship_hints: list[dict[str, Any]] | None = None,
    history: list[dict[str, str]] | None = None,
    max_retries: int = 2,
    max_rows: int = 200,
    timeout_s: float = 10.0,
    llm_timeout_s: float = 30.0,
    budget: Any = None,
    allow_external: bool = False,
    usage_sink: Any = None,
    limit_tracker: Any = None,
    max_output_tokens: int | None = None,
) -> TextToSQLResult:
    """Generate, validate, execute, and self-correct a read-only analytical query."""
    import time

    from aae.llm.security import (
        build_and_emit_usage,
        is_provider_call_allowed,
        is_provider_external_effective,
        sanitize_external_llm_payload,
    )

    allowed, block_reason = is_provider_call_allowed(
        provider, allow_external=allow_external
    )
    if not allowed:
        return TextToSQLResult(
            ok=False,
            errors=[block_reason or "LLM provider is blocked."],
        )
    if not tables:
        return TextToSQLResult(ok=False, errors=["No tables registered."])

    schema = build_warehouse_schema_metadata(tables)
    session = WarehouseSession(tables)
    errors: list[str] = []
    last_sql: str | None = None
    attempts = 0
    max_attempts = max(1, int(max_retries) + 1)
    cancel_event = getattr(budget, "cancel_event", None) if budget is not None else None
    effective_ext = is_provider_external_effective(provider)

    while attempts < max_attempts:
        if budget is not None and budget.is_cancelled():
            errors.append("SQL generation cancelled.")
            break
        if budget is not None and budget.is_exhausted():
            errors.append("Global execution budget exhausted before SQL retry.")
            break

        attempts += 1
        step_llm_timeout = (
            budget.step_timeout(llm_timeout_s) if budget is not None else llm_timeout_s
        )
        payload: dict[str, Any] = {
            "question": question[:600],
            "dialect": session.engine,
            "tables": schema,
            "history": (history or [])[-3:],
        }
        if relationship_hints:
            payload["candidate_joins"] = relationship_hints
        if errors:
            payload["previous_sql"] = last_sql
            payload["error_to_fix"] = errors[-1]

        outbound_payload = (
            sanitize_external_llm_payload(payload) if effective_ext else payload
        )
        if limit_tracker is not None:
            try:
                limit_tracker.check_before_call(
                    provider=provider,
                    prompt=_TEXT_TO_SQL_PROMPT,
                    payload=outbound_payload,
                    max_output_tokens=max_output_tokens or 256,
                )
            except Exception as exc:
                errors.append(f"SQL generation blocked by limit: {exc}")
                break

        started_at = time.perf_counter()
        try:
            response = provider.generate(
                LLMRequest(
                    task_type="text_to_sql",
                    prompt=_TEXT_TO_SQL_PROMPT,
                    payload=outbound_payload,
                    timeout_s=max(0.5, step_llm_timeout),
                    num_predict=max_output_tokens or 256,
                    max_tokens=max_output_tokens or 256,
                    num_ctx=4096,
                    keep_alive="10m",
                    cancel_event=cancel_event,
                )
            )
        except Exception as exc:
            build_and_emit_usage(
                provider,
                None,
                started_at=started_at,
                usage_sink=usage_sink,
                limit_tracker=limit_tracker,
                synthesis_mode="text_to_sql",
                verified=False,
                fallback_reason=str(exc),
            )
            errors.append(f"LLM error ({type(exc).__name__}): {exc}")
            if budget is not None and budget.is_cancelled():
                break
            continue

        build_and_emit_usage(
            provider,
            response,
            started_at=started_at,
            usage_sink=usage_sink,
            limit_tracker=limit_tracker,
            synthesis_mode="text_to_sql",
            verified=True,
        )

        if budget is not None and budget.is_cancelled():
            errors.append("SQL execution cancelled.")
            break

        candidate = extract_sql_text(response.text)
        last_sql = candidate
        if not candidate:
            errors.append("LLM returned an empty SQL query.")
            continue

        try:
            validated_sql = validate_read_only_sql(candidate)
        except SQLValidationError as exc:
            errors.append(f"SQL validation blocked query: {exc}")
            continue

        step_sql_timeout = (
            budget.step_timeout(timeout_s) if budget is not None else timeout_s
        )
        if step_sql_timeout <= 0:
            errors.append("Global execution budget exhausted before SQL query.")
            break

        try:
            query_result = session.query(
                validated_sql,
                max_rows=max_rows,
                timeout_s=step_sql_timeout,
            )
            return TextToSQLResult(
                ok=True,
                sql=validated_sql,
                query_result=query_result,
                attempts=attempts,
                errors=errors,
                engine=query_result.engine,
            )
        except WarehouseTimeoutError as exc:
            errors.append(str(exc))
            break
        except Exception as exc:
            errors.append(f"SQL execution error: {exc}")

    return TextToSQLResult(
        ok=False,
        sql=last_sql,
        attempts=attempts,
        errors=errors,
        engine=session.engine,
    )
