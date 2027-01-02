"""Genetic algorithm engine for evolving coaster tracks.

Provides population management and evolution loop for optimizing
track designs according to a pluggable fitness function.
"""

import random
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from rct2.calibration_log import CalibrationRecord
from rct2.construction import (
    DEFAULT_STATION_LENGTH,
    build_station,
    station_length,
    validate_construction,
)
from rct2.fitness import FitnessFunction, ProxyFitness
from rct2.mutations import (
    crossover,
    crossover_parts,
    ensure_hill_parts,
    flatten_parts,
    generate_random_track,
    generate_random_track_parts,
    mutate,
    mutate_parts,
    repair_circuit,
    segments_to_parts,
)


@dataclass
class Individual:
    """A single track design with its fitness score."""

    segments: list[int]
    fitness: float = 0.0
    # Only set by the part-based evolve_parts() path below; `segments` above
    # is always the flattened, canonical view everything else in the project
    # (fitness, construction, td6 export) consumes, regardless of which path
    # built the individual. Added after `fitness` since it has a default.
    parts: Optional[list[list[int]]] = None

    def is_valid(self) -> bool:
        """Check whether this individual passes all construction rules."""
        return validate_construction(self.segments).valid


@dataclass(frozen=True)
class TrackedRide:
    """A ride the tracker kept, with the score the search gave it."""

    segments: list[int]
    fitness: float
    playable: bool


class RideTracker:
    """Wraps a fitness function and retains diagnostic rides and a qualified export.

    One is the best ride the game would build and a train could finish; the
    other is the best ride that fits the site, even when its train stalls. A
    tight site can leave no playable ride that fits, and the second one still
    shows how far the search got. The third record requires both, so only it
    can supply the site's normal export.

    It only watches. Every score passes through unchanged, so selection, the
    best overall and every seeded run are exactly what they were without it.
    Anything else asked of it (`site`, `max_width`, ...) goes to the wrapped
    fitness function.

    Args:
        fitness_fn: The scorer the search uses.
        fits: Whether a track fits the site.
        buildable: Whether the game would build the track. A stalled train or an
            energy estimate that falls short does not count against it, because
            those only make a ride not playable.
        playable: Whether the track is buildable and a train finishes it.
    """

    def __init__(
        self,
        fitness_fn: FitnessFunction,
        fits: Callable[[list[int]], bool],
        buildable: Callable[[list[int]], bool],
        playable: Callable[[list[int]], bool],
    ):
        self.fitness_fn = fitness_fn
        self._fits = fits
        self._buildable = buildable
        self._playable = playable
        self.best_playable: Optional[TrackedRide] = None
        self.best_fitting: Optional[TrackedRide] = None
        self.best_qualified: Optional[TrackedRide] = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self.fitness_fn, name)

    def evaluate(self, segments: list[int]) -> float:
        score = self.fitness_fn.evaluate(segments)

        # Independently retain a fitting AND playable ride, even when a
        # higher-scoring non-fitting or stalled design wins the search.
        beats_playable = self.best_playable is None or score > self.best_playable.fitness
        beats_fitting = self.best_fitting is None or score > self.best_fitting.fitness
        beats_qualified = self.best_qualified is None or score > self.best_qualified.fitness
        is_playable = None
        if beats_playable:
            is_playable = self._playable(segments)
            if is_playable:
                self.best_playable = TrackedRide(list(segments), score, True)
        if (beats_fitting or beats_qualified) and self._fits(segments) and self._buildable(segments):
            if is_playable is None:
                is_playable = self._playable(segments)
            if beats_fitting:
                self.best_fitting = TrackedRide(list(segments), score, is_playable)
            if beats_qualified and is_playable:
                self.best_qualified = TrackedRide(list(segments), score, True)
        return score


