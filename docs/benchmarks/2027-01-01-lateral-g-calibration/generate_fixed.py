"""Generate fixed validation designs on the frozen baseline (seeds 51–75)."""
import argparse
import concurrent.futures
import json
import random
import subprocess
import time
from pathlib import Path

from rct2 import physics, ratings
from rct2.benchmark import evaluate_result
from rct2.evolution import evolve_parts
from rct2.fitness import PhysicsFitness
from rct2.generate import create_hill_circuit

BASE = "5da2be821e7cda979703030c5ba513072009429a"


class CountedFitness(PhysicsFitness):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.evaluations = 0

    def evaluate(self, segments):
        self.evaluations += 1
        return super().evaluate(segments)


def run(job):
    seed, ported, generations = job
    scorer = CountedFitness(ported_ratings=ported, max_width=30, max_depth=30)
    start = time.monotonic()
    stats = evolve_parts(
        create_hill_circuit(), random.Random(seed), fitness_fn=scorer,
        population_size=40, generations=generations,
    )
    segments = stats.best_individual.segments
    result = evaluate_result(
        "ported" if ported else "fitted", seed, segments, scorer.evaluations,
    ).to_dict()
    inputs = ratings.inputs_from_stats(physics.simulate(segments), segments)
    table = ratings.MINE_TRAIN
    result["requirements"] = {
        "drop": inputs.highest_drop_height >= table["requirement_drop_height"][0],
        "speed": inputs.max_speed_units >= table["requirement_max_speed"][0],
        "drop_count": inputs.num_drops >= table["requirement_num_drops"][0],
        "negative_g": inputs.max_negative_g <= -table["requirement_negative_gs"][0],
        "length": inputs.ride_length_m >= table["requirement_length"][0],
    }
    result.update(base_commit=BASE, generations=generations, population=40,
                  search_score=stats.best_fitness, elapsed_s=round(time.monotonic()-start, 3))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=25)
    parser.add_argument("--generations", type=int, default=120)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != BASE:
        raise ValueError("must run in pinned baseline checkout")
    if args.seeds != 25 or args.generations != 120:
        raise ValueError("locked validation budget: 25 paired seeds, 120 generations")
    completed = set()
    if args.output.exists():
        for line in args.output.read_text().splitlines():
            row = json.loads(line)
            assert row["base_commit"] == BASE and row["generations"] == args.generations
            completed.add((row["seed"], row["method"]))
    jobs = [(s, p, args.generations) for s in range(51, 51 + args.seeds)
            for p in (False, True) if (s, "ported" if p else "fitted") not in completed]
    with args.output.open("a") as f, concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
        for future in concurrent.futures.as_completed([pool.submit(run, job) for job in jobs]):
            row = future.result()
            if row["evaluations_used"] != 4600:
                raise ValueError("unexpected evaluation budget")
            f.write(json.dumps(row) + "\n")
            f.flush()
            print(row["seed"], row["method"], row["ported_excitement"],
                  row["evaluations_used"], row["elapsed_s"], flush=True)


if __name__ == "__main__":
    main()
