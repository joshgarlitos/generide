"""Compare a penalty candidate on fixed designs, not a new search result."""
import argparse
import importlib.util
import json
import statistics
from dataclasses import replace
from pathlib import Path

from rct2 import physics, ratings

HERE = Path(__file__).resolve().parent
REPLAY_PATH = HERE.parent / "2026-12-29-part-rating-comparison" / "replay_game.py"
METRICS = ("excitement", "intensity", "nausea")


def compare(archive, results, first_seed):
    spec = importlib.util.spec_from_file_location("replay_game", REPLAY_PATH)
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    manifest = json.loads((results / "manifest.json").read_text())
    if replay.digest(archive.read_bytes()) != manifest["archive_sha256"]:
        raise ValueError("archive hash mismatch")
    expected = {(s, m) for s in range(first_seed, first_seed + 25) for m in ("fitted", "ported")}
    designs = replay.archived_designs(archive, expected)
    for (s, m), d in designs.items():
        if replay.digest(replay.canonical(d).encode()) != manifest["design_hashes"][f"{s}:{m}"]:
            raise ValueError("design or baseline measurement changed")
    completed = replay.load_completed(results / "attempts.jsonl", manifest, designs)
    if any(completed.get((k, 1), {}).get("status") != "rated" for k in expected):
        raise ValueError("missing or unrated fixed design")

    def as_ratings(calculated):
        return {m: getattr(calculated, m) / 100 for m in METRICS}

    rows = []
    for k in sorted(expected):
        record, design = completed[k, 1], designs[k]
        segments = design["segments"]
        stats = physics.simulate(segments, lift_indices=set(design["lift_indices"]))
        if not stats.completed or abs(stats.max_lateral_g - record["predicted"]["max_lateral_g"]) > 1e-12:
            raise ValueError("force estimate or completion changed; this runner isolates ratings")
        inputs = ratings.inputs_from_stats(stats, segments)
        actual_g = record["measurements"]["max_lateral_gs"]
        rows.append(dict(seed=k[0], method=k[1], design_sha256=record["design_sha256"],
                         predicted_g=stats.max_lateral_g, game_g=actual_g,
                         baseline={m: record["predicted"][m] for m in METRICS},
                         penalty_only=as_ratings(ratings.calculate(inputs)),
                         measured_g_diagnostic=as_ratings(ratings.calculate(replace(inputs, max_lateral_g=round(actual_g*100)))),
                         game={m: record[m] for m in METRICS}))
    summary = {}
    for variant in ("baseline", "penalty_only", "measured_g_diagnostic"):
        summary[variant] = {}
        for m in METRICS:
            errors = [abs(r[variant][m]-r["game"][m]) for r in rows]
            summary[variant][m] = dict(mae=statistics.mean(errors), median_ae=statistics.median(errors), max_ae=max(errors))
        for m, threshold, above in (("excitement", 2, False), ("intensity", 9, True), ("nausea", 7, True)):
            bad = (lambda v: v > threshold) if above else (lambda v: v < threshold)
            summary[variant][m].update(missed_extreme=sum(bad(r["game"][m]) and not bad(r[variant][m]) for r in rows),
                                       false_extreme=sum(not bad(r["game"][m]) and bad(r[variant][m]) for r in rows))
    baseline, candidate = summary["baseline"], summary["penalty_only"]
    checks = {"intensity_mae_decreased": candidate["intensity"]["mae"] < baseline["intensity"]["mae"],
              "excitement_mae_no_more_than_point_one_worse": candidate["excitement"]["mae"] <= baseline["excitement"]["mae"] + .10,
              "nausea_mae_no_more_than_point_one_worse": candidate["nausea"]["mae"] <= baseline["nausea"]["mae"] + .10,
              "both_sides_of_both_game_thresholds": all(any(r["game_g"] > t for r in rows) and any(r["game_g"] <= t for r in rows) for t in (2.8, 3.1))}
    return dict(count=len(rows), first_seed=first_seed, manifest_sha256=replay.digest(replay.canonical(manifest).encode()),
                summary=summary, checks=checks, rows=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--first-seed", type=int, required=True)
    args = p.parse_args()
    print(json.dumps(compare(args.archive, args.results, args.first_seed), indent=2, allow_nan=False))
