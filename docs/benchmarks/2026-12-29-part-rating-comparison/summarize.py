"""Summarize the paired part-based rating experiment from archived JSONL."""
import argparse
import json
import random
import statistics
from pathlib import Path


def summarize(path, seeds=25):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line]
    pairs = {(r["seed"], r["method"]): r for r in rows}
    assert len(pairs) == len(rows)
    assert set(pairs) == {(s, m) for s in range(1, seeds+1)
                          for m in ("fitted", "ported")}
    assert all(r["base_commit"] == "c3f7db3364ab3bcdbeeb3f81dd95f774a8a7b322"
               and r["generations"] == 120 and r["population"] == 40
               and r["evaluations_used"] == 4600 for r in rows)
    result = {}
    for method in ("fitted", "ported"):
        arm = [pairs[(s, method)] for s in range(1, seeds+1)]
        playable = [r for r in arm if r["valid"] and r["completed"]]
        e = [r["ported_excitement"] for r in playable]
        result[method] = {
            "n": len(arm), "valid": sum(r["valid"] for r in arm),
            "completed": sum(r["completed"] for r in arm), "playable": len(playable),
            "all_five_requirements": sum(all(r["requirements"].values()) for r in playable),
            "requirements": {k: sum(r["requirements"][k] for r in playable) for k in arm[0]["requirements"]},
            "mean_basic_requirements": statistics.mean(sum(r["requirements"][k] for k in ("drop", "speed", "drop_count")) for r in playable) if playable else None,
            "mean_all_requirements": statistics.mean(sum(r["requirements"].values()) for r in playable) if playable else None,
            "mean_drop": statistics.mean(r["highest_drop"] for r in arm),
            "mean_mph": statistics.mean(r["max_speed_mph"] for r in arm),
            "mean_length": statistics.mean(r["ride_length_m"] for r in arm),
            "mean_e": statistics.mean(e) if e else None,
            "median_e": statistics.median(e) if e else None,
            "min_e": min(e) if e else None, "max_e": max(e) if e else None,
            "sd_e": statistics.stdev(e) if len(e) > 1 else None,
            "mean_i": statistics.mean(r["ported_intensity"] for r in playable) if playable else None,
            "mean_n": statistics.mean(r["ported_nausea"] for r in playable) if playable else None,
            "unique_layouts": len({tuple(r["segments"]) for r in playable}),
        }
    differences = []
    scores = []
    for seed in range(1, seeds+1):
        fitted, ported = pairs[(seed, "fitted")], pairs[(seed, "ported")]
        f, p = fitted["ported_excitement"], ported["ported_excitement"]
        d = round(p-f, 2) if f is not None and p is not None else None
        scores.append({"seed":seed, "fitted":f, "ported":p, "difference":d})
        if d is not None:
            differences.append(d)
    rng = random.Random(72)
    means = sorted(statistics.mean(rng.choices(differences, k=len(differences)))
                   for _ in range(10000)) if differences else []
    result["paired"] = {
        "n": len(differences),
        "ported_wins": sum(d > 0 for d in differences),
        "ties": sum(d == 0 for d in differences),
        "fitted_wins": sum(d < 0 for d in differences),
        "mean_difference": statistics.mean(differences) if differences else None,
        "median_difference": statistics.median(differences) if differences else None,
        "bootstrap_95_mean_difference": [means[249], means[9749]] if means else None,
        "scores": scores,
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", type=Path)
    parser.add_argument("--seeds", type=int, default=25)
    args = parser.parse_args()
    print(json.dumps(summarize(args.runs, args.seeds), indent=2))
