#!/usr/bin/env python3
"""CLI tool for evolving coaster tracks using genetic algorithm.

Usage:
    python evolve_coaster.py --output evolved.td6
    python evolve_coaster.py --generations 200 --population 100 --output best.td6
"""

import argparse
import random
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

from rct2 import physics, ratings, render, runrecord, settings, td6
from rct2.construction import default_lift_indices, validate_for_request
from rct2.evolution import Individual, evolve, evolve_parts, site_ride_tracker
from rct2.fitness import CoasterRequest, PhysicsFitness, ProxyFitness
from rct2.generate import (
    BEGIN_STATION,
    DEFAULT_STATION_LENGTH,
    END_STATION,
    MIN_STATION_LENGTH,
    calculate_entrance_positions,
    calculate_space_required,
    create_hill_circuit,
    create_simple_circuit,
)
from rct2.site import Site, SiteError
from rct2.td6 import Entrance, Ride, TrackElement


def create_ride_from_segments(
    segments: list[int],
    template_path: Path,
) -> Ride:
    """Create a Ride object from evolved segments."""
    template = td6.load(template_path)

    # Find the first hill to add chain lift
    first_hill = default_lift_indices(segments)

    # Create track elements with chain lift on first hill
    elements = [
        TrackElement(
            segment_type=seg,
            chain_lift=(seg == BEGIN_STATION or i in first_hill),
            inverted=False,
            colour_scheme=0,
            cable_lift=False,
        )
        for i, seg in enumerate(segments)
    ]

    # Calculate positions
    entrance, exit_ = calculate_entrance_positions(segments)
    x_space, y_space = calculate_space_required(segments)

    return Ride(
        ride_type=template.ride_type,
        operating_mode=template.operating_mode,
        color_scheme=template.color_scheme,
        control_flags=template.control_flags,
        num_trains=1,
        cars_per_train=2,
        min_wait_time=template.min_wait_time,
        max_wait_time=template.max_wait_time,
        max_speed=template.max_speed,
        average_speed=template.average_speed,
        excitement=0,
        intensity=0,
        nausea=0,
        dat_data=template.dat_data,
        x_space_required=x_space,
        y_space_required=y_space,
        circuits_and_lift_speed=template.circuits_and_lift_speed,
        header=template.header,
        elements=elements,
        entrances=[entrance, exit_],
        scenery=b"\xff",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Evolve coaster tracks using genetic algorithm"
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=None,
        help="Output TD6 file path (default: generide-<timestamp>.td6)",
    )
    parser.add_argument(
        "--generations", "-g",
        type=int,
        default=100,
        help="Number of generations to evolve (default: 100)",
    )
    parser.add_argument(
        "--population", "-p",
        type=int,
        default=50,
        help="Population size (default: 50)",
    )
    parser.add_argument(
        "--mutation-rate", "-m",
        type=float,
        default=0.1,
        help="Mutation rate (default: 0.1)",
    )
    parser.add_argument(
        "--seed",
        type=str,
        default=None,
        help="Seed track: 'simple' for simple circuit, or path to TD6 file",
    )
    parser.add_argument(
        "--station-length",
        type=int,
        default=DEFAULT_STATION_LENGTH,
        help=(
            f"Station platform length in tiles "
            f"(default: {DEFAULT_STATION_LENGTH}, minimum: {MIN_STATION_LENGTH}). "
            f"Only applies to the generated seed circuit."
        ),
    )
    parser.add_argument(
        "--template",
        type=Path,
        default=None,
        help="Template TD6 file for ride header data",
    )
    parser.add_argument(
        "--fitness",
        choices=["proxy", "physics"],
        default="proxy",
        help="Fitness function: geometric proxy or physics simulation (default: proxy)",
    )
    parser.add_argument(
        "--rating-model",
        choices=ratings.RATING_MODELS,
        default=ratings.DEFAULT_RATING_MODEL,
        help="Rating estimate and physics search model (default: ported; fitted for old runs)",
    )
    parser.add_argument(
        "--genome",
        choices=["parts", "pieces"],
        default="parts",
        help=(
            "Track representation. 'parts' groups pieces into runs so crossover "
            "can't split one, and gives every design a lift hill with a tunable "
            "height; 'pieces' is the older flat list, kept as a baseline. "
            "See docs/devlog.md 2026-08-15 for the measured difference (default: parts)"
        ),
    )
    parser.add_argument(
        "--max-width",
        type=int,
        default=30,
        help=(
            "Maximum track footprint width in tiles (default: 30). Footprints "
            "may be rotated to fit, so this and --max-depth are interchangeable "
            "rather than a fixed orientation."
        ),
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=30,
        help="Maximum track footprint depth in tiles (default: 30)",
    )
    parser.add_argument(
        "--site",
        type=str,
        default=None,
        help=(
            "Path to a site file (JSON): the space the ride has to fit, with "
            "blocked tiles, ground height and an anchor for the first station "
            "piece. When given, it replaces --max-width and --max-depth, and "
            "all four headings are tried."
        ),
    )
    parser.add_argument(
        "--target-excitement",
        type=str,
        default=None,
        metavar="MIN:MAX",
        help="Excitement window for physics fitness, e.g. 5:7",
    )
    parser.add_argument(
        "--target-intensity",
        type=str,
        default=None,
        metavar="MIN:MAX",
        help="Intensity window for physics fitness",
    )
    parser.add_argument(
        "--target-nausea",
        type=str,
        default=None,
        metavar="MIN:MAX",
        help="Nausea window for physics fitness",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print progress during evolution",
    )
    parser.add_argument(
        "--rng-seed",
        type=int,
        default=None,
        help="Random seed for reproducible runs (default: random)",
    )
    parser.add_argument(
        "--render",
        action="store_true",
        help="Also write an SVG plan of the best track and a fitness curve for "
             "the run, next to the .td6 output",
    )
    parser.add_argument(
        "--oracle-calibrate",
        action="store_true",
        help="Periodically check the run's best track against the real game "
             "via the headless oracle, purely for calibration logging -- "
             "never affects fitness or selection. Requires --genome parts "
             "(default: off)",
    )
    parser.add_argument(
        "--oracle-interval",
        type=int,
        default=10,
        help="Generations between oracle calibration samples (default: 10)",
    )
    parser.add_argument(
        "--oracle-max-calls",
        type=int,
        default=20,
        help="Hard cap on total oracle calls this run (default: 20)",
    )
    parser.add_argument(
        "--oracle-log",
        type=Path,
        default=None,
        help="Calibration log path (default: <output>.oracle-log.jsonl)",
    )

    parser.add_argument(
        "--run-id",
        type=str,
        default=None,
        help="Id for this run's saved record. The web UI sets it so it knows "
             "where the record is before the run starts (default: made from "
             "the time and seed)",
    )
    parser.add_argument(
        "--parent-run",
        type=str,
        default=None,
        help="Id of the saved run this one reruns, kept so the two can be compared",
    )
    parser.add_argument(
        "--no-record",
        action="store_true",
        help="Do not save this run to the run library (~/.generide/runs, or "
             "$GENERIDE_HOME/runs)",
    )
    return parser


