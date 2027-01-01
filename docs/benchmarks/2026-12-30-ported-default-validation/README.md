# Validate the proposed rating-model default

**Recommendation: use the ported rating model for new physics-scored Mine Train runs.** All four decision checks passed on 25 new matched seed pairs. The candidate implementation is in draft PR #93. The default on main remains fitted until Josh approves the merge.

## Results

The first [controlled game replay](../2026-12-30-verified-rating-replay/README.md) compared the search models using seeds 1 to 25. This new test uses seeds 26 to 50 on the latest merged baseline. Both tests measure the rides in OpenRCT2, not in Generide's own rating model.

| Game result | Fitted | Ported |
| --- | ---: | ---: |
| Rides rated | 25/25 | 25/25 |
| Intensity above 9 | 21/25 (84%) | 4/25 (16%) |
| Excitement below 2 | 8/25 (32%) | 1/25 (4%) |
| Nausea above 7 | 8/25 (32%) | 1/25 (4%) |
| Mean excitement | 4.01 | 5.04 |
| Median excitement | 5.03 | 5.17 |
| Median intensity | 9.55 | 6.67 |
| Median nausea | 6.54 | 4.65 |

The median difference in excitement within a matched seed pair was +0.16. The mean paired difference was +1.03. The ported search had higher game excitement in 14 pairs and fitted in 11. The ported model still produced an unpleasant outlier (seed 34: excitement 1.77, intensity 14.38, nausea 9.89), so the improvement reduces poor rides rather than eliminating them.

## Decision

| Acceptance criterion | Result |
| --- | --- |
| All 25 pairs have compatible, verified ratings. | Pass: 25/25 per model |
| Ported rating rate is no worse. | Pass: 100% for both |
| Improve at least one poor-rating count and worsen none. | Pass: intensity 21 → 4; low excitement 8 → 1; nausea 8 → 1 |
| Median paired excitement loss is no greater than 0.25. | Pass: +0.16 |

The earlier test and this holdout independently favor ported on the agreed criteria. The remaining difference between estimated and game ratings is real; these thresholds compare in-game quality, not physical ride safety. This result does not establish accuracy for another ride type, another park, or a different search budget.

## Implementation

- New physics-scored runs in the CLI, local web app, and browser demo use the ported model. Geometry-only proxy scoring is unchanged.
- Both rating models remain selectable in the CLI and local web app. The chosen model is stored in the run request and used to estimate the result's ratings.
- Rerunning a saved request from before this field existed selects fitted without rewriting the old record. The browser demo includes the model in the copyable reproduction command.
- A regression test reproduces the exact exported file from the pre-change main branch using the historical inputs. Existing fixed-seed expectations continue to test fitted explicitly.

## Test method and evidence

Search baseline: `0287fb4576d2e5637be21d347b2b79662720e913`. The part-based search uses 120 generations, population 40, footprint 30 by 30 tiles, and 4,600 evaluations per arm. Each seed runs once under each model. All 50 winners passed construction, simulated completion, and all five modeled rating requirements. Search ran on macOS arm64 with Python 3.15.2, four workers, at reduced priority; it resumed from its own checkpoint after a connection interruption. Median elapsed time per arm was 62.35 s fitted and 59.39 s ported. These concurrent timings are descriptive, not a controlled speed comparison.

Game replay ran at candidate commit `bc6d752e5762f98c96ffa8e95eff842c49a6854a`, using OpenRCT2 0.5.3 build f503f57, the same disposable Forest Frontiers park and Mine Train vehicle as the original test, one train, two cars, lift speed 5 mph, continuous circuit block sectioned mode, and common station origin (100, 90). The binary, park and isolated profile configuration hashes matched the previous verified fixture. Each design used a new disposable park copy; the player's profile and saves were not used. The eight smoke evaluations passed, and repeat ratings of the Manic Miner control and both seed 26 tracks matched exactly. All 54 records rated, including 50 distinct generated designs and four control/repeat records. This does not test opening the ride to paying guests.

The exact candidate code passed GitHub Tests, Browser demo and Claude Code Review workflows. No written review findings were reported. The review workflow's success is not a separate manual code-review receipt. The evidence-only follow-up commit requires its own CI check before merge.

### Reproduce the holdout

Use **[the holdout-specific compare_parts.py](compare_parts.py)** from PR #93, not the original seed 1–25 script in the December 29 archive. Copy it outside the pinned baseline checkout. Its SHA-256 is `dcc8bd4bd4c50c2c36f5ddb95b9adddd644b8fe4880703d634467dad03a8ba90`; it explicitly schedules seeds 26–50 when `--seeds 25` is passed and records base `0287fb4`.

```sh
PYTHONPATH=. python /path/to/holdout-specific/compare_parts.py \
  --seeds 25 --generations 120 --workers 4 --output /path/to/holdout/runs.jsonl
```

From the candidate branch, use the existing replay script with the generated archive:

```sh
PYTHONPATH=. python docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py \
  --binary /path/to/OpenRCT2 --park /path/to/disposable.park \
  --profile-template /path/to/isolated-profile \
  --archive /path/to/holdout/runs.jsonl --first-seed 26 \
  --output /path/to/replay --stage smoke
```

Use the same invocation with `--stage full` only after smoke succeeds. Never use the player's active profile. Summarize using:

```sh
PYTHONPATH=. python docs/benchmarks/2026-12-29-part-rating-comparison/summarize_replay.py \
  /path/to/replay --archive /path/to/holdout/runs.jsonl --first-seed 26
```

### Recorded artifacts

- [runs.jsonl](runs.jsonl): 50 generated designs and search settings/timings. SHA-256: `f32b4c7e7cedd4f489fab96aa2335958c2e98a9fccdaea370e549212cb8cf28a`.
- [manifest.json](manifest.json): exact test fixture, version, configuration, and design hashes.
- [attempts.jsonl](attempts.jsonl): all 54 game test records, including smoke and repeats.
- [summary.json](summary.json): all decision checks and metrics, calculated from the raw records.

## Rollback and remaining work

If a regression appears after an approved merge, revert the default constant to fitted through a reviewed change. Retain the explicit choice and stored request model so runs remain reproducible with matching code and settings. A player can select fitted or pass `--rating-model fitted` without waiting for rollback.

Calibrate the remaining underestimation of lateral G-forces separately. Do not change physics, construction rules, vehicle types, or the catalog preview as part of this work order.
