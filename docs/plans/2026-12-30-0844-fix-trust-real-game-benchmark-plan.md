---
title: Trust the Real-Game Benchmark - Plan
type: fix
date: 2026-12-30
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-plan-bootstrap
execution: code
---

# Trust the Real-Game Benchmark - Plan

## Goal Capsule

**Goal:** Find out which of Generide's two rating models produces better Mine Train coasters in RollerCoaster Tycoon 2 (OpenRCT2).

**What we will do:** First, fix the automated test that has trouble building entrances and exits. Then test the same 50 rides from our previous experiment in the actual game, under the same conditions for both rating models. Use the results to recommend whether to change the default model.

**What this plan does not do:** Change the default, release software, or alter any personal game saves. After Josh approves the plan, implementation and research go into separate draft pull requests for review. Stop for review if we cannot establish a fair comparison, need to change the ride design to make a test pass, or need to expand the scope.

- Related work: [#87: Fix entrance/exit placement](https://github.com/joshgarlitos/generide/issues/87), [#72: Compare the rating models](https://github.com/joshgarlitos/generide/issues/72), [#41: Improve lateral G-force estimates](https://github.com/joshgarlitos/generide/issues/41).
- Starting code: `0ca99a0737a2cf88276db6bc25740df16261d5b7` (includes merged PRs #85 and #86).

---

## Product Contract

### Summary

Generide currently uses the fitted rating model by default. The ported model is a promising alternative because it produced fewer rides with extreme intensity in the game. Before changing the default, we need an automated test that reliably builds and tests the designs in OpenRCT2.

### Problem Frame

#### How Generide evaluates a coaster

Generide has two ways to estimate a ride's rating:

- **Fitted model:** Estimates ratings using weights fitted to earlier game measurements. This is the current default.
- **Ported model:** Uses a version of OpenRCT2's rating calculations in Generide. It still uses estimated physics inputs and does not account for every effect of the surrounding park.

Generide uses a physics simulation to test thousands of designs quickly. The **oracle** is Generide's automated integration test: it starts OpenRCT2, builds a selected ride, runs a test lap, and reads the ratings the game actually calculates.

#### What we found

In the previous experiment, all 50 selected coasters completed the simulation and passed all five modeled rating requirements. The game results were different. Of the 49 rides that received a rating, fitted produced 19 rides with intensity above 9 and six with excitement below 2. Ported produced five with intensity above 9 and none with excitement below 2. Typical excitement was nearly identical. See [PR #85](https://github.com/joshgarlitos/generide/pull/85).

There were two problems with the automated game test:

1. OpenRCT2 ran some rides with three trains of four cars rather than the exported one train of two cars. [PR #86](https://github.com/joshgarlitos/generide/pull/86) fixed that problem and added checks for the settings the game actually uses.
2. The test could not build an entrance and exit for one design (seed 22, fitted model). It searches opposite sides of the same station tile, while a player can place the entrance and exit beside different station tiles. We need to make the test more flexible and verify what it built.

In the subsequent ordinary player test, all four original TD6 track design files imported without changing any file bytes. We built the rides, manually placed their entrances and exits, and ran the game's test mode. All four retained one train, two cars, Continuous Circuit Block Sectioned Mode (mode 34), and a 5 mph lift speed.

| Design | Excitement | Intensity | Nausea |
| --- | ---: | ---: | ---: |
| Seed 9, fitted | 1.70 | 14.27 | 9.23 |
| Seed 9, ported | 4.62 | 6.03 | 3.80 |
| Seed 22, fitted | 5.00 | 9.29 | 5.88 |
| Seed 22, ported | 4.76 | 6.35 | 3.81 |

**Seed 22 fitted can be built and rated in the game.** We found valid entrance and exit locations without changing its track. This rules out a universal inability to build that ride, but does not establish why the automated test failed in Forest Frontiers: the manual test used a fresh Six Flags scenario. We did not connect guest paths or open the rides to guests.

The catalog also displayed zero approximate ratings and ride length before building these four rides. Fixing the catalog preview is separate work.

### Key Decisions

- **Fix the test before changing the rating model.** (session-settled: user-approved — chosen over immediately changing the default: verify which model produces better actual game results.) Governs R1, R2, R3, R4, R5.
- **Keep the default unchanged while we investigate.** Josh reviews the final recommendation before any switch. Governs R5.

### Requirements

#### Build and test the ride

- R1. For each station, try legal entrance and exit locations adjacent to that station's platform. They can be on different tiles or different sides. Confirm both buildings exist at the intended locations in the game before running the ride.
- R2. Record why a test fails: unsuitable test location, station access, incorrect ride settings, a stalled train, or a test timeout/error. Only report a numerical rating if the game actually supplies a verified rating.
- R3. Test a known-good coaster with multiple stations, plus both versions of seeds 9 and 22, in a repeatable isolated test park. Use the original track geometry and exported settings so the results are comparable.

#### Compare rating models

- R4. Test the same 50 archived designs (25 seeds × two rating models). Keep all results, including failed attempts, and use the same test environment and location policy for both models.
- R5. Report whether to keep, defer, or propose changing the default model. Include the actual excitement, intensity and nausea results, incomplete tests, and limitations. A change to the default requires separate approval.

### Acceptance Examples

- AE1. Covers R1, R2. The entrance fits on one side of a station tile, but the opposite exit is obstructed. The test finds another legal exit beside the same station and confirms both buildings without modifying the track.
- AE2. Covers R1, R2. OpenRCT2 rejects an entrance or exit action, or the coordinates returned by the game do not match the intended location. The test does not report success.
- AE3. Covers R3. The exact seed 22 fitted design either receives a verified game rating under repeatable conditions or produces an actionable error. An unresolved setup failure is not labeled an unplayable coaster.
- AE4. Covers R4, R5. If seed 22 fitted fails but seed 22 ported receives a rating, report each result separately. Exclude only that pair from matched-rating statistics; never assign the failed ride zero excitement.

### Scope Boundaries

This work fixes the automated game test, adds repeatable test inputs, reruns the previous 50-ride comparison and documents a recommendation.

Deferred to follow-up work: changing the rating-model default, improving lateral G-force estimates (#41), fixing the zero ratings/length in the TD6 catalog preview, testing new random seeds if more evidence is needed, expanding the available ride types or track-generation features, connecting guest paths, and park-specific placement (#78).

---

## Planning Contract

### Key Technical Decisions

KTD1. **Try more combinations of entrance and exit locations.** OpenRCT2 accepts different entrance and exit tiles. The current code tries only opposite-side pairs on a single tile and uses one shared set of candidate stations. Build candidate lists from the actual track and the station they belong to, using the game's coordinates, track direction and height. Try valid old-style pairs first, then other distinct adjacent locations. Never add, remove, or move track pieces to make a test pass. Covers R1.

KTD2. **Check whether each action worked.** OpenRCT2's place action can move an existing entrance/exit and reports whether it succeeded. A successful action response alone is not enough: read back the actual station, coordinates, height, direction and non-ghost entrance/exit tile element for the correct ride. Coordinate objects can exist even when access points are unset. If a trial partially builds access, remove those trial buildings and verify cleanup before retrying, or restart from a clean disposable park. Use a deterministic, finite search and the existing process timeout; a missing or invalid callback is a test error, not evidence of an illegal ride. Covers R1, R2.

KTD3. **Keep precise failure information.** Retain the existing top-level `OracleResult.status` values so existing consumers still work. Add optional diagnostics describing the failure stage, each attempted location and the game's response. Older log entries remain readable without inventing fields that were not captured. Check affected web, run-library and calibration consumers for compatibility; do not redesign the UI. Covers R2, R3.

KTD4. **Keep the experiment conditions the same.** Test the exact archived track layouts and chain-lift flags from #85 rather than generating new layouts. Pin the game build, vehicle object, park file hash and exported ride settings. Use a fresh copy of the test park for each attempt. Before scoring, check the footprint (including the land-leveling margin) fits at the intended origin. Prefer one common origin for all designs; otherwise specify the same ordered set of candidate origins for each matched pair, rerun both at a shared valid origin and document any unmatched cases. Record the code commit, game build, park hash and actual ride settings. Do not commit proprietary game saves or assets. Covers R3, R4.

KTD5. **Compare how often each model produces bad rides, as well as average ratings.** Use the full 25 submitted designs per model for rating availability and failures, and clearly label rated-only results. Count rides with intensity >9, excitement <2 and nausea >7. Also report mean and median E/I/N, matched differences and wins/ties, an uncertainty interval, prediction errors and lateral G-force residuals for #41. Proposed decision rule: recommend ported only if its verified result rate is no worse, at least one poor-rating count improves without worsening another, and its paired median excitement is no more than 0.25 below fitted. If results remain inconclusive or conflict, keep the current default and say what further evidence is needed. The thresholds are comparison heuristics, not safety standards. Covers R4, R5.

### High-Level Technical Design

The automated test runs in this order. A ride must pass each check before the next one starts.

```mermaid
flowchart TD
 A[Load archived design in test park] --> B[Check footprint and requested settings]
 B --> C[Build track in OpenRCT2]
 C --> D[Find candidate station access tiles]
 D --> E[Try entrance and exit]
 E --> F{Game confirms both buildings?}
 F -->|No, retry after cleanup| E
 F -->|No legal pair or test error| G[Record reason, no rating]
 F -->|Yes| H[Verify actual ride settings and run test]
 H --> I{Game returns verified rating?}
 I -->|No| G
 I -->|Yes| J[Record actual ratings and stats]
 G --> K[Compare both models]
 J --> K
 K --> L[Josh reviews recommendation]
```

A retry must start with verified cleanup or a fresh disposable park. Never treat a missing callback as a legal placement refusal.

### Assumptions and risks

- We will target OpenRCT2 0.5.3 (commit `f503f57`). During implementation, confirm the exact scripting operation names, coordinate conventions and station mapping against that version.
- The candidate-search restriction and missing callback checks are visible in the current code. We have not yet proven the exact cause of the seed 22 failure. Reproduce it before modifying the test.
- Scenery and placement can affect game ratings. Repeat the control and representative rides to check whether the chosen test environment produces stable results; don't treat ratings from different origins as directly comparable.
- The legacy oracle writes a plugin to its configured plugin directory. Use a separate temporary OpenRCT2 profile and plugin folder, one test at a time. No game save or user settings changes. If we cannot run the isolated game, report that game verification is blocked.
- During implementation, select a finite search limit based on the actual number of valid positions and enforce callback and process timeouts. No new dependencies or scoring features without review.
- `CONCEPTS.md` currently describes older train-count limitations. If updating it, correct only verified outdated statements.

### Sources & Research

- `STRATEGY.md`: use fast approximate scoring for iteration and check uncertain results in the actual game; ordinary player placement is a distinct outcome.
- `rct2/oracle.py`: `_build_plugin_source`, `startTest`, `tryPair`, `openRide`, `score_track`. Existing tests in `tests/test_oracle.py` cover the generated game plugin, result parsing and mocked game processes.
- `docs/solutions/integration-issues/openrct2-oracle-effective-profile.md`: how #86 verifies the settings actually used by the game.
- `docs/benchmarks/2026-12-29-part-rating-comparison/{README.md,game-validation.md,runs.jsonl,game-runs.jsonl,game-controls-and-exports.json,summarize_game.py}`: existing experiment data and scripts.
- OpenRCT2 source: [Place entrance/exit](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideEntranceExitPlaceAction.cpp), [Remove entrance/exit](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideEntranceExitRemoveAction.cpp), [Read station properties](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/scripting/bindings/ride/ScRideStation.cpp). These define action response and access-point readback behavior.

---

## Implementation Units

### U1. Fix entrance and exit placement

**Goal:** Make the automated test find valid station entrances and exits without claiming success when it has not built them.

**Requirements:** R1, R2; AE1, AE2; KTD1, KTD2.

**Dependencies:** None. #86 is already merged.

**Files:** `rct2/oracle.py`, `tests/test_oracle.py`.

**Approach:** First write a regression test that captures the current failure. Then implement the station-specific candidate search and confirmation described in KTD1 and KTD2. Preserve the existing behavior for valid same-tile opposite-side pairs and multi-station rides, including station pieces that wrap around the end of the track sequence. Record the station, candidate coordinates, action result and failure stage.

**Test scenarios:**
- A blocked opposite-side exit does not prevent finding a valid exit next to another station tile (AE1).
- A candidate for station A cannot satisfy station B. All stations, including a wrapped station, must have both buildings.
- Missing stations, duplicate candidates, out-of-bounds or obstructed locations, and all candidates refused produce a finite, explained failure with no rating.
- Rejected actions, exceptions, missing callbacks, stale/unset coordinate objects, wrong direction/height/ride, or ghost elements cannot produce a false success (AE2).
- A partial attempt is removed before retrying. If cleanup fails, abort or restart in a fresh park.
- An existing legal opposite-side pair still works. #86's ride-settings verification still passes.

**Verification:** Focused automated tests pass before real-game control and seed 22 testing in U2.

### U2. Verify the fix in OpenRCT2

**Goal:** Confirm the repaired automated test against a known-good coaster and the four representative exported designs.

**Requirements:** R2, R3; AE3; KTD2, KTD3, KTD4.

**Dependencies:** U1.

**Files:** `rct2/oracle.py`, `rct2/calibration_log.py`, `tests/test_oracle.py`, `tests/test_calibration_log.py`, `tests/test_openrct2_paths.py`; new proposed replay script `docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py` and test `tests/test_replay_game.py`.

**Approach:** Use a separate copy of the game and a test-park manifest (a file that records the exact game version, park hash, origin and ride settings). Test the known-good Manic Miner control and all four representative designs before scaling to 50. Repeat the control and one ride from each model at the same origin to check stability. Record all attempts and failures. Report ordinary player placement separately from automated placement.

**Test scenarios:**
- Old calibration logs remain readable. New failure records specify the stage/reason and contain null ratings.
- A mismatched test environment or profile, invalid map origin, process failure or callback timeout cannot produce a low or fabricated rating.
- Retrying a design keeps the original segments and agreed location policy, records the prior attempt and verifies the park was reset.
- Manic Miner and all four selected exports retain their intended game settings. Seed 22 fitted either rates or returns a precise, recorded error (AE3).
- After an interrupted replay, resume rejects mismatched test inputs and does not silently rerun completed designs.

**Verification:** The targeted parser, log and replay tests pass. Record the actual OpenRCT2 results and screenshots or logs, including anything not verified.

### U3. Test all 50 rides and compare the results

**Goal:** Give Josh a recommendation backed by reproducible actual game results.

**Requirements:** R4, R5; AE4; KTD4, KTD5.

**Dependencies:** U2's actual game checks must pass. If blocked, resolve the issue or get approval for a revised test plan before running the full experiment.

**Files:** `docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py` and `summarize_game.py` in that directory, `tests/test_replay_game.py`. New dated results directory under `docs/benchmarks/` containing the test manifest, all attempt records, calculated summary and decision report. Add the verified learning to `docs/solutions/integration-issues/` and update relevant statements in `docs/devlog.md` and `CONCEPTS.md` only after verification.

**Approach:** Test the frozen 50 layouts, not new evolution runs. Save every attempt. Ensure all 25 seed pairs are represented, record whether each ride received a verified rating and independently recalculate the statistics from the records. Apply the decision rule in KTD5. Capture lateral G-force error measurements for #41 without changing the physics model.

**Test scenarios:**
- If one model's ride fails, keep the other model's rating and report the missing result without assigning it a zero (AE4).
- Duplicate attempts, mismatched manifest, non-finite values, stale/missing settings, missing design keys and zero complete pairs produce explicit errors or unavailable statistics.
- The report accounts for 50 distinct designs. Independently recalculate its numbers; historical #85 files and summaries remain unchanged.
- Mixed poor-rating outcomes, lower median excitement or incompatible placements lead to a retain/defer recommendation where appropriate, rather than forcing a switch.

**Verification:** Review the raw results, recalculated summary and recommendation. Open a separate research draft PR without changing the default rating model.

---

## Verification Contract

1. **Automated tests:** Run the focused oracle, calibration log, OpenRCT2 path and new replay tests, followed by the full pytest suite. Record test counts and the exact commit. Require GitHub Tests and Browser demo workflows to pass on the implementation draft PR head. A green workflow is not evidence of an independent written code review.
2. **Actual game:** Run the pinned isolated OpenRCT2 integration test. Confirm every control and representative export has verified entrance/exit access, effective settings and actual rating readback or a documented failure. Only then run the full 50-design replay. A paper or simulated result cannot substitute for game verification.
3. **Comparison:** Confirm 50 unique identities and all 25 paired seeds, preserve failed attempts, verify the same fixture/location policy, and check all reported statistics against raw data. Do not mix ratings measured in different parks as if conditions were identical.
4. **Review:** Review the code changes after U1–U2 and the experiment results after U3. Keep both pull requests in draft form until Josh decides whether to merge.

---

## Definition of Done

- [#87](https://github.com/joshgarlitos/generide/issues/87): The automated test searches legal station access positions and checks the results. Regression tests pass, and real-game evidence is documented. If actual verification is blocked, keep the issue open.
- [#72](https://github.com/joshgarlitos/generide/issues/72): The comparison accounts for all 50 designs, explains any missing ratings and supports a clear recommendation. The default stays unchanged until Josh approves a separate change.
- Each unit has evidence showing what was tested. Remove abandoned experimental code. Do not include private game data or proprietary assets in the public repository.
- Add a reusable lesson to the repository once the fix is proven: check both the action result and actual game state, reproduce the test environment, and distinguish failures in the test from failures in the ride.
