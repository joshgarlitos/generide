# Which rating model produces better Mine Train coasters?

**Recommendation:** Propose switching the default from fitted to ported in a separate, reviewed change. Both models produced 25 completed, rated coasters, but the ported model produced far fewer unpleasant rides. It did not materially reduce typical excitement.

This is a research decision, not a change to the default. [PR #89](https://github.com/joshgarlitos/generide/pull/89) fixes the automated game test. The [approved plan](https://github.com/joshgarlitos/generide/blob/faf8b3417b19a06f95aa435b4ade7eb7fa5e7863/docs/plans/2026-12-30-0844-fix-trust-real-game-benchmark-plan.md) defines the decision rule.

## Results

| Actual game metric | Fitted | Ported |
| --- | ---: | ---: |
| Rated / submitted | 25/25 | 25/25 |
| Mean excitement | 4.32 | 5.17 |
| Median excitement | 5.13 | 5.11 |
| Mean intensity | 10.08 | 7.22 |
| Median intensity | 9.36 | 6.66 |
| Mean nausea | 6.83 | 4.96 |
| Median nausea | 6.32 | 4.53 |
| Intensity above 9 | 20/25 (80%) | 5/25 (20%) |
| Excitement below 2 | 6/25 (24%) | 0/25 |
| Nausea above 7 | 6/25 (24%) | 0/25 |

Of the 25 matched seed pairs, ported had higher excitement in 12, fitted in 11, and 2 tied. The mean paired excitement difference was +0.848 and the median paired difference was 0.00. The descriptive 95% bootstrap interval for the mean paired difference was [+0.267, +1.494], using 10,000 paired resamples. It captures variation in these 25 pairs, not uncertainty from a different ride type, park, or search configuration.

The important result is the reduction in poor ratings, not a consistent increase in excitement for every ride. The thresholds are comparison heuristics, not ride safety standards.

## Apply the agreed decision rule

| Requirement | Evidence | Pass? |
| --- | --- | --- |
| Ported verified-rating rate no worse | Both 25/25 | Yes |
| At least one poor-rating count improves, none worsens | Intensity 20 → 5; low excitement 6 → 0; nausea 6 → 0 | Yes |
| Median paired excitement no more than 0.25 below fitted | Difference 0.00 | Yes |

There are no missing or incompatible pairs. Recommend a separate default-change plan for review. Do not change the scorer in this research PR.

## How we tested

We replayed the 50 archived layouts from [the December 29 experiment](../2026-12-29-part-rating-comparison/README.md). None was regenerated. The four previously exported TD6 files were reconstructed byte-for-byte and their digests verified; for every design, the manifest identifies exact segment order, chain flags, and exported settings. The known-good Manic Miner control and both seed 9 arms were repeated. The two seed 22 arms verified the previously refused case. All eight smoke evaluations rated, and the three repeated designs returned identical ratings.

Every attempt used a fresh disposable copy of Forest Frontiers, OpenRCT2 0.5.3 build f503f57, the same Mine Train vehicle object, common station origin (100,90), and the same three-tile land-leveling margin. The measured configuration was Continuous Circuit Block Sectioned Mode (34), 5 mph lift, one train, two cars. Code commit and asset hashes are in [manifest.json](manifest.json). Every accepted rating had game-verified access at all stations and matching effective configuration.

In the first smoke attempt, the Python footprint check and the game used different margins. Seven of eight attempts failed the game bounds check (not a ride failure); those [initial attempts](initial-smoke-attempts.jsonl) and [their manifest](initial-smoke-manifest.json) are preserved separately. The corrected manifest pins the same three-tile margin for both. Do not mix initial-smoke results into the controlled comparison.

The corrected run contains 54 records: 50 distinct archived designs plus two Manic Miner runs and one repeat each for the two seed 9 arms. All 54 rated. See [attempts.jsonl](attempts.jsonl) and [summary.json](summary.json). None is imputed. After the final implementation change, eight smoke evaluations independently reran on the exact draft PR #89 head (e9e2069832fbbbd21a518b17644704320f84326e). All eight ratings matched exactly; see [final smoke manifest](final-head-smoke-manifest.json) and [attempts](final-head-smoke-attempts.jsonl). This is automated piece placement and testing; the earlier four-file normal player import check provides separate evidence, not guest operation.

## What the rating models still get wrong

The common ported prediction model was applied to both model arms in the original experiment. Its mean absolute excitement error is 1.32 for fitted-selected tracks and 0.73 for ported-selected tracks. Mean absolute intensity error is 3.66 versus 1.23; mean absolute nausea error is 2.86 versus 1.17. These are common-model prediction errors on selected layouts, not separate fitted-model prediction errors.

The simulation underestimates maximum lateral G by a mean of 0.253 g on fitted-selected designs and 0.208 g on ported-selected designs. Absolute and signed errors are equal at those means because the measured differences were non-negative. This suggests further calibration work ([#41](https://github.com/joshgarlitos/generide/issues/41)); it does not authorize changing physics or safety rules based on this experiment alone.

## Reproduce the report

From the repository root, run:

```sh
PYTHONPATH=. python docs/benchmarks/2026-12-29-part-rating-comparison/summarize_replay.py \
  docs/benchmarks/2026-12-30-verified-rating-replay
```

The summary validates the manifest, exact design IDs, verified ratings and effective settings. It rejects duplicate attempts rather than silently taking the last one. To replay the game itself, use `replay_game.py --help` with the pinned OpenRCT2 build, matching park and isolated profile configuration. The full stage is blocked until the smoke stage passes. Do not use the player's active profile or publish park data.

## Limits

The evidence covers one ride type, one archived search configuration, 25 matched seeds, and one test park and common origin. It does not establish how every generated ride will perform across parks, vehicle choices, or future search methods. Ordinary placement was checked on four designs, but guest path connections and opening to paying guests were not tested. The catalog preview still needs its own fix.
