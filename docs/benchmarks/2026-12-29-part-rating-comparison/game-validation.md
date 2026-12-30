# Actual OpenRCT2 validation of the archived 50 rides

## Decision

The earlier simulated common-score comparison favored retaining fitted as the default. Actual game evidence changes the recommendation: **ported is the leading candidate for reducing bad rides, but do not switch the production default in this research PR.** The median paired excitement gain (0.05) is smaller than the proposed 0.25 threshold. The improvement is concentrated in the lower tail and ride intensity. Validate ordinary TD6 import and placement, investigate one station entrance/exit refusal, and explicitly review the scorer decision.

| Actual OpenRCT2 metric (rated rides only) | Fitted | Ported |
| --- | ---: | ---: |
| Rated / submitted | 24/25 | 25/25 |
| Mean excitement | 4.276 | 5.168 |
| Median excitement | 5.125 | 5.12 |
| Mean intensity | 10.098 | 7.219 |
| Intensity > 9 | 19/24 | 5/25 |
| Nausea > 7 | 6/24 | 0/25 |
| Excitement < 2 | 6/24 | 0/25 |
| Mean max lateral g | 2.901 | 2.449 |
| Mean absolute excitement prediction error (common ported model) | 1.335 | 0.723 |
| Mean absolute intensity prediction error (common ported model) | 3.690 | 1.234 |

On 24 rated matched pairs, ported wins 13, fitted 10, ties 1; mean paired excitement gain +0.900, median +0.050; descriptive 95% percentile bootstrap interval for the mean [0.293, 1.564] from 10,000 paired resamples (seed 72). Median paired intensity and nausea differences are −2.64 and −1.76. The mean gains reflect avoided severe intensity penalties, not a large shift in typical excitement. Six fitted ratings below 2 versus zero for ported is the product-relevant signal; the one unrated fitted track is not assigned a zero. These thresholds are illustrative of poor player-facing ratings, not a new safety or product standard.

## Method and controls

Exact submitted segment lists from `runs.jsonl`, benchmark baseline `c3f7db3364ab3bcdbeeb3f81dd95f774a8a7b322`. OpenRCT2 0.5.3 (`f503f57`, macOS AArch64, plugin API 115), disposable copy of Forest Frontiers and isolated user-data directory. No generation runs repeated. Use existing headless `rct2.oracle.score_track` with train configuration as exported: operating mode 34, one train of two cars, lift speed 5 (template byte 37: low five bits 5, high bits one circuit). Actual profile readback was required before accepting a rating. Game vehicle object is the Mine Train template object; the headless oracle builds individual pieces with the track-design placement flag, not a loaded TD6.

**Control exposed a test-harness defect.** Existing `ridesetvehicle` action calls threw invalid parameters and a known-good Manic Miner rated E/I/N 3.12/3.48/2.55 with actual 3 trains × 4 cars despite a 1 × 2 request. In a disposable copy only, replace the four guesses in `_build_plugin_source` with these actions, in this order:

```js
['ridesetsetting', { ride: rideId, setting: 0, value: 34 }],
['ridesetsetting', { ride: rideId, setting: 8, value: 5 }],
['ridesetvehicle', { ride: rideId, type: 1, value: CARS_PER_TRAIN, colour: 0 }],
['ridesetvehicle', { ride: rideId, type: 0, value: NUM_TRAINS, colour: 0 }],
```

Add a readback log immediately after `var ride0 = map.getRide(rideId);` in `reallyOpen`, before calculating builtCars:
```js
console.log('GENERIDE_PROFILE|mode=' + ride0.mode + '|liftHillSpeed=' + ride0.liftHillSpeed);
```

This is the exact relevant temporary change, not a production patch. [OpenRCT2 vehicle action](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideSetVehicleAction.cpp) requires all parameters including `colour`; [setting action enum](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideSetSettingAction.h) defines mode and lift speed. [TD6 importer](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/rct2/T6Importer.cpp) decodes lift speed and circuit count. Corrected control rated 3.06/3.44/2.53 with actual mode 34, lift speed 5, train count 1, total cars 2.

