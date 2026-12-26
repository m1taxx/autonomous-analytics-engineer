"""FastAPI REST layer exposing AAE's deterministic analytics core."""

import json
import math
import os
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from aae import __version__
from aae.agent import (
    AgentLimits,
    run_live_research_turn,
    stream_live_research,
)
from aae.agent.artifacts import compute_dataset_fingerprint
from aae.agent.knowledge import valid_knowledge_scope
from aae.agent.memory import AnalysisCache, upload_scope
from aae.analytics import (
    AnalyticsTable,
    compute_cohort_retention,
    compute_retention_from_flags,
    evaluate_ab_experiment,
    load_analytics_table,
    run_autonomous_eda,
)
from aae.api.helpers import (
    DEFAULT_MAX_SQL_ROWS,
    DEFAULT_MAX_UPLOAD_BYTES,
    attach_optional_summary,
    local_llm_status,
    normalize_allowed_dbs,
    parse_allowed_dbs,
    save_upload_tempfile,
)
from aae.chat import run_chat_turn, stream_chat_events
from aae.cli_helpers import (
    parse_flag_columns,
    parse_float_list,
    parse_int_list,
    parse_sheet_arg,
    split_csv_arg,
)
from aae.data import profile_csv, profile_excel
from aae.llm import (
    LLMProvider,
    NormalizedLLMError,
    SettingsStore,
    create_provider,
    create_provider_from_store,
    list_provider_specs,
)
from aae.reporting import (
    ab_report_to_dict,
    autonomous_report_to_dict,
    profile_to_dict,
    query_result_to_dict,
    retention_to_dict,
    validation_report_to_dict,
)
from aae.sql import SQLiteReadOnlyEngine, SQLValidationError
from aae.validation import schema_from_dict, validate_table_schema
from aae.warehouse import (
    WarehouseDependencyError,
    WarehouseSession,
    WarehouseTimeoutError,
    get_warehouse_status,
    load_parquet_rows,
)
from aae.warehouse.engine import sanitize_table_name


class SQLQueryRequest(BaseModel):
    """Request body for allowlist-gated read-only SQLite execution."""

    db_alias: str = Field(..., min_length=1, max_length=128)
    query: str = Field(..., min_length=1, max_length=20_000)
    max_rows: int = Field(default=100, ge=1, le=DEFAULT_MAX_SQL_ROWS)


class WarehouseDatasetPayload(BaseModel):
    """Named dataset registered into an isolated multi-table warehouse session."""

    name: str = Field(..., min_length=1, max_length=128)
    columns: list[str] = Field(..., min_length=1)
    rows: list[dict[str, Any]] = Field(default_factory=list)


class WarehouseQueryRequest(BaseModel):
    """Request body for isolated read-only multi-table DuckDB/SQLite SQL."""

    datasets: list[WarehouseDatasetPayload] = Field(..., min_length=1)
    sql: str = Field(..., min_length=1, max_length=20_000)
    max_rows: int = Field(default=200, ge=1, le=1000)
    timeout_s: float = Field(default=10.0, gt=0.0, le=60.0)


class WorkspaceToolRequest(BaseModel):
    """Request body for deterministic Data Analyst workspace tools."""

    tool: str = Field(..., min_length=1, max_length=64)
    columns: list[str] = Field(..., min_length=1)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)


class LLMSettingsUpdateRequest(BaseModel):
    """Request body for updating server-side LLM Gateway settings."""

    active_provider: str | None = None
    active_model: str | None = None
    provider_id: str | None = None
    endpoint: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    allow_external: bool | None = None
    fast_budget_s: float | None = Field(default=None, gt=0.0, le=300.0)
    deep_budget_s: float | None = Field(default=None, gt=0.0, le=600.0)
    timeout_s: float | None = Field(default=None, gt=0.0, le=600.0)
    max_output_tokens: int | None = Field(default=None, ge=0, le=32768)
    max_tokens_per_request: int | None = Field(default=None, ge=0, le=200000)
    max_cost_usd_per_request: float | None = Field(default=None, ge=0.0, le=100.0)


