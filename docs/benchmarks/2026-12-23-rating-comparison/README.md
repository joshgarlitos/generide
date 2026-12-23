# Scoring model comparison, 2026-12-23

Issue: #72. Tested main at `c3f7db3364ab3bcdbeeb3f81dd95f774a8a7b322`.

**Decision: retain the fitted default in `PhysicsFitness` for now.** The transcribed game formula won three of five paired seeds, but tied the median and neither method reliably produces exciting rides in this experiment. Preserve the port as the common evaluation model, not as proof of what the game will rate.

## Method

5 paired seeds (1–5), population 40, 120 generations, a 30×30 footprint, default flat-genome GA starting with `create_simple_circuit()`, equal budget of 4,840 nominal evaluations per run. The original Aug 8 entry does not name its exact seeds or preserve the comparison script, so this is a matched-design replication using the harness's usual base seed, not an exact rerun. The same current physics and validation apply to both arms. All results use the benchmark harness's common validity/completion gate and ported final score. No OpenRCT2 process was run. The old table's three requirement checks are not explicitly enumerated, so we show drop height, maximum speed, and number of drops as the three basic checks, and separately show all five present today. Thresholds and input units come directly from `ratings.MINE_TRAIN` and `inputs_from_stats`.

## Results

| Search scorer | Playable | Mean highest drop (game height units) | Mean max mph | Mean basic requirements /3 | Mean all requirements /5 | Length ≥370 m | Mean length (m) | Mean ported E | Median ported E |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fitted | 5/5 | 2.4 | 17.35 | 0.8 | 1.8 | 0/5 | 280.5 | 0.446 | 0.49 |
| Ported | 5/5 | 2.4 | 17.16 | 1.0 | 2.2 | 1/5 | 263.8 | 0.594 | 0.49 |

| Seed | Fitted ported E | Ported ported E | Difference |
| --- | ---: | ---: | ---: |
| 1 | 0.49 | 0.99 | +0.50 |
| 2 | 0.51 | 0.49 | −0.02 |
| 3 | 0.49 | 0.49 | 0.00 |
| 4 | 0.25 | 0.49 | +0.24 |
| 5 | 0.49 | 0.51 | +0.02 |

Both models produced a construction-valid, simulated-completing ride in every run. The ported model increased the mean score by 0.148 (about 33% on this very low baseline), but the median stayed 0.49. One ported ride cleared the 370 m length threshold; none of the fitted rides did. The drop height requirement (8 units) was not cleared by either arm. Small sample, model-scored results, and no independent game scoring. The far lower rating estimates than August (1.71 and 1.67) cannot be attributed to the corrected length alone: the coasting/drag physics and other parts of the generator have also changed. No inference about isolated length-fix effect is justified.

## What to do next

The flat-genome comparison is historical; the browser demo uses the part-based search. Run a larger paired comparison on that actual search path (at least 25 seeds, matched budget) and trace which winning rides clear speed, drop-height and length thresholds. Then validate selected designs with the local OpenRCT2 oracle, accounting for its train-length limitation. Investigate hill/drop and energy constraints before tuning the rating objective if both arms continue missing basic requirements. Leave the current scorer default and issue open until the game/path evidence supports a lasting decision.

## Reproduction

From the pinned commit's root, run the unchanged experimental script in a temporary directory (so the archived results are not overwritten):

```sh
mkdir -p /tmp/generide-rating-run
cp docs/benchmarks/2026-12-23-rating-comparison/compare.py /tmp/generide-rating-run/
PYTHONPATH=. python3 /tmp/generide-rating-run/compare.py
```

When running against the pinned commit, copy the script before checking out that commit. The script uses Python's standard library and the repo's existing benchmark harness; results contain each winning track's segment list for later common re-scoring. The archived `runs.json` and `benchmark.log` are from the executed comparison, not hand-entered estimates.
