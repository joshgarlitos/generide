---
title: Verify the terrain before accepting an OpenRCT2 rating
date: 2027-01-01
category: integration-issues
module: rct2/oracle.py
problem_type: integration_issue
root_cause: mixed_height_units_and_unverified_actions
resolution_type: code_fix
tags: [openrct2, oracle, terrain, benchmarks]
---

# A rated train can be underground

[Issue #99](https://github.com/joshgarlitos/generide/issues/99) came from a native screenshot of an apparently empty plateau. The test had built and rated all 120 pieces underneath it. Valid [station access](openrct2-station-access.md) and an [effective train profile](openrct2-oracle-effective-profile.md) did not verify the test environment.

## Invariant

Use the station surface's **baseHeight** for landsetheight.height. Keep **baseZ** for the station, track and joint offsets. One height step is eight world Z units. Snapshot both values before any mutations. Actions can finish after dispatch, so wait for every callback, then re-read every surface by type. A read taken immediately after dispatch in this run still showed the previous hills.

Before creating a ride, require matching height, world Z and zero slope across the footprint and margin. A failed action, missing surface, wrong readback or callback timeout yields a fixture failure without ratings. The Python receiver also requires a matching terrain receipt. Scope this check to the oracle's leveled test ground. It does not prohibit deliberate tunnels or authorize terrain changes in a player's park.

## Controlled replay

Baseline c22f381cf0e0d331c57933b38bd679e0e8ae8ebb. OpenRCT2 0.5.3 f503f57, macOS ARM64. The binary, disposable park, config template, archive and selected design matched the [December 30 manifest](../../benchmarks/2026-12-30-verified-rating-replay/manifest.json). Only the test setup changed. The 120 placement log entries matched byte for byte. Both runs verified both station buildings, mode 34, lift 5, one train and two cars.

| Measurement | Before | After |
| --- | ---: | ---: |
| Leveling action failures | 0 | 0 |
| Tiles read after leveling | 615 | 615 |
| Flat surface height / world Z | 128 / 1024 | 16 / 128 |
| Station world Z | 128 | 128 |
| Excitement | 5.77 | 5.46 |
| Intensity | 7.32 | 6.73 |
| Nausea | 5.27 | 4.23 |

The corrected result also reproduced in the uninstrumented headless runner. These are observations for one archived layout. The landscaped park is a different experiment.

## Repeat the check

Run from the repository root in each revision. Use isolated copies of the inputs matching the manifest. Set OPENRCT2_BINARY to the executable, FIXTURE_PARK to the copied park and PROFILE_TEMPLATE to a disposable directory containing config.ini. The archive helper creates a fresh working copy per run. Keep logs outside the repository.

```sh
python -m pytest -q tests/test_oracle.py tests/test_oracle_terrain.py
PYTHONPATH=. python - <<'PY'
import json, os, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
root = Path("docs/benchmarks")
sys.path.insert(0, str(root / "2026-12-29-part-rating-comparison"))
import replay_game as replay
spec = json.loads((root / "2026-12-30-verified-rating-replay/manifest.json").read_text())
args = SimpleNamespace(binary=Path(os.environ["OPENRCT2_BINARY"]),
                       park=Path(os.environ["FIXTURE_PARK"]),
                       profile_template=Path(os.environ["PROFILE_TEMPLATE"]))
design = replay.archived_designs()[2, "ported"]
for path, key in [(args.binary, "binary"), (args.park, "park"),
                  (args.profile_template / "config.ini", "profile_config"),
                  (replay.ARCHIVE, "archive")]:
    assert replay.digest(path.read_bytes()) == spec[key + "_sha256"]
assert replay.digest(replay.canonical(design).encode()) == spec["design_hashes"]["2:ported"]
log = Path(tempfile.mkdtemp()) / "oracle.log"
result = replay.replay(args, design, spec, 1, log)
print(log, result["status"], result["excitement"], result["intensity"], result["nausea"])
PY
```

The new terrain tests exist only on the fixed revision. For a visual check use a graphics-enabled isolated run, read LEVEL_TILES inside the ride creation callback before the first track placement, then call context.captureImage in report with position (3136, 2848, 144), rotation 0, zoom 0, 1800 × 1000. Keep private screenshots local.

## Impact and next decision

- Direct consumers include benchmark rescoring, optional evolution calibration, the oracle CLI, archived replay harness and captured game traces. Audit provenance before reusing historical calibration records or traces. Missing observations are not zero scores.
- The December 29 game validation and both December 30 cohorts used the suspect setup. Simulation-only results, archived segment sequences and TD6 bytes are separate evidence. Preserve those archives.
- [Issue #100](https://github.com/joshgarlitos/generide/issues/100) owns replaying seeds 1–25 and 26–50 separately and revisiting the rationale for #93. Keep the default unchanged until reviewed. Correct current claims without rewriting the historical studies.
