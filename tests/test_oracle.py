"""Tests for the headless oracle's non-game-dependent parts."""

from rct2 import oracle, td6
from rct2.oracle import (
    TICKS_PER_SECOND,
    _build_plugin_source,
    _default_timeout_ticks,
    _assign_piece_indices,
    _parse_result,
    _parse_trace,
    _parse_trains,
    _parse_profile,
)


def test_parses_a_rated_result():
    result = _parse_result("'GENERIDE_RESULT|status=rated|E=652|I=498|N=310'")
    assert result.status == "rated"
    assert result.excitement == 6.52
    assert result.intensity == 4.98
    assert result.nausea == 3.10


def test_parses_a_failure_with_no_ratings():
    result = _parse_result("'GENERIDE_RESULT|status=timeout'")
    assert result.status == "timeout"
    assert result.excitement is None
    assert result.intensity is None
    assert result.nausea is None


def test_parses_a_failure_with_a_detail():
    # Real OpenRCT2 output wraps each line in quotes and an ANSI reset code,
    # e.g. "'GENERIDE_RESULT|status=placement_failed:piece_20_type_12'\x1b[0m".
    result = _parse_result(
        "'GENERIDE_RESULT|status=placement_failed:piece_20_type_12'\x1b[0m"
    )
    assert result.status == "placement_failed"
    assert result.detail == "piece_20_type_12"


def test_ignores_lines_without_a_result():
    assert _parse_result("'GENERIDE_PLACE|i=0|type=1|error=0|msg='") is None
    assert _parse_result("just some other output") is None


def test_plugin_source_embeds_the_segment_list_and_build_site():
    source = _build_plugin_source([0, 4, 4, 9], base_x_tile=100, base_y_tile=100,
                                   timeout_ticks=2000, level_radius=20)
    assert "[0, 4, 4, 9]" in source
    assert "BASE_X_TILE = 100" in source
    assert "BASE_Y_TILE = 100" in source
    assert "registerPlugin" in source


def test_the_timeout_budget_covers_a_real_ride():
    # The old flat 2000-tick default was 50s of game time against Manic
    # Miner's real 83s, so a ride that ran perfectly came back as a timeout.
    ride = td6.load("data/sample_rides/manic_miner_test.td6")
    segments = [e.segment_type for e in ride.elements]

    budget_seconds = _default_timeout_ticks(segments) / TICKS_PER_SECOND

    assert budget_seconds > 83


def test_the_timeout_budget_has_a_floor_for_short_tracks():
    # A stub too short to simulate must still get a usable budget rather than
    # a couple of seconds scaled off a near-zero ride time.
    assert _default_timeout_ticks([0x02, 0x01, 0x00]) >= 4000


def test_reads_back_the_train_configuration_the_game_actually_used():
    # Only actual car entities are trustworthy, not an echoed request.
    assert _parse_trains("'GENERIDE_TRAINS|numTrains=3|totalCars=12'") == (3, 4)
    assert _parse_trains("'GENERIDE_TRAINS|numTrains=3|carsPerTrain=4'") is None


def test_an_unreadable_train_configuration_is_not_a_number():
    assert _parse_trains("'GENERIDE_TRAINS|numTrains=-1|carsPerTrain=2'") is None
    assert _parse_trains("'GENERIDE_PLACE|i=0|type=1|error=0'") is None


# ---------------------------------------------------------------------------
# Which game binary score_track launches, and cleanup when it cannot.
# ---------------------------------------------------------------------------

import subprocess

import pytest


class _Launched(Exception):
    pass


def _capture_launch(monkeypatch):
    launched = []

    def fake_popen(argv, **kwargs):
        launched.append(argv)
        raise _Launched

    monkeypatch.setattr(oracle.subprocess, "Popen", fake_popen)
    return launched


def test_score_track_launches_the_overridden_binary(monkeypatch, tmp_path):
    monkeypatch.setenv("GENERIDE_OPENRCT2_BINARY", "/opt/games/OpenRCT2")
    launched = _capture_launch(monkeypatch)
    with pytest.raises(_Launched):
        oracle.score_track([0x02, 0x01])
    assert launched[0][0] == "/opt/games/OpenRCT2"


