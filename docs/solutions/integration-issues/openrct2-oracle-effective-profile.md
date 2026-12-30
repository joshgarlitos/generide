---
title: A rated ride is not evidence unless the effective game profile matches
date: 2026-12-29
category: integration-issues
module: rct2/oracle.py
problem_type: integration_issue
root_cause: action_schema_and_missing_readback
resolution_type: code_fix
tags: [openrct2, oracle, validation, calibration, td6]
related_components: [rct2/openrct2_paths.py, rct2/calibration_log.py]
---

# Verify the oracle's effective ride configuration

## Problem

During the [paired rating-model experiment](https://github.com/joshgarlitos/generide/pull/85), the known-good Manic Miner control was requested as one train of two cars but OpenRCT2 actually ran three trains of four cars. The old action guesses failed yet evaluation continued. The game's rating was real; it described the wrong configuration. The old parser could also substitute requested cars when the total built entity count did not divide evenly, or substitute the entire requested pair if there was no readback.

## Contract

- Match the default exported Mine Train profile: continuous circuit block-sectioned mode (34), lift speed 5, one train with two cars. When checking a saved Generide export, derive the four values directly from its TD6 header instead.
- Use the game's actual action schemas. Stop with `configuration_failed` on rejected action, exception, callback timeout or different observed settings. In Python, treat a nominal "rated" result with incomplete or mismatched readback as configuration failure with **no rating or measurements**.
- Preserve observed rather than requested settings in the check/calibration record. Read old log rows without fabricating the missing values. Leave search, scoring, generation and export behavior unchanged.
- Verify a known-good control and representative archived designs. Keep ordinary TD6 import/placement separate from headless piece placement; no assertion of normal import without evidence.

## Fix

OpenRCT2 0.5.3 (source commit `f503f57`) defines numeric vehicle action types and requires a `colour` parameter ([RideSetVehicleAction.cpp](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideSetVehicleAction.cpp)). [RideSetSettingAction.h](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/actions/ride/RideSetSettingAction.h) defines mode and lift speed as setting IDs 0 and 8. Set mode, lift speed, cars, and then trains. After opening the ride, read `ride.mode`, `ride.liftHillSpeed`, actual vehicle heads and count of car entities belonging to that ride. Reject a missing/nonpositive/indivisible train count, not just an out-of-range rating.

In `score_track`, separately parse the effective profile and actual car count before accepting the resulting ratings. Return unknown for unavailable readbacks. The run check now derives the low five lift-speed bits from the saved TD6 and persists the observed profile; calibration logs preserve that profile too. Old rows lacking the field remain readable, not newly verified.

## Real game evidence

On the proposed implementation based on main `a6ff9bbdf2003518f323d1a4ea14d1b7e1398546`, OpenRCT2 0.5.3 (f503f57, macOS arm64), disposable Forest Frontiers park and isolated plugin/profile, exact archived TD6 segment lists and chain flags:

| Design | Status | E | I | N | Observed mode / lift / trains / cars |
| --- | --- | ---: | ---: | ---: | --- |
| Manic Miner control (1 × 2 requested) | Rated | 3.06 | 3.44 | 2.53 | 34 / 5 / 1 / 2 |
| 9 fitted | Rated | 1.40 | 14.84 | 10.25 | 34 / 5 / 1 / 2 |
| 9 ported | Rated | 4.98 | 6.35 | 4.35 | 34 / 5 / 1 / 2 |
| 22 fitted | Entrance/exit placement failed | — | — | — | not reached |
| 22 ported | Rated | 4.99 | 6.76 | 4.53 | 34 / 5 / 1 / 2 |

All four rated cases had error=0 for all four setting/vehicle actions and built exactly two car entities. The failed station design was not rated and had null readback. Same ratings as the corrected disposable harness; the previous failed control used three trains of four cars. No regeneration, scoring switch, game save modifications, or ordinary install/placement occurred.

Reproduce by loading the exact archived segment list and chain flags into `score_track`, with a disposable park and separately configured plugin location. Launch the game through a wrapper that appends `--user-data-path=<isolated profile>`; this works with the no-subcommand invocation used here. Do not copy a generated plugin into an active game's real profile for integration tests. The CLI's normal track-design install and the player construction window are distinct; a successful TD6 round trip or headless build does not prove placement.

Focused tests: `python -m pytest -q tests/test_oracle.py tests/test_calibration_log.py tests/test_openrct2_paths.py` (87 passed). Tests cover exact action schema, malformed/missing readback, mismatched mode/speed/trains/cars, correctly rated profile, legacy unwitnessed count, saved-export settings and log propagation.

## Durable lesson

A third-party oracle is independent only when it evaluates the intended case. Require readback of relevant effective settings, record the actual configuration alongside the outcome, and distinguish instrumentation failures from product failures. Do not discard refusals or turn unknown outcomes into low scores. Keep ordinary player acceptance and seed 22's station entrance/exit as separate open checks.
