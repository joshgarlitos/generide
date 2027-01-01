---
title: Import a saved park and verify that a generated ride fits
type: feat
date: 2027-01-01
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-plan-bootstrap
execution: code
---

# Import a saved park and verify that a generated ride fits

> **Review decision:** approve Units 1–2 first. Units 3–4 are subsequent work orders; do not start them until reviewed. The existing [site-aware plan](2026-10-09-0326-feat-site-aware-ride-fit-plan.md) remains the broader contract for #78. This plan extends its saved-park import phase using the completed pilot; it does not replace its no-site contract or authorize merging.

## Goal Capsule

- **Objective:** Generate a playable Mine Train for a player-selected area in any compatible OpenRCT2 saved park, and know it fits before trying to install it. The desert park is one test case, not a product constraint.
- **Means:** Import real map tiles into the existing site model, accept only fitting playable results, then verify selected candidates on an isolated copy of the original terrain (KTD1–3).
- **Authority:** The requirements define player behavior; technical decisions define implementation. Keep the current rating default and existing no-site behavior.
- **Stop conditions:** Missing or ambiguous map data; changed source park/fixture hash; an unsafe or unisolated game launch; regression in no-site output; or any request to modify live park data. Report the blocker rather than loosening constraints.
- **Execution profile:** One work order/feature branch at a time; test-first, review, draft PR, explicit Josh approval before any merge, release, or next work order. #41/#95 are independent; neither is required for this plan.
- **Tail ownership:** The executor owns tests, CI and a reproducible evidence report until handing back a reviewable PR. No unattended launch in the player's active game.

---

## Product Contract

### Problem Frame

The engine already accepts a site file: an irregular mask, ground height, and station anchor. But supplying that file requires manual work, and a construction-valid track may still violate the site's boundaries or blocked tiles.

The January 1 pilot used a read-only map probe on a saved-park copy. It read all 16,384 tiles; a 15 × 20 selected plot produced a 7 × 20 Mine Train. A first candidate was construction-valid but crossed two blocked tiles; a second fit and completed. All 58 pieces of the second candidate were then placed in an isolated copy of the original park without flattening terrain, and the game rated it 4.91 excitement, 6.10 intensity, 3.83 nausea. The original save was unchanged. See [pilot evidence](../park-read-spike.md).

The feature must generalize: map size, region dimensions and shape, terrain, obstacles, anchor, orientation, rating targets, and search settings come from the player or the selected park. Nothing is hard-coded to the pilot's 128 × 128 map, 15 × 20 plot, station coordinates, terrain, or resulting design. The initial supported ride type remains Mine Train; other ride types and unsupported game/save formats are separate work, not silently treated as compatible.

The proof distinguishes three things: the track's geometry is valid, its mapped footprint fits, and the game accepts the placement in this park. A player should not have to infer one from another.

### Requirements

This is a follow-up to original R1–R11; use the original IDs when discussing that plan. The IDs below belong to this work order.

- **R1. Safe import.** Select a local saved park, a region and first-station tile. Read the source without changing it or the user's normal OpenRCT2 profile. Generate a versioned site from the exact tiles.
- **R2. Conservative constraints.** Treat unowned land, water, existing track, paths, scenery, walls, and other obstacles as blocked. Use the highest ground corner on sloped tiles. Unknown or missing data must never default to usable flat land.
- **R3. Correct placement.** Record the region's map origin, source hash, station anchor, height units and explicit game direction. Return world coordinates for the station, not site-relative coordinates presented as global coordinates.
- **R4. Fit acceptance.** An ordinary export/install presented as a site-fitting ride must be construction-valid, simulation-completed and have zero outside, blocked or below-ground violations. Keep graded search penalties; if no qualifying ride exists show the best attempts, exact reasons, and no normal install/placement instruction. An explicit diagnostic view may retain non-fitting candidates but must not mislabel them.
- **R5. Reproducibility.** Persist the derived site and input metadata with the run. A rerun uses the saved derived site, not whatever the original park happens to look like today. No automatic uploads of a player's park, maps, screenshots or source paths.
- **R6. Actual terrain verification.** For a selected qualifying candidate, build in a distinct, disposable copy of the specified park at the explicit mapped anchor and game direction, without landscaping, removing obstacles, expanding land ownership or altering game settings to bypass rules. Report exact placement, test-lap and entrance/exit results. A verified piece-by-piece placement is not proof that the exported TD6 UI places at the same cursor tile or that paths connect.
- **R7. Local selection.** Provide a map preview to select the region and station visually. Show owned/blocked tiles, slope and coordinates; show the fitting ride in context and whether it was merely simulated or checked in the actual park.
- **R8. Compatibility.** With no site, the same seed and settings produce the same result as main. Existing hand-authored site JSON remains supported. The hosted browser demo stays independent of local game/save access.
- **R9. Generality and player control.** Derive map size and legal region limits at import time. Support differently sized regions, irregular owned boundaries, varying terrain and obstacles, arbitrary valid station anchors and all four rotations. Preserve the existing user-selected rating windows, station length, seed and search budget. No assumptions about the pilot's coordinate system origin, dimensions, objects or ride shape. Report supported limits and unsupported park formats clearly.

