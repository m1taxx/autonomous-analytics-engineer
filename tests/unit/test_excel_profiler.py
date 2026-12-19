"""Unit tests for XLSX workbook profiling and CLI routing."""

import json
from pathlib import Path

import openpyxl
import pytest

from aae.cli import main
from aae.data import DatasetProfile, profile_excel


def _create_sample_workbook(path: Path) -> Path:
    wb = openpyxl.Workbook()
    overview = wb.active
    assert overview is not None
    overview.title = "Overview"
    overview.append(["metric", "value"])
    overview.append(["users", 100])
    overview.append(["orders", 42])

    sales = wb.create_sheet("Sales")
    sales.append(["order_id", "amount", "region"])
    sales.append([1, 50.0, "UA"])
    sales.append([2, 75.0, "UA"])
    sales.append([3, 100.0, "UA"])

    empty = wb.create_sheet("Empty")
    assert empty.title == "Empty"

    wb.save(path)
    wb.close()
    return path


def test_profile_excel_default_first_sheet(tmp_path: Path) -> None:
    wb_path = _create_sample_workbook(tmp_path / "workbook.xlsx")

    profile = profile_excel(wb_path)

    assert isinstance(profile, DatasetProfile)
    assert profile.info.source_name == "workbook.xlsx:Overview"
    assert profile.info.rows == 2
    assert profile.info.columns == 2


def test_profile_excel_named_sheet(tmp_path: Path) -> None:
    wb_path = _create_sample_workbook(tmp_path / "workbook.xlsx")

    profile = profile_excel(wb_path, sheet_name="Sales")

    assert profile.info.source_name == "workbook.xlsx:Sales"
    assert profile.info.rows == 3
    assert profile.info.columns == 3
    issues = {(i.code, i.column) for i in profile.issues}
    assert ("possible_id_column", "order_id") in issues
    assert ("constant_column", "region") in issues


def test_profile_excel_missing_file_raises(tmp_path: Path) -> None:
    missing = tmp_path / "nope.xlsx"
    with pytest.raises(FileNotFoundError, match="nope.xlsx"):
        profile_excel(missing)


def test_profile_excel_missing_sheet_lists_available(tmp_path: Path) -> None:
    wb_path = _create_sample_workbook(tmp_path / "workbook.xlsx")

    with pytest.raises(ValueError, match="Overview") as exc_info:
        profile_excel(wb_path, sheet_name="Unknown")

    assert "Unknown" in str(exc_info.value)
    assert "Sales" in str(exc_info.value)


def test_profile_excel_empty_sheet(tmp_path: Path) -> None:
    wb_path = _create_sample_workbook(tmp_path / "workbook.xlsx")

    profile = profile_excel(wb_path, sheet_name="Empty")

    assert profile.info.rows == 0
    assert profile.info.columns == 0
    assert any(
        i.code == "empty_dataset" and i.severity == "warning"
        for i in profile.issues
    )


def test_profile_excel_formula_cells_read_without_crash(tmp_path: Path) -> None:
    wb_path = tmp_path / "formulas.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Calc"
    ws.append(["a", "b", "total"])
    ws.append([10, 20, "=A2+B2"])
    ws.append([30, 40, "=A3+B3"])
    wb.save(wb_path)
    wb.close()

    # openpyxl does not calculate formula caches on save, so values are None
    profile = profile_excel(wb_path, sheet_name="Calc")
    cols = {c.name: c for c in profile.columns}
    assert profile.info.rows == 2
    assert cols["total"].missing_count == 2


def test_cli_profiles_xlsx_named_sheet_to_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wb_path = _create_sample_workbook(tmp_path / "workbook.xlsx")

    exit_code = main(
        ["profile", str(wb_path), "--sheet", "Sales", "--format", "json"]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["info"]["source_name"] == "workbook.xlsx:Sales"
    assert payload["info"]["rows"] == 3
