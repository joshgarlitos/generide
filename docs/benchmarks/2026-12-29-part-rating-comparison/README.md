# Part-based rating-model comparison, 2026-12-29

Related: #72. Tested the pre-fix main baseline `c3f7db3364ab3bcdbeeb3f81dd95f774a8a7b322` (PR #83), independently of the later block-brake PR #84.

**Simulation-stage decision: retain the fitted default in `PhysicsFitness`.** The later [actual OpenRCT2 validation](game-validation.md) changes the recommendation: ported is the stronger candidate for preventing bad rides; no production default is changed by this research PR. The current part-based search produced construction-valid, simulated-completing tracks with all five modeled rating requirements met in every run. Changing the search objective to the ported model did not improve reliability or common-model excitement. The fitted arm had the slightly higher common-model median and won 17 of 25 pairs; the difference was small and uncertain. The port remains the common evaluation model, not game ground truth.

## Method

25 paired seeds (1–25), 120 generations, population 40, two elites retained, 30×30 footprint, identical part-based GA using `create_hill_circuit()`, default mutation and free-hill settings. Only `PhysicsFitness(ported_ratings=...)` changes. Each arm consumed exactly 4,600 counted fitness evaluations (40 initial + 120 × 38 new offspring), 230,000 total. Both arms use the existing benchmark `evaluate_result` construction/completion gate and the same ported final rating. The earlier five-seed flat-genome comparison did not use this hill-preserving search path; this is a different search design, not an isolated estimate of the length fix or hill improvement.

The smoke run (one seed per arm, five generations) completed 230 evaluations per arm. The full run was checkpointed after each completed arm and resumed from 16 saved rows following an execution interruption. Python 3.12.16, standard library and pinned repo only. No game oracle or game placement was run in this simulation phase.

## Results

| Search scorer | Valid and completed | Mean highest drop (game height units) | Mean max mph | Mean basic requirements /3 | Mean all requirements /5 | Length ≥370 m | Mean length (m) | Mean ported E | Median ported E | E range | Sample SD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| Fitted | 25/25 | 18.72 | 35.97 | 3.00 | 5.00 | 25/25 | 524.23 | 4.487 | 4.44 | 4.23–4.96 | 0.152 |
| Ported | 25/25 | 13.92 | 31.08 | 3.00 | 5.00 | 25/25 | 506.97 | 4.445 | 4.40 | 4.31–4.79 | 0.132 |

The three basic checks are drop height, maximum speed and drop count; the five include negative g and length. Thresholds and units are derived from `ratings.MINE_TRAIN` and `inputs_from_stats`. Every one of the 50 winning tracks cleared all five modeled checks. Each arm had 25 distinct exact segment sequences (not a claim of perceived variety). Common-model mean intensity/nausea was 6.42/3.97 fitted and 5.986/3.783 ported.

Ported minus fitted: mean paired E difference −0.0424, median −0.07; 8 wins / 17 losses / 0 ties. A descriptive paired bootstrap of 10,000 resamples (seed 72) gives a 95% percentile interval [−0.130, +0.050] for the mean difference; it spans zero and only reflects this set of simulated seeds, not game accuracy. See `summary.json` for every paired score and `runs.jsonl` for each winning segment list.

**Contrast with Dec 23 flat-genome result:** neither scorer cleared the eight-unit drop threshold in the five-seed flat study; now both clear it and the length threshold in 25/25 runs. Even the lower common-model median is 4.40 instead of 0.49. We changed the genome/search starting point, not just the scorer, so this supports investigating the search design first, not assigning a causal speedup or rating gain to an isolated change. The fitted arm's larger drops and speed do not imply better real-game experience.

## Verification and next step

All 50 archived tracks were independently rescored through `evaluate_result` at the pinned base; every field matched the stored output exactly, including the common ratings and completion gate. The known lateral-g gap (#41), omitted scenery/proximity/vehicle effects, and train configuration difference between the oracle and exported ride still limit the result. The later [actual game validation](game-validation.md) rates 49/50 archived candidates with verified exported ride settings; ported reduced extreme intensity and low-excitement failures. Ordinary TD6 import and placement still require verification.

## Reproduce

Copy `compare_parts.py` and `summarize.py` to a scratch directory before checking out the pinned baseline in an isolated worktree. The scripts require Python and the pinned repo's standard-library modules.

```sh
git worktree add --detach /tmp/generide-rating-baseline c3f7db3364ab3bcdbeeb3f81dd95f774a8a7b322
PYTHONPATH=/tmp/generide-rating-baseline python /path/to/compare_parts.py --seeds 25 --generations 120 --workers 4 --output /tmp/generide-paired-runs.jsonl
python /path/to/summarize.py /tmp/generide-paired-runs.jsonl
```

Use a new output path for a fresh run. To resume, reuse the same output file and run settings; completed seed/method rows are skipped. Worker count affects runtime, not inputs. Raw results retain completion order and measured per-arm elapsed seconds; summary is recalculated, not hand-entered. All research artifacts are separate from the previously merged bug fix.