def site_ride_tracker(
    fitness_fn: FitnessFunction,
    site: Any,
    max_width: Optional[int] = None,
    max_depth: Optional[int] = None,
) -> RideTracker:
    """A `RideTracker` that judges fit, buildable and playable the way a request does."""
    from rct2 import physics
    from rct2.construction import validate_for_request
    from rct2.site import best_fit

    last = {}

    def validate(segments):
        # buildable and playable both ask about the same track, so the check
        # runs once for it.
        key = tuple(segments)
        if last.get("key") != key:
            last["key"] = key
            last["result"] = validate_for_request(
                segments, site=site, max_width=max_width, max_depth=max_depth,
            )
        return last["result"]

    def buildable(segments):
        # Only the energy estimate may fail: everything else is a rule the game
        # enforces (closed circuit, geometry, slope, bank, lift steepness).
        return all(issue.code == "energy_shortfall" for issue in validate(segments).issues)

    def playable(segments):
        return validate(segments).valid and physics.simulate(segments).completed

    return RideTracker(
        fitness_fn,
        fits=lambda segments: best_fit(site, segments).fits,
        buildable=buildable,
        playable=playable,
    )


@dataclass
class Population:
    """A population of track designs."""

    individuals: list[Individual] = field(default_factory=list)

    def best(self) -> Optional[Individual]:
        """Return the individual with highest fitness."""
        if not self.individuals:
            return None
        return max(self.individuals, key=lambda ind: ind.fitness)

    def average_fitness(self) -> float:
        """Return the average fitness of the population."""
        if not self.individuals:
            return 0.0
        return sum(ind.fitness for ind in self.individuals) / len(self.individuals)

    def valid_count(self) -> int:
        """Return the number of construction-valid individuals."""
        return sum(1 for ind in self.individuals if ind.is_valid())


@dataclass
class EvolutionStats:
    """Statistics from an evolution run."""

    generations: int
    best_fitness: float
    best_individual: Individual
    fitness_history: list[float]
    valid_ratio_history: list[float]


def _ensure_station(
    segments: list[int],
    length: int = DEFAULT_STATION_LENGTH,
) -> list[int]:
    """Ensure segments open with a well-formed station platform.

    A platform is BEGIN, then middles, then END. Checking only the first two
    pieces is not enough: on a track that already starts BEGIN, MIDDLE, ...
    that test sees a middle where it wants an END and splices one in, which
    cuts the platform down to two tiles and strands the remaining middles
    outside it.

    Args:
        segments: Track to check.
        length: Platform length to build when one has to be added.
    """
    if station_length(segments) > 0:
        return segments.copy()
    return build_station(length) + list(segments)


def _create_initial_population(
    seed: list[int],
    population_size: int,
    fitness_fn: FitnessFunction,
    rng: random.Random,
    platform: int = DEFAULT_STATION_LENGTH,
) -> Population:
    """Create initial population from seed and random variations."""
    individuals = []

    # Add seed individual
    seed_with_station = _ensure_station(seed, platform)
    seed_ind = Individual(segments=seed_with_station)
    seed_ind.fitness = fitness_fn.evaluate(seed_ind.segments)
    individuals.append(seed_ind)

    # Fill rest with mutations of seed and random tracks
    while len(individuals) < population_size:
        if rng.random() < 0.7:
            # Mutate seed
            mutated = mutate(seed_with_station, rng, rate=0.3)
            mutated = _ensure_station(mutated, platform)
        else:
            # Generate random track
            mutated = generate_random_track(rng, station_tiles=platform)

        # Try to repair
        repaired = repair_circuit(mutated, rng)
        if repaired is not None:
            mutated = repaired

        ind = Individual(segments=mutated)
        ind.fitness = fitness_fn.evaluate(ind.segments)
        individuals.append(ind)

    return Population(individuals=individuals)


def _tournament_select(
    population: Population,
    rng: random.Random,
    tournament_size: int = 3,
) -> Individual:
    """Select an individual using tournament selection."""
    candidates = rng.sample(population.individuals, min(tournament_size, len(population.individuals)))
    return max(candidates, key=lambda ind: ind.fitness)


def _create_offspring(
    parent1: Individual,
    parent2: Individual,
    mutation_rate: float,
    fitness_fn: FitnessFunction,
    rng: random.Random,
    platform: int = DEFAULT_STATION_LENGTH,
) -> list[Individual]:
    """Create offspring from two parents via crossover and mutation."""
    offspring = []

    # Crossover
    child1_segs, child2_segs = crossover(parent1.segments, parent2.segments, rng)

    for child_segs in [child1_segs, child2_segs]:
        # Ensure station
        child_segs = _ensure_station(child_segs, platform)

        # Mutate
        child_segs = mutate(child_segs, rng, rate=mutation_rate)
        child_segs = _ensure_station(child_segs, platform)

        # Try to repair
        repaired = repair_circuit(child_segs, rng)
        if repaired is not None:
            child_segs = repaired

        child = Individual(segments=child_segs)
        child.fitness = fitness_fn.evaluate(child.segments)
        offspring.append(child)

    return offspring