def test_score_track_defaults_to_the_mac_app_binary(monkeypatch):
    monkeypatch.delenv("GENERIDE_OPENRCT2_BINARY")
    launched = _capture_launch(monkeypatch)
    with pytest.raises(_Launched):
        oracle.score_track([0x02, 0x01])
    assert launched[0][0] == oracle.OPENRCT2_BINARY


def test_an_explicit_binary_argument_wins(monkeypatch):
    launched = _capture_launch(monkeypatch)
    with pytest.raises(_Launched):
        oracle.score_track([0x02, 0x01], binary="/elsewhere/OpenRCT2")
    assert launched[0][0] == "/elsewhere/OpenRCT2"


def test_a_failed_launch_removes_the_plugin_it_wrote(monkeypatch):
    # The conftest points the binary at a path that does not exist, so the
    # real Popen raises; the plugin written just before must not be left in
    # the game's plugin folder.
    with pytest.raises(FileNotFoundError):
        oracle.score_track([0x02, 0x01])
    assert oracle.PLUGIN_DIR.is_dir()
    assert list(oracle.PLUGIN_DIR.iterdir()) == []


# The game's per-tick car trace (U1 of the train-drag plan). The trace is how
# the simulator's speed model gets checked against the game's own, so the
# parser has to be exact about units: velocity and acceleration stay in the
# game's integer units and are converted only where they are compared.

def test_parses_a_trace_sample_keeping_the_games_units():
    sample = _parse_trace(
        "'GENERIDE_TRACE|t=655|v=777626|a=-353|mass=500|tt=0|prog=2"
        "|tx=3040|ty=3200|tz=148|z=148'\x1b[0m"
    )
    assert sample.tick == 655
    assert sample.velocity == 777626
    assert sample.acceleration == -353
    assert sample.mass == 500
    assert sample.track_type == 0
    assert (sample.track_x, sample.track_y, sample.track_z) == (3040, 3200, 148)


def test_a_trace_line_with_a_missing_field_is_skipped_not_a_crash():
    assert _parse_trace("'GENERIDE_TRACE|t=5|v=0'") is None
    assert _parse_trace("'GENERIDE_TRACE|t=5|v=undefined|a=0|mass=500|tt=1|prog=1|tx=1|ty=1|tz=1|z=1'") is None
    assert _parse_trace("'GENERIDE_STATS|maxSpeed=26'") is None


def test_the_plugin_only_logs_a_trace_when_asked():
    plain = _build_plugin_source([0, 4, 4, 9], 100, 100, 2000, 20)
    traced = _build_plugin_source([0, 4, 4, 9], 100, 100, 2000, 20, trace_every_ticks=5)
    assert "GENERIDE_TRACE" not in plain
    assert "GENERIDE_TRACE" in traced


def test_samples_are_matched_to_the_piece_the_car_is_on():
    placements = {0: (3200, 3200, 144, 2), 1: (3168, 3200, 144, 3), 2: (3136, 3200, 144, 3)}
    samples = [
        _parse_trace("'GENERIDE_TRACE|t=1|v=1|a=0|mass=500|tt=3|prog=1|tx=3136|ty=3200|tz=144|z=144'"),
        _parse_trace("'GENERIDE_TRACE|t=2|v=1|a=0|mass=500|tt=2|prog=1|tx=3200|ty=3200|tz=144|z=144'"),
    ]
    indexed = _assign_piece_indices(samples, placements)
    assert [s.piece_index for s in indexed] == [2, 0]


def test_a_sample_on_no_placed_piece_has_no_index():
    samples = [_parse_trace("'GENERIDE_TRACE|t=1|v=1|a=0|mass=500|tt=3|prog=1|tx=1|ty=1|tz=1|z=1'")]
    assert _assign_piece_indices(samples, {0: (3200, 3200, 144, 2)})[0].piece_index is None


