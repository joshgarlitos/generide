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

Related: [#87](https://github.com/joshgarlitos/generide/issues/87) (station-placement fix), [#72](https://github.com/joshgarlitos/generide/issues/72) (scorer decision), [#41](https://github.com/joshgarlitos/generide/issues/41) (lateral-g calibration).
Planning baseline: `0ca99a0737a2cf88276db6bc25740df16261d5b7`, including merged #85 and #86. This is a plan for review, not permission to implement or change the scorer.

## Goal Capsule

- Objective: Make the player-facing quality comparison trustworthy enough that a maintainer can decide which scorer produces more enjoyable, playable Mine Train designs without confusing a game-test failure with a bad ride.
- Means: Repair the independent game-check station placement, then replay the exact 50 archived candidates under a versioned, controlled fixture (KTD1–KTD4).
- Authority: The Product Contract, then the Planning Contract, then the unit details. Evidence may invalidate a hypothesis; never force the result to favor either scorer.
- Stop conditions: Stop and report if the game fixture or effective ride profile cannot be verified, the experiment cannot be paired fairly, or a change would require modifying production scoring, user game data, or scope outside these requirements.
- Execution profile: After maintainer approval, work in isolated branches and draft PRs. The maintainer retains merge, default-switch and release authority. No autonomous merge.
- Tail ownership: Record tested commits, evidence, unresolved failures and the resulting recommendation; leave the default switch for a separately approved change.

---

## Product Contract

### Summary

Fix the real-game test harness before drawing a product conclusion. Bound station entrance/exit search, verify the actual game state rather than action intentions, and replay the previous paired corpus. Treat successful player-path checks as distinct evidence. Report the scorer recommendation and residual uncertainty, not a code change to the default.

### Problem Frame

The part-based search made all 50 winners simulation-valid and cleared the five modeled rating requirements. Actual OpenRCT2 ratings in [#85](https://github.com/joshgarlitos/generide/pull/85) instead favored ported for reducing poor outliers (19/24 fitted vs 5/25 ported with intensity >9; 6/24 vs 0/25 with excitement <2). Median E was almost identical. #86 corrected an earlier mismatch between requested and effective ride settings, but seed 22 fitted still failed automated station access.

A subsequent ordinary OpenRCT2 0.5.3 player smoke test imported the four original TD6 exports byte-identically. Each built, accepted manually placed entrance/exit buildings, and completed a test run with mode 34 (Continuous Circuit Block Sectioned Mode), 5 mph lift, 1 train and 2 cars. The fresh Six Flags scenario differed from the oracle's Forest Frontiers fixture; these ratings are not controlled paired evidence.

| Seed / scorer | Excitement | Intensity | Nausea |
| --- | ---: | ---: | ---: |
| 9 fitted | 1.70 | 14.27 | 9.23 |
| 9 ported | 4.62 | 6.03 | 3.80 |
| 22 fitted | 5.00 | 9.29 | 5.88 |
| 22 ported | 4.76 | 6.35 | 3.81 |

Seed 22 fitted was missing a headless station-access result, not demonstrated unplayable. No track alterations were required in the ordinary player test; guest path connectivity was not tested. All four displayed zero approximate ratings/length in the catalog before building; export-preview metadata is a separate UX follow-up.

### Key Decisions

- **Validate the benchmark before adding track-generation features.** Test artifacts, not simulated scores alone, determine whether a scorer merits review. (session-settled: user-approved — chosen over an immediate default change: first establish that the actual test measures the intended ride.) Governs R1, R2, R3, R4, R5.
- **Do not change the default in this work order.** A recommendation is the deliverable, not a switch. Governs R5.

### Requirements

**Placement and evidence**

- R1. A station may use any legal, distinct entrance and exit positions adjacent to its own platform; success requires both positions to be confirmed against the actual ride, not just non-null-looking objects.
- R2. Refusals, partial placement, fixture/boundary errors, configuration mismatches and unavailable results remain distinguishable from an actual stalled or rated ride. Non-rated results have null ratings; preserve the attempted candidates, reason and evidence.
- R3. The known-good control, both seed 9 exports and both seed 22 exports run against a reproducible disposable fixture with unchanged geometry and effective exported profile; failure is reported honestly if a case remains unavailable.

**Scorer evaluation**

- R4. Replay the exact 25 matched seeds × two archived winners; preserve all 50 unique identities and every attempt. Use identical versioned fixture, vehicle, profile and location policy for both arms. Report all outcomes on submitted denominators and ratings only when available, plus complete-pair results and missingness.
- R5. Provide an explicit retain/defer/propose-switch recommendation with paired and tail-quality metrics, confidence limitations, and a separate approval gate before any scorer/default change.

### Acceptance Examples

- AE1. Covers R1, R2. An entrance succeeds at a station tile while the corresponding opposite exit is obstructed; a different valid adjacent exit can be selected without moving the track. Both callbacks and exact readback agree.
- AE2. Covers R1, R2. A failed callback or non-null coordinate object that doesn't correspond to the candidate tile is not success; no rating is accepted.
- AE3. Covers R3. Seed 22 fitted is rated in a reproducible isolated fixture without changed track/chain flags or export settings, or the report identifies the specific remaining refusal and withholds a product-playability conclusion.
- AE4. Covers R4, R5. If a pair has only one rating, retain that design's actual value, report the missing counterpart and exclude only the pair from paired differences. No zero imputation or selective reruns.

### Scope Boundaries

In scope: bounded oracle repair, optional isolated real-game regression, reproducible corpus replay, result classification, analysis and documented decision.

Deferred to follow-up work: a separate PR for any default switch; lateral-g model changes (#41); export catalog preview metrics; fresh-seed external validation if the archived comparison is inconclusive; broader ride types, search operators, guest-path accessibility and park-specific fitting (#78). Existing production scorer and export behavior are not modified here.

---

## Planning Contract

### Key Technical Decisions

- KTD1. Replace same-station-tile opposite-side pairs with a deterministic cross-product of distinct legal candidate locations, restricted to each actual station's geometry. Derive station identity, direction and height from placed station track and game state; do not infer one global platform from the input list. Preserve a preference for the old opposite-side pairs where valid for regression stability. Apply legal game actions, not direct mutation of station properties. Covers R1.
- KTD2. Use OpenRCT2's action query/execute contract and observed coordinates/element identity to validate each entrance and exit. The action can remove an existing entrance/exit when moving it. A failed attempt must leave a known clean state before trying another pair; use the verified remove action or discard the disposable ride/fixture if cleanup cannot be established. Use callback timeout/exception handling modeled on #86, deduplicate candidates, bound attempts and honor the existing process watchdog. Station presence, expected coordinate/direction, station ID, height and non-ghost tile element must agree. Do not infer success from object truthiness; the pinned station binding returns coordinate objects. Covers R1, R2.
- KTD3. Preserve existing top-level `OracleResult.status` compatibility; distinguish failure stages/reasons through structured, optional diagnostic fields and backward-readable log records. Separate callback/instrumentation and fixture errors from exhausted legal combinations. Audit existing web/run/library/calibration consumers; no behavior-changing UI redesign. Covers R2, R3.
- KTD4. Freeze the #85 corpus, not regenerate with a changed generator. Select one clean fixture/origin policy before scoring; preflight all footprints plus the leveling margin against valid owned land. Prefer one common origin for all designs, else pre-specify identical candidate origins and order for each matched pair, replay both arms at the same valid origin, and report unmatched cases. Use a fresh copy for each attempt and log fixture identifier/hash (without committing proprietary game saves/assets), OpenRCT2 build, exact commit, ride inputs and settings. This isolates harness effects from changing search; new-seed optimization is deferred. Covers R3, R4.
- KTD5. Evaluate on both the 25 submitted per arm and rated-only denominators. Primary comparison is tail quality: count/rate with intensity >9, excitement <2 and nausea >7 plus non-rated outcomes by class. Secondary: paired mean/median E/I/N, wins/ties, uncertainty interval, predicted-versus-actual residuals and measured lateral-g residuals for #41. Proposed decision rule for review: recommend ported only if verified rate is not worse, poor tails improve without worsening another tail, and paired median excitement is not materially lower (proposed tolerance 0.25); do not declare a win from one mean statistic or missing designs. If outcomes remain unresolved or criteria conflict, retain/defer and state what evidence would change the decision. Thresholds are product comparison heuristics, not physical safety standards. Covers R4, R5.

### High-Level Technical Design

```mermaid
flowchart TD
 A[Archived exact design and fixture] --> B[Preflight footprint and profile]
 B --> C[Place track in isolated game]
 C --> D[Enumerate station-specific candidates]
 D --> E[Try distinct entrance and exit]
 E --> F{Callbacks and readback match?}
 F -->|No, clean retry| E
 F -->|Exhausted or uncertain| G[Record failure, no rating]
 F -->|Yes| H[Verify effective profile, run test]
 H --> I{Actual rating readback?}
 I -->|No| G
 I -->|Yes| J[Record actual E/I/N and measurements]
 G --> K[Paired replay report]
 J --> K
 K --> L[Maintainer scorer decision]
```

State transition boundary: initialize isolated fixture → valid track → station access verified → configuration verified → test run and effective vehicle readback → rated or classified failure. A retry is permitted only after verified cleanup or fresh fixture; a malformed/missing callback is infrastructure failure, not a legal refusal. Never enter rated from any other state.

### Assumptions and risks

- OpenRCT2 0.5.3/f503f57 remains the replay target; version changes require a separate comparison. Verify exact scripting operation names and coordinate semantics against this version during implementation. The source supports removal and movement; it does not establish that candidate endpoints generated by a new wrapper are correct.
- The current source's station lookup includes all collected station tiles and checks only truthiness of entrance/exit readback; this is a plausible mechanism, not proof of seed 22's exact failure. Characterization and isolated runtime evidence must resolve the actual cause.
- The game can apply terrain, scenery and location-dependent ratings. Do not compare differently placed arms as though controlled. Repeated smoke ratings quantify fixture jitter before interpreting small differences.
- The legacy oracle writes a plugin to its configured plugin location. All checks here must use disposable game data and a dedicated plugin directory, never a running player's normal profile. Sequential calls avoid shared plugin collisions. If isolated runtime is unavailable, report blocked game verification rather than substituting simulation.
- Actual station mapping and candidate bound are implementation-time details; choose a deterministic finite bound proportional to legitimate positions and ensure callback/watchdog termination. No new scoring feature or dependencies unless reviewed.
- `CONCEPTS.md` currently describes older train-count limitations; if documentation is touched, correct only the relevant outdated clause with verified evidence, not unrelated concepts.

### Sources & Research

- `STRATEGY.md`: cheap scores for iteration, actual game as the rating bar, ordinary player placement as a distinct outcome.
- `rct2/oracle.py` (`_build_plugin_source`, `startTest`, `tryPair`, `openRide`, `score_track`); `tests/test_oracle.py` follows generated plugin, parser, and process-double patterns.
- `docs/solutions/integration-issues/openrct2-oracle-effective-profile.md`: reject nominal ratings without effective profile, preserve unknowns.
- `docs/benchmarks/2026-12-29-part-rating-comparison/{README.md,game-validation.md,runs.jsonl,game-runs.jsonl,game-controls-and-exports.json,summarize_game.py}`: corpus and comparison evidence.
- Pinned game source: [RideEntranceExitPlaceAction](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideEntranceExitPlaceAction.cpp), [RideEntranceExitRemoveAction](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideEntranceExitRemoveAction.cpp) and [ScRideStation](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/scripting/bindings/ride/ScRideStation.cpp). Confirm callbacks and exact tile identity, since the place action can move an existing building and exposed readback may be an object even when an access point is unset.

---

## Implementation Units

### U1. Characterize and repair station access placement

**Goal:** Eliminate avoidable station-access false refusals and false successes while keeping the track unchanged.

**Requirements:** R1, R2; AE1, AE2; KTD1, KTD2.

**Dependencies:** None; #86 is already merged.

**Files:** `rct2/oracle.py`, `tests/test_oracle.py`. Add a focused station-action double in the existing tests if necessary.

**Approach:** Characterize current pair enumeration and action/readback behavior before changing it. Partition candidates by actual station, prefer known valid combinations, allow distinct same-side and opposite-side positions, and verify cleanup and readback. Capture candidate IDs/coordinates, phase and result reason. Preserve the known-good multi-station and wrapped station behavior described in the oracle comments.

**Test scenarios:**
- Covers AE1: opposite-side same-tile exit fails, distinct adjacent exit succeeds; no change to track.
- Multiple stations (including wrapped station pieces): no candidate from station A can satisfy B, and each station independently has both required buildings.
- Zero stations, duplicate candidates, out-of-bounds/blocked location, all candidates refused: deterministic terminal failure; no ratings.
- Covers AE2: rejected entrance or exit, missing callback, exception, stale or null-sentinel station coordinates, wrong direction/height, wrong ride or ghost tile element: no false success. Verified cleanup before retry; failed cleanup aborts.
- A legal old opposite-side pair still succeeds; effective configuration logic from #86 remains unchanged.

**Verification:** Focused deterministic tests cover search, bounded termination, readback and cleanup. Runtime control plus seed 22 prove the implementation against the actual game in U2.

### U2. Record reproducible game evidence and run smoke checks

**Goal:** Reproduce the four representative cases and a known-good multi-station control under an isolated, versioned fixture.

**Requirements:** R2, R3; AE3; KTD2, KTD3, KTD4.

**Dependencies:** U1.

**Files:** `rct2/oracle.py`, `rct2/calibration_log.py`, `tests/test_oracle.py`, `tests/test_calibration_log.py`, `tests/test_openrct2_paths.py`; proposed benchmark replay entry point `docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py` and new `tests/test_replay_game.py`.

**Approach:** Add optional attempt/failure-stage diagnostics compatible with existing logs, construct a deterministic fixture manifest, and preflight all candidate footprints. Use original archived segments/chain flags and exported settings. Record game-build, fixture hash, origin and verified effective vehicle/profile alongside every result. Replay known-good Manic Miner and seeds 9 and 22 (both arms) first. Repeat control and one representative case from each arm at the same origin to detect instability. Document the ordinary player UI observations separately, not as oracle parity.

**Test scenarios:**
- Old calibration rows lacking diagnostics remain readable without fabricated values. New failure records contain structured stage/attempt reason and null ratings.
- Manifest or profile mismatch, blocked map origin, process failure and callback timeout are distinguishable; no attempt becomes a low rating.
- Retry uses unchanged segment identity and same preselected origin policy; previous attempts remain present and fixture reset is verified.
- Covers AE3: Manic Miner and the four archival cases retain exported settings, valid test runs and actual game outcomes; if seed 22 remains refused, preserve detailed evidence and mark replay decision withheld.
- Replay interruption/resume refuses conflicting manifest and never rescores already-completed identities silently.

**Verification:** Focused parser/log/replay unit tests and isolated OpenRCT2 smoke evidence. Explicitly distinguish verified in-game checks from skipped checks.

### U3. Replay 50 archived designs and prepare scorer recommendation

**Goal:** Produce a fair, traceable comparison for the maintainer under the repaired harness.

**Requirements:** R4, R5; AE4; KTD4, KTD5.

**Dependencies:** U2 passes its smoke gate. If U2 is blocked, do not scale the replay until resolved or a revised test plan is approved.

**Files:** `docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py`, `summarize_game.py` under the same directory (preserve reproduction of old data; version the new schema), `tests/test_replay_game.py`; add a new dated results directory under `docs/benchmarks/` containing manifest, attempt log, machine-readable summary and decision report. Record durable station-access learning under `docs/solutions/integration-issues/` and update relevant `docs/devlog.md` / `CONCEPTS.md` statements only after evidence exists.

**Approach:** Replay exactly the frozen 50 winners, not an evolution rerun. Keep each attempted placement, profile and outcome, and verify all 25 pairs are represented. Recompute statistics from raw records, include status breakdown and selection of final attempt, compare tail and paired metrics following KTD5, and report why ported should or should not become the default. Capture lateral-g residuals without fitting the model. Document separate ordinary player smoke results and the source/version limits.

**Test scenarios:**
- Covers AE4: missing arm stays in submitted denominator, no fabricated rating; rated counterpart is retained and pair excluded only from paired statistics.
- Duplicate attempts, mismatched manifest, non-finite values, stale readbacks, missing keys and zero complete pairs are handled explicitly rather than silently selecting an invalid result or crashing.
- All 50 distinct keys accounted for; independent summary recomputation matches; old #85 reports remain reproducible and unchanged.
- Mixed tail results, small typical E decline, missingness or incompatible placement produce a defer/retain recommendation rather than a forced switch.

**Verification:** Review raw attempt log, recalculated statistics and decision report against KTD5. No production scorer change; draft research PR for maintainer review.

---

## Verification Contract

- Targeted: existing `tests/test_oracle.py`, `tests/test_calibration_log.py`, `tests/test_openrct2_paths.py`, plus new replay tests. Characterization first; then run the whole `pytest` suite and record exact pass/fail totals and commit. Existing CI Tests and Browser demo must pass on the exact draft PR head; distinguish workflow success from actual written review findings.
- Game integration (not satisfied by unit tests): isolated OpenRCT2 pinned to f503f57 and versioned fixture, actual callback and complete readback evidence for control and representative exports, followed by corpus replay. Record exact phase and stop reason if blocked. No claim of ordinary TD6 parity from headless piece placement.
- Analysis: 50 identities, 25 seed pairs, all attempts retained, same fixture/location policy, raw-log-based summaries independently checked. Compare historical and repaired results without conflating fixture differences.
- Review: code review after harness implementation, evidence review after replay; preserve discovered regressions, documented limitations and a separate approval decision.

---

## Definition of Done

- #87: station search and evidence classification are regression-tested; actual game proof (or a specific unresolved blocker) is documented; accepted ratings preserve effective configuration. A blocked proof leaves the issue open.
- #72: repaired replay records all 50 unique identities and pass/fail reasons; report makes a transparent scorer recommendation using paired and tail metrics. A recommendation is not a default change.
- Each work unit has its own tests/evidence, no abandoned experimental code or private/game-owned data in the public repository, no production default changes, and the maintainer reviews the draft code and research PRs before merging.
- Compound the verified lesson: successful action callback plus matching state, reproducible environment, and classification of instrumentation failures vs product failures in a durable solution note. No documentation claim without evidence.