def evolve(
    seed: list[int],
    rng: random.Random,
    fitness_fn: Optional[FitnessFunction] = None,
    population_size: int = 50,
    generations: int = 100,
    mutation_rate: float = 0.1,
    elitism: int = 2,
    tournament_size: int = 3,
    progress_callback: Optional[Callable[[int, Population], None]] = None,
    stop_check: Optional[Callable[[], bool]] = None,
) -> EvolutionStats:
    """Run genetic algorithm to evolve optimal tracks.

    Args:
        seed: Initial track segment list to evolve from
        rng: Random number generator for reproducible runs
        fitness_fn: Fitness evaluation function (defaults to ProxyFitness)
        population_size: Number of individuals in population
        generations: Number of evolution generations
        mutation_rate: Probability of mutation per segment
        elitism: Number of best individuals to preserve each generation
        tournament_size: Number of candidates for tournament selection
        progress_callback: Optional callback(generation, population) for progress
        stop_check: Optional callable consulted once per generation, right
            after the progress callback. When it returns True the run ends
            there and returns the best of the current population, with
            `generations` set to the number of generations actually bred.

    Returns:
        EvolutionStats with best individual and history
    """
    if fitness_fn is None:
        fitness_fn = ProxyFitness()

    # Initialize population
    platform = station_length(seed) or DEFAULT_STATION_LENGTH
    population = _create_initial_population(
        seed, population_size, fitness_fn, rng, platform
    )

    fitness_history = []
    valid_ratio_history = []
    generations_run = generations

    for gen in range(generations):
        # Record statistics
        best = population.best()
        if best:
            fitness_history.append(best.fitness)
        valid_ratio_history.append(
            population.valid_count() / len(population.individuals)
            if population.individuals else 0.0
        )

        # Progress callback
        if progress_callback:
            progress_callback(gen, population)

        if stop_check is not None and stop_check():
            generations_run = gen
            break

        # Sort by fitness (descending)
        population.individuals.sort(key=lambda ind: ind.fitness, reverse=True)

        # Create next generation
        next_gen = []

        # Elitism: keep best individuals
        next_gen.extend(population.individuals[:elitism])

        # Fill rest with offspring
        while len(next_gen) < population_size:
            parent1 = _tournament_select(population, rng, tournament_size)
            parent2 = _tournament_select(population, rng, tournament_size)
            offspring = _create_offspring(
                parent1, parent2, mutation_rate, fitness_fn, rng, platform
            )
            next_gen.extend(offspring)

        # Trim to population size
        next_gen = next_gen[:population_size]
        population = Population(individuals=next_gen)

    # Final statistics
    best = population.best()
    return EvolutionStats(
        generations=generations_run,
        best_fitness=best.fitness if best else 0.0,
        best_individual=best if best else Individual(segments=seed),
        fitness_history=fitness_history,
        valid_ratio_history=valid_ratio_history,
    )


def evolve_until(
    seed: list[int],
    target_fitness: float,
    rng: random.Random,
    fitness_fn: Optional[FitnessFunction] = None,
    max_generations: int = 1000,
    population_size: int = 50,
    mutation_rate: float = 0.1,
) -> EvolutionStats:
    """Evolve until reaching a target fitness or max generations.

    Args:
        seed: Initial track segment list
        target_fitness: Stop when fitness reaches this value
        rng: Random number generator for reproducible runs
        fitness_fn: Fitness evaluation function
        max_generations: Maximum generations to run
        population_size: Number of individuals in population
        mutation_rate: Probability of mutation

    Returns:
        EvolutionStats with best individual
    """
    if fitness_fn is None:
        fitness_fn = ProxyFitness()

    platform = station_length(seed) or DEFAULT_STATION_LENGTH
    population = _create_initial_population(
        seed, population_size, fitness_fn, rng, platform
    )
    fitness_history = []
    valid_ratio_history = []

    for gen in range(max_generations):
        best = population.best()
        if best:
            fitness_history.append(best.fitness)
            if best.fitness >= target_fitness:
                break

        valid_ratio_history.append(
            population.valid_count() / len(population.individuals)
            if population.individuals else 0.0
        )

        population.individuals.sort(key=lambda ind: ind.fitness, reverse=True)
        next_gen = population.individuals[:2]  # Elitism

        while len(next_gen) < population_size:
            parent1 = _tournament_select(population, rng)
            parent2 = _tournament_select(population, rng)
            offspring = _create_offspring(
                parent1, parent2, mutation_rate, fitness_fn, rng, platform
            )
            next_gen.extend(offspring)

        population = Population(individuals=next_gen[:population_size])

    best = population.best()
    return EvolutionStats(
        generations=gen + 1,
        best_fitness=best.fitness if best else 0.0,
        best_individual=best if best else Individual(segments=seed),
        fitness_history=fitness_history,
        valid_ratio_history=valid_ratio_history,
    )