def test_cars_per_train_is_read_from_the_cars_the_game_built():
    # The plugin echoes the cars it asked for, which the game ignores. The
    # count that matters is how many car entities exist per train, and train
    # mass (and so the speed-squared drag) depends on it.
    line = "'GENERIDE_TRAINS|numTrains=1|carsPerTrain=2|totalCars=7'"

    assert _parse_trains(line) == (1, 7)


def test_cars_per_train_divides_the_cars_across_the_trains():
    line = "'GENERIDE_TRAINS|numTrains=3|carsPerTrain=2|totalCars=12'"

    assert _parse_trains(line) == (3, 4)


def test_a_car_count_that_does_not_split_evenly_is_not_trusted():
    line = "'GENERIDE_TRAINS|numTrains=3|carsPerTrain=2|totalCars=10'"

    assert _parse_trains(line) is None


# A saved design loaded the normal way skips the game's check that a piece
# clears the ride's own earlier track (TrackPlaceAction's `_fromTrackDesign`),
# because a real coaster crosses itself. Placing pieces one at a time used to
# apply that check, so rides that load fine in the player's park came back as
# "in the way". `isFromTrackDesign` on the `trackplace` action switches it off.

def test_pieces_are_placed_the_way_a_loaded_design_places_them_by_default():
    source = _build_plugin_source([0, 4, 4, 9], 100, 100, 2000, 20)

    assert "isFromTrackDesign: true" in source


def test_the_stricter_piece_by_piece_check_can_be_asked_for():
    source = _build_plugin_source([0, 4, 4, 9], 100, 100, 2000, 20, from_track_design=False)

    assert "isFromTrackDesign: false" in source

def test_default_game_profile_matches_export_template():
    template = td6.load("data/sample_rides/manic_miner_test.td6")
    assert oracle.DEFAULT_OPERATING_MODE == template.operating_mode
    assert oracle.DEFAULT_LIFT_HILL_SPEED == template.circuits_and_lift_speed & 0x1f


def test_action_schema_and_order_match_game():
    source = _build_plugin_source([0, 4, 4, 9], 100, 100, 2000, 20)
    actions = [
        "'ridesetsetting', { ride: rideId, setting: 0, value: OPERATING_MODE }",
        "'ridesetsetting', { ride: rideId, setting: 8, value: LIFT_HILL_SPEED }",
        "'ridesetvehicle', { ride: rideId, type: 1, value: CARS_PER_TRAIN, colour: 0 }",
        "'ridesetvehicle', { ride: rideId, type: 0, value: NUM_TRAINS, colour: 0 }",
    ]
    offsets = [source.index(action) for action in actions]
    assert offsets == sorted(offsets)
    assert "configuration_failed:effective_profile_mismatch" in source


@pytest.mark.parametrize("line, expected", [
    ("'GENERIDE_PROFILE|mode=34|liftHillSpeed=5'", (34, 5)),
    ("'GENERIDE_PROFILE|mode=34|liftHillSpeed=undefined'", None),
    ("'GENERIDE_PROFILE|mode=34|liftHillSpeed=5.5'", None),
])
def test_profile_parses_effective_mode_and_speed(line, expected):
    assert _parse_profile(line) == expected


class _GameProcess:
    def __init__(self, lines):
        self.stdout = iter(lines)
    def kill(self):
        pass
    def wait(self):
        pass