### Success Criteria

1. Import three deliberately different synthetic park/region fixtures: a small flat plot, an irregular plot with water, paths and holes, and a larger sloped plot on a map with a different size and origin. Each must produce its independently specified mask, conservative heights, and coordinate transform across arbitrary station anchors and rotations. Include the pilot-shaped fixture as an additional regression, not the only success test. A player can choose a compatible saved region without authoring JSON.
2. A blocked-tile counterexample is retained as a diagnostic, but cannot be exported or installed as a fitting playable ride. A fitting, completed ride is exported with correct map coordinates.
3. Reproduce the original pilot as one actual-game regression, then repeat on a distinct authorized park or a deliberately constructed disposable game fixture with different terrain and boundaries. Both use the same generic importer and verification code, unchanged source hashes, no leveling, and explicit placement/test-lap outcomes. Do not require every request to yield a ride; a no-fit result with accurate reasons is valid. Do not claim universal compatibility from any finite set of fixtures.
4. Validate the local UI on a full workflow: import, select, generate, inspect reasons and placement, then explicitly choose whether to install. No user-facing install if fit failed.

### Scope Boundaries

- **First delivery (Units 1–2):** import a region by explicit coordinates through a local interface and make the fit acceptance check reliable. This is the smallest useful and verifiable slice.
- **Second delivery (Unit 3):** add actual-terrain verification and explicit distinction between flat-fixture and park-copy results.
- **Third delivery (Unit 4):** visual selection in the local UI. The old plan's browser painter, screenshot pre-fill, automatic queue routing, automatic anchor search, higher-quality candidate reranking, and broad rating/physics improvements remain future work. Support one user-selected anchor initially.
- No automatic installation or park changes, new ride types, game asset redistribution, public upload of private park data, or #95/default changes.

### Acceptance Examples

- **AE1:** a tile whose ownership is land-for-sale but not owned is blocked; ownership combining owned and available is usable if otherwise clear. A sloped tile uses its maximum corner height, not just its base.
- **AE2:** a candidate touches a path or tree while geometrically valid: the result says it does not fit, names the blocked tiles, and cannot be installed as a fitting result.
- **AE3:** a playable candidate fits at a rotated anchor: result shows the correct global tile and actual game-direction transform; no implied TD6 cursor mapping until verified.
- **AE4:** missing map record, malformed ownership, truncated output or source hash mismatch fails with an actionable error, not a partly usable site.
- **AE5:** existing no-site fixed seed remains byte-identical.

---

## Planning Contract

### Key Technical Decisions

- **KTD1 — Isolated game launch.** Reuse the proven separate `--user-data-path` pattern, packaging a fresh disposable copy and minimal required local configuration. Put only the reader plugin in the scratch profile. Fail if the binary or assets are unavailable. Use a bounded process, kill only the owned child, and expose no private paths in public logs. The old instructions to put a probe in the real plugin directory are obsolete.
- **KTD2 — Separate fit from construction.** Existing `rct2/site.py` owns the fit predicate. Use that predicate plus construction validity and simulation completion at the final export/install boundary; do not make invalid search mutations illegal. Validate source and world-to-site transforms in one place, and store metadata beside the existing versioned site so legacy manual sites still load.
- **KTD3 — Park verification is not flat calibration.** The current `rct2/oracle.py` deliberately executes land leveling around the track. Add an explicit mode or separate placement helper that never does so when checking a specific park; preserve flat oracle behavior and its independent CI fixtures. Pin game version and fixture hash; distinguish game direction from the engine's heading labels (the existing NORTH maps to increasing y). Never choose the more favorable placement or clear terrain after a failure.
- **KTD4 — Acceptance artifact, not new model.** Record quality estimates and actual ratings as distinct fields. The baseline simulation estimated the fitting pilot's ride length at 369 m, narrowly below the 370 m modeled length threshold; the game measured 375 m. This explains one rating cliff, but not all error. Do not tune length correction or change the rating default as part of #78.
- **KTD5 — Local privacy.** Raw map read and source park stay local. Sanitized deliberately constructed tile fixtures and aggregate results can be stored in the repo; no private original park, track, screenshot or filesystem paths.