# ---------------------------------------------------------------------------
# Part-based evolution loop.
#
# Mirrors evolve()'s structure exactly (same tournament selection, elitism,
# generation loop) but calls the part-based generation/mutation/crossover
# functions from mutations.py, so a slope run or banked turn can never be
# split apart by crossover. Kept alongside evolve() rather than replacing it,
# so the existing GA stays available as an unmodified baseline -- see
# rct2/benchmark.py's "ga_parts" method, registered next to "ga".
# ---------------------------------------------------------------------------


def _ensure_station_parts(
    parts: list[list[int]],
    length: int = DEFAULT_STATION_LENGTH,
) -> list[list[int]]:
    """Part-based counterpart to `_ensure_station`."""
    if parts and station_length(parts[0]) > 0:
        return [part.copy() for part in parts]
    return [build_station(length)] + [part.copy() for part in parts]


def _ensure_scaffold_parts(
    parts: list[list[int]],
    rng: random.Random,
    length: int = DEFAULT_STATION_LENGTH,
    free_hill: bool = True,
) -> list[list[int]]:
    """Station at part 0, then exactly one lift hill somewhere after it.

    Order matters: `ensure_hill_parts` looks for the hill after the station
    and inserts a missing one just behind it, so a genome missing both would
    otherwise end up with the hill in the wrong slot.
    """
    return ensure_hill_parts(_ensure_station_parts(parts, length), rng, free_hill)


def _create_initial_population_parts(
    seed_parts: list[list[int]],
    population_size: int,
    fitness_fn: FitnessFunction,
    rng: random.Random,
    platform: int = DEFAULT_STATION_LENGTH,
    free_hill: bool = True,
    relocate_hill: bool = False,
) -> Population:
    """Part-based counterpart to `_create_initial_population`."""
    individuals = []

    seed_ind = Individual(segments=flatten_parts(seed_parts), parts=seed_parts)
    seed_ind.fitness = fitness_fn.evaluate(seed_ind.segments)
    individuals.append(seed_ind)

    while len(individuals) < population_size:
        if rng.random() < 0.7:
            mutated = mutate_parts(
                seed_parts, rng, rate=0.3, free_hill=free_hill, relocate_hill=relocate_hill,
            )
            mutated = _ensure_scaffold_parts(mutated, rng, platform, free_hill)
        else:
            mutated = generate_random_track_parts(
                rng, station_tiles=platform, free_hill=free_hill,
            )

        ind = Individual(segments=flatten_parts(mutated), parts=mutated)
        ind.fitness = fitness_fn.evaluate(ind.segments)
        individuals.append(ind)

    return Population(individuals=individuals)


def _create_offspring_parts(
    parent1: Individual,
    parent2: Individual,
    mutation_rate: float,
    fitness_fn: FitnessFunction,
    rng: random.Random,
    platform: int = DEFAULT_STATION_LENGTH,
    free_hill: bool = True,
    relocate_hill: bool = False,
) -> list[Individual]:
    """Part-based counterpart to `_create_offspring`."""
    offspring = []

    child1_parts, child2_parts = crossover_parts(
        parent1.parts, parent2.parts, rng, free_hill,
    )

    for child_parts in [child1_parts, child2_parts]:
        child_parts = _ensure_scaffold_parts(child_parts, rng, platform, free_hill)
        child_parts = mutate_parts(
            child_parts, rng, rate=mutation_rate, free_hill=free_hill,
            relocate_hill=relocate_hill,
        )
        child_parts = _ensure_scaffold_parts(child_parts, rng, platform, free_hill)

        child = Individual(segments=flatten_parts(child_parts), parts=child_parts)
        child.fitness = fitness_fn.evaluate(child.segments)
        offspring.append(child)

    return offspring


