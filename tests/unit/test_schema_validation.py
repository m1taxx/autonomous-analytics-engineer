"""Unit tests for deterministic zero-dependency table schema validation."""

from aae.analytics import table_from_mappings
from aae.validation import ColumnRule, TableSchema, validate_table_schema


def test_valid_table_passes_schema() -> None:
    table = table_from_mappings(
        [
            {
                "userid": 1,
                "version": "gate_30",
                "rounds": 12.5,
                "retained": True,
                "signup_date": "2026-01-01",
            },
            {
                "userid": 2,
                "version": "gate_40",
                "rounds": 0,
                "retained": False,
                "signup_date": "2026-01-02",
            },
        ],
        source_name="players",
    )
    schema = TableSchema(
        name="cookie_cats",
        strict_columns=True,
        columns=(
            ColumnRule("userid", dtype="int", nullable=False, unique=True),
            ColumnRule(
                "version",
                dtype="str",
                nullable=False,
                allowed_values=frozenset({"gate_30", "gate_40"}),
            ),
            ColumnRule("rounds", dtype="float", nullable=False, min_value=0.0),
            ColumnRule("retained", dtype="bool", nullable=False),
            ColumnRule("signup_date", dtype="date", nullable=False),
        ),
    )
    report = validate_table_schema(table, schema)
    assert report.is_valid is True
    assert report.violations == ()
    assert report.row_count == 2


def test_missing_and_unexpected_columns() -> None:
    table = table_from_mappings([{"a": 1, "extra": "x"}])
    schema = TableSchema(
        name="strict",
        strict_columns=True,
        columns=(
            ColumnRule("a", dtype="int"),
            ColumnRule("b", dtype="str", required=True),
        ),
    )
    report = validate_table_schema(table, schema)
    assert report.is_valid is False
    codes = {(v.code, v.column) for v in report.violations}
    assert codes == {("unexpected_column", "extra"), ("missing_column", "b")}


def test_null_type_bool_vs_int_range_allowed_and_duplicates() -> None:
    table = table_from_mappings(
        [
            {"id": 1, "group": "A", "score": 10},
            {"id": 1, "group": "Z", "score": -5},
            {"id": True, "group": "B", "score": 20},
            {"id": None, "group": "A", "score": 5},
        ]
    )
    schema = TableSchema(
        name="edge_cases",
        columns=(
            ColumnRule("id", dtype="int", nullable=False, unique=True),
            ColumnRule(
                "group",
                dtype="str",
                nullable=False,
                allowed_values=frozenset({"A", "B"}),
            ),
            ColumnRule("score", dtype="float", min_value=0.0, max_value=15.0),
        ),
    )
    report = validate_table_schema(table, schema)
    assert report.is_valid is False

    by_key = {(v.code, v.column): v for v in report.violations}
    assert by_key[("null_values", "id")].count == 1
    assert by_key[("invalid_type", "id")].examples == (True,)
    assert by_key[("duplicate_values", "id")].count == 1
    assert by_key[("disallowed_value", "group")].examples == ("Z",)
    assert by_key[("out_of_range", "score")].count == 2
    assert set(by_key[("out_of_range", "score")].examples) == {-5, 20}
