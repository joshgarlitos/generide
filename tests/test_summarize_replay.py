"""Decision rule and missing-data tests for the frozen replay."""
from pathlib import Path
import runpy

import pytest


@pytest.fixture
def summary(monkeypatch):
    directory = Path(__file__).resolve().parents[1] / "docs/benchmarks/2026-12-29-part-rating-comparison"
    monkeypatch.syspath_prepend(str(directory))
    return runpy.run_path(str(directory/"summarize_replay.py"))["summarize"]


def records():
    return {((seed,method),1):dict(seed=seed,method=method,status="rated",
            excitement=5.0,intensity=10.0 if method=="fitted" else 5.0,
            nausea=3.0,measurements={"max_lateral_gs":2.0},
            predicted={"excitement":5.0,"intensity":5.0,"nausea":3.0,"max_lateral_g":1.5})
            for seed in range(1,26) for method in ("fitted","ported")}


def test_ported_can_be_proposed_only_with_required_evidence(summary):
    out=summary(records())
    assert out["decision"]=="propose_ported"
    assert out["complete_pairs"]==25
    assert out["groups"]["fitted"]["intensity_gt9"]==25
    assert out["groups"]["ported"]["lateral_g_residuals"]["mean"]==0.5


def test_incomplete_attempts_stop_comparison(summary):
    r=records()
    del r[((3,"fitted"),1)]
    with pytest.raises(ValueError,match="all 50"):
        summary(r)


def test_missing_rating_is_not_a_zero(summary):
    r=records()
    r[((3,"fitted"),1)].update(status="placement_failed",excitement=None,intensity=None,nausea=None)
    out=summary(r)
    assert out["complete_pairs"]==24 and out["groups"]["fitted"]["submitted"]==25
    assert out["groups"]["fitted"]["rated"]==24
    assert out["groups"]["fitted"]["metrics"]["excitement"]["mean"]==5.0
    assert out["decision"]=="retain_or_defer"


@pytest.mark.parametrize("change",[{"nausea":8},{"excitement":4.5}])
def test_mixed_tail_or_median_loss_defers(summary,change):
    r=records()
    for k,v in r.items():
        if k[0][1]=="ported":
            v.update(change)
    assert summary(r)["decision"]=="retain_or_defer"


def test_holdout_summary_uses_all_fresh_seed_pairs(summary):
    shifted = {((k[0][0]+25,k[0][1]),k[1]):dict(v,seed=v["seed"]+25)
               for k,v in records().items()}
    expected = {k[0] for k in shifted}
    out = summary(shifted,expected)
    assert out["complete_pairs"] == 25
    assert out["decision"] == "propose_ported"
    shifted[((26,"ported"),1)]["nausea"] = 8
    assert summary(shifted,expected)["decision"] == "retain_or_defer"
