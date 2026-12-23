"""Reproduce issue #72 on the current code using the shared benchmark harness.

The 2026-08-08 devlog does not preserve its five RNG seeds. Use explicit
paired seeds 1..5 (run_benchmark.py's usual base), and label this a replication,
not a byte-identical rerun. To compare the old table, report the three basic
requirements (drop height, max speed, number of drops) separately from all five.
"""
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import json, random, statistics, sys, subprocess
from dataclasses import asdict

from rct2 import physics, ratings
from rct2.benchmark import run_benchmark, summarize
from rct2.evolution import evolve
from rct2.fitness import PhysicsFitness
from rct2.generate import create_simple_circuit

OUT = Path(__file__).parent
def method(ported, rng, budget):
    population = 40
    return evolve(create_simple_circuit(), rng,
                  fitness_fn=PhysicsFitness(ported_ratings=ported, max_width=30, max_depth=30),
                  population_size=population, generations=(budget-population)//population
                  ).best_individual.segments

def one(args):
    ported, seed = args
    name = "ported" if ported else "fitted"
    run, = run_benchmark({name: lambda rng, budget: method(ported,rng,budget)}, [seed], 4840)
    x = ratings.inputs_from_stats(physics.simulate(run.segments), run.segments)
    thresholds = ratings.MINE_TRAIN
    checks = {
        "drop_height": x.highest_drop_height >= thresholds["requirement_drop_height"][0],
        "speed": x.max_speed_units >= thresholds["requirement_max_speed"][0],
        "drop_count": x.num_drops >= thresholds["requirement_num_drops"][0],
        "negative_g": x.max_negative_g <= -thresholds["requirement_negative_gs"][0],
        "length": x.ride_length_m >= thresholds["requirement_length"][0],
    }
    return {**asdict(run), "checks": checks}

if __name__ == "__main__":
    import time
    rows = []
    print("HEAD:", subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip(), flush=True)
    started=time.monotonic()
    tasks = [(m, s) for s in range(1,6) for m in (False, True)]
    with ProcessPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(one, a) for a in tasks]
        for f in as_completed(futures):
            row=f.result()
            rows.append(row)
            print(f'{row["method"]} seed={row["seed"]}: playable={row["valid"] and row["completed"]}, E={row["ported_excitement"]}, length={row["ride_length_m"]:.1f}m, elapsed={time.monotonic()-started:.1f}s', flush=True)
            (OUT/"runs.json").write_text(json.dumps(sorted(rows,key=lambda r:(r["method"],r["seed"])),indent=2))
    for name in ("fitted","ported"):
        group=[r for r in rows if r["method"]==name]
        valid=[r for r in group if r["ported_excitement"] is not None]
        mean=lambda key: statistics.mean(r[key] for r in group)
        print(name, "playable", len(valid), "/5",
              "mean_drop",mean("highest_drop"),"mean_mph",mean("max_speed_mph"),
              "mean_basic_req",statistics.mean(sum(r["checks"][k] for k in ("drop_height","speed","drop_count")) for r in group),
              "mean_all_req",statistics.mean(sum(r["checks"].values()) for r in group),
              "length_clear",sum(r["checks"]["length"] for r in group),
              "mean_length",mean("ride_length_m"),
              "mean_E",statistics.mean(r["ported_excitement"] for r in valid) if valid else None,
              "median_E",statistics.median(r["ported_excitement"] for r in valid) if valid else None, flush=True)
