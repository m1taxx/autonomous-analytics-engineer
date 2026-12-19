"""Unit tests for JSON schema loader, validation renderers, and aae validate CLI."""

import json
import sqlite3
from pathlib import Path

import pytest

from aae.cli import main
from aae.reporting import render_validation_json, render_validation_markdown
from aae.validation import (
    SchemaValidationReport,
    ValidationViolation,
    load_table_schema,
    schema_from_dict,
)


def _write_schema(path: Path, *, strict: bool = True) -> Path:
    schema = {
        "name": "players_contract",
        "strict_columns": strict,
        "columns": [
            {"name": "userid", "dtype": "int", "nullable": False, "unique": True},
            {
                "name": "version",
                "dtype": "str",
                "nullable": False,
                "allowed_values": ["gate_30", "gate_40"],
            },
            {"name": "rounds", "dtype": "float", "nullable": True, "min_value": 0},
        ],
    }
    path.write_text(json.dumps(schema), encoding="utf-8")
    return path


def test_load_table_schema_and_validation_errors(tmp_path: Path) -> None:
    schema_path = _write_schema(tmp_path / "schema.json")
    schema = load_table_schema(schema_path)
    assert schema.name == "players_contract"
    assert schema.strict_columns is True
    assert schema.columns[1].allowed_values == frozenset({"gate_30", "gate_40"})

    with pytest.raises(ValueError, match="dtype"):
        schema_from_dict({"name": "bad", "columns": [{"name": "x", "dtype": "uuid"}]})

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid JSON"):
        load_table_schema(bad_json)


def test_render_validation_report_json_and_md() -> None:
    report = SchemaValidationReport(
        schema_name="demo",
        source_name="players.csv",
        row_count=3,
        is_valid=False,
        violations=(
            ValidationViolation(
                code="out_of_range",
                column="rounds",
                count=1,
                message="Value outside [0.0, None].",
                examples=(-5,),
            ),
        ),
    )
    payload = json.loads(render_validation_json(report))
    assert payload["is_valid"] is False
    assert payload["violation_count"] == 1
    assert payload["violations"][0]["examples"] == [-5]

    md = render_validation_markdown(report)
    assert "`invalid`" in md
    assert "`out_of_range`" in md
    assert "-5" in md


def test_cli_validate_csv_valid_and_invalid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    schema_path = _write_schema(tmp_path / "schema.json")

    valid_csv = tmp_path / "valid.csv"
    valid_csv.write_text(
        "userid,version,rounds\n"
        "1,gate_30,10\n"
        "2,gate_40,25.5\n",
        encoding="utf-8",
    )
    code_ok = main(
        [
            "validate",
            str(valid_csv),
            "--schema",
            str(schema_path),
            "--format",
            "json",
        ]
    )
    assert code_ok == 0
    ok_payload = json.loads(capsys.readouterr().out)
    assert ok_payload["is_valid"] is True

    invalid_csv = tmp_path / "invalid.csv"
    invalid_csv.write_text(
        "userid,version,rounds\n"
        "1,gate_30,10\n"
        "1,bad_group,-5\n",
        encoding="utf-8",
    )
    code_bad = main(
        [
            "validate",
            str(invalid_csv),
            "--schema",
            str(schema_path),
            "--format",
            "md",
        ]
    )
    assert code_bad == 1
    md_out = capsys.readouterr().out
    assert "`invalid`" in md_out
    assert "`duplicate_values`" in md_out
    assert "`disallowed_value`" in md_out
    assert "`out_of_range`" in md_out


def test_cli_validate_sqlite_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    schema_path = _write_schema(tmp_path / "schema.json")
    db_path = tmp_path / "demo.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE players (userid INTEGER, version TEXT, rounds REAL)")
        conn.executemany(
            "INSERT INTO players VALUES (?, ?, ?)",
            [(1, "gate_30", 5.0), (2, "gate_40", None)],
        )
        conn.commit()
    finally:
        conn.close()

    code = main(
        [
            "validate",
            "--db",
            str(db_path),
            "--sql",
            "SELECT userid, version, rounds FROM players",
            "--schema",
            str(schema_path),
            "--format",
            "json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["source_name"] == "sql:sqlite"
    assert payload["is_valid"] is True


@pytest.mark.parametrize("field", ["required", "nullable", "unique"])
def test_schema_loader_rejects_string_boolean_values(field: str) -> None:
    with pytest.raises(ValueError, match="boolean"):
        schema_from_dict({
            "name": "bad",
            "columns": [{"name": "x", field: "false"}],
        })


def test_schema_loader_rejects_invalid_range() -> None:
    with pytest.raises(ValueError, match="min_value"):
        schema_from_dict({
            "name": "bad",
            "columns": [{"name": "x", "min_value": 10, "max_value": 1}],
        })


def test_schema_loader_rejects_non_finite_range() -> None:
    with pytest.raises(ValueError, match="finite"):
        schema_from_dict({
            "name": "bad",
            "columns": [{"name": "x", "min_value": float("inf")}],
        })


def test_schema_loader_rejects_unhashable_allowed_values() -> None:
    with pytest.raises(ValueError, match="hashable"):
        schema_from_dict({
            "name": "bad",
            "columns": [{"name": "x", "allowed_values": [["nested"]]}],
        })


def test_schema_loader_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError, match="unknown field"):
        schema_from_dict({
            "name": "bad",
            "columns": [{"name": "x", "typo": True}],
        })
    with pytest.raises(ValueError, match="unknown field"):
        schema_from_dict({
            "name": "bad",
            "columns": [{"name": "x"}],
            "strict_column": True,
        })
