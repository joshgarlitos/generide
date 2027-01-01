---
title: Improve Sideways-Force Rating Accuracy - Plan
type: fix
date: 2027-01-01
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-plan-bootstrap
execution: code
---

# Improve Sideways-Force Rating Accuracy - Plan

## Goal Capsule

**Goal:** Make Generide better at recognizing Mine Train designs that OpenRCT2 rates as too intense or nauseating, before spending time building them in the game.

**Approach:** Use the 50 archived coasters to isolate two potential faults: underestimated sideways forces in the simulation and a missing penalty in the ported rating calculation. Verify each independently before choosing a correction. Compare the correction against the same fixed tracks, then perform a separate game test on previously unseen designs.

**Authority:** Josh has requested a plan, not implementation of #41. After approval, use a separate branch and draft pull request. No merge, release, scoring-default change, or personal game-save changes without separate approval. Stop for review if the game measurements cannot be verified, if a proposed correction requires broader physics or search changes, or if validation fails.

- Tracking: [Issue #41](https://github.com/joshgarlitos/generide/issues/41).
- Baseline: the approved #93 candidate `584afa9a8b66791566b370454ef415235528791e`, including the default change and combined documentation. Before implementation, verify that merged main contains the same code; pin that commit rather than assuming the branch was merged.

## Product Contract

### Problem Frame

Generide searches thousands of candidate coaster layouts using its simulation and estimated ratings. It then tests selected rides in OpenRCT2 to obtain the game's actual ratings. A small numerical error in estimated sideways force (lateral G) can matter because the game applies penalties at specific thresholds.

The [independent validation report](../benchmarks/2026-12-30-ported-default-validation/README.md) tested 50 distinct Mine Train designs using two cars, one train, a 5 mph lift, and Continuous Circuit Block Sectioned Mode. It supports the ported rating model as the default. It also exposes a remaining error: the ported design from seed 34 was estimated at 6.66 intensity, but the game rated it 14.38.

| Seed and search model | Estimated lateral G | Game lateral G | Estimated intensity | Game intensity |
|---|---:|---:|---:|---:|
| 34, fitted | 2.750 | 3.01 | 6.47 | 9.55 |
| 34, ported | 2.867 | 3.14 | 6.66 | 14.38 |
| 35, fitted | 2.978 | 3.27 | 7.24 | 15.05 |
| 35, ported | 2.156 | 2.35 | 5.81 | 6.62 |

The method labels identify how each ride was selected. The archived estimated intensity is the same ported calculation for both search methods, not a comparison of two estimation formulas.

The full archive shows a systematic difference, not just one outlier. On all 50 unique rated records (seeds 26–50, one record per model and seed; exclude repeats and controls), the estimate was low. Mean absolute error was 0.234g, with a signed error range of −0.302g to −0.135g. The simulation missed 16 of 25 rides above 2.80g and five of nine above 3.10g. There were no false positives at either breakpoint. See [raw game records](../benchmarks/2026-12-30-ported-default-validation/attempts.jsonl).

A second finding is more direct. The [game's Mine Train definition](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/ride/rtd/coaster/MineTrainCoaster.h#L66-L81) includes a lateral-G penalty. [The actual game calculation](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/ride/RideRatings.cpp#L2063-L2098) changes it strictly above 2.80g and 3.10g. Generide's `rct2/ratings.py` defines the modifier coefficients but `calculate()` currently does not apply the modifier before its general intensity penalty. Correcting the physics alone would therefore not restore that rating behavior. This could explain part of seed 34's unusually large discrepancy, but the exact contribution and build conditions must be verified.

These are thresholds in a video game's scoring system; they are not physical coaster safety limits.

### Requirements

- R1. Reproduce the archived numerical and breakpoint errors without changing track geometry, settings, or original records. Record measured and estimated G-forces and ratings separately.
- R2. Establish whether the estimated peak sideways force is wrong because of speed, the selected track-piece factor, unit conversion, tick sampling, or another verified cause. Do not refit an obsolete coefficient: `rct2/physics.py` already uses the game's per-piece formula. Avoid an unexplained global multiplier.
- R3. Establish the exact effect and ordering of the game's lateral-G penalty for Mine Trains. Keep a scoring correction separate from any physics correction so each effect can be measured. Repair only source-confirmed behavior.
- R4. Test any proposed correction against locked, previously unseen Mine Train designs measured in the same verified game fixture. Compare the same tracks with the unchanged baseline and each candidate; keep all failures and record why a game score is unavailable.
- R5. Preserve construction validation, export geometry, historical records, explicit fitted selection, and reproducibility with the original code revision. Report all changes to current estimates clearly. Do not promise that the simulator equals the game.

### Acceptance Examples

- AE1. Covers R1/R2. Seed 34 ported remains the same design and configuration; the diagnostic records 2.867g versus 3.14g, not a new track or a rounded header value.
- AE2. Covers R3. A lateral G input of exactly 2.80g receives no excessive-force penalty, 2.81g receives the lower penalty, 3.10g still receives the lower penalty, and 3.11g receives the upper penalty. Validate fixed-point rounding and the subsequent general intensity penalty against source arithmetic.
- AE3. Covers R4. Missing or mismatched game settings, station access, or ratings invalidate a comparison. A failed test is not assigned a zero rating. A validation set that lacks cases above either threshold is insufficient evidence for the threshold gate.
- AE4. Covers R5. A low-force track, straight piece, or legacy fitted-run reproduction remains covered by existing behavior and export tests. Any change to shared simulated stats or fitted results is explicitly measured, not silently accepted.

### Scope Boundaries

Includes Mine Train sideways-force measurement and the directly related scoring modifier only. No new ride types, search algorithm changes, different vehicle profiles, unrelated scoring modifiers, construction rules, guest opening or park-specific placement. The ordinary TD6 catalog preview and broader accuracy of vertical G, speed, or park-scene bonuses remain separate work unless the evidence shows a specific dependency and Josh approves a revised scope.

## Planning Contract

### Key Technical Decisions

- KTD1. **Use existing evidence first, and keep a frozen baseline.** Reuse the archived runs and original game results rather than asking OpenRCT2 to rate them again. The baseline must reproduce the archive before any candidate is evaluated. Governs R1 and R4.
- KTD2. **Separate measurement from rating.** The formula in `physics._lateral_g()` uses the faster of entry/exit speeds and per-piece OpenRCT2 factors; the real game evaluates per tick. First inspect that approximation and its inputs. The penalty in `ratings.calculate()` is a different problem: port it only when the upstream behavior and ordering are confirmed. Compare baseline, penalty-only, physics-only (if justified), and combined candidates with the same inputs. Governs R2/R3.
- KTD3. **Use measured runtime G-forces, not rounded TD6 headers.** Earlier fitting absorbed downward rounding of 0.32g in exported headers (see `physics.py` and the devlog). The existing versioned oracle validates actual train settings and station access. Preserve its failure semantics and artifact digests. Governs R1/R4.
- KTD4. **Use independent game testing to decide, not the simulator's own score.** Freeze the candidate and metrics before new game data is opened. The 50 archived designs are now diagnostic data, not a blind validation set. Generate 25 new matched seed pairs (51–75) with the frozen baseline, 120 generations, population 40, 30 × 30 footprint and 4,600 evaluations per arm, matching the prior benchmark. Score identical exported designs under each candidate without regenerating tracks. Governs R4.

### High-Level Technical Design

```mermaid
flowchart TD
  A[Archived tracks and game measurements] --> B[Reproduce baseline and inspect force error]
  B --> C[Source-derived penalty candidate]
  B --> D[Physics candidate only if cause is verified]
  C --> E[Compare fixed designs and freeze candidates]
  D --> E
  E --> F[New fixed tracks generated by baseline]
  F --> G[Verified game test and comparison]
  G --> H[Recommendation and owner review]
```

### Assumptions and open questions

- The target is OpenRCT2 0.5.3 build `f503f57` used in the archive. Verify the game build's penalty configuration and exact raw velocity/speed conversion before modeling an adjustment.
- The archived rows provide maximum G-force but not the exact game tick and element that produced it. If static traces cannot distinguish speed versus factor/sampling errors, instrument a disposable game test on the four documented cases. Do not assume faster entry/exit speed explains the error.
- The success criteria below are proposed for review. A fixed-track comparison measures rating fidelity, not whether evolving with the revised model produces better new rides. Because a rating or physics correction can affect search rankings, do not recommend merging a behavior-changing candidate on fidelity alone. Propose a separate matched search-quality experiment for Josh to approve before a production change.

## Implementation Units

### U1. Reproduce and diagnose the existing error

- **Covers:** R1/R2/R3, KTD1/KTD2/KTD3.
- **Files:** `rct2/physics.py`, `rct2/ratings.py`, `docs/benchmarks/2026-12-30-ported-default-validation/{runs.jsonl,attempts.jsonl,manifest.json}`, `docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py`, `tests/test_physics.py`, `tests/test_ratings.py`.
- **Approach:** Recompute each baseline from archived segments and exported chain flags. Match all 50 unique keys and design hashes. Produce per-track absolute/signed residuals, breakpoint false negatives and false positives, and maximum-force element, segment type, banking, and entry/exit speed from the simulated trace. Compare the current factors and fixed-point conversion to the pinned game source. Verify that the current ported ratings do not apply the declared excessive-G modifier. If needed, use only a disposable game profile to collect raw speed, segment identity and peak force readings on seeds 34 and 35, both models, plus a known-good control. Preserve raw data in a new benchmark directory.
- **Test scenarios:** Duplicate/missing pair rejected; original archive digest and baseline metrics reproduced; track with no lateral factor has no spurious force; left/right and banked/unbanked cases preserve the documented factor relationships; seed 34 and seed 35 comparisons agree with stored readings. Stop if the baseline or fixture cannot be reproduced. No production logic changes in this unit.

### U2. Isolate the rating calculation and physics correction

- **Covers:** R2/R3/R5, KTD2/KTD3. Depends on U1.
- **Files:** `rct2/ratings.py`, `tests/test_ratings.py`, `rct2/physics.py`, `tests/test_physics.py`; shared call-site regressions in `tests/test_fitness.py` and `tests/test_rating_model_default.py` as applicable.
- **Approach:** Add failing characterization tests before changing behavior. For the penalty, use the exact source and Mine Train coefficients; apply the scoped correction before the general intensity penalty. Test penalty-only with unchanged simulation, then with measured game force injected as a diagnostic upper bound. If U1 identifies a verified physics mismatch, correct only that mechanism separately. A blanket force multiplier based on one cohort is not accepted. Compare each candidate using the fixed archive; no changes to saved runs or legacy model selection. Keep component-level results so the effect of each change is inspectable.
- **Test scenarios:** At 279/280/281/310/311 hundredths of G, verify exact scaled contribution, upper tier replacing rather than accumulating the lower tier, and resulting intensity-driven excitement adjustment. Include negative vertical-G clamping and fixed-point integer behavior, baseline below thresholds, high/low-force tracks, matched segment factor and speed tests. For a physics candidate test the specific verified cause, stationary or straight segments, and the representative banked/unbanked cases. Retain export, construction and completion regressions; any unexplained change outside the scoped effect blocks the candidate.

### U3. Validate on new fixed designs and decide

- **Covers:** R4/R5, KTD4. Depends on U2.
- **Files:** New reports and isolated runner under `docs/benchmarks/2027-01-01-lateral-g-calibration/`; reuse the existing replay and summary patterns, especially `tests/test_replay_game.py` and `tests/test_summarize_replay.py`. Do not edit previous published runners or raw records.
- **Approach:** Freeze candidate commits and the acceptance criteria below, then create the 50 baseline-generated designs using seeds 51–75. Preserve settings, exact segment lists, hashes and evaluation budget. Use the isolated versioned game fixture; run a known-good control and a small representative smoke set before the full batch. Record repeated controls, station access, readback and ratings. Recompute baseline and candidate estimated ratings and compare per-design G and rating error. Use separate runs/records for each candidate, one actual game measurement per design when fixture and design hashes agree. If high-force cases are not represented, report insufficient coverage; do not silently replace the samples. Keep all raw results and a concise summary.
- **Test scenarios:** Missing or duplicate records rejected, mismatched configuration blocked, identical repeated-control ratings, all 50 verified comparable records, both breakpoint classes represented, no omitted failures. Recompute the summary from a clean checkout and compare with the archived output. The game test budget is one 50-design batch plus smoke/repeats; request approval before expanding it.

## Verification Contract

These proposed gates apply to new fixed designs (not the exploratory archive). They should be agreed before implementation. A penalty-only correction has no reason to change the force residual itself; evaluate it against the rating gates. A physics correction must pass the force gates as well. If neither candidate meets its applicable gates, keep current behavior and report the evidence.

| Check | Proposed pass condition |
|---|---|
| Valid evidence | All 50 distinct designs receive verified ratings on a common fixture; both sides of each force threshold represented; exact hash and profile checks pass. |
| Lateral-force accuracy | For a physics candidate, mean absolute error reduced by at least 25% vs baseline on the fresh set; at each breakpoint, false-negative count falls or stays equal and false-positive count does not increase, with improvement at least at one breakpoint. |
| Ratings accuracy | For each candidate, mean absolute intensity error decreases; mean absolute excitement and nausea errors do not increase by more than 0.10 rating points. Report medians, extreme-rating misses, and per-design regressions, including the worst cases. |
| Scope and compatibility | Geometry, chain flags, construction validity, existing serialized records, explicit model selection, and historical reproduction with the pinned historical code remain intact. Any shared physics effect is explained. |
| Automated checks | Focused tests for physics, ratings, default selection, replay, summary, fitness and export pass. Full `python -m pytest -q` passes; exact-head GitHub Tests, Browser demo and Claude Code Review runs succeed. Review findings and unavailable checks are stated separately. |

## Definition of Done

A reviewable draft PR contains the smallest validated correction, or a documented no-change recommendation if evidence does not justify one. The report distinguishes the contribution of sideways-force estimation from the missing rating penalty, provides original and new game evidence with reproducible configuration and explicit limits, and records whether each proposed gate passed. No change is merged or published until Josh reviews the results. A behavior-changing candidate requires a separate matched search-quality experiment before a merge recommendation.

### Sources and research

- [Issue #41](https://github.com/joshgarlitos/generide/issues/41) and `docs/devlog.md`: prior historical fitting work and risks of relying on rounded header values.
- `docs/solutions/integration-issues/openrct2-oracle-effective-profile.md` and `docs/solutions/integration-issues/openrct2-station-access.md`: independent game verification conditions and failure classification.
- [OpenRCT2 scoring function at the verified build](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/ride/RideRatings.cpp#L2063-L2098) and [Mine Train definition](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/ride/rtd/coaster/MineTrainCoaster.h#L66-L81): strict breakpoints and modifier; verify runtime configuration against this build, rather than inferring game behavior from Generide's formula alone.
