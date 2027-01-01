"""Replay validation is game-independent; smoke verification needs OpenRCT2."""
import json
from pathlib import Path
import runpy

import pytest

replay = runpy.run_path(str(Path(__file__).resolve().parents[1] /
    "docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py"))


def test_archive_and_common_origin():
    designs = replay["archived_designs"]()
    assert set(designs) == replay["EXPECTED"] | {(0,"control")}
    assert replay["common_origin"](designs) == [100,90]
    assert not replay["footprint_fits"](designs[(16,"fitted")]["segments"],(100,100))


def example():
    designs={(1,"fitted"):{"segments":[2,1]}}
    spec=dict(origin=[100,90],design_hashes={"1:fitted":"sha"})
    row=dict(seed=1,method="fitted",repeat=1,origin=[100,90],
        manifest_sha256=replay["digest"](replay["canonical"](spec).encode()),
        design_sha256="sha",status="rated",station_access_verified=True,
        excitement=4.3,intensity=5.0,nausea=2.0,measurements={"max_lateral_gs":2.0},
        **replay["PROFILE"])
    return row,spec,designs


@pytest.mark.parametrize("change",[
    {"origin":[100,100]},{"manifest_sha256":"old"},{"design_sha256":"old"},
    {"operating_mode":0},{"station_access_verified":False},{"excitement":float("nan")},
    {"excitement":None},{"seed":2},{"status":"placement_failed"}])
def test_record_rejects_mismatch(change):
    row,spec,designs=example()
    with pytest.raises(ValueError):
        replay["validate_record"]({**row,**change},spec,designs)


def test_numerical_rating_is_not_required_for_a_refusal():
    row,spec,designs=example()
    row.update(status="placement_failed",excitement=None,intensity=None,nausea=None)
    replay["validate_record"](row,spec,designs)


def test_duplicate_completed_attempt_is_not_silently_overwritten(tmp_path):
    row,spec,designs=example()
    path=tmp_path/"runs.jsonl"
    path.write_text(json.dumps(row)+"\n")
    assert replay["load_completed"](path,spec,designs)=={((1,"fitted"),1):row}
    path.write_text(json.dumps(row)+"\n"+json.dumps(row)+"\n")
    with pytest.raises(ValueError,match="duplicate"):
        replay["load_completed"](path,spec,designs)


def test_full_replay_requires_stable_smoke_results():
    smoke={j:dict(status="rated",excitement=4,intensity=5,nausea=2)
           for j in replay["jobs"]("smoke")}
    assert replay["smoke_passed"](smoke)
    smoke[((9,"fitted"),2)]["excitement"]=3
    assert not replay["smoke_passed"](smoke)
    del smoke[((22,"ported"),1)]
    assert not replay["smoke_passed"](smoke)


def test_holdout_smoke_uses_fresh_seed_pairs():
    expected={(seed,method) for seed in range(26,51) for method in ("fitted","ported")}
    smoke_seeds=(26,27)
    jobs=replay["jobs"]("smoke",expected,smoke_seeds)
    assert ((26,"fitted"),2) in jobs and ((27,"ported"),1) in jobs
    assert ((9,"fitted"),1) not in jobs
    completed={j:dict(status="rated",excitement=4,intensity=5,nausea=2) for j in jobs}
    assert replay["smoke_passed"](completed,smoke_seeds)
    completed[((26,"ported"),2)]["excitement"]=3
    assert not replay["smoke_passed"](completed,smoke_seeds)
    assert set(replay["jobs"]("full",expected,smoke_seeds)) == {(k,1) for k in expected}
