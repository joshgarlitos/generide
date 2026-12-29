"""Construction rules shared by generation, fitness, and evolution.

Buildability versus completability
----------------------------------
`validate_construction` answers "would the game reject this track?" It does not
answer "would a train get around it?" Those are different questions, and this
module deliberately only owns the first.

`create_simple_circuit()` is the proof: a flat, liftless 8-segment loop that
OpenRCT2 will happily let you build, and that no train can run. It is valid
here, and `rct2.physics.simulate` reports it stalling at segment 5. Both are
right. Folding a stall check into `.valid` would make the project's own seed
track invalid and start every evolution run from an illegal individual.

So completability lives in `energy_stall_index` below, outside `.valid`, for
callers that must stay physics-free. `rct2.physics.simulate` remains the
authority; `energy_stall_index` is a cheap conservative screen that agrees with
it on where a train dies. `physics` imports this module, so the dependency
cannot run the other way — `tests/test_construction.py` pins the shared
constants against `physics` instead, so the two models cannot drift apart
silently.
"""

from dataclasses import dataclass
from typing import Optional, Set, Tuple

from rct2.coasting import (
    CAR_MASS,
    DEFAULT_TRAIN_CARS,
    HEIGHT_UNIT_M,
    LIFT_SPEED_MS,
    MIN_SPEED_MS,
    coast,
    segment_length,
)
from rct2.geometry import Position, ValidationIssue, ValidationResult, is_closed_circuit, validate_track
from rct2.segments import SEGMENTS


SLOPE_TRANSITIONS = {
    0x04: ("up", "up"), 0x05: ("steep_up", "steep_up"),
    0x06: ("flat", "up"), 0x07: ("up", "steep_up"),
    0x08: ("steep_up", "up"), 0x09: ("up", "flat"),
    0x0A: ("down", "down"), 0x0B: ("steep_down", "steep_down"),
    0x0C: ("flat", "down"), 0x0D: ("down", "steep_down"),
    0x0E: ("steep_down", "down"), 0x0F: ("down", "flat"),
    0x18: ("flat", "up"), 0x19: ("flat", "up"),
    0x1A: ("up", "flat"), 0x1B: ("up", "flat"),
    0x1C: ("flat", "down"), 0x1D: ("flat", "down"),
    0x1E: ("down", "flat"), 0x1F: ("down", "flat"),
    0x22: ("up", "up"), 0x23: ("up", "up"),
    0x24: ("down", "down"), 0x25: ("down", "down"),
}

FLAT_ONLY_SEGMENTS = {
    0x00, 0x10, 0x11, 0x2A, 0x2B, 0x16, 0x17, 0x2C, 0x2D,
    0x12, 0x13, 0x14, 0x15, 0x20, 0x21, 0x63, 0xD8,
    0x5A, 0x5E, 0x01, 0x02, 0x03,
}

BANK_TRANSITIONS = {
    0x12: ("flat", "left"), 0x13: ("flat", "right"),
    0x14: ("left", "flat"), 0x15: ("right", "flat"),
    0x20: ("left", "left"), 0x21: ("right", "right"),
    0x16: ("left", "left"), 0x17: ("right", "right"),
    0x2C: ("left", "left"), 0x2D: ("right", "right"),
    0x18: ("left", "flat"), 0x19: ("right", "flat"),
    0x1A: ("flat", "left"), 0x1B: ("flat", "right"),
    0x1C: ("left", "flat"), 0x1D: ("right", "flat"),
    0x1E: ("flat", "left"), 0x1F: ("flat", "right"),
}

FLAT_BANK_SEGMENTS = {
    0x00, 0x10, 0x11, 0x2A, 0x2B,
    0x04, 0x05, 0x06, 0x07, 0x08, 0x09,
    0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F,
    0x63, 0xD8, 0x01, 0x02, 0x03,
}

CHAIN_LIFT_SEGMENTS = {0x04, 0x05, 0x06, 0x07, 0x08, 0x09}