def fits_path(output: Path) -> Path:
    """Where the best ride that fits the site goes: the main file's name plus `-fits`."""
    return output.with_name(f"{output.stem}-fits{output.suffix}")


def main():
    parser = build_parser()
    args = parser.parse_args()

    if args.output is None:
        args.output = Path(f"generide-{datetime.now():%Y%m%d-%H%M%S}.td6")

    if args.oracle_calibrate:
        if args.genome != "parts":
            print(
                "Error: --oracle-calibrate requires --genome parts "
                "(evolve() has no calibration hook)",
                file=sys.stderr,
            )
            sys.exit(1)
        if args.oracle_interval < 1:
            print(
                f"Error: --oracle-interval must be at least 1, got {args.oracle_interval}",
                file=sys.stderr,
            )
            sys.exit(1)
        if args.oracle_max_calls < 1:
            print(
                f"Error: --oracle-max-calls must be at least 1, got {args.oracle_max_calls}",
                file=sys.stderr,
            )
            sys.exit(1)
        if args.oracle_log is None:
            args.oracle_log = args.output.with_suffix(".oracle-log.jsonl")

    for flag, value in (("--run-id", args.run_id), ("--parent-run", args.parent_run)):
        if value is not None and not runrecord.RUN_ID_PATTERN.fullmatch(value):
            print(f"Error: {flag} is not a run id: {value!r}", file=sys.stderr)
            sys.exit(1)

    # Setup RNG with seed
    if args.rng_seed is None:
        rng_seed = random.randint(0, 2**31 - 1)
    else:
        rng_seed = args.rng_seed
    rng = random.Random(rng_seed)
    print(f"RNG seed: {rng_seed}")
    print()

    # Determine template path
    template_path = args.template
    if template_path is None:
        template_path = (
            Path(__file__).parent / "data" / "sample_rides" / "manic_miner_test.td6"
        )

    if not template_path.exists():
        print(f"Error: Template file not found: {template_path}", file=sys.stderr)
        sys.exit(1)

    # Determine seed track
    if args.seed is None or args.seed == "simple":
        if args.station_length < MIN_STATION_LENGTH:
            print(
                f"Error: --station-length must be at least {MIN_STATION_LENGTH}, "
                f"got {args.station_length}",
                file=sys.stderr,
            )
            sys.exit(1)
        if args.genome == "parts":
            # The part-based genome gives every design a lift hill, and a hill
            # is a straight run longer than repair_circuit can close back into
            # the flat oval. Seed from a loop that already contains one.
            seed = create_hill_circuit(station_length=args.station_length)
            print(
                f"Using hill circuit as seed "
                f"({args.station_length}-tile station platform, lift hill)"
            )
        else:
            seed = create_simple_circuit(station_length=args.station_length)
            print(
                f"Using simple circuit as seed "
                f"({args.station_length}-tile station platform)"
            )
    else:
        seed_path = Path(args.seed)
        if not seed_path.exists():
            print(f"Error: Seed file not found: {seed_path}", file=sys.stderr)
            sys.exit(1)
        seed_ride = td6.load(seed_path)
        seed = [e.segment_type for e in seed_ride.elements]
        print(f"Using {seed_path} as seed ({len(seed)} segments)")

    # Create fitness function
    def parse_window(raw):
        if raw is None:
            return None
        low, _, high = raw.partition(":")
        return (float(low), float(high))

    site = None
    if args.site:
        try:
            site = Site.load(Path(args.site).expanduser())
        except SiteError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)

    request = CoasterRequest(
        max_width=args.max_width,
        max_depth=args.max_depth,
        site=site,
        excitement=parse_window(args.target_excitement),
        intensity=parse_window(args.target_intensity),
        nausea=parse_window(args.target_nausea),
    )

    if args.fitness == "physics":
        fitness_fn = PhysicsFitness.from_request(request, ported_ratings=args.rating_model == "ported")
    else:
        fitness_fn = ProxyFitness(
            max_width=request.max_width, max_depth=request.max_depth, site=request.site
        )

    # With a site, watch every ride the search scores so the best ride that
    # fits can be returned even when a train would stall on it. Scores pass
    # through unchanged.
    tracker = None
    if site is not None:
        tracker = site_ride_tracker(fitness_fn, site, args.max_width, args.max_depth)
        fitness_fn = tracker

    # Every run is saved to the library unless asked not to, so the web UI
    # can show terminal runs alongside its own.
    run_id = None
    if not args.no_record:
        record_request = settings.request_from_args(args)
        record_request["seed"] = rng_seed
        try:
            run_id = runrecord.create_run(
                run_id=args.run_id,
                seed=rng_seed,
                request=record_request,
                settings=sys.argv[1:],
                generations=args.generations,
                parent=args.parent_run,
            )
        except FileExistsError:
            print(f"Error: a saved run already has the id {args.run_id}", file=sys.stderr)
            sys.exit(1)
        if site is not None:
            runrecord.save_site(run_id, site)
        print(f"Run record: {runrecord.run_dir(run_id)}")

    best_logged = []

    def log_improvement(gen, individual):
        best_logged[:] = [individual.fitness]
        runrecord.append_improvement(run_id, {
            "generation": gen,
            "time": time.time(),
            "fitness": individual.fitness,
            "segments": list(individual.segments),
            "parts": individual.parts,
        })

    # Progress callback
    def progress(gen, pop):
        best = pop.best()
        if args.verbose:
            valid = pop.valid_count()
            total = len(pop.individuals)
            if best:
                print(
                    f"Gen {gen:4d}: best={best.fitness:7.1f}, "
                    f"avg={pop.average_fitness():7.1f}, "
                    f"valid={valid}/{total}"
                )
        if run_id is None or best is None:
            return
        runrecord.append_progress(run_id, {
            "generation": gen,
            "time": time.time(),
            "best_fitness": best.fitness,
            "avg_fitness": pop.average_fitness(),
            "population": len(pop.individuals),
        })
        if not best_logged or best.fitness > best_logged[0]:
            log_improvement(gen, best)

    print(f"Evolving for {args.generations} generations with population {args.population}")
    print(f"Mutation rate: {args.mutation_rate}")
    if args.oracle_calibrate:
        from rct2.oracle import DEFAULT_PROCESS_TIMEOUT_S

        worst_case_seconds = int(args.oracle_max_calls * DEFAULT_PROCESS_TIMEOUT_S)
        print(
            f"Oracle calibration enabled: up to {args.oracle_max_calls} calls, "
            f"up to {worst_case_seconds}s ({worst_case_seconds / 60:.1f} min) added"
        )
    print()

    # Run evolution
    run = evolve_parts if args.genome == "parts" else evolve
    run_kwargs = dict(
        seed=seed,
        rng=rng,
        fitness_fn=fitness_fn,
        population_size=args.population,
        generations=args.generations,
        mutation_rate=args.mutation_rate,
        progress_callback=progress if (args.verbose or run_id) else None,
    )
    if args.genome == "parts":
        # Moving the hill is what fits a very tight site; without a site it
        # only costs ride quality, so it is on for site runs alone.
        run_kwargs["relocate_hill"] = site is not None
    if args.oracle_calibrate:
        from rct2.calibration_log import append_record

        run_kwargs.update(
            oracle_interval=args.oracle_interval,
            oracle_max_calls=args.oracle_max_calls,
            oracle_rng_seed=rng_seed,
            oracle_log_writer=lambda record: append_record(args.oracle_log, record),
        )

    # Ctrl-C in a terminal and Stop on the page (SIGTERM) both end the run at
    # the next generation with its best ride so far. A second Ctrl-C quits
    # at once.
    stop_requested = []

    def request_stop(signum, frame):
        if stop_requested:
            raise KeyboardInterrupt
        stop_requested.append(signum)
        print("\nStopping after this generation (Ctrl-C again to quit now)...",
              file=sys.stderr)

    previous_handlers = {
        sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        stats = run(**run_kwargs, stop_check=lambda: bool(stop_requested))
    except BaseException as exc:
        if run_id is not None:
            status = "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed"
            runrecord.finish_run(
                run_id, status, result={"error": str(exc) or type(exc).__name__},
            )
        raise
    finally:
        for sig, handler in previous_handlers.items():
            signal.signal(sig, handler)

    print()
    print("Stopped early." if stop_requested else "Evolution complete!")
    print(f"  Final best fitness: {stats.best_fitness:.1f}")
    print(f"  Generations run: {stats.generations}")

    best = stats.best_individual
    if run_id is not None and (not best_logged or best.fitness > best_logged[0]):
        # The progress callback runs before each generation breeds, so a new
        # best from the final generation's offspring only shows up here.
        log_improvement(stats.generations, best)
    search_best = best
    if tracker is not None:
        # The objective can legitimately prefer an invalid site fit. Export
        # the best independently qualified candidate, not the objective winner.
        qualified = tracker.best_qualified
        if qualified is not None and qualified.segments != best.segments:
            best = Individual(segments=qualified.segments, fitness=qualified.fitness)
            print("  Selected highest-scoring fitting playable ride for export.")
    print(f"  Best track length: {len(best.segments)} segments")
    print(f"  Best track valid: {best.is_valid()}")

    if args.fitness == "physics":
        ride_stats = physics.simulate(best.segments)
        rating_values = ratings.estimate(ride_stats, best.segments, args.rating_model)
        print(f"  Simulated max speed: {ride_stats.max_speed:.1f} m/s")
        print(f"  Drops: {ride_stats.drop_count} "
              f"(total {ride_stats.total_drop_height:.0f} height units)")
        print(f"  Airtime: {ride_stats.airtime:.1f}s, "
              f"lateral g: {ride_stats.max_lateral_g:.2f}")
        print(f"  Circuit completed: {ride_stats.completed}")
        print(
            f"  Approx ratings: excitement={rating_values.excitement:.2f}, "
            f"intensity={rating_values.intensity:.2f}, nausea={rating_values.nausea:.2f} ({args.rating_model} model)"
        )

    # Validate the best track
    result = validate_for_request(
        best.segments, site=site, max_width=args.max_width, max_depth=args.max_depth,
    )
    if result.valid:
        print("  Validation: PASSED")
    else:
        print("  Validation issues:")
        for issue in result.issues:
            print(f"    - {issue.code}: {issue.message}")

    # Construction approval is not site-fit approval. Keep the diagnostic
    # result in the run record, never in a normal TD6 file.
    exportable = result.valid
    if site is not None:
        from rct2.site import best_fit
        fit = best_fit(site, best.segments)
        completed = physics.simulate(best.segments, lift_indices=set(result.lift_indices)).completed
        exportable = result.valid and completed and fit.fits
        print(f"  Site fit: {'PASSED' if fit.fits else 'FAILED'} "
              f"({fit.outside} outside, {fit.blocked} blocked, {fit.below_ground} below ground)")
        if not completed:
            print("  Ride is not playable: the simulated train fails to finish.")

    fitting = tracker.best_fitting if tracker is not None else None
    if fitting is not None and fitting.segments == best.segments:
        fitting = None

    summary = None
    if run_id is not None:
        summary = runrecord.ride_summary(
            best.segments, args.max_width, args.max_depth, site=site,
            rating_model=args.rating_model,
        )
        summary.update(fitness=best.fitness, stopped_early=bool(stop_requested),
                       exported=exportable)
        if site is not None:
            summary["track"] = list(best.segments)
            if not exportable:
                summary["site"]["place_at"] = None
            if search_best.segments != best.segments:
                summary["search_best"] = dict(
                    runrecord.ride_summary(search_best.segments, args.max_width, args.max_depth,
                                           site=site, rating_model=args.rating_model),
                    track=list(search_best.segments), fitness=search_best.fitness,
                    exported=False)
        if fitting is not None:
            summary["fitting_ride"] = dict(
                runrecord.ride_summary(fitting.segments, args.max_width, args.max_depth,
                                       site=site, rating_model=args.rating_model),
                track=list(fitting.segments), playable=fitting.playable,
                fitness=fitting.fitness, exported=False,
            )

    if not exportable:
        if run_id is not None:
            runrecord.finish_run(
                run_id, "failed", generations_run=stats.generations, result=summary,
            )
        message = ("No fitting playable ride was found; nothing was exported." if site is not None
                   else "No construction-valid track was found; nothing was exported.")
        print("\n" + message, file=sys.stderr)
        if args.output.exists():
            print(f"Existing file {args.output} was left unchanged; it is not this run's result.",
                  file=sys.stderr)
        sys.exit(1)

    ride = create_ride_from_segments(best.segments, template_path)
    td6.save(ride, args.output)
    print(f"\nSaved evolved track to: {args.output}")

    if run_id is not None:
        td6.save(ride, runrecord.run_dir(run_id) / runrecord.BEST_TD6)
        runrecord.finish_run(
            run_id,
            "stopped" if stop_requested else "completed",
            generations_run=stats.generations,
            result=summary,
        )

    if args.oracle_calibrate:
        print(f"Saved oracle calibration log to: {args.oracle_log}")

    if args.render:
        # Written after the export, so a rendering problem can never cost
        # someone the track they waited for.
        plan_path = args.output.with_suffix(".plan.svg")
        curve_path = args.output.with_suffix(".fitness.svg")
        plan_path.write_text(render.render_track(
            best.segments, title=f"{args.output.stem} (seed {rng_seed})",
        ))
        curve_path.write_text(render.render_fitness_history(
            stats.fitness_history, stats.valid_ratio_history,
            title=f"{args.output.stem} fitness (seed {rng_seed})",
        ))
        print(f"Saved plan view to:        {plan_path}")
        print(f"Saved fitness curve to:    {curve_path}")


if __name__ == "__main__":
    main()
