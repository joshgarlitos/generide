---
title: Verify station access before accepting an OpenRCT2 rating
date: 2026-12-30
category: integration-issues
module: rct2/oracle.py
problem_type: integration_issue
root_cause: restricted_search_and_unverified_action_results
resolution_type: code_fix
tags: [openrct2, oracle, station, entrance, exit, test-reliability]
---

# Verify station access before accepting an OpenRCT2 rating

## Problem

The automatic game test could not rate one of the 50 archived Mine Train designs from [PR #85](https://github.com/joshgarlitos/generide/pull/85): seed 22, selected by the fitted rating model. The track pieces were all built, but the entrance and exit were not. A player later built the same exported design and tested it without changing the track.

The automated test tried opposite sides of the same station tile. It also ignored placement-action errors and treated a returned coordinate object as proof that the building existed. OpenRCT2 can return a coordinate object for an unset entrance or exit.

## Change

Read the station index, direction, and height from the actual completed station track. Try opposite-side locations first and then other distinct adjacent positions. Confirm both action success and the actual non-ghost entrance/exit tile elements, including the correct ride, station, height, and facing direction. Reject missing callbacks and inconsistent readback. If an exit is refused after placing an entrance, remove the entrance and verify removal before trying another pair.

The game check records each attempt and why it failed. Existing logs without access records still read correctly. A new rating must have both verified station access and matching effective train settings. The benchmark checks that the track and its land-leveling margin fit the same test park before running. A three-tile margin around the actual footprint replaces the former oversized 20-tile default; the replay pins it explicitly.

## Evidence

A generated-JavaScript regression harness exercises actual generated search code against a fake game API with separate action and tile state. Before the fix, nine of twelve test cases failed, including falsely opening a ride when actions were refused or the returned geometry was wrong. All twelve pass after the repair. The real game tests independently check the API assumptions.

The isolated replay used OpenRCT2 0.5.3 (f503f57), a copy of Forest Frontiers, common origin (100, 90), a three-tile land margin and 34 / 5 mph / 1 train / 2 cars. The recorded code commit for this run is `0fe1445b58793be443d92a4898fa51ea3f9be6e9`. The four known TD6 export hashes matched the archived exports. An earlier smoke attempt failed the map preflight because the Python preflight and game used different margins; the corrected run used identical margins.

| Design | Excitement | Intensity | Nausea |
| --- | ---: | ---: | ---: |
| Manic Miner (two stations) | 3.07 | 3.44 | 2.53 |
| Seed 9 fitted | 1.40 | 14.84 | 10.25 |
| Seed 9 ported | 4.98 | 6.35 | 4.35 |
| Seed 22 fitted | 5.43 | 9.70 | 6.64 |
| Seed 22 ported | 5.00 | 6.76 | 4.53 |

The control and both seed 9 rides repeated exactly. The seed 22 fitted log shows the game rejecting multiple placements because the coaster was in the way. After verified removal of unsuccessful entrance trials, the game accepted entrance at (3168, 2912), exit at (3136, 2912), facing direction 3, base height 128 (game coordinates). Both were read back successfully. No track pieces were changed. The height and coordinates apply only to this test park.

These ratings are not a claim about the optimal placement in every park, nor are they a safety assessment. The normal player placement experiment and the isolated automatic checks are separate evidence.

## Reuse

When a game or external service reports success, verify the actual state that matters to the next step. Distinguish a failed test location, a failed access check, a wrong configuration, and an actual ride failure. Freeze the input and test environment before comparing algorithms; preserve refusals and do not substitute guessed numerical results.

Related: [#87](https://github.com/joshgarlitos/generide/issues/87), [#72](https://github.com/joshgarlitos/generide/issues/72).