# Which of those a chain lift may actually occupy. The Mine Train's lift tops
# out at 25 degrees, so putting one on a 60-degree piece (0x05, or either of
# the 0x07/0x08 transitions into and out of it) gets "Too steep for lift hill"
# and the game refuses to build the ride at all.
#
# Learned the hard way, from the game's own error dialog, after a generated
# ride passed every check here and then would not place. The headless oracle
# did not catch it either: it builds track without ever setting the chain lift
# flag, so no lift rule can fire there. See docs/devlog.md (2026-08-16).
LIFT_CAPABLE_SEGMENTS = {0x04, 0x06, 0x09}
FRICTION_PER_SEGMENT = 0.1

# Station pieces drive the train, exactly as a chain lift does.
STATION_SEGMENTS = {0x01, 0x02, 0x03}

BEGIN_STATION = 0x02
END_STATION = 0x01
MIDDLE_STATION = 0x03
BLOCK_BRAKE = 0xD8

# A platform is BEGIN, then middle pieces, then END. Two tiles is the shortest
# the format expresses, but it is degenerate: the game reserves station
# footprint with no middle piece to render on it, which shows up in-game as a
# bare tile beside the platform. Real rides use middles — the Mine Train
# fixture's station is BEGIN, MIDDLE, MIDDLE, END.
DEFAULT_STATION_LENGTH = 6
MIN_STATION_LENGTH = 2


def build_station(length: int = DEFAULT_STATION_LENGTH) -> list[int]:
    """Return the station pieces for a platform `length` tiles long.

    Args:
        length: Number of station tiles, at least MIN_STATION_LENGTH.

    Raises:
        ValueError: If length is below MIN_STATION_LENGTH.
    """
    if length < MIN_STATION_LENGTH:
        raise ValueError(
            f"station length must be at least {MIN_STATION_LENGTH}, got {length}"
        )
    return [BEGIN_STATION] + [MIDDLE_STATION] * (length - 2) + [END_STATION]


def station_length(segments: list[int]) -> int:
    """Length of the leading station run, or 0 if the track has no valid one.

    Only counts a well-formed platform: BEGIN, then zero or more middles, then
    END. Anything else returns 0, including a track that opens with a middle
    piece or never closes the platform with an END.
    """
    if len(segments) < MIN_STATION_LENGTH or segments[0] != BEGIN_STATION:
        return 0
    index = 1
    while index < len(segments) and segments[index] == MIDDLE_STATION:
        index += 1
    if index >= len(segments) or segments[index] != END_STATION:
        return 0
    return index + 1


# The game divides all three ratings when a ride's highest drop falls below
# this many height units (ratings.py's "requirement_drop_height"). Benchmarked
# tracks split cleanly on that line: the 3 of 25 ga_parts runs that cleared it
# scored 3.74-3.85, every run that missed it scored 1.9-2.1, and nothing
# landed between. See docs/devlog.md (2026-08-15).
DROP_HEIGHT_THRESHOLD = 8

# A hill climbs gently and drops steeply, which is not a stylistic choice on
# either half. The climb carries the chain lift, so it is restricted to the
# 25-degree pieces in LIFT_CAPABLE_SEGMENTS. The drop carries no lift and has
# no such limit, so it uses 60-degree pieces: they are more exciting, and they
# give the height back in fewer tiles. Tiles matter because a hill is a
# straight run that pushes the end of the track away from the station, and
# repair_circuit may only add 8 pieces to steer it home again.
#
# The smallest hill we build is 10, over the threshold above and the same
# height as the real Manic Miner's biggest drop.
MIN_HILL_HEIGHT = 10
MAX_HILL_HEIGHT = 26


