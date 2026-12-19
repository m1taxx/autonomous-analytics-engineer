"""Unit tests for the AAE command-line interface."""

import json
import urllib.error
from pathlib import Path
from unittest.mock import patch

import pytest

from aae.cli import main
from aae.data import profile_csv
from aae.reporting import render_json


def _write_csv(tmp_path: Path, name: str, content: str) -> Path:
    file_path = tmp_path / name
    file_path.write_text(content, encoding="utf-8")
    return file_path


def test_cli_profile_json_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = _write_csv(tmp_path, "data.csv", "id,value\n1,10\n2,20\n")

    exit_code = main(["profile", str(csv_path), "--format", "json"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert captured.out == render_json(profile_csv(csv_path))


def test_cli_profile_markdown_to_nested_out_file(tmp_path: Path) -> None:
    csv_path = _write_csv(tmp_path, "data.csv", "id,value\n1,10\n2,20\n")
    out_file = tmp_path / "nested" / "reports" / "report.md"

    exit_code = main(
        ["profile", str(csv_path), "--format", "md", "--out", str(out_file)]
    )

    assert exit_code == 0
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "# Data Profile: data.csv" in content
    assert "| `id` |" in content


def test_cli_missing_file_returns_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.csv"

    exit_code = main(["profile", str(missing), "--format", "json"])
    captured = capsys.readouterr()

    assert exit_code != 0
    assert "missing.csv" in captured.err


def test_cli_invalid_utf8_returns_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_file = tmp_path / "bad.csv"
    bad_file.write_bytes(b"col\n\xff\xfe\xfd\n")

    exit_code = main(["profile", str(bad_file), "--format", "md"])
    captured = capsys.readouterr()

    assert exit_code != 0
    assert "UTF-8" in captured.err or "decode" in captured.err.lower()


def test_cli_profile_json_summarize_fallback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = _write_csv(tmp_path, "data.csv", "id,value\n1,10\n2,20\n")

    with patch(
        "urllib.request.urlopen",
        side_effect=urllib.error.URLError("connection refused"),
    ):
        exit_code = main(
            ["profile", str(csv_path), "--format", "json", "--summarize"]
        )
    captured = capsys.readouterr()

    assert exit_code == 0
    payload = json.loads(captured.out)
    assert payload["info"]["rows"] == 2
    assert payload["summary"]["used_fallback"] is True
    assert "data.csv" in payload["summary"]["text"]
    assert payload["summary"]["usage"]["provider"] == "ollama"


def test_cli_profile_markdown_summarize_fallback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = _write_csv(tmp_path, "data.csv", "id,value\n1,10\n2,20\n")

    with patch(
        "urllib.request.urlopen",
        side_effect=urllib.error.URLError("connection refused"),
    ):
        exit_code = main(
            ["profile", str(csv_path), "--format", "md", "--summarize"]
        )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "## AI Summary" in captured.out
    assert "Deterministic fallback used" in captured.out
