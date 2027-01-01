"""Replay the archived control and seeds 34/35 with isolated per-tick tracing."""
import argparse
import importlib.util
import json
from pathlib import Path

from rct2 import oracle

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "2026-12-30-ported-default-validation"
REPLAY_PATH = HERE.parent / "2026-12-29-part-rating-comparison" / "replay_game.py"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--park", type=Path, required=True)
    parser.add_argument("--profile-template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    module_spec = importlib.util.spec_from_file_location("replay_game", REPLAY_PATH)
    replay = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(replay)
    archive = ARCHIVE / "runs.jsonl"
    expected = {(s, m) for s in range(26, 51) for m in ("fitted", "ported")}
    designs = replay.archived_designs(archive, expected)
    original = json.loads((ARCHIVE / "manifest.json").read_text())
    manifest = replay.manifest(args, designs, archive)
    for field in ("game_version", "binary_sha256", "park_sha256",
                  "profile_config_sha256", "vehicle", "profile", "origin",
                  "design_hashes", "archive_sha256"):
        if manifest[field] != original[field]:
            raise ValueError(f"archive fixture does not match: {field}")
    manifest["trace_every_ticks"] = 1
    args.output.mkdir(parents=True, exist_ok=False)
    logs = args.output / "logs"
    logs.mkdir()
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    original_score = oracle.score_track
    def instrument(*a, **kw):
        return original_score(*a, trace_every_ticks=1, **kw)
    oracle.score_track = instrument
    try:
        for key in ((0, "control"), (34, "fitted"), (34, "ported"),
                    (35, "fitted"), (35, "ported")):
            record = replay.replay(args, designs[key], manifest, 1,
                                   logs / f"{key[0]}-{key[1]}.log")
            with (args.output / "attempts.jsonl").open("a") as output:
                output.write(replay.canonical(record) + "\n")
            print(key, record["status"], len(record.get("trace", [])), flush=True)
            if record["status"] != "rated" or not record.get("trace"):
                raise SystemExit("trace gate failed; inspect the isolated logs")
    finally:
        oracle.score_track = original_score


if __name__ == "__main__":
    main()