def _drop_steps(height: int) -> tuple[int, int]:
    """Steep and gentle middle-piece counts making up a `height` descent.

    The drop is a fixed 10-unit frame (the entry, the two 25-to-60 transitions,
    and the exit) plus any number of 8-unit steep middles and 2-unit gentle
    ones, so `height` = 10 + 8*steep + 2*gentle.
    """
    remainder = height - MIN_HILL_HEIGHT
    steep = remainder // 8
    return steep, (remainder - 8 * steep) // 2


def build_hill(height: int = MIN_HILL_HEIGHT) -> list[int]:
    """Return one climb-then-drop sequence that clears `height` height units.

    The climb uses only pieces a chain lift is allowed to sit on, and the
    descent gives the whole height back without a single level piece breaking
    it up, so `physics.simulate` measures it as one drop of exactly `height`.

    The two halves are returned as one list on purpose: grouped into a single
    genome part they cannot be separated by crossover, which is what stops a
    tall drop from being assembled by luck and then cut apart. See
    docs/research-plan.md.

    Args:
        height: Height units to climb and then drop. Must be even and between
            MIN_HILL_HEIGHT and MAX_HILL_HEIGHT.

    Raises:
        ValueError: If height is odd or outside the supported range.
    """
    if not MIN_HILL_HEIGHT <= height <= MAX_HILL_HEIGHT:
        raise ValueError(
            f"hill height must be in [{MIN_HILL_HEIGHT}, {MAX_HILL_HEIGHT}], "
            f"got {height}"
        )
    if height % 2:
        raise ValueError(f"hill height must be even, got {height}")

    climb = [0x06] + [0x04] * (height // 2 - 1) + [0x09]
    steep, gentle = _drop_steps(height)
    drop = [0x0C, 0x0D] + [0x0B] * steep + [0x0E] + [0x0A] * gentle + [0x0F]
    return climb + drop


# Every hill the search can build, by its pieces, so recognising one is a lookup.
_HILL_HEIGHTS = {
    tuple(build_hill(height)): height
    for height in range(MIN_HILL_HEIGHT, MAX_HILL_HEIGHT + 1, 2)
}
_MIN_HILL_PIECES = min(len(pieces) for pieces in _HILL_HEIGHTS)


def hill_height(part: list[int]) -> int:
    """Height units a `build_hill` sequence climbs, or 0 if `part` isn't one."""
    if len(part) < _MIN_HILL_PIECES:
        return 0
    return _HILL_HEIGHTS.get(tuple(part), 0)


@dataclass(frozen=True)
class ConstructionResult:
    issues: tuple[ValidationIssue, ...]
    geometry: ValidationResult
    lift_indices: frozenset[int]

    @property
    def valid(self) -> bool:
        return not self.issues

    def count(self, code: str) -> int:
        return sum(issue.code == code for issue in self.issues)


def _step_slope(state: str, segment: int) -> Tuple[str, Optional[str]]:
    """Advance slope state by one segment.

    Returns (resulting_state, required_state) where required_state is None
    when the segment is unconstrained by slope (state passes through unchanged).
    """
    if segment in SLOPE_TRANSITIONS:
        required, resulting = SLOPE_TRANSITIONS[segment]
        return resulting, required
    if segment in FLAT_ONLY_SEGMENTS:
        return "flat", "flat"
    return state, None


def _step_bank(state: str, segment: int) -> Tuple[str, Optional[str]]:
    """Advance bank state by one segment.

    Returns (resulting_state, required_state) where required_state is None
    when the segment is unconstrained by banking (state passes through unchanged).
    """
    if segment in BANK_TRANSITIONS:
        required, resulting = BANK_TRANSITIONS[segment]
        return resulting, required
    if segment in FLAT_BANK_SEGMENTS:
        return "flat", "flat"
    return state, None


def slope_state_at(segments: list[int], position: Optional[int] = None) -> str:
    """Slope state after replaying segments[:position] (or the full list)."""
    state = "flat"
    for segment in segments[:position]:
        state, _ = _step_slope(state, segment)
    return state


def elevation_at(segments: list[int], position: Optional[int] = None) -> int:
    """Cumulative elevation, in RCT2 height units, after segments[:position].

    Lets a mutation know how much room is left before the floor without
    tracing full 3D geometry -- same replay-and-sum shape as slope_state_at.
    """
    elevation = 0
    for segment in segments[:position]:
        piece = SEGMENTS.get(segment)
        if piece is not None:
            elevation += piece.elevation_delta
    return elevation


def bank_state_at(segments: list[int], position: Optional[int] = None) -> str:
    """Bank state after replaying segments[:position] (or the full list)."""
    state = "flat"
    for segment in segments[:position]:
        state, _ = _step_bank(state, segment)
    return state


def legal_slope_segments(state: str) -> dict[int, str]:
    """Segments that can legally follow the given slope state, mapped to the
    resulting state each would produce."""
    return {
        segment: resulting
        for segment, (required, resulting) in SLOPE_TRANSITIONS.items()
        if required == state
    }


def legal_bank_segments(state: str) -> dict[int, str]:
    """Segments that can legally follow the given bank state, mapped to the
    resulting state each would produce."""
    return {
        segment: resulting
        for segment, (required, resulting) in BANK_TRANSITIONS.items()
        if required == state
    }


def _closing_path(state: str, legal_fn, excluded: Set[int]) -> list[int]:
    """Shortest sequence of non-excluded segments back to 'flat', via BFS."""
    if state == "flat":
        return []
    frontier = [(state, [])]
    visited = {state}
    while frontier:
        current_state, path = frontier.pop(0)
        for segment, resulting in legal_fn(current_state).items():
            if segment in excluded:
                continue
            next_path = path + [segment]
            if resulting == "flat":
                return next_path
            if resulting not in visited:
                visited.add(resulting)
                frontier.append((resulting, next_path))
    return []


def slope_closing_path(state: str) -> list[int]:
    """Shortest sequence of non-combo slope segments back to flat."""
    return _closing_path(state, legal_slope_segments, set(BANK_TRANSITIONS))


def bank_closing_path(state: str) -> list[int]:
    """Shortest sequence of non-combo bank segments back to flat."""
    return _closing_path(state, legal_bank_segments, set(SLOPE_TRANSITIONS))


def _slope_issues(segments: list[int]) -> list[ValidationIssue]:
    issues = []
    state = "flat"
    for index, segment in enumerate(segments):
        resulting, required = _step_slope(state, segment)
        if required is not None and state != required:
            reason = "flat track" if required == "flat" else f"slope {required}"
            issues.append(ValidationIssue(
                "slope_transition",
                f"segment {index} (0x{segment:02X}) requires {reason}, found {state}",
            ))
        state = resulting
    if state != "flat":
        issues.append(ValidationIssue(
            "slope_transition",
            f"track reconnects to the station with slope state {state}",
        ))
    return issues


def _bank_issues(segments: list[int]) -> list[ValidationIssue]:
    issues = []
    state = "flat"
    for index, segment in enumerate(segments):
        resulting, required = _step_bank(state, segment)
        if required is not None and state != required:
            reason = "unbanked track" if required == "flat" else f"bank {required}"
            issues.append(ValidationIssue(
                "bank_transition",
                f"segment {index} (0x{segment:02X}) requires {reason}, found {state}",
            ))
        state = resulting
    if state != "flat":
        issues.append(ValidationIssue(
            "bank_transition",
            f"track reconnects to the station with bank state {state}",
        ))
    return issues


def find_first_hill(segments: list[int]) -> Optional[Tuple[int, int]]:
    start = None
    for index, segment in enumerate(segments):
        if segment in CHAIN_LIFT_SEGMENTS:
            if start is None:
                start = index
        elif start is not None:
            return start, index
    return (start, len(segments)) if start is not None else None


def default_lift_indices(segments: list[int]) -> set[int]:
    first_hill = find_first_hill(segments)
    if first_hill is None:
        return set()
    return set(range(first_hill[0], first_hill[1]))


def block_brake_issues(
    segments: list[int], lift_indices: Optional[Set[int]] = None,
) -> list[ValidationIssue]:
    """Reject predecessor pieces forbidden in block-sectioned operation.

    Generide exports the Mine Train template's block-sectioned mode (34).
    OpenRCT2 calls RideCheckBlockBrakes only in block-sectioned modes:
    https://github.com/OpenRCT2/OpenRCT2/blob/c612ba8d7b553d73a06e63378368c52dc0709274/src/openrct2/ride/Ride.cpp#L2500-L2545
    It rejects a block brake immediately after an end station, another block
    brake, or a chain-lift piece (except curved lifts, not in our segment set).
    Ordinary brakes (0x63) are not block brakes. Only the supported straight
    block brake is modeled here; this isn't a rule for other operating modes.
    """
    if BLOCK_BRAKE not in segments:
        return []
    resolved = default_lift_indices(segments) if lift_indices is None else lift_indices
    issues = []
    for index, segment in enumerate(segments):
        if segment != BLOCK_BRAKE:
            continue
        if index == 0 and not is_closed_circuit(Position(), segments):
            continue
        previous_index = (index - 1) % len(segments)
        previous = segments[previous_index]
        if previous == END_STATION:
            reason = "an end station"
        elif previous == BLOCK_BRAKE:
            reason = "another block brake"
        elif previous_index in resolved:
            reason = "a chain-lift piece"
        else:
            continue
        issues.append(ValidationIssue(
            "block_brake_transition",
            f"segment {index} (block brake) directly follows {reason} "
            f"at segment {previous_index}",
        ))
    return issues


def check_first_hill_has_lift(segments: list[int], lift_indices: set[int]) -> bool:
    first_hill = find_first_hill(segments)
    if first_hill is None:
        return True
    start, end = first_hill
    return any(index in lift_indices for index in range(start, end))


def _lift_steepness_issues(
    segments: list[int], lift_indices: Set[int],
) -> list[ValidationIssue]:
    """Chain lift pieces the game would reject as too steep.

    The game refuses to build the whole ride, with "Too steep for lift hill",
    rather than quietly dropping the lift from those pieces.
    """
    return [
        ValidationIssue(
            "lift_too_steep",
            f"segment {index} carries the chain lift on a piece too steep "
            f"for it (0x{segments[index]:02X})",
        )
        for index in sorted(lift_indices)
        if index < len(segments)
        and segments[index] not in LIFT_CAPABLE_SEGMENTS
        and segments[index] not in STATION_SEGMENTS
    ]


def _energy_issues(segments: list[int], lift_indices: set[int]) -> list[ValidationIssue]:
    """Segments that climb higher than the lift could ever carry the train.

    This is the reachable-height check only. `available` floors at zero on
    purpose: that floor is what keeps this scoped to climbs, so a track sitting
    at or below the datum is never flagged here no matter how much friction has
    accumulated. Running out of speed on the flat is a different failure, and
    `energy_stall_index` owns it — see the module docstring.
    """
    issues = []
    elevation = 0
    powered_height = 0
    segments_since_lift = 0
    for index, segment in enumerate(segments):
        elevation += SEGMENTS.get(segment, SEGMENTS[0x00]).elevation_delta
        if index in lift_indices:
            powered_height = max(powered_height, elevation)
            segments_since_lift = 0
            continue
        segments_since_lift += 1
        available = max(0.0, powered_height - segments_since_lift * FRICTION_PER_SEGMENT)
        if elevation > available + 0.5:
            issues.append(ValidationIssue(
                "energy_shortfall",
                f"segment {index} reaches elevation {elevation:.1f} with only "
                f"{available:.1f} estimated energy available",
            ))
    return issues


def energy_stall_index(
    segments: list[int],
    lift_indices: Optional[Set[int]] = None,
    train_cars: int = DEFAULT_TRAIN_CARS,
) -> Optional[int]:
    """Index of the first segment where the train would run out of speed.

    Walks the track with `rct2.coasting`, the same speed walk `physics.trace`
    takes, so the two always name the same piece. Chain lift and station
    pieces drive the train, so they restore its speed instead of spending it.
    The train stalls once its speed falls below MIN_SPEED_MS.

    This is the cheap, physics-free route to that answer: it needs no ride
    statistics, only the speed. construction.py cannot import physics.py
    (physics depends on construction), which is why the walk lives in
    `rct2/coasting.py`. It is deliberately not part of `validate_construction`:
    a stalling track is still buildable.

    Unlike `_energy_issues`, nothing floors the budget at zero, so this catches
    a train dying on flat ground from accumulated drag as well as one that
    fails to crest a hill.

    Args:
        train_cars: Cars in the train. The squared term of the drag divides by
            the train's mass, so a shorter train stalls sooner.

    Returns:
        The index of the first stalling segment, or None if the train gets
        all the way around.
    """
    resolved = default_lift_indices(segments) if lift_indices is None else set(lift_indices)
    train_mass = train_cars * CAR_MASS
    speed = LIFT_SPEED_MS
    for index, segment_id in enumerate(segments):
        if index in resolved or segment_id in STATION_SEGMENTS:
            speed = max(speed, LIFT_SPEED_MS)
            continue
        segment = SEGMENTS.get(segment_id, SEGMENTS[0x00])
        speed = coast(
            speed, segment.elevation_delta * HEIGHT_UNIT_M,
            segment_length(segment).length_m, train_mass,
        )
        if speed < MIN_SPEED_MS:
            return index
    return None


def count_slope_violations(segments: list[int]) -> int:
    return len(_slope_issues(segments))


def count_bank_violations(segments: list[int]) -> int:
    return len(_bank_issues(segments))


def estimate_energy_violations(
    segments: list[int],
    lift_indices: Optional[Set[int]] = None,
) -> Tuple[int, bool]:
    resolved = default_lift_indices(segments) if lift_indices is None else set(lift_indices)
    return len(_energy_issues(segments, resolved)), check_first_hill_has_lift(segments, resolved)


# A floor no ride reaches, for when a site, not the flat datum, decides what is too low.
NO_MINIMUM_ELEVATION = -10**9


def validate_construction(
    segments: list[int],
    *,
    lift_indices: Optional[Set[int]] = None,
    max_width: Optional[int] = None,
    max_depth: Optional[int] = None,
    max_height: Optional[int] = None,
    min_elevation: int = 0,
) -> ConstructionResult:
    geometry = validate_track(
        Position(), segments,
        max_width=max_width,
        max_depth=max_depth,
        max_height=max_height,
        min_elevation=min_elevation,
    )
    resolved = default_lift_indices(segments) if lift_indices is None else set(lift_indices)
    issues = list(geometry.issues)
    issues.extend(_slope_issues(segments))
    issues.extend(_bank_issues(segments))
    issues.extend(block_brake_issues(segments, resolved))
    if not check_first_hill_has_lift(segments, resolved):
        issues.append(ValidationIssue("missing_chain_lift", "the first uphill section has no chain lift"))
    issues.extend(_lift_steepness_issues(segments, resolved))
    issues.extend(_energy_issues(segments, resolved))
    return ConstructionResult(tuple(issues), geometry, frozenset(resolved))


def validate_for_request(
    segments: list[int],
    *,
    site=None,
    max_width: Optional[int] = None,
    max_depth: Optional[int] = None,
) -> ConstructionResult:
    """Construction validity for a request: the site's space, or the footprint rectangle.

    With a site, the site decides what is too big or too low, so the width,
    depth and minimum-elevation checks are left out. Without one, this is
    `validate_construction` with the rectangle, unchanged.
    """
    if site is None:
        return validate_construction(segments, max_width=max_width, max_depth=max_depth)
    return validate_construction(segments, min_elevation=NO_MINIMUM_ELEVATION)
