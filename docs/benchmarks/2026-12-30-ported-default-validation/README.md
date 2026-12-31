# Validate the proposed rating-model default

**Status: draft, pending independent game verification. Do not merge until the decision checks pass and Josh approves.**

The [December 30 game replay](../2026-12-30-verified-rating-replay/README.md) supports switching from the fitted rating model to the calculation ported from OpenRCT2. Of 25 designs per model, the ported search produced 5 rides with intensity above 9 instead of 20. The median paired excitement difference was 0.00.

## Proposed change

- Use the ported model for new physics-scored runs in the CLI, local web app, and browser demo.
- Keep the fitted model selectable, including for research. Geometry-only proxy scoring is unchanged.
- Save the model in each request and use it for the estimated ratings shown with the result. Saved requests that predate the model field use fitted when rerun, without rewriting historical records.
- Include the model in the browser demo's reproducible command.

## Confirm the result independently

Generate 25 matched pairs from seeds 26 to 50, not the original 1 to 25. Use the latest merged baseline at 0287fb4576d2e5637be21d347b2b79662720e913, 120 generations, population 40, footprint 30 by 30 tiles, part-based search, and 4,600 evaluations per arm. Explicitly set the selected model for each arm. Save the winning segment sequences and elapsed runtime. Use the same controlled OpenRCT2 fixture and require the smoke checks to pass before measuring the full set.

The approval criteria are unchanged:

1. Both arms produce complete comparable rating pairs. Ported's verified-rating rate must not be lower.
2. At least one of intensity above 9, excitement below 2, or nausea above 7 improves, and none worsens.
3. Median paired game excitement does not fall by more than 0.25.

If any criterion fails or there are missing pairs, retain fitted on main and investigate. These thresholds compare game ratings, not safety standards.

## Reproduce the holdout

Run the search script from a clean checkout of the pinned baseline, with the script copied outside that checkout:

```sh
PYTHONPATH=. python /path/to/compare_parts.py --seeds 25 --generations 120 --workers 4 --output /path/to/holdout/runs.jsonl
```

From the candidate branch, use the existing replay script with an explicit archive and first seed:

```sh
PYTHONPATH=. python docs/benchmarks/2026-12-29-part-rating-comparison/replay_game.py \
  --binary /path/to/OpenRCT2 --park /path/to/disposable.park \
  --profile-template /path/to/isolated-profile \
  --archive /path/to/holdout/runs.jsonl --first-seed 26 \
  --output /path/to/replay --stage smoke
```

Use the same invocation with `--stage full` only after smoke succeeds; do not use the player's active profile. Summarize using:

```sh
PYTHONPATH=. python docs/benchmarks/2026-12-29-part-rating-comparison/summarize_replay.py \
  /path/to/replay --archive /path/to/holdout/runs.jsonl --first-seed 26
```

## Rollback

If the change reaches main and causes a regression, revert the default constant to fitted through a reviewed change. Keep the explicit model field, choice, and historical fallback so runs saved with either model remain reproducible with matching code and settings. A player can select fitted or pass `--rating-model fitted` without waiting for rollback.

Physics calibration, new ride types, changes to construction, and the catalog preview are out of scope.
