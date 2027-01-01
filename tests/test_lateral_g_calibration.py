"""Regression checks for the fixed-design diagnostic (no game required)."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "docs/benchmarks/2027-01-01-lateral-g-calibration"
ARCHIVE = BENCH.parent / "2026-12-30-ported-default-validation"


def load(name):
    spec = importlib.util.spec_from_file_location(name, BENCH / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_archived_force_diagnostic_reproduces_all_unique_designed_rides():
    out = load("analyze_archive").analyze()
    assert out["count"] == out["underestimates"] == 50
    assert out["mean_absolute_error"] == pytest.approx(.2335152793575008)
    assert [b["missed"] for b in out["breakpoints"]] == [16, 5]
    assert sum(out["peak_element_counts"].values()) == 50


def test_fixed_design_comparison_isolates_scoring_from_force():
    out = load("compare_fixed").compare(ARCHIVE / "runs.jsonl", ARCHIVE, 26)
    assert out["count"] == 50
    row = next(r for r in out["rows"] if r["seed"] == 34 and r["method"] == "ported")
    assert row["baseline"]["intensity"] == 6.66
    assert row["penalty_only"]["intensity"] == 8.70
    assert row["measured_g_diagnostic"]["intensity"] == 13.50
    assert row["game"]["intensity"] == 14.38


@pytest.mark.parametrize("corruption", ["missing", "duplicate"])
def test_fixed_design_comparison_rejects_incomplete_or_duplicate_records(tmp_path, corruption):
    (tmp_path / "manifest.json").write_bytes((ARCHIVE / "manifest.json").read_bytes())
    rows = (ARCHIVE / "attempts.jsonl").read_text().splitlines()
    if corruption == "missing":
        rows = [line for line in rows if not (json.loads(line)["seed"] == 34 and json.loads(line)["method"] == "ported")]
    else:
        rows.append(rows[-1])
    (tmp_path / "attempts.jsonl").write_text("\n".join(rows) + "\n")
    with pytest.raises(ValueError, match="missing or unrated|duplicate attempt"):
        load("compare_fixed").compare(ARCHIVE / "runs.jsonl", tmp_path, 26)
