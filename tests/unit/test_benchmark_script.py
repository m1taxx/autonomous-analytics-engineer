"""Unit tests for the standalone performance benchmark script."""

import importlib.util
from pathlib import Path

BENCHMARK_PATH = Path(__file__).resolve().parents[2] / "scripts" / "benchmark.py"


def _load_benchmark_module():
    spec = importlib.util.spec_from_file_location(
        "aae_benchmark_script", BENCHMARK_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_generate_synthetic_csv_is_deterministic(tmp_path: Path) -> None:
    bench = _load_benchmark_module()
    path_a = tmp_path / "a.csv"
    path_b = tmp_path / "b.csv"

    bytes_a = bench.generate_synthetic_csv(path_a, 100, seed=7)
    bytes_b = bench.generate_synthetic_csv(path_b, 100, seed=7)

    assert bytes_a == bytes_b
    assert path_a.read_text(encoding="utf-8") == path_b.read_text(encoding="utf-8")


def test_run_benchmark_and_render_markdown_small_dataset() -> None:
    bench = _load_benchmark_module()
    file_bytes, results = bench.run_benchmark_for_rows(200, seed=42)

    assert file_bytes > 0
    assert len(results) == 5
    for item in results:
        assert item.rows == 200
        assert item.seconds >= 0.0
        assert item.peak_mib >= 0.0

    report = bench.render_markdown_report([(200, file_bytes, results)], seed=42)
    assert "# Performance Benchmarks" in report
    assert "### 200 rows" in report
    assert "Profiling (`profile_csv`)" in report
    assert "Validation (`validate_table_schema`)" in report
    assert "A/B Test (`evaluate_ab_experiment`)" in report
    assert "Retention (`compute_retention_from_flags`)" in report
