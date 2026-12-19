"""Deterministic retention and cohort calculations over AnalyticsTable."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from aae.analytics.inputs import require_columns
from aae.analytics.models import (
    AnalyticsTable,
    CohortRetention,
    RetentionReport,
    RetentionWindow,
)


def _is_retained(value: Any) -> bool:
    """Interpret binary retention flag values deterministically."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(int(value) != 0)
    if isinstance(value, str):
        normalized = value.strip().lower()
        return normalized in {"1", "true", "yes", "y", "retained"}
    return bool(value)


def _parse_date(value: Any) -> date | None:
    """Parse ISO date/datetime strings or date objects into a date."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if "T" in text:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        return date.fromisoformat(text)
    raise ValueError(f"Unsupported date value for cohort calculation: {value!r}")


def _build_window(label: str, cohort_size: int, retained_count: int) -> RetentionWindow:
    rate = None if cohort_size == 0 else retained_count / cohort_size
    return RetentionWindow(
        label=label,
        cohort_size=cohort_size,
        retained_count=retained_count,
        rate=rate,
    )


def compute_retention_from_flags(
    table: AnalyticsTable,
    retention_columns: Sequence[str] | Mapping[str, str],
    *,
    cohort_column: str | None = None,
    expected_cohorts: Sequence[str] | None = None,
) -> RetentionReport:
    """Compute overall and optional per-cohort retention from binary flag columns."""
    if isinstance(retention_columns, Mapping):
        col_pairs = tuple((label, col) for label, col in retention_columns.items())
    else:
        col_pairs = tuple((col, col) for col in retention_columns)

    required = [col for _, col in col_pairs]
    if cohort_column is not None:
        required.append(cohort_column)
    idx_map = require_columns(table, required)

    total_users = len(table.rows)
    overall_counts = [0] * len(col_pairs)
    cohort_sizes: dict[str, int] = defaultdict(int)
    cohort_retained: dict[str, list[int]] = defaultdict(lambda: [0] * len(col_pairs))

    cohort_idx = idx_map[cohort_column] if cohort_column is not None else None

    for row in table.rows:
        cohort_key = None
        if cohort_idx is not None:
            raw_cohort = row[cohort_idx]
            cohort_key = "<missing>" if raw_cohort is None else str(raw_cohort)
            cohort_sizes[cohort_key] += 1

        for i, (_, col_name) in enumerate(col_pairs):
            if _is_retained(row[idx_map[col_name]]):
                overall_counts[i] += 1
                if cohort_key is not None:
                    cohort_retained[cohort_key][i] += 1

    overall_windows = tuple(
        _build_window(label, total_users, overall_counts[i])
        for i, (label, _) in enumerate(col_pairs)
    )

    cohorts: list[CohortRetention] = []
    if cohort_column is not None:
        keys = list(
            dict.fromkeys([*(expected_cohorts or ()), *sorted(cohort_sizes.keys())])
        )
        for key in keys:
            size = cohort_sizes.get(key, 0)
            counts = cohort_retained.get(key, [0] * len(col_pairs))
            windows = tuple(
                _build_window(label, size, counts[i])
                for i, (label, _) in enumerate(col_pairs)
            )
            cohorts.append(
                CohortRetention(
                    cohort_key=key,
                    cohort_size=size,
                    windows=windows,
                    is_empty=(size == 0),
                )
            )

    return RetentionReport(
        source_name=table.source_name,
        total_users=total_users,
        overall_windows=overall_windows,
        cohorts=tuple(cohorts),
    )


def compute_cohort_retention(
    table: AnalyticsTable,
    *,
    user_column: str,
    cohort_column: str,
    event_column: str | None = None,
    offset_column: str | None = None,
    windows: Sequence[int] = (1, 7),
    window_prefix: str = "D",
    expected_cohorts: Sequence[str] | None = None,
) -> RetentionReport:
    """Compute distinct-user cohort retention for explicit integer day/period windows.

    Provide either ``offset_column`` (pre-computed integer offsets since cohort start)
    or ``event_column`` (date values compared against date-parsed ``cohort_column``).
    """
    if (event_column is None) == (offset_column is None):
        raise ValueError("Specify exactly one of 'event_column' or 'offset_column'.")

    required = [user_column, cohort_column]
    if event_column is not None:
        required.append(event_column)
    if offset_column is not None:
        required.append(offset_column)
    idx_map = require_columns(table, required)

    cohort_users: dict[str, set[str]] = defaultdict(set)
    cohort_retained_users: dict[str, dict[int, set[str]]] = defaultdict(
        lambda: {w: set() for w in windows}
    )
    window_set = set(windows)

    for row in table.rows:
        raw_user = row[idx_map[user_column]]
        raw_cohort = row[idx_map[cohort_column]]
        if raw_user is None or raw_cohort is None:
            continue

        user_id = str(raw_user)
        cohort_key = str(raw_cohort)
        cohort_users[cohort_key].add(user_id)

        if offset_column is not None:
            raw_offset = row[idx_map[offset_column]]
            if raw_offset is None:
                continue
            offset = int(raw_offset)
        else:
            cohort_dt = _parse_date(raw_cohort)
            event_dt = _parse_date(row[idx_map[event_column]])  # type: ignore[index]
            if cohort_dt is None or event_dt is None:
                continue
            offset = (event_dt - cohort_dt).days

        if offset in window_set:
            cohort_retained_users[cohort_key][offset].add(user_id)

    all_keys = list(
        dict.fromkeys([*(expected_cohorts or ()), *sorted(cohort_users.keys())])
    )

    cohorts: list[CohortRetention] = []
    total_users = 0
    overall_retained = {w: 0 for w in windows}

    for key in all_keys:
        users = cohort_users.get(key, set())
        size = len(users)
        total_users += size
        retained_map = cohort_retained_users.get(key, {w: set() for w in windows})
        cohort_windows = []
        for w in windows:
            retained_count = len(retained_map.get(w, set()))
            overall_retained[w] += retained_count
            cohort_windows.append(
                _build_window(f"{window_prefix}{w}", size, retained_count)
            )
        cohorts.append(
            CohortRetention(
                cohort_key=key,
                cohort_size=size,
                windows=tuple(cohort_windows),
                is_empty=(size == 0),
            )
        )

    overall_windows = tuple(
        _build_window(f"{window_prefix}{w}", total_users, overall_retained[w])
        for w in windows
    )

    return RetentionReport(
        source_name=table.source_name,
        total_users=total_users,
        overall_windows=overall_windows,
        cohorts=tuple(cohorts),
    )