# How much less often the worst individual is sampled than the best, when
# oracle calibration is enabled -- both count against the same call budget.
_ORACLE_WORST_SAMPLE_EVERY = 3


def _default_oracle_scorer(segments: list[int]) -> Any:
    """Lazily import the real oracle so this module stays importable with no
    OpenRCT2 install, mirroring `rct2.benchmark`'s `_oracle_scorer`."""
    from rct2.oracle import score_track

    return score_track(segments)


def _sample_oracle_calibration_one(
    role: str,
    gen: int,
    rng_seed: Optional[int],
    segments: list[int],
    scorer: Callable[[list[int]], Any],
    log_writer: Callable[[Any], None],
) -> None:
    """Score one track and log the result, never raising.

    A scorer exception becomes a synthetic `oracle_error` record instead of
    propagating; a log-writer exception is dropped, since there is nowhere
    left to report it.
    """
    try:
        result = scorer(segments)
        record = CalibrationRecord.from_oracle_result(role, gen, rng_seed, segments, result)
    except Exception as exc:
        record = CalibrationRecord.oracle_error(role, gen, rng_seed, segments, exc)

    try:
        log_writer(record)
    except Exception as exc:
        print(
            f"oracle calibration: failed to write log record (gen={gen}, role={role}): {exc}",
            file=sys.stderr,
        )


def _maybe_sample_oracle_calibration(
    gen: int,
    best: Optional[Individual],
    valid_individuals: list[Individual],
    interval: int,
    max_calls: int,
    calls_so_far: int,
    rng_seed: Optional[int],
    scorer: Callable[[list[int]], Any],
    log_writer: Callable[[Any], None],
) -> int:
    """Sample the best (and, less often, the worst valid) individual against
    the oracle for calibration. Purely observational: takes the generation's
    already-computed best individual and valid-individual list rather than
    recomputing either, and returns the updated call count without mutating
    anything the GA loop depends on.
    """
    if calls_so_far >= max_calls or gen % interval != 0:
        return calls_so_far

    if best is not None:
        _sample_oracle_calibration_one("best", gen, rng_seed, best.segments, scorer, log_writer)
        calls_so_far += 1

    tick = gen // interval
    if calls_so_far < max_calls and tick % _ORACLE_WORST_SAMPLE_EVERY == 0 and valid_individuals:
        worst = min(valid_individuals, key=lambda ind: ind.fitness)
        _sample_oracle_calibration_one("worst", gen, rng_seed, worst.segments, scorer, log_writer)
        calls_so_far += 1

    return calls_so_far


