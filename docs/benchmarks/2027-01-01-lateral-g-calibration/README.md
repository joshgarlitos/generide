# Diagnose excessive sideways-force ratings

**Candidate, not a release.** This report characterizes the previously rated seeds 26–50 and isolates a missing rating modifier. It does not establish improved search quality and is not a recommendation to merge. The physics model is unchanged. The separate fresh-design validation is outstanding.

## The two errors

The [previous holdout](../2026-12-30-ported-default-validation/README.md) used the same versioned game fixture for 50 distinct designs. We verified the original archive hash, all 51 exported design hashes (including the control), 54 recorded attempts, and the verified profile and station access. The 50 unique rated generated designs reproduce their archived simulation peak G-forces and contain no duplicated pairs.

**Force estimation:** all 50 estimates were too low. Mean absolute error was 0.234g (range of signed error −0.302 to −0.135g); the game was above the 2.80g penalty threshold 25 times but the simulation predicted this nine times. Above 3.10g, it missed five of nine. Both game breakpoints are strict comparisons, not physical ride safety thresholds.

Every simulated peak came from an unbanked three-tile quarter turn (49 right, one left), with factor 59. The ratio of measured to simulated peak lateral force is tightly grouped: 1.089–1.100, median 1.094. The game's reported maximum speed is also greater than simulated maximum speed on all 50 (ratio 1.061–1.101, median 1.091). The [game's per-tick G-force calculation](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/ride/Vehicle.cpp#L1103-L1126) uses raw velocity and the piece's lateral-factor function; it [smooths adjacent tick measurements before tracking the maximum](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/ride/Vehicle.cpp#L472-L492). The first diagnostic suggested a speed-model difference. We then replayed a known-good control and both versions of seeds 34 and 35 in the exact same isolated fixture with per-tick speed sampling. All five reproduced the archived game ratings and effective settings. On the simulated peak piece, the measured raw velocity is higher in every case; applying the game's factor-59 formula to that velocity gives a force within 0.01–0.02g of the measured lap maximum. The evidence identifies underestimated speed at the same turn, not a wrong turn factor. The underlying speed-model cause remains unproven; changing shared coasting/gravity would expand the scope. Do not multiply force by 1.094 based on these data.

| Seed and model | Simulated peak speed (m/s) | Game max sampled speed on same piece (m/s) | G from sampled raw velocity | Game peak G |
| --- | ---: | ---: | ---: | ---: |
| 34, fitted | 16.65 | 18.39 | 3.03 | 3.01 |
| 34, ported | 17.36 | 19.19 | 3.16 | 3.14 |
| 35, fitted | 18.03 | 19.93 | 3.29 | 3.27 |
| 35, ported | 13.06 | 14.31 | 2.36 | 2.35 |

**Rating calculation:** the Mine Train descriptor includes an excessive lateral-G modifier, defined in Generide's `MINE_TRAIN` table but previously not applied. In [OpenRCT2 f503f57](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/ride/RideRatings.cpp#L2063-L2098), the lower penalty begins strictly above 2.80g; above 3.10g the larger penalty replaces it. It adds intensity/nausea and removes some excitement in the upper tier, before the general intensity-driven excitement adjustment. The proposed correction uses this source behavior rather than a fitted coefficient. The boundary regression tests failed above the thresholds before the change and now pass.

## Fixed archived designs, same game observations

The model names in the archive describe the models that selected each track. The baseline estimates for both are the ported rating calculation. These 50 rides are exploratory data, not a blind validation set.

| Mean absolute rating error (lower is better) | Original ported estimate | Penalty-only candidate | Candidate with actual game lateral G injected |
| --- | ---: | ---: | ---: |
| Excitement | 1.178 | 0.936 | 0.658 |
| Intensity | 2.716 | 1.977 | 0.730 |
| Nausea | 2.194 | 1.680 | 0.834 |

For seed 34 ported, the original prediction was 4.75/6.66/4.19 (excitement/intensity/nausea); applying the missing penalty gives 4.75/8.70/5.70. Giving just the measured lateral force of 3.14g to the corrected calculation yields 1.42/13.50/8.79, closer to the actual game's 1.77/14.38/9.89. This last result is a diagnostic, not a prediction available during search. It is not evidence for a force multiplier or exact game-rating parity. On the archive, the penalty-only candidate still misses 20 of 25 actual intensity ratings above 9 (original estimate missed 25); the 16 missed force breakpoints remain unchanged.

## Reproduce and validate

From the candidate checkout, use `PYTHONPATH=. python docs/benchmarks/2027-01-01-lateral-g-calibration/analyze_archive.py` and `PYTHONPATH=. python docs/benchmarks/2027-01-01-lateral-g-calibration/compare_fixed.py --archive docs/benchmarks/2026-12-30-ported-default-validation/runs.jsonl --results docs/benchmarks/2026-12-30-ported-default-validation --first-seed 26`. Output should match the two archived JSON reports in this directory. The runner fails closed on missing or duplicate rows, changed manifest inputs and altered design hashes.

New validation will use the unmodified baseline `5da2be821e7cda979703030c5ba513072009429a` and 25 matched pairs, seeds 51–75, 120 generations, population 40, 30×30 footprint, 4,600 evaluations per arm. Copy `generate_fixed.py` outside the frozen baseline checkout, run it there with `PYTHONPATH=.` and `--output` set to a new validation archive, and record file hashes. Use the existing version-pinned replay runner with `--first-seed 51`, smoke first and full only after smoke checks pass. Require equivalent isolated park, configuration and game build hashes; never use a player's active profile. The candidate is scored on these same designs; no new candidate-generated track selection is used in this fidelity test.

Pre-agreed gates: all 50 rated with verified settings; both sides of both force thresholds represented; decreased mean intensity error and no more than a 0.10 point increase in either excitement or nausea MAE. This candidate changes only rating arithmetic, not force estimates. A later physics correction must independently pass the force accuracy gates in the approved plan. Even a passing fixed-design validation must be followed by a separate approved matched search-quality experiment before recommending a merge.

- [Archived force diagnostic](archive-diagnostic.json)
- [Penalty comparison, including measured G diagnostic](archive-penalty-comparison.json)
- [Archived per-piece speed trace summary](archived-trace-summary.json) · exact five replays; raw trace digest and [reproduction script](trace_archived.py) retained.
- [Planning PR #94](https://github.com/joshgarlitos/generide/pull/94)