class LLMConnectionTestRequest(BaseModel):
    """Request body for probing connectivity to a configured or candidate provider."""

    provider_id: str | None = None
    model: str | None = None
    endpoint: str | None = None
    api_key: str | None = None


def _profile_uploaded_file(path_str: str, suffix: str, sheet: str | None) -> Any:
    if suffix == ".xlsx":
        return profile_excel(path_str, sheet_name=parse_sheet_arg(sheet))
    return profile_csv(path_str)


def _load_uploaded_table(path_str: str, sheet: str | None) -> Any:
    path = Path(path_str)
    if path.suffix.lower() == ".parquet":
        cols, rows = load_parquet_rows(path)
        return AnalyticsTable(columns=cols, rows=rows)
    return load_analytics_table(path_str, sheet_name=parse_sheet_arg(sheet))


def _load_viz_module() -> Any:
    try:
        from aae import viz
    except ModuleNotFoundError as exc:
        raise HTTPException(
            status_code=501,
            detail=(
                "Visualization requires the optional 'plotly' package. "
                "Install with: pip install -e '.[viz]'"
            ),
        ) from exc
    return viz


def _resolve_default_frontend_dist() -> Path | None:
    env_dir = os.environ.get("AAE_FRONTEND_DIST")
    if env_dir:
        candidate = Path(env_dir)
        return candidate if (candidate / "index.html").is_file() else None
    repo_dist = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    return repo_dist if (repo_dist / "index.html").is_file() else None


def _extra_table_alias(filename: str, tables: dict[str, AnalyticsTable]) -> str:
    """Reserve dataset for the primary table even when uploads share a stem."""
    stem = sanitize_table_name(filename)
    alias = stem
    suffix = 2
    while alias == "dataset" or alias in tables:
        alias = f"{stem}_{suffix}"
        suffix += 1
    return alias


