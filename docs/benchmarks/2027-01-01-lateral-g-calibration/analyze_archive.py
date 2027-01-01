"""Characterize the frozen #93 cohort; this is not the new validation set."""
import importlib.util
import json
import statistics
from collections import Counter
from pathlib import Path

from rct2 import physics

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "2026-12-30-ported-default-validation"
REPLAY_PATH = HERE.parent / "2026-12-29-part-rating-comparison" / "replay_game.py"


def analyze(archive=ARCHIVE):
    spec = importlib.util.spec_from_file_location("replay_game", REPLAY_PATH)
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
    manifest = json.loads((archive / "manifest.json").read_text())
    raw = archive / "runs.jsonl"
    if replay.digest(raw.read_bytes()) != manifest["archive_sha256"]:
        raise ValueError("archive hash mismatch")
    expected = {(seed, method) for seed in range(26, 51) for method in ("fitted", "ported")}
    designs = replay.archived_designs(raw, expected)
    for (seed, method), design in designs.items():
        if replay.digest(replay.canonical(design).encode()) != manifest["design_hashes"][f"{seed}:{method}"]:
            raise ValueError("design or baseline measurement changed")
    completed = replay.load_completed(archive / "attempts.jsonl", manifest, designs)
    if any(completed.get((key, 1), {}).get("status") != "rated" for key in expected):
        raise ValueError("missing or unrated diagnostic design")
    runs = {replay.key(row): row for row in replay.read_rows(raw)}
    rows = []
    for key in sorted(expected):
        row = completed[key, 1]
        d = designs[key]
        trace = physics.trace(d["segments"], lift_indices=set(d["lift_indices"]))
        if not trace.completed:
            raise ValueError("baseline did not complete")
        peak = max((p for p in trace.points if p.g_lateral is not None), key=lambda p: p.g_lateral)
        predicted = row["predicted"]["max_lateral_g"]
        if abs(peak.g_lateral - predicted) > 1e-12:
            raise ValueError("peak does not reproduce archived estimate")
        actual = row["measurements"]["max_lateral_gs"]
        rows.append(dict(seed=key[0], method=key[1], design_sha256=row["design_sha256"],
                         predicted_g=predicted, actual_g=actual, delta_g=predicted-actual,
                         peak_segment_index=peak.index, peak_segment_id=hex(peak.segment),
                         lateral_factor=physics.LATERAL_FACTOR[peak.segment],
                         speed_in_ms=peak.speed_in, speed_out_ms=peak.speed_out,
                         simulated_max_speed_mph=runs[key]["max_speed_mph"],
                         game_max_speed_mph=row["measurements"]["max_speed"]))
    errors = [r["delta_g"] for r in rows]
    ratios = [r["actual_g"] / r["predicted_g"] for r in rows]
    speed_ratios = [r["game_max_speed_mph"] / r["simulated_max_speed_mph"] for r in rows]
    return dict(count=len(rows), manifest_sha256=replay.digest(replay.canonical(manifest).encode()),
                mean_signed_error=statistics.mean(errors), mean_absolute_error=statistics.mean(map(abs, errors)),
                error_range=[min(errors), max(errors)], underestimates=sum(x < 0 for x in errors),
                game_over_sim_force_ratio=[min(ratios), statistics.median(ratios), max(ratios)],
                game_over_sim_max_speed_ratio=[min(speed_ratios), statistics.median(speed_ratios), max(speed_ratios)],
                peak_element_counts=dict(Counter(r["peak_segment_id"] for r in rows)),
                breakpoints=[dict(threshold=t, actual_above=sum(r["actual_g"]>t for r in rows),
                                  predicted_above=sum(r["predicted_g"]>t for r in rows),
                                  missed=sum(r["actual_g"]>t>=r["predicted_g"] for r in rows),
                                  false_above=sum(r["predicted_g"]>t>=r["actual_g"] for r in rows))
                             for t in (2.8, 3.1)], rows=rows)


if __name__ == "__main__":
    print(json.dumps(analyze(), indent=2, allow_nan=False))