@pytest.mark.parametrize("mode,speed,trains,total,expected", [
    (34, 5, 1, 2, "rated"),
    (34, 5, 3, 12, "configuration_failed"),
    (34, 5, 1, 7, "configuration_failed"),
    (0, 5, 1, 2, "configuration_failed"),
    (34, 4, 1, 2, "configuration_failed"),
    (None, None, 1, 2, "configuration_failed"),
    (34, 5, None, None, "configuration_failed"),
    (34, 5, 3, 10, "configuration_failed"),
])
def test_score_track_rejects_unverified_or_wrong_game_profile(
    mode, speed, trains, total, expected, monkeypatch
):
    lines = []
    if mode is not None:
        lines.append(f"GENERIDE_PROFILE|mode={mode}|liftHillSpeed={speed}")
    if trains is not None:
        lines.append(f"GENERIDE_TRAINS|numTrains={trains}|totalCars={total}")
    lines += [
        'GENERIDE_FIXTURE|tiles=56|baseHeight=16|baseZ=128',
        'GENERIDE_STATIONS|count=1|ids=0',
        'GENERIDE_ACCESS|{"stage":"verified","station":0,"is_exit":false}',
        'GENERIDE_ACCESS|{"stage":"verified","station":0,"is_exit":true}',
        'GENERIDE_ACCESS_COMPLETE|stations=0',
    ]
    lines += ["GENERIDE_STATS|maxSpeed=42", "GENERIDE_RESULT|status=rated|E=652|I=498|N=310"]
    monkeypatch.setattr(oracle.subprocess, "Popen", lambda *a, **kw: _GameProcess(lines))
    result = oracle.score_track([2, 1], timeout_ticks=2000)
    assert result.status == expected
    if expected == "rated":
        assert result.excitement == 6.52
        assert result.measurements.max_speed == 42
        assert (result.operating_mode, result.lift_hill_speed, result.num_trains, result.cars_per_train) == (34, 5, 1, 2)
    else:
        assert (result.excitement, result.intensity, result.nausea, result.measurements) == (None, None, None, None)


def test_configuration_failure_has_no_requested_settings_disguised_as_readback(monkeypatch):
    lines = ["GENERIDE_RESULT|status=configuration_failed:ridesetvehicle:action_rejected"]
    monkeypatch.setattr(oracle.subprocess, "Popen", lambda *a, **kw: _GameProcess(lines))
    result = oracle.score_track([2, 1], timeout_ticks=2000)
    assert result.status == "configuration_failed"
    assert (result.operating_mode, result.lift_hill_speed, result.num_trains, result.cars_per_train) == (None, None, None, None)