Pilot seeds 2, 9, 11, 20 were preselected to include differing simulated winner patterns; all eight rated. Remaining arms run sequentially, checkpoint one result at a time. See `game-runs.jsonl`: 52 attempts, 50 unique seed/method keys. Two original placement attempts (seed 16 fitted and seed 25 ported) hit the park edge at y=4032; the log said "Off edge of map!". These were repeated with identical segments, same isolated park/settings, origin (100,90) instead of (100,100), and both rated. Original failures retained. For older rows without explicit origin the default was (100,100). Location may influence game proximity/scenery effects, so keep this caveat; the retry is not a track repair. Seed 22 fitted placed every track piece but the headless oracle could not place station entrance/exit; its game score remains null. This is an unresolved placement/entry harness issue, not evidence the exported design is necessarily invalid.

All 49 rated rows had exact observed mode/lift/one train/two cars and game measurements. Negative g, latency and speed measurements are recorded in raw rows; common-model ratings are predicted, not ground truth. The game is independent of either search scorer but the environment and selected seeds limit generalization.

## Reproduction

1. Check out the pinned baseline in an isolated worktree/scratch copy and copy the archived `runs.jsonl` outside it. Use OpenRCT2 0.5.3 and a disposable park. Do not run concurrently with another oracle or game using that profile.
2. Set `oracle.PLUGIN_DIR` to the isolated profile's plugin directory. A small executable wrapper must `exec` the OpenRCT2 binary with the original arguments followed by `--user-data-path=<isolated profile>`. Supply a copied park to `score_track`; do not use the regular profile. Minimal config locates the installed game assets without copying account settings.
3. Apply the scratch-only changes above to `rct2/oracle.py`. Run known-good control first. Call `score_track(row["segments"], park=copy, binary=wrapper, num_trains=1, cars_per_train=2, base_x_tile=100, base_y_tile=100, process_timeout_s=45)` for each archived row. Capture the stdout `GENERIDE_PROFILE`, `GENERIDE_TRAINS`, `GENERIDE_STATS` and `GENERIDE_RESULT` lines and dataclass result. Accept a rating only with mode=34, liftHillSpeed=5, numTrains=1, totalCars=2 read back. Never substitute requested settings when the game does not report them. Retry only documented map-edge failures at shifted origin; preserve all attempts and distinct failures. Group by seed/method; use last attempt after documented retry, never drop a game refusal or fabricate missing ratings.
4. Run `python summarize_game.py game-runs.jsonl` to verify the summary. Record both rating and non-rating outcomes; compare matched pairs only when both rated.

## Export and user-entry-point verification

Generated and decoded TD6s for seeds 9 and 22, both scorers. All four had exact original segment sequence, mode 34, one train, two cars, lift speed 5; SHA-256s in `game-controls-and-exports.json`. An isolated headless CLI import of seed 9 ported timed out without an observed track installation; **normal TD6 import/placement is not verified**. Do not infer it from export round-trip or headless piece placement. The next manual test is to import these four generated designs into a disposable park through the ordinary RCT2 player flow, including seed 22 fitted to investigate its station entrance/exit.

## Compound learning and next work order

The most consequential finding is not an excitement-model preference: test success was initially false comfort because intended configuration differed from effective game configuration. Require readback of model inputs and actual outputs before treating a third-party oracle as ground truth. A source-grounded setting action plus observed game state corrected the disposable test harness. The production oracle is unchanged. Scope the production action-schema/readback fix (including unit and optional integration tests), separate map-boundary setup from true placement refusals, and calibrate lateral g / intensity against actual gameplay (issue #41). Prioritize avoiding bad rides, not merely maximizing a predicted scalar. Use the archived corpus as a regression fixture; normal export player acceptance remains outstanding.