### Data and Failure Flow

```mermaid
flowchart LR
  A[Saved park copy] --> B[Isolated read-only probe]
  B --> C[Validate tiles and map units]
  C --> D[Site mask + origin + anchor]
  D --> E[Existing part-based search]
  E --> F{Buildable, completed, zero fit violations?}
  F -- No --> G[Diagnostic result; no fitting export]
  F -- Yes --> H[Fit-checked TD6]
  H --> I[Optional isolated actual-park verification]
  I --> J[Placement, ratings and remaining checks]
```

### Assumptions and Open Questions

- The private pilot proves data availability on OpenRCT2 0.5.3 f503f57, not every release. Reject unsupported/unknown schemas; pin a supported version initially.
- For an imported site, conservative maximum corner height may reject layouts that the game would allow with more precise clearance logic. Prefer false rejection to false fit for the first release; actual game check remains the next validation layer.
- The exported TD6's entrance/exit positioning and construction UI cursor placement differ from the oracle's independently placed entrances. Unit 3 must describe the distinction and test actual TD6 placement when supported, or explicitly leave it manual.
- Verify normal game availability of the Mine Train and affordability, if relevant. Do not use cheats or changes to the original park as shortcuts.
- No claim about guest flow, queue capacity, park-specific rating improvement, or a best-fit rate beyond observed seeds.

---

## Implementation Units

### U1. Import a local park region using an isolated reader

**Goal:** Turn a saved region into a valid site without modifying the game or requiring manual grid editing.

**Requirements:** R1–R3, R5, R8–R9. **Dependencies:** Existing site model and completed probe.

**Files:** new `rct2/parkimport.py`, `tools/park_dump.js`, `tests/test_parkimport.py`, synthetic fixture under `tests/data/`; reuse relevant isolation guard in `rct2/openrct2_paths.py`; document CLI/usage in README.

**Approach:** Use a typed, versioned output contract identifying bounds, map size, source and game hashes, and a complete row for every requested tile. Read only fields relevant to each element type; capture surface and obstacles. Source ownership bits and corner height formula are established in the spike. Add a local CLI import path or entry point accepting the park path, inclusive map bounds and station anchor, and writing a site file/metadata. Validate region, map bounds, output completeness and input hash; keep config and copy outside the live profile.

**Test scenarios:**
- Owned vs available, combined ownership, water, paths, scenery, track, walls and unknown elements; sloped vs double-height corners.
- Independently specified masks in small flat, irregular obstructed, and larger sloped fixtures with different map sizes, offsets, dimensions and anchor positions; all four rotated heading transforms. The 15 × 20 pilot fixture is an extra regression. Reject invalid or blocked anchors and unsupported region sizes.
- Duplicate/missing tile, out-of-bounds, malformed values, timeout, missing completion marker, game failure, changed source hash.
- Stub launch proves temporary-profile-only access, process cleanup and original file/hash preservation; no dependence on installed game in unit tests.

**Verification:** `pytest tests/test_parkimport.py tests/test_site.py`. Read a small authorized real park region once on macOS; show counts, correct transform, and identical source hash before/after. Use the generic interface without changing code or supplying pilot-specific defaults. Do not persist the actual park in Git.

### U2. Enforce fitting playable exports and correct placement metadata

**Goal:** A site run never describes a blocked or unplayable track as a successful fitting export.

**Requirements:** R3–R5, R8–R9. **Dependencies:** U1 metadata contract; compatible existing site files.

**Files:** `evolve_coaster.py`, `rct2/evolution.py`, `rct2/runrecord.py`, `rct2/webui.py`, `rct2/openrct2_paths.py`; `tests/test_evolution.py`, `tests/test_runrecord.py`, `tests/test_webui.py`, `tests/test_openrct2_paths.py`; add CLI integration regression where needed.

**Approach:** Reuse the existing tracker and site predicate. Retain the best candidate satisfying all three final conditions, even if a non-fitting attempt has a higher fitness score. Keep diagnostic results distinct and emitted reasons explicit. Reject normal download/install actions for a site result that has not passed the combined gate. Display local coordinates only for local hand-drawn sites; world coordinates and verified rotation for imported sites.

**Test scenarios:**
- Construction passing while 2 blocked tiles remain reproduces the pilot failure; no ordinary fitting export/install.
- Best score fails fit, lower-scoring candidate fits and completes; lower-scoring qualifying candidate is selected.
- Fitting candidate stalls, no fitting completed candidate; report both reasons without a success claim.
- No-site and old hand-authored-site regression; checks enforce the same gate through CLI, run summary and local web endpoints.
- Saved site reused after original changes; world coordinate and game direction round-trip.

