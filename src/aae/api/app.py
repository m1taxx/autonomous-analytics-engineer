"""FastAPI REST layer exposing AAE's deterministic analytics core."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from aae import __version__
from aae.analytics import (
    compute_cohort_retention,
    compute_retention_from_flags,
    evaluate_ab_experiment,
    load_analytics_table,
)
from aae.api.helpers import (
    DEFAULT_MAX_UPLOAD_BYTES,
    attach_optional_summary,
    save_upload_tempfile,
)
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
    profile_to_dict,
    retention_to_dict,
    validation_report_to_dict,
)
from aae.validation import schema_from_dict, validate_table_schema


def _profile_uploaded_file(path_str: str, suffix: str, sheet: str | None) -> Any:
    if suffix == ".xlsx":
        return profile_excel(path_str, sheet_name=parse_sheet_arg(sheet))
    return profile_csv(path_str)


def _load_uploaded_table(path_str: str, sheet: str | None) -> Any:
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
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    """Build a FastAPI application backed by AAE's deterministic modules."""
    if (
        isinstance(max_upload_bytes, bool)
        or not isinstance(max_upload_bytes, int)
        or max_upload_bytes <= 0
    ):
        raise ValueError("max_upload_bytes must be a positive integer.")

    application = FastAPI(
        title="Autonomous Analytics Engineer API",
        version=__version__,
    )

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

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
            llm_provider_factory=llm_provider_factory,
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
            llm_provider_factory=llm_provider_factory,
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
            llm_provider_factory=llm_provider_factory,
        )
        if include_charts:
            viz = _load_viz_module()
            result["charts"] = {
                "retention": viz.build_retention_chart(payload),
            }
        return result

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