def create_app(
    *,
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    allowed_dbs: Mapping[str, str | Path] | None = None,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    """Build a FastAPI application backed by AAE's deterministic modules."""
    if (
        isinstance(max_upload_bytes, bool)
        or not isinstance(max_upload_bytes, int)
        or max_upload_bytes <= 0
    ):
        raise ValueError("max_upload_bytes must be a positive integer.")

    resolved_dbs = (
        normalize_allowed_dbs(allowed_dbs)
        if allowed_dbs is not None
        else parse_allowed_dbs(os.environ.get("AAE_ALLOWED_DBS"))
    )
    settings_store = SettingsStore()
    resolved_llm_factory: Callable[[], LLMProvider] = (
        llm_provider_factory
        if llm_provider_factory is not None
        else lambda: create_provider_from_store(settings_store)
    )

    def runtime_limit(name: str, default: float, maximum: float) -> float:
        raw = os.environ.get(name, str(default))
        value = float(raw)
        if not math.isfinite(value) or not 1 <= value <= maximum:
            raise ValueError(f"{name} must be between 1 and {maximum:g} seconds.")
        return value

    agent_limits = AgentLimits(
        timeout_s=runtime_limit("AAE_AGENT_TIMEOUT_S", 300.0, 900.0),
        llm_timeout_s=runtime_limit("AAE_LLM_TIMEOUT_S", 120.0, 600.0),
    )

    application = FastAPI(
        title="Autonomous Analytics Engineer API",
        version=__version__,
    )

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @application.get("/api/v1/llm/status")
    def llm_status() -> dict[str, Any]:
        return local_llm_status(resolved_llm_factory)

    @application.get("/api/v1/llm/providers")
    def llm_providers() -> dict[str, Any]:
        cfg = settings_store.get_settings()
        return {
            "active_provider": cfg.active_provider,
            "active_model": cfg.active_model,
            "allow_external": cfg.allow_external,
            "providers": [
                spec.to_dict(
                    endpoint=cfg.endpoints.get(spec.id, spec.default_url),
                    model=cfg.models.get(spec.id, ""),
                    api_key_configured=settings_store.is_api_key_configured(spec.id),
                    allowed_endpoints=(
                        cfg.allowed_endpoints
                        if spec.capabilities.supports_custom_endpoint
                        else ([spec.default_url] if spec.default_url else [])
                    ),
                )
                for spec in list_provider_specs()
            ],
        }

    @application.get("/api/v1/llm/settings")
    def get_llm_settings() -> dict[str, Any]:
        cfg = settings_store.get_settings()
        data = cfg.to_public_dict()
        data["api_key_configured"] = {
            spec.id: settings_store.is_api_key_configured(spec.id)
            for spec in list_provider_specs()
        }
        return data

    @application.put("/api/v1/llm/settings")
    def update_llm_settings(body: LLMSettingsUpdateRequest) -> dict[str, Any]:
        patch = body.model_dump(exclude_none=True)
        try:
            updated = settings_store.update(patch)
        except NormalizedLLMError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        data = updated.to_public_dict()
        data["api_key_configured"] = {
            spec.id: settings_store.is_api_key_configured(spec.id)
            for spec in list_provider_specs()
        }
        return data

    @application.post("/api/v1/llm/test")
    def test_llm_connection(body: LLMConnectionTestRequest) -> dict[str, Any]:
        cfg = settings_store.get_settings()
        pid = (body.provider_id or cfg.active_provider).strip().lower()
        model = (
            body.model
            if body.model is not None
            else (
                cfg.active_model
                if pid == cfg.active_provider
                else cfg.models.get(pid, "")
            )
        )
        endpoint = body.endpoint or cfg.endpoints.get(pid, "")
        api_key = body.api_key or settings_store.get_api_key(pid)
        try:
            provider = create_provider(
                pid,
                model=model,
                base_url=endpoint,
                api_key=api_key,
                max_output_tokens=cfg.max_output_tokens,
                allowed_endpoints=cfg.allowed_endpoints,
            )
        except NormalizedLLMError as exc:
            return {
                "ok": False,
                "provider": pid,
                "model": model,
                "status": exc.code,
                "latency_ms": 0.0,
                "models": [],
                "error_code": exc.code,
                "message": str(exc),
            }
        tester = getattr(provider, "test_connection", None)
        if tester is None:
            return {
                "ok": False,
                "provider": pid,
                "model": model,
                "status": "disabled",
                "latency_ms": 0.0,
                "models": [],
                "error_code": "disabled",
                "message": "Provider is disabled.",
            }
        return tester(timeout_s=5.0).to_dict()

    @application.get("/api/v1/llm/models")
    def list_llm_models(provider_id: str | None = None) -> dict[str, Any]:
        cfg = settings_store.get_settings()
        pid = (provider_id or cfg.active_provider).strip().lower()
        try:
            provider = create_provider(
                pid,
                model=cfg.models.get(pid, ""),
                base_url=cfg.endpoints.get(pid, ""),
                api_key=settings_store.get_api_key(pid),
                allowed_endpoints=cfg.allowed_endpoints,
            )
            lister = getattr(provider, "list_models", None)
            if lister is None:
                return {"provider": pid, "models": [], "error": None}
            models = lister(timeout_s=5.0)
            return {
                "provider": pid,
                "models": [m.to_dict() for m in models],
                "error": None,
            }
        except NormalizedLLMError as exc:
            return {"provider": pid, "models": [], "error": str(exc)}
        except (OSError, ValueError) as exc:
            return {"provider": pid, "models": [], "error": str(exc)}

    @application.get("/api/v1/llm/usage")
    def get_llm_usage() -> dict[str, Any]:
        return settings_store.usage_summary()

    @application.get("/api/v1/sql/databases")
    def api_sql_databases() -> dict[str, list[dict[str, str]]]:
        return {
            "databases": [{"alias": alias} for alias in sorted(resolved_dbs)],
        }

    @application.post("/api/v1/sql")
    def api_sql_query(body: SQLQueryRequest) -> dict[str, Any]:
        db_path = resolved_dbs.get(body.db_alias.strip())
        if db_path is None:
            raise HTTPException(
                status_code=403,
                detail=f"Database alias '{body.db_alias}' is not allowed.",
            )
        try:
            engine = SQLiteReadOnlyEngine.from_file(db_path)
            try:
                result = engine.execute(body.query, max_rows=body.max_rows)
            finally:
                engine.close()
        except TimeoutError as exc:
            raise HTTPException(status_code=408, detail="SQL query timed out.") from exc
        except (FileNotFoundError, PermissionError) as exc:
            raise HTTPException(
                status_code=400, detail="Allowlisted database is unavailable."
            ) from exc
        except sqlite3.Error as exc:
            raise HTTPException(
                status_code=400,
                detail="SQLite query failed. Check the query and schema.",
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        payload = query_result_to_dict(result)
        # SQLite supports BLOBs and non-finite REAL values, neither of which
        # can be emitted directly as strict JSON.
        payload["rows"] = [
            [
                "0x" + cell.hex()
                if isinstance(cell, bytes)
                else None
                if isinstance(cell, float) and not math.isfinite(cell)
                else cell
                for cell in row
            ]
            for row in payload["rows"]
        ]
        return payload

    @application.post("/api/v1/profile")
    async def api_profile(
        file: UploadFile = File(...),  # noqa: B008
        sheet: str | None = Form(default=None),
        summarize: bool = Form(default=False),
        include_charts: bool = Form(default=False),
    ) -> dict[str, Any]:
        try:
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                profile = _profile_uploaded_file(
                    str(temp_path), temp_path.suffix, sheet
                )
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        payload = profile_to_dict(profile)
        cfg = settings_store.get_settings()
        result = attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_summary",
            llm_provider_factory=resolved_llm_factory,
            allow_external=cfg.allow_external,
            on_usage=settings_store.record_usage,
            max_tokens_per_request=cfg.max_tokens_per_request,
            max_cost_usd_per_request=cfg.max_cost_usd_per_request,
            custom_pricing=cfg.custom_pricing,
        )
        if include_charts:
            viz = _load_viz_module()
            result["charts"] = {
                "missingness": viz.build_missingness_chart(payload),
            }
        return result

    @application.post("/api/v1/validate")
    async def api_validate(
        file: UploadFile = File(...),  # noqa: B008
        schema_payload: str = Form(..., alias="schema_json"),
        sheet: str | None = Form(default=None),
    ) -> dict[str, Any]:
        try:
            raw_schema = json.loads(schema_payload)
            schema = schema_from_dict(raw_schema)
        except (json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                report = validate_table_schema(table, schema)
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return validation_report_to_dict(report)

    @application.post("/api/v1/ab")
    async def api_ab(
        file: UploadFile = File(...),  # noqa: B008
        group_col: str = Form(...),
        control: str = Form(...),
        treatment: str = Form(...),
        prop_metrics: str = Form(default=""),
        cont_metrics: str = Form(default=""),
        expected_ratio: str | None = Form(default=None),
        alpha: float = Form(default=0.05),
        correction: str = Form(default="holm"),
        sheet: str | None = Form(default=None),
        summarize: bool = Form(default=False),
        include_charts: bool = Form(default=False),
    ) -> dict[str, Any]:
        try:
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                report = evaluate_ab_experiment(
                    table,
                    group_column=group_col,
                    control_group=control,
                    treatment_group=treatment,
                    proportion_metrics=split_csv_arg(prop_metrics),
                    continuous_metrics=split_csv_arg(cont_metrics),
                    expected_ratio=parse_float_list(
                        expected_ratio, flag_name="expected_ratio"
                    ),
                    alpha=alpha,
                    correction_method=correction,  # type: ignore[arg-type]
                )
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        payload = ab_report_to_dict(report)
        cfg = settings_store.get_settings()
        result = attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_ab_summary",
            llm_provider_factory=resolved_llm_factory,
            allow_external=cfg.allow_external,
            on_usage=settings_store.record_usage,
            max_tokens_per_request=cfg.max_tokens_per_request,
            max_cost_usd_per_request=cfg.max_cost_usd_per_request,
            custom_pricing=cfg.custom_pricing,
        )
        if include_charts:
            viz = _load_viz_module()
            result["charts"] = {
                "srm": viz.build_ab_srm_chart(payload),
                "proportions": viz.build_ab_proportion_chart(payload),
            }
        return result

    @application.post("/api/v1/retention")
    async def api_retention(
        file: UploadFile = File(...),  # noqa: B008
        flag_cols: str | None = Form(default=None),
        user_col: str | None = Form(default=None),
        cohort_col: str | None = Form(default=None),
        activity_col: str | None = Form(default=None),
        windows: str | None = Form(default=None),
        sheet: str | None = Form(default=None),
        summarize: bool = Form(default=False),
        include_charts: bool = Form(default=False),
    ) -> dict[str, Any]:
        try:
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                if flag_cols:
                    report = compute_retention_from_flags(
                        table,
                        parse_flag_columns(flag_cols),
                        cohort_column=cohort_col,
                    )
                else:
                    if not (user_col and cohort_col and activity_col and windows):
                        raise ValueError(
                            "Provide either flag_cols or all of "
                            "user_col, cohort_col, activity_col, and windows."
                        )
                    report = compute_cohort_retention(
                        table,
                        user_column=user_col,
                        cohort_column=cohort_col,
                        event_column=activity_col,
                        windows=parse_int_list(windows, flag_name="windows"),
                    )
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        payload = retention_to_dict(report)
        cfg = settings_store.get_settings()
        result = attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_retention_summary",
            llm_provider_factory=resolved_llm_factory,
            allow_external=cfg.allow_external,
            on_usage=settings_store.record_usage,
            max_tokens_per_request=cfg.max_tokens_per_request,
            max_cost_usd_per_request=cfg.max_cost_usd_per_request,
            custom_pricing=cfg.custom_pricing,
        )
        if include_charts:
            viz = _load_viz_module()
            result["charts"] = {
                "retention": viz.build_retention_chart(payload),
            }
        return result

    @application.post("/api/v1/autonomous")
    async def api_autonomous(
        file: UploadFile = File(...),  # noqa: B008
        question: str | None = Form(default=None),
        sheet: str | None = Form(default=None),
        summarize: bool = Form(default=False),
    ) -> dict[str, Any]:
        try:
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                report = run_autonomous_eda(table, question=question)
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        payload = autonomous_report_to_dict(report)
        cfg = settings_store.get_settings()
        return attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_autonomous_summary",
            llm_provider_factory=resolved_llm_factory,
            allow_external=cfg.allow_external,
            on_usage=settings_store.record_usage,
            max_tokens_per_request=cfg.max_tokens_per_request,
            max_cost_usd_per_request=cfg.max_cost_usd_per_request,
            custom_pricing=cfg.custom_pricing,
        )

    def _parse_chat_history(raw_history: str | None) -> list[dict[str, Any]]:
        if not raw_history or not raw_history.strip():
            return []
        try:
            parsed = json.loads(raw_history)
        except json.JSONDecodeError as exc:
            raise ValueError(f"history_json must be valid JSON: {exc}") from exc
        if not isinstance(parsed, list):
            raise ValueError("history_json must be a JSON array of messages.")
        return parsed

    @application.post("/api/v1/chat")
    async def api_chat(
        file: UploadFile = File(...),  # noqa: B008
        message: str = Form(...),
        history_json: str | None = Form(default=None),
        sheet: str | None = Form(default=None),
        use_llm: bool = Form(default=True),
    ) -> dict[str, Any]:
        try:
            history = _parse_chat_history(history_json)
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                return run_chat_turn(
                    table,
                    message=message,
                    history=history,
                    use_llm=use_llm,
                    llm_provider_factory=resolved_llm_factory,
                )
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/v1/chat/stream")
    async def api_chat_stream(
        file: UploadFile = File(...),  # noqa: B008
        message: str = Form(...),
        history_json: str | None = Form(default=None),
        sheet: str | None = Form(default=None),
        use_llm: bool = Form(default=True),
    ) -> StreamingResponse:
        try:
            history = _parse_chat_history(history_json)
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                result = run_chat_turn(
                    table,
                    message=message,
                    history=history,
                    use_llm=use_llm,
                    llm_provider_factory=resolved_llm_factory,
                )
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return StreamingResponse(
            stream_chat_events(result),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    memory_path = os.environ.get("AAE_RESEARCH_MEMORY_PATH", "").strip()
    analysis_cache = AnalysisCache(Path(memory_path) if memory_path else None)

    def _knowledge_scope(conversation_id: str, scope: str) -> None:
        if not valid_knowledge_scope(conversation_id, scope):
            raise HTTPException(status_code=400, detail="Invalid knowledge scope.")

    @application.get("/api/v1/agent/knowledge/{conversation_id}/{scope}")
    def list_business_knowledge(conversation_id: str, scope: str) -> dict[str, Any]:
        _knowledge_scope(conversation_id, scope)
        try:
            return {
                "entries": analysis_cache.knowledge.list(conversation_id, scope),
                "durable": analysis_cache.knowledge.durable,
            }
        except sqlite3.Error as exc:
            raise HTTPException(
                status_code=503, detail="Knowledge unavailable."
            ) from exc

    @application.post("/api/v1/agent/knowledge/{conversation_id}/{scope}")
    def confirm_business_knowledge(
        conversation_id: str, scope: str, body: dict[str, Any],
    ) -> dict[str, Any]:
        _knowledge_scope(conversation_id, scope)
        if set(body) != {"kind", "definition", "confirmed"} or (
            body["confirmed"] is not True or not isinstance(body["kind"], str)
        ):
            raise HTTPException(
                status_code=400, detail="Explicit confirmation required."
            )
        try:
            return analysis_cache.knowledge.save(
                conversation_id, scope, body["kind"], body["definition"]
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except sqlite3.Error as exc:
            raise HTTPException(
                status_code=503, detail="Knowledge unavailable."
            ) from exc

    @application.delete("/api/v1/agent/knowledge/{conversation_id}/{scope}/{entry_id}")
    def delete_business_knowledge(
        conversation_id: str, scope: str, entry_id: str,
    ) -> dict[str, bool]:
        _knowledge_scope(conversation_id, scope)
        try:
            return {"deleted": analysis_cache.knowledge.delete(
                conversation_id, scope, entry_id
            )}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except sqlite3.Error as exc:
            raise HTTPException(
                status_code=503, detail="Knowledge unavailable."
            ) from exc

    @application.delete("/api/v1/agent/memory/{conversation_id}")
    def clear_research_memory(conversation_id: str) -> dict[str, bool]:
        if not re.fullmatch(r"[0-9a-f]{32}", conversation_id):
            raise HTTPException(status_code=400, detail="Invalid conversation_id.")
        if not analysis_cache.clear_conversation(conversation_id):
            raise HTTPException(status_code=503, detail="Research memory unavailable.")
        return {"ok": True}

    def _runtime_agent_context(
        research_mode: str,
    ) -> tuple[Any, Any, Any]:
        from dataclasses import replace

        from aae.agent.models import normalize_research_mode
        from aae.llm.security import BudgetLimitTracker

        cfg = settings_store.get_settings()
        mode_name = normalize_research_mode(research_mode)
        budget_s = cfg.fast_budget_s if mode_name == "fast" else cfg.deep_budget_s
        llm_timeout = cfg.timeout_s if cfg.timeout_s > 0 else budget_s
        base = agent_limits or AgentLimits()
        runtime_limits = replace(
            base,
            timeout_s=float(budget_s),
            llm_timeout_s=float(llm_timeout),
        )
        tracker = (
            BudgetLimitTracker(
                max_tokens_per_request=cfg.max_tokens_per_request,
                max_cost_usd_per_request=cfg.max_cost_usd_per_request,
                custom_pricing=cfg.custom_pricing,
            )
            if (
                cfg.max_tokens_per_request is not None
                or cfg.max_cost_usd_per_request is not None
            )
            else None
        )
        return cfg, runtime_limits, tracker

    def _parse_active_artifacts(raw: str | None) -> list[dict[str, Any]]:
        if not raw or not raw.strip():
            return []
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid active_artifacts_json: {exc}") from exc
        if not isinstance(parsed, list):
            raise ValueError("active_artifacts_json must be a JSON array.")
        return [item for item in parsed if isinstance(item, dict)][:20]

    @application.post("/api/v1/agent")
    async def agent_turn(
        file: UploadFile = File(...),  # noqa: B008
        message: str = Form(...),
        history_json: str | None = Form(default=None),
        active_artifacts_json: str | None = Form(default=None),
        sheet: str | None = Form(default=None),
        use_llm: bool = Form(default=True),
        research_mode: str = Form(default="fast"),
        conversation_id: str | None = Form(default=None),
        extra_files: list[UploadFile] = File(default=[]),  # noqa: B008
    ) -> dict[str, Any]:
        try:
            history = _parse_chat_history(history_json)
            active_artifacts = _parse_active_artifacts(active_artifacts_json)
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                if file.filename:
                    table = replace(table, source_name=Path(file.filename).name)
                memory = upload_scope(
                    analysis_cache, conversation_id, Path(temp_path), sheet
                )
            extra_tables: dict[str, AnalyticsTable] = {
                sanitize_table_name(file.filename or "dataset"): table
            }
            for idx, extra in enumerate(extra_files[:10]):
                async with save_upload_tempfile(
                    extra, max_upload_bytes=max_upload_bytes
                ) as extra_path:
                    extra_tbl = _load_uploaded_table(str(extra_path), None)
                    if extra.filename:
                        extra_tbl = replace(
                            extra_tbl, source_name=Path(extra.filename).name
                        )
                alias = _extra_table_alias(
                    extra.filename or f"table_{idx + 1}", extra_tables
                )
                extra_tables[alias] = extra_tbl
            if memory is not None and extra_files:
                memory = memory.bind_dataset(compute_dataset_fingerprint(
                    table, sheet=sheet, extra_tables=extra_tables
                ))
            cfg, runtime_limits, tracker = _runtime_agent_context(research_mode)
            return run_live_research_turn(
                table,
                message,
                history=history,
                use_llm=use_llm,
                research_mode=research_mode,
                llm_provider_factory=resolved_llm_factory,
                limits=runtime_limits,
                extra_tables=extra_tables,
                memory=memory,
                active_artifacts=active_artifacts,
                allow_external=cfg.allow_external,
                usage_sink=settings_store.record_usage,
                limit_tracker=tracker,
                max_output_tokens=cfg.max_output_tokens,
            )
        except WarehouseDependencyError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/v1/agent/stream")
    async def agent_stream(
        file: UploadFile = File(...),  # noqa: B008
        message: str = Form(...),
        history_json: str | None = Form(default=None),
        active_artifacts_json: str | None = Form(default=None),
        sheet: str | None = Form(default=None),
        use_llm: bool = Form(default=True),
        research_mode: str = Form(default="fast"),
        conversation_id: str | None = Form(default=None),
        extra_files: list[UploadFile] = File(default=[]),  # noqa: B008
    ) -> StreamingResponse:
        try:
            history = _parse_chat_history(history_json)
            active_artifacts = _parse_active_artifacts(active_artifacts_json)
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                if file.filename:
                    table = replace(table, source_name=Path(file.filename).name)
                memory = upload_scope(
                    analysis_cache, conversation_id, Path(temp_path), sheet
                )
            extra_tables: dict[str, AnalyticsTable] = {
                sanitize_table_name(file.filename or "dataset"): table
            }
            for idx, extra in enumerate(extra_files[:10]):
                async with save_upload_tempfile(
                    extra, max_upload_bytes=max_upload_bytes
                ) as extra_path:
                    extra_tbl = _load_uploaded_table(str(extra_path), None)
                    if extra.filename:
                        extra_tbl = replace(
                            extra_tbl, source_name=Path(extra.filename).name
                        )
                alias = _extra_table_alias(
                    extra.filename or f"table_{idx + 1}", extra_tables
                )
                extra_tables[alias] = extra_tbl
            if memory is not None and extra_files:
                memory = memory.bind_dataset(compute_dataset_fingerprint(
                    table, sheet=sheet, extra_tables=extra_tables
                ))
        except WarehouseDependencyError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg, runtime_limits, tracker = _runtime_agent_context(research_mode)
        return StreamingResponse(
            stream_live_research(
                table,
                message,
                history=history,
                use_llm=use_llm,
                research_mode=research_mode,
                llm_provider_factory=resolved_llm_factory,
                limits=runtime_limits,
                extra_tables=extra_tables,
                memory=memory,
                active_artifacts=active_artifacts,
                allow_external=cfg.allow_external,
                usage_sink=settings_store.record_usage,
                limit_tracker=tracker,
                max_output_tokens=cfg.max_output_tokens,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @application.get("/api/v1/warehouse/status")
    def warehouse_status() -> dict[str, Any]:
        return get_warehouse_status()

    @application.post("/api/v1/warehouse/query")
    def warehouse_query(payload: WarehouseQueryRequest) -> dict[str, Any]:
        tables = {
            ds.name: AnalyticsTable(
                columns=tuple(ds.columns),
                rows=tuple(ds.rows),
            )
            for ds in payload.datasets
        }
        session = WarehouseSession(tables)
        try:
            result = session.query(
                payload.sql,
                max_rows=payload.max_rows,
                timeout_s=payload.timeout_s,
            )
        except WarehouseTimeoutError as exc:
            raise HTTPException(status_code=504, detail=str(exc)) from exc
        except SQLValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except WarehouseDependencyError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return result.to_dict()

    @application.post("/api/v1/workspace/tools")
    def workspace_tool(payload: WorkspaceToolRequest) -> dict[str, Any]:
        from aae.analytics import workspace_tools as wt

        table = AnalyticsTable(
            columns=tuple(payload.columns),
            rows=tuple(payload.rows),
        )
        p = payload.params
        try:
            tool = payload.tool.strip().lower()
            if tool == "filter":
                res = wt.filter_rows(
                    table,
                    column=str(p["column"]),
                    op=str(p["op"]),
                    value=p["value"],
                    limit=int(p.get("limit", 50)),
                )
            elif tool == "group_agg":
                res = wt.group_aggregate(
                    table,
                    group_by=str(p["group_by"]),
                    metric=str(p["metric"]),
                    agg=str(p.get("agg", "mean")),
                    limit=int(p.get("limit", 25)),
                )
            elif tool == "distribution":
                res = wt.compute_distribution(
                    table,
                    column=str(p["column"]),
                    bins=int(p.get("bins", 8)),
                )
            elif tool == "correlation_matrix":
                res = wt.compute_correlation_matrix(
                    table,
                    numeric_columns=p.get("columns"),
                )
            elif tool == "segment_compare":
                res = wt.compare_segments(
                    table,
                    segment_column=str(p["segment_column"]),
                    metric_column=str(p["metric_column"]),
                )
            elif tool == "linear_regression":
                res = wt.simple_linear_regression(
                    table,
                    x_column=str(p["x_column"]),
                    y_column=str(p["y_column"]),
                )
            elif tool == "time_series":
                res = wt.analyze_time_series(
                    table,
                    time_column=str(p["time_column"]),
                    metric_column=str(p["metric_column"]),
                    limit=int(p.get("limit", 100)),
                )
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported workspace tool '{payload.tool}'.",
                )
        except HTTPException:
            raise
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"tool": tool, "result": res}

    dist_dir = (
        Path(frontend_dist_dir).resolve()
        if frontend_dist_dir is not None
        else _resolve_default_frontend_dist()
    )
    if dist_dir is not None and (dist_dir / "index.html").is_file():
        resolved_dist = dist_dir.resolve()
        index_file = resolved_dist / "index.html"
        assets_dir = resolved_dist / "assets"
        if assets_dir.is_dir():
            application.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="frontend-assets",
            )

        @application.get("/", include_in_schema=False)
        def serve_spa_root() -> FileResponse:
            return FileResponse(index_file)

        @application.get("/{full_path:path}", include_in_schema=False)
        def serve_spa_fallback(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path in {
                "health",
                "docs",
                "redoc",
                "openapi.json",
            }:
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (resolved_dist / full_path).resolve()
            if candidate.is_relative_to(resolved_dist) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(index_file)

    return application


app = create_app()