def evolve_parts(
    seed: list[int],
    rng: random.Random,
    fitness_fn: Optional[FitnessFunction] = None,
    population_size: int = 50,
    generations: int = 100,
    mutation_rate: float = 0.1,
    elitism: int = 2,
    tournament_size: int = 3,
    progress_callback: Optional[Callable[[int, Population], None]] = None,
    oracle_interval: Optional[int] = None,
    oracle_max_calls: int = 0,
    oracle_rng_seed: Optional[int] = None,
    oracle_scorer: Optional[Callable[[list[int]], Any]] = None,
    oracle_log_writer: Optional[Callable[[Any], None]] = None,
    stop_check: Optional[Callable[[], bool]] = None,
    free_hill: bool = True,
    relocate_hill: bool = False,
) -> EvolutionStats:
    """Part-based counterpart to `evolve`.

    Same genetic algorithm loop, but genomes are lists of parts (a single
    piece or a whole pre-built run) instead of a flat list of segments, so
    crossover and mutation can never split a run apart. See
    docs/research-plan.md for why that matters.

    Seed with `generate.create_hill_circuit()`, not `create_simple_circuit()`.
    Every genome here carries exactly one lift hill, and a hill is a straight
    run of 8 or more tiles, so inserting one into the flat oval displaces its
    end further than `repair_circuit` can walk back and leaves every descendant
    open. Seeded correctly this run improves; seeded with the flat oval it does
    not, by a wide margin.

    Args:
        seed: Initial track segment list to evolve from (flat, same as
            evolve()). Should already close with a lift hill in it.
        rng: Random number generator for reproducible runs
        fitness_fn: Fitness evaluation function (defaults to ProxyFitness)
        population_size: Number of individuals in population
        generations: Number of evolution generations
        mutation_rate: Probability of mutation per part
        elitism: Number of best individuals to preserve each generation
        tournament_size: Number of candidates for tournament selection
        progress_callback: Optional callback(generation, population) for progress
        oracle_interval: When set, sample the best individual against the
            real oracle every this many generations, purely for calibration
            logging -- never affects fitness, selection, or output. None
            (the default) disables calibration sampling entirely.
        oracle_max_calls: Hard cap on total oracle calls this run; reaching
            it stops sampling for the rest of the run.
        oracle_rng_seed: The run's RNG seed, stamped on each log record so
            multiple runs can share one log file. Purely a label -- does not
            affect this function's own randomness.
        oracle_scorer: Callable(segments) -> OracleResult-shaped object,
            injectable for testing. Defaults to `rct2.oracle.score_track`,
            imported lazily so this module stays importable with no
            OpenRCT2 install.
        oracle_log_writer: Callable(CalibrationRecord) -> None. Required
            when `oracle_interval` is set -- the log path is the caller's
            decision, not something this function invents.
        stop_check: Optional callable consulted once per generation, right
            after the progress callback. When it returns True the run ends
            there and returns the best of the current population, with
            `generations` set to the number of generations actually bred.
        free_hill: When True (the default) the hill may sit anywhere after
            the station and the search can move it. When False it stays pinned
            at the slot right after the station.
        relocate_hill: Also let mutation move the hill to another slot. Meant
            for runs with a site: it fits tight sites that nothing else does,
            and costs ordinary rides some quality (see `mutate_parts`).

    Returns:
        EvolutionStats with best individual and history
    """
    if fitness_fn is None:
        fitness_fn = ProxyFitness()
    if oracle_interval and oracle_log_writer is None:
        raise ValueError("oracle_log_writer is required when oracle_interval is set")
    if oracle_interval and oracle_max_calls <= 0:
        raise ValueError("oracle_max_calls must be > 0 when oracle_interval is set")

    platform = station_length(seed) or DEFAULT_STATION_LENGTH
    seed_parts = _ensure_scaffold_parts(
        segments_to_parts(_ensure_station(seed, platform)), rng, platform, free_hill
    )
    population = _create_initial_population_parts(
        seed_parts, population_size, fitness_fn, rng, platform, free_hill, relocate_hill
    )

    fitness_history = []
    valid_ratio_history = []
    oracle_calls_made = 0
    generations_run = generations

    for gen in range(generations):
        best = population.best()
        if best:
            fitness_history.append(best.fitness)
        valid_individuals = [ind for ind in population.individuals if ind.is_valid()]
        valid_ratio_history.append(
            len(valid_individuals) / len(population.individuals)
            if population.individuals else 0.0
        )

        if progress_callback:
            progress_callback(gen, population)

        if stop_check is not None and stop_check():
            generations_run = gen
            break

        if oracle_interval:
            scorer = oracle_scorer or _default_oracle_scorer
            oracle_calls_made = _maybe_sample_oracle_calibration(
                gen, best, valid_individuals, oracle_interval, oracle_max_calls,
                oracle_calls_made, oracle_rng_seed, scorer, oracle_log_writer,
            )

        population.individuals.sort(key=lambda ind: ind.fitness, reverse=True)

        next_gen = []
        next_gen.extend(population.individuals[:elitism])

        while len(next_gen) < population_size:
            parent1 = _tournament_select(population, rng, tournament_size)
            parent2 = _tournament_select(population, rng, tournament_size)
            offspring = _create_offspring_parts(
                parent1, parent2, mutation_rate, fitness_fn, rng, platform, free_hill,
                relocate_hill,
            )
            next_gen.extend(offspring)

        next_gen = next_gen[:population_size]
        population = Population(individuals=next_gen)

    best = population.best()
    return EvolutionStats(
        generations=generations_run,
        best_fitness=best.fitness if best else 0.0,
        best_individual=best if best else Individual(segments=seed, parts=seed_parts),
        fitness_history=fitness_history,
        valid_ratio_history=valid_ratio_history,
    )