**Verification:** focused tests above, existing no-site fixed-seed digests, full `pytest -q`. Compare the synthetic fit/no-fit cases and private pilot against baseline without requiring an active game. Report exact CI results and review the changes before handing back a draft PR.

### U3. Verify a qualifying candidate on the original terrain

**Goal:** Report whether the actual game can place and rate a candidate at the selected site without changing terrain.

**Requirements:** R6, R8–R9. **Dependencies:** Units 1–2 and separate approval.

**Files:** `rct2/oracle.py`, `rct2/openrct2_paths.py`, `rct2/runrecord.py`, `rct2/webui.py`, corresponding tests including `tests/test_oracle.py` and `tests/test_openrct2_paths.py`.

**Approach:** Keep flat oracle as an explicit existing mode. Actual-terrain mode uses same immutable save identity, mapped anchor and orientation, a fresh profile, and no landscaping or clearance-bypass action. Report placed piece count, access results, effective settings, actual ratings, or precise failure. The export's TD6 entrance geometry and manual placement must remain distinct from a piece replay until validated.

**Test scenarios:** no terrain leveling or ownership actions in park mode; flat mode unchanged; all headings; exact anchor and absolute base height; obstacle failure preserved; no rating accepted without verified access/config; source unchanged; stale source blocks replay.

**Verification:** unit tests and two isolated game checks on authorized copies: a valid candidate that places and completes and a blocked candidate that refuses, including a distinct map shape/size and terrain from the pilot. Pin the source and record raw results locally; re-run a known flat-fixture control to confirm unchanged behavior. No real saves or game UI changes.

### U4. Select a region and inspect fit visually

**Goal:** A player can choose the plot and station with the local UI rather than entering coordinates by hand.

**Requirements:** R1–R3, R7–R9. **Dependencies:** Units 1–3 and separate approval.

**Files:** `rct2/webui.py`, `rct2/settings.py`, `rct2/webui_static/app.js`, local stylesheet, `tests/test_webui.py` and browser tests under `demo/tests/` as applicable to shared surfaces. Do not add local game capabilities to the static demo.

**Approach:** Show a local map preview with owned/blocked surface, slope and world coordinates. Select a bounded region and station; preview before submitting. Keep the selector independent of map layout; support varying sizes and irregular blocked masks, and keep the existing user-controlled rating and search settings. Validate on server, show matching track/terrain footprint, and label estimated vs actual-park verification, including the remaining path/cursor limitations. Treat game unavailable/unsupported as an explicit state.

**Test scenarios:** keyboard and pointer selection, invalid anchor, empty/unsupported map, source changed, result with no fit vs fit, actual-park verification failure, no-site and hosted demo unchanged.

**Verification:** local UI endpoint tests, focused browser QA on desktop and mobile, exact seeded calculation checks; run `python3 tools/build_demo.py` and existing demo tests to protect static demo contract.

---

## Verification Contract

| Gate | Evidence required |
| --- | --- |
| Each unit | Focused tests, exact code diff inspection, clear failures; don't silently relax exclusions |
| Before PR review | Full Python suite, existing browser demo workflow, exact-head CI and review findings disposition |
| Import smoke | Source copy hash unchanged, complete tile count, schema and map units confirmed |
| Fit gate | Counterexample rejected, fitting playable candidate exported, fixed-seed no-site output unchanged |
| Park verification | Exact source hash and game settings, no leveling; placement and rated test lap or explicit failure |
| UI | Region/anchor selection across different map layouts and result states verified; no game install without Josh's action |

## Definition of Done

- For first delivery, Units 1–2 and their tests pass; reviewed draft PR links the plan and source evidence; no merge without explicit approval.
- At subsequent deliveries, original-terrain verification and visual picker meet their own acceptance checks. Old no-site seed outputs remain unchanged.
- No private park artifacts, temporary probe copies, abandoned implementations or unsupported claims in the public diff.
- Maintain #78 as the parent tracking issue, record each work order and measured outcome, and update the portfolio only after approved shipped changes.
- Separate work orders for score accuracy/search-quality (#41), automatically choosing anchors/queue placement, and browser-only site painting.

## Sources

- [Site-aware generation plan and owner decisions](2026-10-09-0326-feat-site-aware-ride-fit-plan.md)
- [Park-read spike and pilot evidence](../park-read-spike.md)
- Existing implementation: `rct2/site.py`, `rct2/evolution.py`, `rct2/fitness.py`, `rct2/runrecord.py`, `rct2/oracle.py`.
- OpenRCT2 f503f57: [ownership bits](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/world/tile_element/SurfaceElement.h), [map corner heights](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/world/Map.cpp), [script baseHeight binding](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/scripting/bindings/world/ScTileElement.cpp).
