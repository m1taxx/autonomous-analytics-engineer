"""FastAPI REST layer exposing AAE's deterministic analytics core."""

import json
import math
import os
import sqlite3
from collections.abc import Callable, Mapping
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
    build_server_llm_provider_factory,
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
from aae.llm import LLMProvider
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
    resolved_llm_factory = (
        llm_provider_factory
        if llm_provider_factory is not None
        else build_server_llm_provider_factory()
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
                detail="SQLite query failed. Check the query and schema."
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
        result = attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_summary",
            llm_provider_factory=resolved_llm_factory,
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
        result = attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_ab_summary",
            llm_provider_factory=resolved_llm_factory,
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
        result = attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_retention_summary",
            llm_provider_factory=resolved_llm_factory,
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
        return attach_optional_summary(
            payload,
            summarize=summarize,
            gateway_method="generate_autonomous_summary",
            llm_provider_factory=resolved_llm_factory,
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

    analysis_cache = AnalysisCache()

    @application.post("/api/v1/agent")
    async def agent_turn(
        file: UploadFile = File(...),  # noqa: B008
        message: str = Form(...),
        history_json: str | None = Form(default=None),
        sheet: str | None = Form(default=None),
        use_llm: bool = Form(default=True),
        research_mode: str = Form(default="fast"),
        conversation_id: str | None = Form(default=None),
        extra_files: list[UploadFile] = File(default=[]),  # noqa: B008
    ) -> dict[str, Any]:
        try:
            history = _parse_chat_history(history_json)
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                memory = upload_scope(
                    analysis_cache, conversation_id, Path(temp_path), sheet
                ) if not extra_files else None
            extra_tables: dict[str, AnalyticsTable] = {
                sanitize_table_name(file.filename or "dataset"): table
            }
            for idx, extra in enumerate(extra_files[:10]):
                async with save_upload_tempfile(
                    extra, max_upload_bytes=max_upload_bytes
                ) as extra_path:
                    extra_tbl = _load_uploaded_table(str(extra_path), None)
                alias = sanitize_table_name(extra.filename or f"table_{idx + 1}")
                if alias in extra_tables:
                    alias = f"{alias}_{idx + 1}"
                extra_tables[alias] = extra_tbl
            return run_live_research_turn(
                table,
                message,
                history=history,
                use_llm=use_llm,
                research_mode=research_mode,
                llm_provider_factory=resolved_llm_factory,
                limits=agent_limits,
                extra_tables=extra_tables,
                memory=memory,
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
        sheet: str | None = Form(default=None),
        use_llm: bool = Form(default=True),
        research_mode: str = Form(default="fast"),
        conversation_id: str | None = Form(default=None),
        extra_files: list[UploadFile] = File(default=[]),  # noqa: B008
    ) -> StreamingResponse:
        try:
            history = _parse_chat_history(history_json)
            async with save_upload_tempfile(
                file, max_upload_bytes=max_upload_bytes
            ) as temp_path:
                table = _load_uploaded_table(str(temp_path), sheet)
                memory = upload_scope(
                    analysis_cache, conversation_id, Path(temp_path), sheet
                ) if not extra_files else None
            extra_tables: dict[str, AnalyticsTable] = {
                sanitize_table_name(file.filename or "dataset"): table
            }
            for idx, extra in enumerate(extra_files[:10]):
                async with save_upload_tempfile(
                    extra, max_upload_bytes=max_upload_bytes
                ) as extra_path:
                    extra_tbl = _load_uploaded_table(str(extra_path), None)
                alias = sanitize_table_name(extra.filename or f"table_{idx + 1}")
                if alias in extra_tables:
                    alias = f"{alias}_{idx + 1}"
                extra_tables[alias] = extra_tbl
        except WarehouseDependencyError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return StreamingResponse(
            stream_live_research(
                table,
                message,
                history=history,
                use_llm=use_llm,
                research_mode=research_mode,
                llm_provider_factory=resolved_llm_factory,
                limits=agent_limits,
                extra_tables=extra_tables,
                memory=memory,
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