# Execute the generated station-search JavaScript, not a Python imitation.
# The fake API has the pinned game's read/write shape and supplies independent
# callback and tile state. OpenRCT2 integration separately checks that shape.
@pytest.mark.parametrize("scenario, expected", [
    ("different_tiles", "opened"),
    ("old_pair", "opened"),
    ("multiple", "opened"),
    ("refused", "failed"),
    ("stale", "failed"),
    ("ghost", "failed"),
    ("wrong_direction", "failed"),
    ("wrong_height", "failed"),
    ("wrong_ride", "failed"),
    ("missing_callback", "failed"),
    ("cleanup_fails", "failed"),
    ("no_station", "failed"),
])
def test_station_access_search_executes_generated_code(scenario, expected):
    import json
    import shutil
    node = shutil.which("node")
    if not node:
        pytest.skip("Node required for generated-JavaScript regression")
    source = _build_plugin_source([2, 1], 100, 100, 2000, 20)
    search = source[source.index("function startTest()"):source.index("function openRide()")]
    harness = r"""
const scenario = SCENARIO;
var rideId = 7;
var stationTiles = [{x:320, y:320}, {x:352, y:320}, {x:320, y:320}];
if (scenario === 'multiple') stationTiles.push({x:640,y:640},{x:672,y:640});
if (scenario === 'no_station') stationTiles = [];
const tiles = {};
const empty = () => ({x:-32768,y:-32768,z:0,direction:0});
function addStation(id, points) {
    for (const p of points) {
        tiles[p.x+','+p.y] = [{type:'track',ride:7,station:id,trackType:1,
                               baseZ:16,direction:0,isGhost:false}];
    }
    return {start:{x:points[0].x,y:points[0].y,z:16},length:points.length,
            entrance:empty(),exit:empty()};
}
const stations = [];
if (stationTiles.length) stations.push(addStation(0,stationTiles.slice(0,2)));
if (scenario === 'multiple') stations.push(addStation(1,stationTiles.slice(-2)));
var map = {size:{x:128,y:128}, getRide:()=>({stations}),
    getTile(x,y) { const elements=tiles[(x*32)+','+(y*32)]||[];
        return {elements,numElements:elements.length}; }};
var stationOrigin={x:320,y:320,z:16};
let outcome, attempts=0, removed=0, violation=false, timers=[];
var context = {setTimeout(cb) {timers.push(cb);},executeAction(name,p,cb) {
    attempts++;
    if (attempts>1000) throw Error('unbounded search');
    const s=stations[p.station], k=p.x+','+p.y, which=p.isExit?'exit':'entrance';
    const old=s[which];
    if(name==='rideentranceexitremove') {
        removed++;
        if(scenario==='cleanup_fails') {cb({error:1});return;}
        tiles[k]=(tiles[k]||[]).filter(e=>!(e.type==='entrance'&&e.ride===7&&e.station===p.station&&e.object===Number(p.isExit)));
        s[which]=empty(); cb({error:0});return;
    }
    if (name!=='rideentranceexitplace') throw Error(name);
    if(scenario==='missing_callback') return;
    const bx=p.station===1?640:320, by=p.station===1?640:320;
    const entranceOK=p.x===bx&&p.y===by+32&&p.direction===3;
    const exitOK=(scenario==='old_pair'||scenario==='multiple')
        ? p.x===bx&&p.y===by-32&&p.direction===1
        : p.x===bx+32&&p.y===by+32&&p.direction===3;
    if (old.x!==-32768) violation=true;
    if(scenario==='refused'||(!p.isExit&&!entranceOK)||(p.isExit&&!exitOK)) {
        cb({error:1,errorMessage:'blocked'});return;
    }
    if(scenario==='stale'){cb({error:0});return;}
    let v={x:p.x,y:p.y,z:16,direction:p.direction};
    if(scenario==='wrong_direction') v.direction=0;
    if(scenario==='wrong_height') v.z=24;
    s[which]=v;
    tiles[k]=[{type:'entrance',ride:scenario==='wrong_ride'?8:7,station:p.station,
        object:Number(p.isExit),baseZ:v.z,direction:v.direction,isGhost:scenario==='ghost'}];
    cb({error:0});
}};
function fail(reason){outcome='failed';}
function openRide(){outcome='opened';}
SEARCH
startTest();
while(timers.length&&!outcome) timers.shift()();
console.log('TEST_RESULT '+JSON.stringify({outcome,attempts,removed,violation}));
"""
    script = harness.replace("SCENARIO", json.dumps(scenario)).replace("SEARCH", search)
    run = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True)
    result = json.loads(next(line.removeprefix("TEST_RESULT ") for line in
                             run.stdout.splitlines() if line.startswith("TEST_RESULT ")))
    assert result["outcome"] == expected
    assert not result["violation"]
    if scenario == "different_tiles":
        assert result["removed"] > 0

def test_rated_result_without_verified_access_is_rejected(monkeypatch):
    lines = ["GENERIDE_PROFILE|mode=34|liftHillSpeed=5",
             "GENERIDE_TRAINS|numTrains=1|totalCars=2",
             "GENERIDE_RESULT|status=rated|E=652|I=498|N=310"]
    monkeypatch.setattr(oracle.subprocess, "Popen", lambda *a, **kw: _GameProcess(lines))
    result = oracle.score_track([2, 1], timeout_ticks=2000)
    assert result.status == "placement_failed"
    assert result.failure_stage == "station_access"
    assert result.excitement is None
    assert result.station_access_verified is False


def test_default_level_margin_covers_footprint_without_old_oversized_buffer():
    import inspect
    assert inspect.signature(oracle.score_track).parameters["level_radius"].default == 3
    ride = td6.load("data/sample_rides/manic_miner_test.td6")
    segments = [el.segment_type for el in ride.elements]
    assert all(0 < x < 127 and 0 < y < 127
               for x, y in oracle._tiles_to_level(segments, 100, 100))
