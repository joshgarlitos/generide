"""The default, estimates and saved-run reruns agree on the rating model."""
from dataclasses import asdict
import hashlib
import subprocess
import sys
from pathlib import Path

from evolve_coaster import build_parser
from rct2 import demo, physics, ratings, runrecord, settings
from rct2.fitness import PhysicsFitness
from rct2.generate import create_hill_circuit


def test_physics_default_is_ported_but_fitted_remains_available():
    segments = create_hill_circuit()
    assert PhysicsFitness().ported_ratings is True
    assert PhysicsFitness().evaluate(segments) == PhysicsFitness(ported_ratings=True).evaluate(segments)
    assert PhysicsFitness(ported_ratings=False).ported_ratings is False


def test_new_cli_and_web_defaults_are_ported():
    assert build_parser().parse_args([]).rating_model == "ported"
    values = settings.validate({}).values
    assert values["rating_model"] == "ported"
    assert build_parser().parse_args(settings.cli_args(values)).rating_model == "ported"


def test_old_saved_runs_keep_fitted_and_new_runs_keep_their_selection():
    assert settings.form_values({"seed": 7, "fitness": "physics"})["rating_model"] == "fitted"
    for model in ("ported", "fitted"):
        args = build_parser().parse_args(["--rating-model", model])
        saved = settings.request_from_args(args)
        values = settings.form_values(saved)
        assert values["rating_model"] == model
        assert build_parser().parse_args(settings.cli_args(settings.validate(values).values)).rating_model == model


def test_estimates_match_selected_model():
    segments = create_hill_circuit()
    stats = physics.simulate(segments)
    assert runrecord.ride_summary(segments)["estimated"] == asdict(ratings.rate(stats, segments))
    assert runrecord.ride_summary(segments, rating_model="fitted")["estimated"] == asdict(physics.rate(stats))


def test_demo_uses_ported_model_in_summary_and_copyable_command():
    result = demo.run({"seed": 7}, lambda *args: None, generations=3, population=8)
    assert result["summary"]["rating_model"] == "ported"
    assert build_parser().parse_args(result["cli_args"]).rating_model == "ported"


def test_legacy_saved_run_reproduces_pre_change_export(tmp_path):
    previous = {"fitness": "physics", "seed": 123, "generations": 4, "population": 8}
    request = settings.validate(settings.form_values(previous)).values
    out = tmp_path / "legacy.td6"
    subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parents[1] / "evolve_coaster.py"),
         *settings.cli_args(request), "--no-record", "--output", str(out)],
        check=True, capture_output=True,
    )
    # Recorded from main at 0287fb4, before switching the default.
    assert hashlib.sha256(out.read_bytes()).hexdigest() == "48a98c40afc7492903bf1b508bd483e60013c7856a37f179678837c8b2d26739"
