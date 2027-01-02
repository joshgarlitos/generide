"""Driver for the headless OpenRCT2 oracle.

Builds a segment list piece by piece in the real game, running headless, and
reads back the ratings the game itself computes. See docs/research-plan.md
and issue #42.

A plugin has no file I/O and cannot quit the game, so results travel over
stdout behind a GENERIDE_ prefix and this module owns killing the child
process. There is no isolated plugin directory available (--user-data-path
is rejected by the subcommands and OPENRCT2_USER_DATA_PATH is ignored), so
the generated plugin is written to the user's real OpenRCT2 plugin folder
for the duration of one run and removed afterward.
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional, Set

from rct2 import construction
from rct2.geometry import Position, occupied_tiles
from rct2.segments import SEGMENTS

OPENRCT2_BINARY = "/Applications/OpenRCT2 2.app/Contents/MacOS/OpenRCT2"
# Set this to point generide at an OpenRCT2 installed somewhere else. Read
# when a check runs, not at import, so the web UI and the CLI's calibration
# sampling both follow it.
BINARY_ENV = "GENERIDE_OPENRCT2_BINARY"
PLUGIN_DIR = Path.home() / "Library/Application Support/OpenRCT2/plugin"
DEFAULT_PARK = Path.home() / "Library/Application Support/OpenRCT2/save/Forest Frontiers.park"

# The plugin API reports ratings x100 (652 -> 6.52). TD6 headers use x10.
# Mixing these up gives a silent 10x error -- see docs/headless-oracle-spike.md.
RATING_SCALE = 100

MINE_TRAIN_RIDE_TYPE = 17
# Match the exported Mine Train template: continuous circuit block-sectioned
# mode, lift speed 5. The game need not choose these defaults for a new ride.
DEFAULT_OPERATING_MODE = 34
DEFAULT_LIFT_HILL_SPEED = 5
# Manic Miner's dat_data identifies its vehicle as "AMT1", which OpenRCT2's
# legacy object-name mapping (src/openrct2/park/Legacy.cpp) resolves to
# rct2.ride.amt1 -- not the generic rct1 mine train object this used to
# reference. A mismatched vehicle can have a different clearance height,
# turning crossings that are fine in the real ride into false collisions.
MINE_TRAIN_OBJECT_IDENTIFIER = "rct2.ride.amt1"

# trackPlaceFlags bit that marks a piece as carrying the chain lift. Confirmed
# by querying the game: with this set, the 60-degree climb pieces come back
# "Too steep for lift hill" (the Mine Train's lift tops out at 25 degrees) and
# without it the same pieces place fine. Before this existed the oracle placed
# every piece with flags 0, so no track it built had a lift at all, no train
# had power to climb, and no lift rule could ever fire. See docs/devlog.md
# (2026-08-16).
TRACK_PLACE_FLAG_CHAIN_LIFT = 1

# Speed the game's own brake pieces are set to, in the units trackplace takes.
# The oracle used to pass 0, which is not what an exported design carries, so
# any track with brakes behaved differently here than in the player's game.
DEFAULT_BRAKE_SPEED = 30

# The ride is treated as stalled once *no* car on it has moved for this many
# consecutive ticks. Generous on purpose: with several trains, some sit at the
# station loading for a long stretch while another runs, and a full circuit
# takes a while. Only total stillness counts.
STALL_TICKS = 1200

# Default wall-clock kill switch for one score_track() call. Callers that
# estimate a run's worst-case added time from oracle_max_calls (e.g. the
# --oracle-calibrate CLI flag) should multiply by this constant rather than
# hardcoding the number, so the two stay in sync.
DEFAULT_PROCESS_TIMEOUT_S = 90.0
# Grow the exact occupied footprint rather than a 20-tile box around it.
DEFAULT_LEVEL_MARGIN = 3

# Pieces are placed the way the game places a loaded design. This module places
# a ride one piece at a time through the scripting API's `trackplace` action,
# which by default checks vertical clearance against the ride's *own*
# already-placed track the same as against anyone else's. Loading a saved .td6
# through the construction window does not: TrackPlaceAction takes a
# `_fromTrackDesign` flag that makes its clearance check ignore the ride under
# construction (`ignoreRideId = _fromTrackDesign ? _rideIndex : RideId::GetNull()`
# in src/openrct2/actions/track/TrackPlaceAction.cpp), because a real coaster
# routinely crosses itself.
#
# Until 2026-10-25 this module sent the flag as false and came back with
# "Mine Train Coaster 1 in the way" for any ride that crosses itself within 3
# height units (docs/devlog.md, 2026-08-29, which concluded the API did not
# expose the flag). It does: `isFromTrackDesign` on the action. With it true,
# the evolved ride that failed on piece 53 builds and runs, and rides that
# built before rate identically (seed circuit 0.54/0.64/0.43, an 80-piece ride
# 5.58/7.08/4.66, with the flag on and off). `from_track_design=False` keeps the
# stricter check for anyone who wants it.


@dataclass(frozen=True)
class RideMeasurements:
    """The game's own measurement of the stats `physics.py` estimates.

    Read off the ride after its test lap, so these are ground truth for
    calibration rather than another model's opinion. See docs/research-plan.md
    ("Feed the game's answers back into the fast model").
    """

    highest_drop_height: Optional[int] = None
    num_drops: Optional[int] = None
    num_lift_hills: Optional[int] = None
    max_speed: Optional[float] = None
    average_speed: Optional[float] = None
    ride_length: Optional[float] = None
    ride_time: Optional[float] = None
    total_air_time: Optional[float] = None
    max_positive_vertical_gs: Optional[float] = None
    max_negative_vertical_gs: Optional[float] = None
    max_lateral_gs: Optional[float] = None


@dataclass(frozen=True)
class TraceSample:
    """One reading of the lead car during the test lap.

    Velocity and acceleration stay in the game's integer units (65536 per
    m/s in the simulator's convention, see rct2/physics.py) so a trace can be
    compared with the game's own formula without a conversion in the way.
    `piece_index` says which piece of the submitted track the car was on; the
    game reports a track type and tile, not an index, so it is filled in
    afterwards from where each piece was placed.
    """

    tick: int
    velocity: int
    acceleration: int
    mass: int
    track_type: int
    progress: int
    track_x: int
    track_y: int
    track_z: int
    z: int
    piece_index: Optional[int] = None


@dataclass(frozen=True)
class OracleResult:
    excitement: Optional[float]
    intensity: Optional[float]
    nausea: Optional[float]
    status: str  # "rated" | "stalled" | "timeout" | "placement_failed" | "configuration_failed"
    detail: str = ""
    # Where a stalled train stopped, so a failure names a piece rather than
    # just reporting that nothing happened.
    stalled_at_index: Optional[int] = None
    stalled_at_type: Optional[int] = None
    measurements: Optional[RideMeasurements] = None
    # Observed game state, never the requested settings when readback is absent.
    num_trains: Optional[int] = None
    cars_per_train: Optional[int] = None
    operating_mode: Optional[int] = None
    lift_hill_speed: Optional[int] = None
    # Only filled when score_track is asked for a trace.
    trace: tuple[TraceSample, ...] = ()
    # The game reports every attempted access action and verified access tile.
    access_checks: tuple[dict, ...] = ()
    station_access_verified: Optional[bool] = None
    failure_stage: Optional[str] = None


def _joint_heights(segments: list[int]) -> list[int]:
    """Height of each piece's entry joint above the station, in game z-units.

    The game works in 8 z-units per height unit. Our elevation table agrees
    with the game's own `beginZ`/`endZ` figures on all 46 pieces we define
    (verified 2026-08-16), which is what makes it safe to drive placement from
    here rather than inferring heights from the game as pieces go down.
    """
    Z_PER_HEIGHT_UNIT = 8
    heights = []
    elevation = 0
    for segment in segments:
        heights.append(elevation * Z_PER_HEIGHT_UNIT)
        elevation += SEGMENTS.get(segment, SEGMENTS[0x00]).elevation_delta
    return heights


def _tiles_to_level(
    segments: list[int], base_x_tile: int, base_y_tile: int, margin: int = DEFAULT_LEVEL_MARGIN,
) -> list[list[int]]:
    """Tiles the track covers, plus `margin`, in tile coordinates.

    Flattening only what the ride needs keeps this to a few hundred game
    actions instead of the thousands a square big enough for a 30-tile ride
    would take. Heading 0 advances -x in the game, which is why x is negated.
    """
    covered = set()
    for tile in occupied_tiles(Position(), segments):
        # Our tracer's forward axis is +y and the game's heading 0 advances
        # -x, so the two frames are a quarter turn apart. Verified against
        # real placement coordinates: piece 100 of a 110-piece ride sits at
        # our (-7, 3) and the game put it on tile (97, 93).
        covered.add((base_x_tile - tile.y, base_y_tile + tile.x))
    grown = set()
    for x, y in covered:
        for dx in range(-margin, margin + 1):
            for dy in range(-margin, margin + 1):
                grown.add((x + dx, y + dy))
    return sorted([x, y] for x, y in grown)


def _build_plugin_source(
    segments: list[int],
    base_x_tile: int,
    base_y_tile: int,
    timeout_ticks: int,
    level_radius: int,
    lift_indices: Optional[Set[int]] = None,
    brake_speed: int = DEFAULT_BRAKE_SPEED,
    num_trains: int = 1,
    cars_per_train: int = 2,
    trace_every_ticks: Optional[int] = None,
    from_track_design: bool = True,
    operating_mode: int = DEFAULT_OPERATING_MODE,
    lift_hill_speed: int = DEFAULT_LIFT_HILL_SPEED,
) -> str:
    """Generate the JS plugin that builds one track and reports its rating.

    Positions are not precomputed in Python. An earlier version traced them
    with `rct2.geometry.trace_track`, our own model of piece displacement,
    and it disagreed with the game: a turn placed right after a straight
    piece collided with the ride's own track, because our forward/right/
    direction convention for that piece doesn't match the game's. Confirmed
    by testing the same piece as the very first element of a ride, where it
    placed without error.

    Instead, after each successful placement, the plugin asks the game
    itself where the next piece goes via `map.getTrackIterator(...)
    .nextPosition` -- the same lookup OpenRCT2's own construction UI uses.
    Python still supplies which piece type comes next (the genome); the game
    supplies where. `elementIndex` for the iterator is the position within
    the tile's *raw* element array (surface is usually index 0), and the
    location argument must be raw game coordinates (32 units per tile), not
    tile indices -- both confirmed by testing, since `map.getTile`'s doc
    comment says "tile coordinates" but `getTrackIterator`'s location turned
    out to need raw units to return anything but null.

    `nextPosition` reports the height of the *connection point* between two
    pieces, but `trackplace` takes the piece's *base* height. Those differ by
    the piece's own `beginZ` whenever it is not a whole 16-unit step, so the
    plugin subtracts `beginZ %% 16`, read from the game's own segment table.

    An earlier version instead retried at height +8 whenever placement failed
    with "Invalid height!", on the theory that there are only two alignments
    so one retry must find it. The retry does succeed, and it is wrong: the
    next position is then read from the shifted piece, so every retry raises
    the whole remainder of the track by 8 and the error compounds. A track
    with three such pieces came out 24 units high at the end, closed nowhere
    near its station, and the oracle reported it as "not a complete circuit"
    -- a track that closes perfectly well in the game when a player places it.
    The retry is kept only as a fallback, and it logs GENERIDE_WARN when it
    fires, because it firing now means the offset rule missed a case.

    Note `startsHalfHeightUp` looks like it should predict which pieces need
    the offset and does not: 0x0F has the flag false and still needs it, while
    0x04 has it true and does not. `beginZ %% 16` matched every piece tested.

    `lift_indices` marks which pieces carry the chain lift, and those are
    placed with TRACK_PLACE_FLAG_CHAIN_LIFT. Getting this wrong in either
    direction hides real failures: with no lift at all (what this did before)
    the train has no power and every rating is for a ride that could not run,
    and with a lift on too steep a piece the game refuses the whole ride with
    "Too steep for lift hill". Both were confirmed against the game rather
    than reasoned about -- see docs/devlog.md (2026-08-16).

    After the ride opens, every car is polled each tick. A train whose
    position stops changing for STALL_TICKS is reported as stalled, along with
    the piece it stopped on. Previously a stalled train and a slow game both
    came back as "timeout" with nothing to tell them apart.
    """
    return """
registerPlugin({
    name: 'generide-oracle', version: '1.0', authors: ['generide'],
    type: 'local', licence: 'MIT', targetApiVersion: 34,
    main: function () {
        context.paused = false;
        context.executeAction('gamesetspeed', { speed: 4 }, function () {});

        var segments = %(segments)s;
        var TIMEOUT_TICKS = %(timeout_ticks)d;
        var BASE_X_TILE = %(base_x_tile)d;
        var BASE_Y_TILE = %(base_y_tile)d;
        var LEVEL_TILES = %(level_tiles)s;
        var LIFT_INDICES = %(lift_indices)s;
        var BRAKE_SPEED = %(brake_speed)d;
        var NUM_TRAINS = %(num_trains)d;
        var CARS_PER_TRAIN = %(cars_per_train)d;
        var OPERATING_MODE = %(operating_mode)d;
        var LIFT_HILL_SPEED = %(lift_hill_speed)d;
        var STALL_TICKS = %(stall_ticks)d;
        var STATION_TILES = %(station_tiles)d;
        var JOINT_Z = %(joint_z)s;

        function fail(reason) {
            console.log('GENERIDE_RESULT|status=' + reason);
            console.log('GENERIDE_DONE');
        }

        // The game forbids construction on the outermost map tiles. Check
        // every land-leveling tile as well as the requested station origin.
        if (LEVEL_TILES.some(function (p) {
            return p[0] <= 0 || p[1] <= 0 || p[0] >= map.size.x-1 || p[1] >= map.size.y-1;
        }) || BASE_X_TILE <= 0 || BASE_Y_TILE <= 0 ||
             BASE_X_TILE >= map.size.x-1 || BASE_Y_TILE >= map.size.y-1) {
            fail('placement_failed:fixture_bounds'); return;
        }
        function surfaceAt(x, y) {
            var tile = map.getTile(x, y);
            return tile && tile.elements.filter(function (e) { return e.type === 'surface'; })[0];
        }
        var surface = surfaceAt(BASE_X_TILE, BASE_Y_TILE);
        if (!surface) { fail('placement_failed:fixture_no_surface'); return; }
        // Snapshot both before editing. Terrain actions take height steps,
        // while trackplace and joint elevations use world Z (8 per step).
        var groundHeight = surface.baseHeight;
        var groundZ = surface.baseZ;
        if (!Number.isInteger(groundHeight) || groundZ !== groundHeight * 8 || !LEVEL_TILES.length) {
            fail('placement_failed:fixture_invalid_height'); return;
        }

        // OpenRCT2 may queue actions. Verify the final footprint after the
        // last callback, never the old surface immediately after dispatch.
        var pending = LEVEL_TILES.length;
        var settled = false;
        var waitTicks = 0;
        var watchdog = context.subscribe('interval.tick', function () {
            if (++waitTicks >= 80) rejectFixture('timeout');
        });
        function rejectFixture(reason) {
            if (settled) return;
            settled = true;
            watchdog.dispose();
            fail('placement_failed:fixture_' + reason);
        }
        function level(p) {
            if (settled) return;
            context.executeAction('landsetheight', {
                x: p[0] * 32, y: p[1] * 32, height: groundHeight, style: 0,
            }, function (r) {
                if (settled) return;
                if (!r || r.error !== 0) {
                    rejectFixture('level_' + p.join('_') + '_error_' + (r && r.error));
                    return;
                }
                if (--pending === 0) verifyTerrain();
            });
        }
        LEVEL_TILES.forEach(level);

        function verifyTerrain() {
            for (var i = 0; i < LEVEL_TILES.length; i++) {
                var p = LEVEL_TILES[i];
                var actual = surfaceAt(p[0], p[1]);
                if (!actual || actual.baseHeight !== groundHeight ||
                        actual.baseZ !== groundZ || actual.slope !== 0) {
                    rejectFixture('readback_' + p.join('_')); return;
                }
            }
            settled = true;
            watchdog.dispose();
            console.log('GENERIDE_FIXTURE|tiles=' + LEVEL_TILES.length +
                        '|baseHeight=' + groundHeight + '|baseZ=' + groundZ);
            var obj = objectManager.load('%(object_id)s');
            if (!obj) { fail('placement_failed:no_object'); return; }
            context.executeAction('ridecreate', {
                rideType: %(ride_type)d, rideObject: obj.index, entranceObject: 0,
                colour1: 0, colour2: 0, inspectionInterval: 0,
            }, onRideCreated);
        }

        function onRideCreated(created) {
            if (created.error !== 0) { fail('placement_failed:ridecreate'); return; }
            var rideId = created.ride;
            var stationOrigin = { x: BASE_X_TILE * 32, y: BASE_Y_TILE * 32, z: groundZ };
            var cursor = { x: stationOrigin.x, y: stationOrigin.y, z: stationOrigin.z, direction: 0 };
            var stationTiles = [];
            placeNext(0);

            function trackSignature(tile) {
                // (type, baseZ) pairs identify every track element already
                // on the origin tile before we place the next piece, so we
                // can spot whichever one is new afterward -- see onPlaced.
                var sig = [];
                for (var e = 0; e < tile.numElements; e++) {
                    var el = tile.elements[e];
                    if (el.type === 'track') { sig.push(el.trackType + '@' + el.baseZ); }
                }
                return sig;
            }

            function placeNext(i) {
                if (i >= segments.length) { startTest(); return; }
                var trackType = segments[i];
                var before = trackSignature(map.getTile(cursor.x / 32, cursor.y / 32));
                // Height comes from Python, not from nextPosition.
                //
                // trackplace does not check that a piece joins the one before
                // it, so a wrong height is accepted silently and the track
                // quietly comes apart; the first symptom is a collision or
                // "Too high for supports" dozens of pieces later. Two attempts
                // to derive the base from nextPosition.z and the piece's own
                // beginZ both failed on some piece or other.
                //
                // JOINT_Z[i] is where the entry joint of piece i belongs,
                // computed in Python from the elevation table, which has been
                // checked against the game's own figures for all 46 pieces we
                // define. The base is that joint less the piece's beginZ,
                // which is how far its entry sits above its base. x, y and
                // direction still come from the game via nextPosition; only
                // height is ours.
                var geo = context.getTrackSegment(trackType);
                var jointZ = groundZ + JOINT_Z[i];
                placeAt(jointZ - (geo ? geo.beginZ : 0), false);

                function placeAt(z, isRetry) {
                    // LIFT_INDICES decides which pieces carry the chain lift.
                    // Placing with the wrong answer here is not cosmetic: no
                    // lift means no power to climb, and a lift on too steep a
                    // piece makes the game reject the whole ride.
                    var wantsLift = LIFT_INDICES.indexOf(i) !== -1;
                    context.executeAction('trackplace', {
                        x: cursor.x, y: cursor.y, z: z, direction: cursor.direction,
                        ride: rideId, trackType: trackType, rideType: %(ride_type)d,
                        brakeSpeed: BRAKE_SPEED, colour: 0, seatRotation: 4,
                        trackPlaceFlags: wantsLift ? %(lift_flag)d : 0,
                        isFromTrackDesign: %(from_track_design)s,
                    }, function (r) {
                        console.log('GENERIDE_PLACE|i=' + i + '|type=' + trackType + '|error=' + r.error +
                                    '|msg=' + (r.errorMessage || '') + '|x=' + cursor.x + '|y=' + cursor.y +
                                    '|z=' + z + '|d=' + cursor.direction + '|retry=' + isRetry +
                                    '|lift=' + wantsLift);
                        if (r.error !== 0) {
                            // Fallback only. The baseOffset above should make
                            // this unnecessary; before it existed, this retry
                            // was the primary mechanism and it silently bent
                            // every track upward, because the next position is
                            // read from the shifted piece and the error then
                            // accumulates for the rest of the ride. That is
                            // what made the oracle report "not a complete
                            // circuit" on tracks that close perfectly well.
                            if (!isRetry && r.errorMessage === 'Invalid height!') {
                                console.log('GENERIDE_WARN|unexpected_height_retry|i=' + i +
                                            '|type=' + trackType + '|baseOffset=' + baseOffset);
                                placeAt(z + 8, true);
                                return;
                            }
                            if (r.errorMessage && r.errorMessage.indexOf('in the way') !== -1) {
                                var ctile = map.getTile(cursor.x / 32, cursor.y / 32);
                                var cdump = 'GENERIDE_COLLIDE|i=' + i + '|wantZ=' + z + '|numElements=' + ctile.numElements;
                                for (var c = 0; c < ctile.numElements; c++) {
                                    var cel = ctile.elements[c];
                                    cdump += '|[' + c + ']type=' + cel.type + ',baseZ=' + cel.baseZ + ',clearanceZ=' + cel.clearanceZ;
                                }
                                console.log(cdump);
                            }
                            fail('placement_failed:piece_' + i + '_type_' + trackType);
                            return;
                        }
                        rememberIfStation(i);
                        onPlaced(i, before);
                    });
                }
            }

            function rememberIfStation(i) {
                // Station tiles are wherever they land, not wherever our own
                // station_length() thinks. On the real Manic Miner the
                // platform wraps past the end of the piece list, so that
                // function correctly reports zero and an earlier version was
                // left with a single candidate spot for the exit.
                var t = segments[i];
                if (t === 1 || t === 2 || t === 3) {
                    stationTiles.push({ x: cursor.x, y: cursor.y });
                }
            }

            function onPlaced(i, before) {
                if (i === segments.length - 1) { startTest(); return; }
                // Neither the tile's element order nor the height/type we
                // asked for is trustworthy for finding the piece we just
                // placed: land leveling reorders elements (surface ended up
                // after track on a leveled tile during development, the
                // opposite of an untouched tile); a piece that changes
                // height across its length stores the origin tile at a
                // different baseZ than the z we passed to trackplace (that
                // argument turned out to be the lowest point across the
                // whole footprint, confirmed by scanning every tile a
                // 5-tile descending turn touched); and an isolated station
                // segment gets silently normalized to a different station
                // sub-type by the game regardless of what we requested
                // (confirmed: a lone "begin station" placement came back
                // reading as "end station"). None of type, height, or
                // position survive as a reliable fingerprint on their own.
                // What's reliable: diff the origin tile's track elements
                // from just before this placement to just after -- whatever
                // is new is what we placed, whatever it turned out to be.
                var tile = map.getTile(cursor.x / 32, cursor.y / 32);
                var after = trackSignature(tile);
                var newSig = null;
                for (var s = 0; s < after.length; s++) {
                    if (before.indexOf(after[s]) === -1) { newSig = after[s]; break; }
                }
                var elementIndex = -1;
                if (newSig !== null) {
                    for (var e = 0; e < tile.numElements; e++) {
                        var el = tile.elements[e];
                        if (el.type === 'track' && (el.trackType + '@' + el.baseZ) === newSig) {
                            elementIndex = e;
                            cursor.z = el.baseZ;
                            break;
                        }
                    }
                }
                if (elementIndex === -1) {
                    fail('placement_failed:element_not_found_at_' + i);
                    return;
                }
                var it = map.getTrackIterator({ x: cursor.x, y: cursor.y }, elementIndex);
                if (!it || !it.nextPosition) {
                    fail('placement_failed:no_iterator_at_' + i);
                    return;
                }
                cursor = it.nextPosition;
                placeNext(i + 1);
            }

            function startTest() {
                // Station IDs and direction are read from the completed track,
                // not inferred from the order of pieces (a platform can wrap).
                var ride = map.getRide(rideId);
                var stationIds = [];
                var byStation = {};
                var finished = false;
                function stop(detail, status) {
                    if (finished) return;
                    finished = true;
                    fail((status || 'placement_failed') + ':station_access_' + detail);
                }
                function inMap(p) {
                    return p && Number.isInteger(p.x) && Number.isInteger(p.y) &&
                        p.x >= 0 && p.y >= 0 && p.x < map.size.x * 32 &&
                        p.y < map.size.y * 32 && p.x %% 32 === 0 && p.y %% 32 === 0;
                }
                function elements(p) {
                    return inMap(p) ? map.getTile(p.x / 32, p.y / 32).elements : [];
                }
                function access(stationId, isExit) {
                    var st = map.getRide(rideId).stations[stationId];
                    return st ? (isExit ? st.exit : st.entrance) : null;
                }
                function matchingElements(p, stationId, isExit) {
                    return elements(p).filter(function (e) {
                        // ScTileElement.object exposes entrance type (0/1).
                        return e.type === 'entrance' && e.ride === rideId &&
                            e.station === stationId && e.object === (isExit ? 1 : 0);
                    });
                }
                function verified(p, stationId, isExit) {
                    var actual = access(stationId, isExit);
                    return inMap(actual) && actual.x === p.x && actual.y === p.y &&
                        actual.z === p.z && actual.direction === p.direction &&
                        matchingElements(p, stationId, isExit).some(function (e) {
                            return !e.isGhost && e.baseZ === p.z && e.direction === p.direction;
                        });
                }
                function clearAt(p, stationId, isExit) {
                    return !inMap(access(stationId, isExit)) &&
                        matchingElements(p, stationId, isExit).length === 0;
                }
                function event(stage, stationId, p, isExit, r, detail) {
                    console.log('GENERIDE_ACCESS|' + JSON.stringify({
                        stage:stage, station:stationId, point:p, is_exit:isExit,
                        error:r ? r.error : null,
                        message:r ? r.errorMessage || '' : '',
                        detail:detail || ''
                    }));
                }
                function act(name, p, stationId, isExit, done) {
                    var settled = false;
                    var args = {x:p.x, y:p.y, ride:rideId, station:stationId, isExit:isExit};
                    if (name === 'rideentranceexitplace') args.direction = p.direction;
                    function abort(reason, status) {
                        if (settled || finished) return;
                        settled = true;
                        event(name, stationId, p, isExit, null, reason);
                        stop(reason, status);
                    }
                    try {
                        context.executeAction(name, args, function (r) {
                            if (settled || finished) return;
                            if (!r || !Number.isInteger(r.error)) {
                                abort('invalid_callback'); return;
                            }
                            settled = true;
                            event(name, stationId, p, isExit, r);
                            done(r.error === 0);
                        });
                    } catch (e) {
                        // A synchronous callback may already have advanced the
                        // search. Abort on exceptions rather than hiding them.
                        event(name, stationId, p, isExit, null, String(e));
                        stop('action_exception');
                        return;
                    }
                    if (!settled) context.setTimeout(function () {
                        abort('callback_timeout', 'timeout');
                    }, 500);
                }
                for (var si = 0; si < ride.stations.length; si++) {
                    var st = ride.stations[si];
                    if (st && inMap(st.start) && st.length > 0) {
                        stationIds.push(si);
                        byStation[si] = [];
                    }
                }
                var seen = {};
                for (var i = 0; i < stationTiles.length; i++) {
                    var tile = stationTiles[i];
                    elements(tile).forEach(function (e) {
                        if (e.type !== 'track' || e.ride !== rideId || e.isGhost ||
                            [1,2,3].indexOf(e.trackType) === -1 ||
                            !byStation[e.station]) return;
                        var st = ride.stations[e.station];
                        if (e.baseZ !== st.start.z || !Number.isInteger(e.direction)) return;
                        var key = [e.station, tile.x, tile.y].join(':');
                        if (seen[key]) return;
                        seen[key] = true;
                        // Perpendicular sides point toward this platform tile.
                        // Direction 0/2 runs along x, 1/3 along y.
                        var sides = e.direction %% 2 === 0 ?
                            [{x:tile.x,y:tile.y+32,direction:3,z:e.baseZ},
                             {x:tile.x,y:tile.y-32,direction:1,z:e.baseZ}] :
                            [{x:tile.x+32,y:tile.y,direction:2,z:e.baseZ},
                             {x:tile.x-32,y:tile.y,direction:0,z:e.baseZ}];
                        byStation[e.station].push(sides.filter(inMap));
                    });
                }
                console.log('GENERIDE_STATIONS|count=' + stationIds.length +
                            '|ids=' + stationIds.join('.'));
                if (!stationIds.length) { stop('no_station'); return; }
                var accepted = [];
                fitStation(0);

                function fitStation(n) {
                    if (finished) return;
                    if (n >= stationIds.length) {
                        // Check all stations again; a later action must not
                        // silently invalidate an earlier station.
                        if (!accepted.every(function (p) {
                            return verified(p[0], p[2], false) && verified(p[1], p[2], true);
                        })) { stop('final_readback_mismatch'); return; }
                        console.log('GENERIDE_ACCESS_COMPLETE|stations=' + stationIds.join('.'));
                        finished = true;
                        openRide(); return;
                    }
                    var stationId = stationIds[n];
                    var groups = byStation[stationId];
                    var spots = [];
                    var pairs = [];
                    var pairKeys = {};
                    function pair(a,b) {
                        if (a.x === b.x && a.y === b.y) return;
                        var key = [a.x,a.y,a.direction,b.x,b.y,b.direction].join(':');
                        if (!pairKeys[key]) { pairKeys[key] = true; pairs.push([a,b]); }
                    }
                    groups.forEach(function (sides) {
                        if (sides.length === 2) { pair(sides[0],sides[1]); pair(sides[1],sides[0]); }
                        spots = spots.concat(sides);
                    });
                    spots.forEach(function (a) { spots.forEach(function (b) { pair(a,b); }); });
                    if (!pairs.length) { stop('no_candidates_station_' + stationId); return; }
                    tryPair(0);
                    function next(index) {
                        // Bound stack depth even for synchronous game callbacks.
                        context.setTimeout(function () { tryPair(index+1); }, 0);
                    }
                    function tryPair(index) {
                        if (finished) return;
                        if (index >= pairs.length) {
                            stop('no_legal_pair_station_' + stationId); return;
                        }
                        var p = pairs[index], a = p[0], b = p[1];
                        if (!clearAt(a,stationId,false) || !clearAt(b,stationId,true)) {
                            stop('unexpected_existing_access'); return;
                        }
                        act('rideentranceexitplace',a,stationId,false,function (ok) {
                            if (!ok) {
                                if (!clearAt(a,stationId,false)) stop('rejected_entrance_changed_state');
                                else next(index);
                                return;
                            }
                            if (!verified(a,stationId,false)) {
                                event('readback',stationId,a,false,null,'entrance_mismatch');
                                stop('entrance_readback_mismatch'); return;
                            }
                            act('rideentranceexitplace',b,stationId,true,function (okExit) {
                                if (okExit) {
                                    if (!verified(a,stationId,false) || !verified(b,stationId,true)) {
                                        event('readback',stationId,b,true,null,'pair_mismatch');
                                        stop('pair_readback_mismatch'); return;
                                    }
                                    event('verified',stationId,a,false,null);
                                    event('verified',stationId,b,true,null);
                                    accepted.push([a,b,stationId]);
                                    fitStation(n+1); return;
                                }
                                if (!clearAt(b,stationId,true)) {
                                    stop('rejected_exit_changed_state'); return;
                                }
                                act('rideentranceexitremove',a,stationId,false,function (removed) {
                                    if (!removed || !clearAt(a,stationId,false) ||
                                        !clearAt(b,stationId,true)) {
                                        stop('cleanup_failed'); return;
                                    }
                                    next(index);
                                });
                            });
                        });
                    }
                }
            }

            function openRide() {
                // Train count and cars per train change whether a ride
                // completes at all, since a long train has cars still climbing
                // while its front is already braking.
                //
                // The action schemas require numeric enum values and colour.
                // See OpenRCT2 RideSetVehicleAction and RideSetSettingAction
                // (f503f57). Set car count before train count. Never proceed
                // after an error, exception or missing callback.
                var steps = [
                    ['ridesetsetting', { ride: rideId, setting: 0, value: OPERATING_MODE }],
                    ['ridesetsetting', { ride: rideId, setting: 8, value: LIFT_HILL_SPEED }],
                    ['ridesetvehicle', { ride: rideId, type: 1, value: CARS_PER_TRAIN, colour: 0 }],
                    ['ridesetvehicle', { ride: rideId, type: 0, value: NUM_TRAINS, colour: 0 }],
                ];
                function nextStep(i) {
                    if (i >= steps.length) { reallyOpen(); return; }
                    var step = steps[i];
                    var settled = false;
                    function reject(detail) {
                        if (settled) return;
                        settled = true;
                        fail('configuration_failed:' + step[0] + ':' + detail);
                    }
                    try {
                        context.executeAction(step[0], step[1], function (r) {
                            if (settled) return;
                            console.log('GENERIDE_CONFIG|' + step[0] + '|index=' + i +
                                        '|value=' + step[1].value + '|error=' + r.error +
                                        '|msg=' + (r.errorMessage || ''));
                            if (r.error !== 0) { reject(r.errorMessage || 'action_rejected'); return; }
                            settled = true;
                            nextStep(i + 1);
                        });
                    } catch (e) {
                        reject(String(e));
                        return;
                    }
                    if (!settled) context.setTimeout(function () { reject('callback_timeout'); }, 500);
                }
                nextStep(0);
            }

            function reallyOpen() {
                context.executeAction('ridesetstatus', { ride: rideId, status: 2 }, function (r) {
                    if (r.error !== 0) {
                        fail('placement_failed:ridesetstatus:' + (r.errorMessage || 'unknown'));
                        return;
                    }
                    var ride0 = map.getRide(rideId);
                    var builtCars = 0;
                    var allCars = map.getAllEntities('car');
                    for (var bc = 0; bc < allCars.length; bc++) {
                        if (allCars[bc].ride === rideId) builtCars++;
                    }
                    var actualTrains = ride0.vehicles ? ride0.vehicles.length : -1;
                    console.log('GENERIDE_PROFILE|mode=' + ride0.mode + '|liftHillSpeed=' + ride0.liftHillSpeed);
                    console.log('GENERIDE_TRAINS|numTrains=' + actualTrains +
                                '|totalCars=' + builtCars);
                    if (ride0.mode !== OPERATING_MODE || ride0.liftHillSpeed !== LIFT_HILL_SPEED ||
                        actualTrains !== NUM_TRAINS || builtCars !== NUM_TRAINS * CARS_PER_TRAIN) {
                        fail('configuration_failed:effective_profile_mismatch');
                        return;
                    }
                    var ticks = 0;
                    var stillTicks = 0;
                    var lastPos = '';
                    var lastTrack = null;
                    var sub = context.subscribe('interval.tick', function () {
                        ticks++;
                        var ride = map.getRide(rideId);
                        if (ride.excitement >= 0) {
                            sub.dispose();
                            report(ride);
                            return;
                        }

                        // Stall detection watches *every* car on the ride,
                        // not one of them. An earlier version followed a
                        // single arbitrary car and reported the real Manic
                        // Miner as stalled within six seconds: with three
                        // trains, two sit at the station loading while the
                        // third runs, and a parked train is not a stuck ride.
                        // The ride is stalled only when nothing at all moves.
                        var cars = map.getAllEntities('car');
                        var mine = [];
                        for (var c = 0; c < cars.length; c++) {
                            if (cars[c].ride === rideId) mine.push(cars[c]);
                        }
%(trace_block)s
                        if (mine.length > 0) {
                            var fingerprint = '';
                            for (var m = 0; m < mine.length; m++) {
                                fingerprint += mine[m].x + ',' + mine[m].y + ',' +
                                               mine[m].z + ',' + mine[m].trackProgress + ';';
                            }
                            if (fingerprint === lastPos) {
                                stillTicks++;
                            } else {
                                stillTicks = 0;
                                lastPos = fingerprint;
                            }
                            if (stillTicks > STALL_TICKS) {
                                sub.dispose();
                                // Report the car that got furthest from the
                                // station, since that is the one that died on
                                // the track rather than one still queued.
                                var worst = mine[0];
                                for (var w = 0; w < mine.length; w++) {
                                    if (mine[w].trackLocation && mine[w].trackLocation.z > (worst.trackLocation ? worst.trackLocation.z : -1)) {
                                        worst = mine[w];
                                    }
                                }
                                var loc = worst.trackLocation || {};
                                console.log('GENERIDE_RESULT|status=stalled:trackType=' + (loc.trackType === undefined ? -1 : loc.trackType) +
                                            '|x=' + worst.x + '|y=' + worst.y + '|z=' + worst.z +
                                            '|velocity=' + worst.velocity +
                                            '|carStatus=' + worst.status +
                                            '|cars=' + mine.length);
                                console.log('GENERIDE_DONE');
                                return;
                            }
                        }

                        if (ticks %% 2000 === 0) {
                            var lead = mine.length ? mine[0] : null;
                            console.log('GENERIDE_TICK|ticks=' + ticks +
                                        '|cars=' + mine.length +
                                        '|leadVelocity=' + (lead ? lead.velocity : 'n/a') +
                                        '|excitement=' + ride.excitement);
                        }
                        if (ticks > TIMEOUT_TICKS) {
                            sub.dispose();
                            fail('timeout:ticks=' + ticks);
                        }
                    });

                    function report(ride) {
                        console.log('GENERIDE_STATS' +
                            '|highestDropHeight=' + ride.highestDropHeight +
                            '|numDrops=' + ride.numDrops +
                            '|numLiftHills=' + ride.numLiftHills +
                            '|maxSpeed=' + ride.maxSpeed +
                            '|averageSpeed=' + ride.averageSpeed +
                            '|rideLength=' + ride.rideLength +
                            '|rideTime=' + ride.rideTime +
                            '|totalAirTime=' + ride.totalAirTime +
                            '|maxPositiveVerticalGs=' + ride.maxPositiveVerticalGs +
                            '|maxNegativeVerticalGs=' + ride.maxNegativeVerticalGs +
                            '|maxLateralGs=' + ride.maxLateralGs);
                        console.log('GENERIDE_RESULT|status=rated|E=' + ride.excitement +
                                    '|I=' + ride.intensity + '|N=' + ride.nausea);
                        console.log('GENERIDE_DONE');
                    }
                });
            }
        }
    },
});
""" % {
        "segments": json.dumps(segments),
        "timeout_ticks": timeout_ticks,
        "base_x_tile": base_x_tile,
        "base_y_tile": base_y_tile,
        "level_tiles": json.dumps(_tiles_to_level(segments, base_x_tile, base_y_tile, level_radius)),
        "object_id": MINE_TRAIN_OBJECT_IDENTIFIER,
        "ride_type": MINE_TRAIN_RIDE_TYPE,
        "lift_indices": json.dumps(sorted(
            construction.default_lift_indices(segments)
            if lift_indices is None else lift_indices
        )),
        "lift_flag": TRACK_PLACE_FLAG_CHAIN_LIFT,
        "trace_block": _trace_block(trace_every_ticks),
        "from_track_design": "true" if from_track_design else "false",
        "brake_speed": brake_speed,
        "num_trains": num_trains,
        "cars_per_train": cars_per_train,
        "operating_mode": operating_mode,
        "lift_hill_speed": lift_hill_speed,
        "stall_ticks": STALL_TICKS,
        "joint_z": json.dumps(_joint_heights(segments)),
        "station_tiles": max(1, construction.station_length(segments)),
    }


_RESULT_RE = re.compile(
    r"GENERIDE_RESULT\|status=(?P<status>\w+)(?::(?P<detail>[^'\x1b]+))?"
    r"(?:\|E=(?P<e>-?\d+)\|I=(?P<i>-?\d+)\|N=(?P<n>-?\d+))?"
)


def _parse_result(line: str) -> Optional[OracleResult]:
    # OpenRCT2 wraps each console.log line in its own quotes and trails it
    # with an ANSI reset code (visible in raw output as `...'[0m`), which a
    # plain \S+ detail match would swallow whole.
    match = _RESULT_RE.search(line)
    if not match:
        return None
    status = match.group("status")
    if status == "rated":
        return OracleResult(
            excitement=int(match.group("e")) / RATING_SCALE,
            intensity=int(match.group("i")) / RATING_SCALE,
            nausea=int(match.group("n")) / RATING_SCALE,
            status="rated",
        )
    detail = match.group("detail") or ""
    stalled_type = None
    if status == "stalled":
        found = re.search(r"trackType=(-?\d+)", detail)
        if found:
            stalled_type = int(found.group(1))
    return OracleResult(
        excitement=None, intensity=None, nausea=None,
        status=status, detail=detail, stalled_at_type=stalled_type,
    )


def _trace_block(every_ticks: Optional[int]) -> str:
    """JS that logs the fastest car every `every_ticks` ticks, or nothing.

    The fastest car is the moving train's: with several trains the others sit
    in the station, and following an arbitrary car would log a parked one.
    """
    if not every_ticks:
        return ""
    return (
        "                        if (mine.length > 0 && ticks %% %d === 0) {\n"
        "                            var q = mine[0];\n"
        "                            for (var k = 1; k < mine.length; k++) {\n"
        "                                if (Math.abs(mine[k].velocity) > Math.abs(q.velocity)) q = mine[k];\n"
        "                            }\n"
        "                            var tl = q.trackLocation || {};\n"
        "                            console.log('GENERIDE_TRACE|t=' + ticks + '|v=' + q.velocity +\n"
        "                                        '|a=' + q.acceleration + '|mass=' + q.mass +\n"
        "                                        '|tt=' + tl.trackType + '|prog=' + q.trackProgress +\n"
        "                                        '|tx=' + tl.x + '|ty=' + tl.y + '|tz=' + tl.z + '|z=' + q.z);\n"
        "                        }\n"
    ) % every_ticks


_TRACE_RE = re.compile(r"GENERIDE_TRACE\|(?P<body>[^'\x1b]+)")
_TRACE_FIELDS = {
    "t": "tick", "v": "velocity", "a": "acceleration", "mass": "mass",
    "tt": "track_type", "prog": "progress", "tx": "track_x", "ty": "track_y",
    "tz": "track_z", "z": "z",
}


def _parse_trace(line: str) -> Optional[TraceSample]:
    """One trace line, or None when it is not one or a field is unreadable."""
    match = _TRACE_RE.search(line)
    if not match:
        return None
    values = {}
    for pair in match.group("body").split("|"):
        key, _, raw = pair.partition("=")
        field = _TRACE_FIELDS.get(key)
        if field is None:
            continue
        try:
            values[field] = int(raw)
        except ValueError:
            return None
    if set(values) != set(_TRACE_FIELDS.values()):
        return None
    return TraceSample(**values)


_PLACE_RE = re.compile(
    r"GENERIDE_PLACE\|i=(?P<i>\d+)\|type=(?P<type>\d+)\|error=0\|msg=[^|]*"
    r"\|x=(?P<x>-?\d+)\|y=(?P<y>-?\d+)\|z=(?P<z>-?\d+)"
)


def _parse_placement(line: str) -> Optional[tuple[int, tuple[int, int, int, int]]]:
    """(piece index, (x, y, z, track type)) for a piece the game accepted."""
    match = _PLACE_RE.search(line)
    if not match:
        return None
    return int(match.group("i")), (
        int(match.group("x")), int(match.group("y")),
        int(match.group("z")), int(match.group("type")),
    )


def _assign_piece_indices(
    samples: list[TraceSample],
    placements: dict[int, tuple[int, int, int, int]],
) -> list[TraceSample]:
    """Say which piece of the track each sample was on.

    A sample matches a piece when its tile, height and track type equal where
    that piece was placed. A ride can cross itself, so several pieces can
    match; the car only moves forward, so take the first match at or after the
    previous sample's piece and fall back to the first match overall once the
    lap wraps.
    """
    by_key: dict[tuple[int, int, int, int], list[int]] = {}
    for index, key in placements.items():
        by_key.setdefault(key, []).append(index)
    result = []
    last = 0
    for sample in samples:
        matches = sorted(by_key.get(
            (sample.track_x, sample.track_y, sample.track_z, sample.track_type), []
        ))
        chosen = next((i for i in matches if i >= last), matches[0] if matches else None)
        if chosen is not None:
            last = chosen
        result.append(replace(sample, piece_index=chosen))
    return result


_STATS_RE = re.compile(r"GENERIDE_STATS\|(?P<body>[^'\x1b]+)")

_STAT_FIELDS = {
    "highestDropHeight": "highest_drop_height",
    "numDrops": "num_drops",
    "numLiftHills": "num_lift_hills",
    "maxSpeed": "max_speed",
    "averageSpeed": "average_speed",
    "rideLength": "ride_length",
    "rideTime": "ride_time",
    "totalAirTime": "total_air_time",
    "maxPositiveVerticalGs": "max_positive_vertical_gs",
    "maxNegativeVerticalGs": "max_negative_vertical_gs",
    "maxLateralGs": "max_lateral_gs",
}


def _parse_measurements(line: str) -> Optional[RideMeasurements]:
    """The game's own stats for the ride it just tested.

    These are what `physics.py` estimates, measured rather than modelled, so
    they are the calibration data the research plan asks for.
    """
    match = _STATS_RE.search(line)
    if not match:
        return None
    values = {}
    for pair in match.group("body").split("|"):
        key, _, raw = pair.partition("=")
        field = _STAT_FIELDS.get(key)
        if field is None or raw in ("", "null", "undefined"):
            continue
        try:
            values[field] = float(raw) if "." in raw else int(raw)
        except ValueError:
            continue
    return RideMeasurements(**values)


_TRAINS_RE = re.compile(
    r"GENERIDE_TRAINS\|numTrains=(?P<trains>-?\d+)"
    r"(?:\|carsPerTrain=-?\d+)?\|totalCars=(?P<total>-?\d+)(?=[|'\x1b\s]|$)"
)
_PROFILE_RE = re.compile(
    r"GENERIDE_PROFILE\|mode=(?P<mode>\d+)\|liftHillSpeed=(?P<speed>\d+)(?=[|'\x1b\s]|$)"
)

TICKS_PER_SECOND = 40  # measured at game speed 1, see docs/headless-oracle-spike.md


def _parse_trains(line: str) -> Optional[tuple[int, int]]:
    """Count actual built cars per train, not the requested configuration."""
    match = _TRAINS_RE.search(line)
    if match is None:
        return None
    trains = int(match.group("trains"))
    total = int(match.group("total"))
    if trains <= 0 or total <= 0 or total % trains:
        return None
    return trains, total // trains


def _parse_profile(line: str) -> Optional[tuple[int, int]]:
    match = _PROFILE_RE.search(line)
    if match is None:
        return None
    return int(match.group("mode")), int(match.group("speed"))


def _default_timeout_ticks(segments: list[int]) -> int:
    """Budget the test lap from the track, not from a flat constant.

    The old default of 2000 ticks was 50 seconds of game time, and the real
    Manic Miner takes 83. It came back as a timeout: a ride that runs
    perfectly, reported as a failure, purely because the budget was shorter
    than the ride. Any track over about 50 seconds hit the same wall.

    The generous margin costs nothing on a ride that works, because the read
    loop stops the moment a rating arrives, and a genuinely stuck train is
    caught by the stall detector long before this. It is only the backstop for
    a ride that neither finishes nor sits still, so it should be too long
    rather than too short.
    """
    from rct2 import physics

    predicted = physics.simulate(segments).ride_time
    # 4x covers station dwell, several trains sharing the circuit, and our own
    # ride-time estimate reading low (65.7s predicted against the game's 83s
    # for Manic Miner). The fixed 120s floor covers a very short track whose
    # station dwell dominates.
    return max(4000, int((predicted * 4 + 120) * TICKS_PER_SECOND))


def resolve_binary() -> str:
    """The OpenRCT2 executable to launch: `$GENERIDE_OPENRCT2_BINARY`, or the
    macOS app path this module was developed against."""
    return os.environ.get(BINARY_ENV) or OPENRCT2_BINARY


def score_track(
    segments: list[int],
    park: Path = DEFAULT_PARK,
    base_x_tile: int = 100,
    base_y_tile: int = 100,
    # Forest Frontiers' starter area near (40, 40) has real paths, walls, and
    # ride entrances that land-leveling doesn't clear, causing false
    # collisions unrelated to the track itself. (100, 100) was confirmed
    # empty (bare surface only) during development.
    level_radius: int = DEFAULT_LEVEL_MARGIN,  # margin around the occupied footprint
    timeout_ticks: Optional[int] = None,  # None sizes it from the track, see _default_timeout_ticks
    process_timeout_s: float = DEFAULT_PROCESS_TIMEOUT_S,
    lift_indices: Optional[Set[int]] = None,
    brake_speed: int = DEFAULT_BRAKE_SPEED,
    num_trains: int = 1,
    cars_per_train: int = 2,
    binary: Optional[str] = None,
    trace_every_ticks: Optional[int] = None,
    from_track_design: bool = True,
    operating_mode: int = DEFAULT_OPERATING_MODE,
    lift_hill_speed: int = DEFAULT_LIFT_HILL_SPEED,
    plugin_dir: Optional[Path] = None,
) -> OracleResult:
    """Build `segments` in a real, headless OpenRCT2 and run a train on it.

    Returns the game's own excitement/intensity/nausea when the ride completes
    a test lap, and `status="stalled"` with the piece it stopped on when the
    train does not get round. A `rated` result also carries the game's measured
    ride stats in `.measurements`.

    `num_trains` and `cars_per_train` matter for whether a ride completes at
    all, not just for throughput: a long train has cars still climbing while
    its front is already braking. They default to the same 1 and 2 the rest of
    the project uses so results stay comparable. Operating mode and lift speed
    match the default exported TD6. A rating is accepted only when all four
    values are independently read back from the game and match the request.

    Installs a generated plugin into the user's real plugin folder for the
    duration of this call and removes it afterward -- there is no isolated
    plugin directory available (see module docstring). Only one call should
    run at a time; concurrent calls would overwrite each other's plugin file.

    `trace_every_ticks` also logs the lead car's speed every that many ticks
    into `OracleResult.trace`, the game's own measurement for checking
    `physics.py` against.

    `from_track_design` places pieces the way a loaded saved design is placed
    (see the note above `RideMeasurements`); False applies the stricter
    piece-by-piece clearance check.

    `binary` defaults to `resolve_binary()`, read at call time.
    """
    if binary is None:
        binary = resolve_binary()
    if timeout_ticks is None:
        timeout_ticks = _default_timeout_ticks(segments)

    plugin_dir = PLUGIN_DIR if plugin_dir is None else plugin_dir
    plugin_dir.mkdir(parents=True, exist_ok=True)
    plugin_path = plugin_dir / "generide-oracle.js"
    plugin_path.write_text(_build_plugin_source(
        segments, base_x_tile, base_y_tile, timeout_ticks, level_radius,
        lift_indices=lift_indices, brake_speed=brake_speed,
        num_trains=num_trains, cars_per_train=cars_per_train,
        trace_every_ticks=trace_every_ticks, from_track_design=from_track_design,
        operating_mode=operating_mode, lift_hill_speed=lift_hill_speed,
    ))

    try:
        process = subprocess.Popen(
            [binary, str(park), "--headless"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
    except BaseException:
        # A game that cannot even start must not leave our plugin behind in
        # the player's real plugin folder.
        plugin_path.unlink(missing_ok=True)
        raise
    # Break on a parsed result rather than a "done" marker string: any other
    # plugin sitting in the same real plugin folder (there is no isolated
    # one -- see module docstring) could print a similarly generic marker
    # and end the read loop before this plugin's own output ever arrives.
    # That happened once during development with a leftover probe script.
    # The reader below blocks on the game's stdout, and the deadline check
    # inside it only runs when a line actually arrives. A game that goes quiet
    # (the land-levelling loop used to take many minutes) would otherwise hang
    # forever, so a watchdog kills the process from the outside.
    watchdog = threading.Timer(process_timeout_s, process.kill)
    watchdog.daemon = True
    watchdog.start()

    result: Optional[OracleResult] = None
    measurements: Optional[RideMeasurements] = None
    actual_trains: Optional[tuple[int, int]] = None
    fixture_verified = False
    expected_tiles = len(_tiles_to_level(segments, base_x_tile, base_y_tile, level_radius))
    actual_profile: Optional[tuple[int, int]] = None
    trace_samples: list[TraceSample] = []
    placements: dict[int, tuple[int, int, int, int]] = {}
    access_checks: list[dict] = []
    expected_stations: Optional[set[int]] = None
    access_complete: Optional[set[int]] = None
    try:
        deadline = time.time() + process_timeout_s
        for line in process.stdout:
            if "GENERIDE" in line:
                print(line.rstrip())
            if "GENERIDE_FIXTURE|" in line:
                match = re.search(
                    r"GENERIDE_FIXTURE\|tiles=(\d+)\|baseHeight=(\d+)\|baseZ=(\d+)(?=['\x1b\s]|$)",
                    line,
                )
                if match:
                    count, height, z = map(int, match.groups())
                    fixture_verified = count == expected_tiles > 0 and z == height * 8
            if "GENERIDE_ACCESS|" in line:
                try:
                    check, _ = json.JSONDecoder().raw_decode(line.split("GENERIDE_ACCESS|", 1)[1])
                    if isinstance(check, dict):
                        access_checks.append(check)
                except ValueError:
                    pass
            if "GENERIDE_STATIONS|" in line:
                found = re.search(r"GENERIDE_STATIONS\|count=(\d+)\|ids=([\d.]*)", line)
                if found:
                    ids = {int(x) for x in found.group(2).split(".") if x}
                    if len(ids) == int(found.group(1)) and ids:
                        expected_stations = ids
            if "GENERIDE_ACCESS_COMPLETE|" in line:
                found = re.search(r"GENERIDE_ACCESS_COMPLETE\|stations=([\d.]+)", line)
                if found:
                    access_complete = {int(x) for x in found.group(1).split(".") if x}
            if "GENERIDE_STATS" in line:
                measurements = _parse_measurements(line) or measurements
            if "GENERIDE_TRAINS" in line:
                actual_trains = _parse_trains(line)
            if "GENERIDE_PROFILE" in line:
                actual_profile = _parse_profile(line)
            if trace_every_ticks:
                if "GENERIDE_TRACE" in line:
                    sample = _parse_trace(line)
                    if sample is not None:
                        trace_samples.append(sample)
                elif "GENERIDE_PLACE" in line:
                    placed = _parse_placement(line)
                    if placed is not None:
                        placements[placed[0]] = placed[1]
            if "GENERIDE_RESULT" in line:
                result = _parse_result(line)
                if result is not None:
                    break
            if time.time() > deadline:
                break
    finally:
        watchdog.cancel()
        process.kill()
        process.wait()
        plugin_path.unlink(missing_ok=True)

    ran_trains, ran_cars = actual_trains or (None, None)
    ran_mode, ran_speed = actual_profile or (None, None)
    if result is None:
        result = OracleResult(
            excitement=None, intensity=None, nausea=None,
            status="timeout", detail="no GENERIDE_RESULT line seen",
        )
    verified_access = {
        (c.get("station"), c.get("is_exit")) for c in access_checks
        if c.get("stage") == "verified" and isinstance(c.get("station"), int)
        and isinstance(c.get("is_exit"), bool)
    }
    access_verified = bool(expected_stations and expected_stations == access_complete and
        verified_access == {(si, is_exit) for si in expected_stations for is_exit in (False, True)})
    # Defense in depth: an old/different plugin or malformed log that claims
    # a rating without the configuration readback cannot enter calibration.
    if result.status == "rated" and (
        actual_trains != (num_trains, cars_per_train)
        or actual_profile != (operating_mode, lift_hill_speed)
    ):
        result = OracleResult(
            excitement=None, intensity=None, nausea=None,
            status="configuration_failed",
            detail=f"requested {(operating_mode, lift_hill_speed, num_trains, cars_per_train)}, "
                   f"observed {(ran_mode, ran_speed, ran_trains, ran_cars)}",
        )
        measurements = None
    if result.status == "rated" and not access_verified:
        result = OracleResult(None, None, None, "placement_failed", "station_access_unverified")
    if result.status == "rated" and not fixture_verified:
        result = OracleResult(None, None, None, "placement_failed", "fixture_unverified")
    if result.status != "rated":
        measurements = None
    if result.status == "rated":
        stage = None
    elif result.detail.startswith("fixture_"):
        stage = "fixture"
    elif result.detail.startswith("station_access_"):
        stage = "station_access"
    elif result.status == "configuration_failed":
        stage = "configuration"
    elif result.status == "placement_failed":
        stage = "track_or_ride_placement"
    elif result.status == "stalled":
        stage = "train_stall"
    else:
        stage = "test_timeout"
    return replace(
        result, measurements=measurements,
        num_trains=ran_trains, cars_per_train=ran_cars,
        operating_mode=ran_mode, lift_hill_speed=ran_speed,
        trace=tuple(_assign_piece_indices(trace_samples, placements)),
        access_checks=tuple(access_checks), station_access_verified=access_verified,
        failure_stage=stage,
    )


if __name__ == "__main__":
    # Manual smoke test: python -m rct2.oracle data/sample_rides/manic_miner_test.td6
    from rct2 import td6

    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/sample_rides/manic_miner_test.td6")
    ride = td6.load(path)
    segs = [e.segment_type for e in ride.elements]
    print(f"Scoring {path.name}: {len(segs)} segments")
    result = score_track(segs)
    print(result)
