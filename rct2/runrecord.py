"""Saved run records: the library the CLI and the web UI share.

Every run, started from a terminal or from the page, gets a directory under
the library root holding:

    run.json            what was asked for and what came of it (rewritten
                        whole, atomically, when its status changes)
    progress.jsonl      one line per generation, appended as the run goes
    improvements.jsonl  the full track every time the best ride improves
    best.td6            the exported ride, when there is one
    fits.td6            the best ride that fits the site, when it differs from
                        the one above
    name.txt            the run's name, written only by the web UI

The two logs are append-only JSON lines, following `rct2.calibration_log`,
so a crash or a closed laptop loses nothing already written. The improvements
log keeps complete tracks rather than just scores so later work (a replay of
how a ride evolved, learning from past runs) needs no new data collection.

The library lives in generide's own folder, `~/.generide/runs/` or
`$GENERIDE_HOME/runs/`, never in the game's folders: clearing it, or deleting
a run from it, cannot touch a ride already installed in OpenRCT2.

Run ids come from outside (the browser, a command line), so every function
that builds a path from one checks it against `RUN_ID_PATTERN` first.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from rct2.ratings import DEFAULT_RATING_MODEL

SCHEMA_VERSION = 1

RUN_FILE = "run.json"
PROGRESS_FILE = "progress.jsonl"
IMPROVEMENTS_FILE = "improvements.jsonl"
BEST_TD6 = "best.td6"
FITS_TD6 = "fits.td6"
NAME_FILE = "name.txt"
SITE_FILE = "site.json"

# Runs are named the way the game names a new ride: the ride type and the
# lowest number not already taken. generide only builds Mine Trains.
RIDE_TYPE_NAME = "Mine Train"
NAME_MAX_LENGTH = 60
_DEFAULT_NAME = re.compile(r"^" + re.escape(RIDE_TYPE_NAME) + r" ([0-9]{1,6})$")

# UTC date-time, then the seed (which can be negative), then an optional
# numeric suffix when two runs would otherwise share an id.
RUN_ID_PATTERN = re.compile(r"^[0-9]{8}T[0-9]{6}Z-s-?[0-9]{1,20}(-[0-9]{1,4})?$")

# How remaining time and stagnation are judged; see time_remaining() and
# stagnation(). Kept here so tuning them is one edit.
ETA_WINDOW = 10
ETA_MIN_DURATIONS = 3
STAGNANT_MIN_GENERATIONS = 20
STAGNANT_MIN_SHARE = 0.25

TERMINAL_STATUSES = ("completed", "stopped", "failed", "interrupted")

# Read-modify-write of run.json from more than one thread in the web server
# (a background check finishing while an install lands) must not interleave.
_write_lock = threading.RLock()

# Names live in their own file, so naming a run never rewrites run.json and
# cannot race a running CLI process that is rewriting it.
_name_lock = threading.RLock()


class InvalidRunId(ValueError):
    """A run id that does not match RUN_ID_PATTERN."""


class UnsupportedSchema(ValueError):
    """A run record written by a newer generide than this one."""


class RunIsActive(RuntimeError):
    """The run is still going, so it cannot be deleted."""


class RunNotRunning(RuntimeError):
    """The run is not running, so there is nothing to stop."""


class CannotVerifyProcess(RuntimeError):
    """The recorded pid cannot be positively confirmed as the same process
    that started this run, so signaling it would risk hitting an unrelated
    process that happens to have reused the pid since."""


@dataclass
class Run:
    record: Dict[str, Any]
    progress: List[Dict[str, Any]] = field(default_factory=list)
    improvements: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.record["id"]

    @property
    def directory(self) -> Path:
        return run_dir(self.id)


def generide_home() -> Path:
    """generide's own folder: `$GENERIDE_HOME`, or `~/.generide`."""
    override = os.environ.get("GENERIDE_HOME")
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / ".generide"


def library_root() -> Path:
    return generide_home() / "runs"


def validate_run_id(run_id: Any) -> str:
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
        raise InvalidRunId(f"not a run id: {run_id!r}")
    return run_id


def run_dir(run_id: str) -> Path:
    run_id = validate_run_id(run_id)  # before any path exists to misuse
    return library_root() / run_id


def new_run_id(seed: int, now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"{now.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}-s{seed}"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_record(directory: Path, record: Dict[str, Any]) -> None:
    """Replace run.json in one step, so a reader never sees half a file."""
    tmp = directory / (RUN_FILE + ".tmp")
    tmp.write_text(json.dumps(record, indent=1) + "\n")
    os.replace(tmp, directory / RUN_FILE)


def _read_record(directory: Path) -> Dict[str, Any]:
    record = json.loads((directory / RUN_FILE).read_text())
    version = record.get("schema_version")
    if not isinstance(version, int) or version > SCHEMA_VERSION:
        raise UnsupportedSchema(
            f"run {directory.name} was saved by a newer version of generide "
            f"(schema {version}, this one reads up to {SCHEMA_VERSION})"
        )
    return record


def _read_lines(path: Path) -> List[Dict[str, Any]]:
    """Every complete JSON line. A crash can leave the last line cut short;
    that line, and only that line, is dropped."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _append_line(path: Path, entry: Dict[str, Any]) -> None:
    with path.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def create_run(
    *,
    seed: int,
    request: Dict[str, Any],
    settings: List[str],
    generations: int,
    run_id: Optional[str] = None,
    parent: Optional[str] = None,
    pid: Optional[int] = None,
    now: Optional[datetime] = None,
) -> str:
    """Create a run directory and its run.json, and return the run's id.

    `request` is the ride request in form terms (what the page shows);
    `settings` is the CLI argument list the run was started with, so a run
    can always be repeated exactly. With `run_id` given (the web server picks
    one so it knows the directory before the process starts), no run may
    already be saved under that id. Without one, an id is made from the time and seed, with a numeric
    suffix when another run already has it.
    """
    now = now or datetime.now(timezone.utc)
    root = library_root()
    root.mkdir(parents=True, exist_ok=True)

    if run_id is not None:
        # The web server may already have made the directory (it starts the
        # run's console log there); the id is taken once a run file exists.
        directory = run_dir(run_id)
        directory.mkdir(exist_ok=True)
        if (directory / RUN_FILE).exists():
            raise FileExistsError(f"run {run_id} already exists")
    else:
        base = new_run_id(seed, now)
        suffix = 1
        while True:
            run_id = base if suffix == 1 else f"{base}-{suffix}"
            directory = run_dir(run_id)
            try:
                directory.mkdir()
                break
            except FileExistsError:
                suffix += 1

    if parent is not None:
        validate_run_id(parent)

    resolved_pid = pid if pid is not None else os.getpid()
    record = {
        "schema_version": SCHEMA_VERSION,
        "id": run_id,
        "created": now.isoformat(),
        "seed": seed,
        "request": request,
        "settings": list(settings),
        "parent": parent,
        "status": "running",
        "pid": resolved_pid,
        # Lets a later reader tell this run's own process apart from an
        # unrelated one that reuses the same pid after it exits -- see
        # _pid_fingerprint(). None when it could not be captured (`ps`
        # missing or failing), which callers treat as unverifiable rather
        # than as a fingerprint that could ever match or mismatch another.
        "pid_started": _pid_fingerprint(resolved_pid),
        "generations_planned": generations,
        "generations_run": None,
        "finished": None,
        "result": None,
        "check_status": None,
        "checks": [],
        "installs": [],
    }
    _write_record(directory, record)
    (directory / PROGRESS_FILE).touch()
    (directory / IMPROVEMENTS_FILE).touch()
    return run_id


def append_progress(run_id: str, entry: Dict[str, Any]) -> None:
    _append_line(run_dir(run_id) / PROGRESS_FILE, entry)


def append_improvement(run_id: str, entry: Dict[str, Any]) -> None:
    _append_line(run_dir(run_id) / IMPROVEMENTS_FILE, entry)


def save_site(run_id: str, site) -> None:
    """Keep a copy of the run's site in its folder and point the request at it.

    The copy is what a rerun starts from, so the run stays repeatable even if
    the file it was given is edited or deleted.
    """
    path = run_dir(run_id) / SITE_FILE
    site.save(path)

    def point_at_copy(record):
        record.setdefault("request", {})["site"] = str(path)

    update_record(run_id, point_at_copy)


def site_from_path(path: Optional[str]):
    """The site saved at `path`, or None when there is no path or it cannot be read."""
    from rct2.site import Site, SiteError

    if not path:
        return None
    try:
        return Site.load(Path(path))
    except SiteError:
        return None


def site_export_block_reason(run_id: str, record=None) -> Optional[str]:
    """Recheck site-run export eligibility, including older saved runs.

    A stored summary or the mere presence of best.td6 is not proof of fit.
    No-site behavior is unchanged.
    """
    record = load_record(run_id) if record is None else record
    request = record.get("request") or {}
    if not request.get("site"):
        return None
    if record.get("status") not in {"completed", "stopped"}:
        return "This site run did not finish with a fitting playable export."
    site = site_from_path(request["site"])
    if site is None:
        return "The saved site is missing or invalid; fit cannot be verified."
    import struct
    from rct2 import td6, construction, physics
    from rct2.site import best_fit
    try:
        ride = td6.load(run_dir(run_id) / BEST_TD6)
        segments = [e.segment_type for e in ride.elements]
        validation = construction.validate_for_request(segments, site=site)
        fit = best_fit(site, segments)
        if not validation.valid or not physics.simulate(
            segments, lift_indices={i for i, e in enumerate(ride.elements) if e.chain_lift}
        ).completed or not fit.fits:
            return (f"No fitting playable export: {fit.outside} outside, {fit.blocked} blocked, "
                    f"{fit.below_ground} below ground, or construction/playability failure.")
    except (OSError, ValueError, IndexError, KeyError, struct.error):
        return "No valid exported TD6 is available to verify against the site."
    if (record.get("result") or {}).get("exported") is False:
        return "This run did not produce a fitting playable export."
    return None


def update_record(run_id: str, change) -> Dict[str, Any]:
    """Apply `change(record)` to run.json under the write lock and save it."""
    directory = run_dir(run_id)
    with _write_lock:
        record = _read_record(directory)
        change(record)
        _write_record(directory, record)
        return record


def finish_run(
    run_id: str,
    status: str,
    *,
    generations_run: Optional[int] = None,
    result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if status not in TERMINAL_STATUSES:
        raise ValueError(f"not a finishing status: {status!r}")

    def change(record):
        record["status"] = status
        record["finished"] = _utc_now()
        record["generations_run"] = generations_run
        record["result"] = result

    return update_record(run_id, change)


def set_check_status(run_id: str, status: Optional[str]) -> Dict[str, Any]:
    return update_record(run_id, lambda r: r.__setitem__("check_status", status))


def record_check(run_id: str, check: Dict[str, Any]) -> Dict[str, Any]:
    """Append a finished check and clear the in-progress flag."""
    entry = dict(check)
    entry.setdefault("time", _utc_now())

    def change(record):
        record["checks"].append(entry)
        record["check_status"] = None

    return update_record(run_id, change)


def record_install(run_id: str, install: Dict[str, Any]) -> Dict[str, Any]:
    entry = dict(install)
    entry.setdefault("time", _utc_now())
    return update_record(run_id, lambda r: r["installs"].append(entry))


def _pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    return True


def _pid_fingerprint(pid: Any) -> Optional[str]:
    """A cheap, best-effort fingerprint of when a pid's process started.

    A pid alone cannot tell generide's own run apart from an unrelated
    process that later reused the same number -- pids get reused quickly,
    especially low ones right after a reboot. This shells out to the
    platform's own `ps` (present on both macOS and Linux; generide already
    shells out the same way to launch OpenRCT2 and the CLI itself) rather
    than adding a dependency for it.

    Returns None when the pid cannot be fingerprinted (a bad pid, or `ps`
    missing or failing), never an empty or synthetic value -- callers must
    treat None as unverifiable, not as a fingerprint that could match or
    mismatch another.
    """
    if not isinstance(pid, int) or pid <= 0:
        return None
    try:
        result = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True, text=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    fingerprint = result.stdout.strip()
    return fingerprint or None


def _running_matches(record: Dict[str, Any]) -> bool:
    """Whether a "running" record's pid still looks like generide's own.

    Requires the pid to be alive. Beyond that, this only ever adds
    detection on top of the plain liveness check, never removes it: an
    alive pid with no captured fingerprint, or one `ps` cannot currently
    read, still counts as matching, so a system where fingerprinting never
    works behaves exactly as it did before this existed. It downgrades only
    on a positive mismatch -- proof the pid was reused.
    """
    if not _pid_alive(record.get("pid")):
        return False
    stored = record.get("pid_started")
    if not stored:
        return True
    current = _pid_fingerprint(record.get("pid"))
    if not current:
        return True
    return current == stored


def can_signal(record: Dict[str, Any]) -> bool:
    """Whether generide can positively confirm the recorded pid is still
    the process that started this run, and so may be sent a stop signal
    directly.

    Unlike `_running_matches`, this requires proof: without a captured
    fingerprint that still matches the pid's current one, signaling it
    risks hitting an unrelated process that happens to have reused the pid.
    """
    if record.get("status") != "running":
        return False
    stored = record.get("pid_started")
    if not stored or not _pid_alive(record.get("pid")):
        return False
    return _pid_fingerprint(record.get("pid")) == stored


def signal_stop(run_id: str) -> None:
    """Send SIGTERM directly to a run's recorded pid.

    Only when `can_signal` finds a verified match -- an alive pid alone is
    not enough. Used for a run the web server did not itself start (a
    terminal run, or one from a previous server process), where there is no
    child handle to signal through.
    """
    record = load_record(run_id)
    if record.get("status") != "running":
        raise RunNotRunning(f"run {run_id} is not running")
    if not can_signal(record):
        raise CannotVerifyProcess(
            f"cannot confirm pid {record.get('pid')} is still the process "
            f"that started run {run_id}"
        )
    os.kill(record["pid"], signal.SIGTERM)


def _repair(directory: Path, record: Dict[str, Any]) -> Dict[str, Any]:
    """A run still marked running whose process is gone, or whose pid was
    reused by an unrelated process, was interrupted."""
    if record.get("status") == "running" and not _running_matches(record):
        with _write_lock:
            record = _read_record(directory)
            if record.get("status") == "running" and not _running_matches(record):
                record["status"] = "interrupted"
                record["finished"] = record.get("finished") or _utc_now()
                _write_record(directory, record)
    return record


def load_record(run_id: str) -> Dict[str, Any]:
    directory = run_dir(run_id)
    return _repair(directory, _read_record(directory))


def load_run(run_id: str) -> Run:
    directory = run_dir(run_id)
    record = _repair(directory, _read_record(directory))
    return Run(
        record=record,
        progress=_read_lines(directory / PROGRESS_FILE),
        improvements=_read_lines(directory / IMPROVEMENTS_FILE),
    )


def list_runs() -> List[Dict[str, Any]]:
    """Every saved run's record, newest first.

    A run whose record cannot be read is listed with status "unreadable"
    rather than hidden, so it can still be seen and deleted.
    """
    root = library_root()
    if not root.is_dir():
        return []
    records = []
    for directory in root.iterdir():
        if not directory.is_dir() or not RUN_ID_PATTERN.fullmatch(directory.name):
            continue
        if not (directory / RUN_FILE).exists():
            continue  # a run the web server is still starting
        try:
            records.append(_repair(directory, _read_record(directory)))
        except (OSError, ValueError) as exc:
            records.append({
                "id": directory.name, "status": "unreadable", "error": str(exc),
                "created": "", "installs": [], "checks": [],
            })
    records.sort(key=lambda r: (r.get("created") or "", r["id"]), reverse=True)
    return records


def delete_run(run_id: str) -> None:
    """Remove a run's directory. Refused while the run is still going.

    Deliberately touches nothing but the run's own directory: a ride installed
    from it lives in the game's track folder and stays there.
    """
    directory = run_dir(run_id)
    if not directory.is_dir():
        raise FileNotFoundError(run_id)
    try:
        record = load_record(run_id)
    except (OSError, ValueError):
        record = {}
    if record.get("status") == "running":
        raise RunIsActive(f"run {run_id} is still running; stop it first")
    shutil.rmtree(directory)


class InvalidRunName(ValueError):
    """A run name that is empty, too long, or has control characters."""


def clean_run_name(name: Any) -> str:
    """A run name with its whitespace tidied, or InvalidRunName."""
    if not isinstance(name, str):
        raise InvalidRunName("Enter a name.")
    cleaned = " ".join(name.split())
    if not cleaned:
        raise InvalidRunName("Enter a name.")
    if len(cleaned) > NAME_MAX_LENGTH:
        raise InvalidRunName(f"Use {NAME_MAX_LENGTH} characters or fewer.")
    if any(ord(c) < 32 or ord(c) == 127 for c in cleaned):
        raise InvalidRunName("Use letters, numbers, spaces, and punctuation only.")
    return cleaned


def saved_name(run_id: str) -> Optional[str]:
    """The name saved for a run, or None if it has not been named yet."""
    try:
        name = (run_dir(run_id) / NAME_FILE).read_text().strip()
    except OSError:
        return None
    return name or None


def set_run_name(run_id: str, name: Any) -> str:
    """Save a run's name and return it as saved."""
    cleaned = clean_run_name(name)
    directory = run_dir(run_id)
    if not directory.is_dir():
        raise FileNotFoundError(run_id)
    with _name_lock:
        tmp = directory / (NAME_FILE + ".tmp")
        tmp.write_text(cleaned + "\n")
        os.replace(tmp, directory / NAME_FILE)
    return cleaned


def _next_default_name(taken: List[str]) -> str:
    numbers = set()
    for name in taken:
        match = _DEFAULT_NAME.fullmatch(name)
        if match:
            numbers.add(int(match.group(1)))
    n = 1
    while n in numbers:
        n += 1
    return f"{RIDE_TYPE_NAME} {n}"


def name_unnamed_runs(records: Optional[List[Dict[str, Any]]] = None) -> Dict[str, str]:
    """Give every run without a name one, oldest first, and return all names.

    A run installed before names existed keeps the name it was installed
    under. Every other run gets the next free "Mine Train N", the way the
    game numbers a new ride, and keeps it from then on.
    """
    if records is None:
        records = list_runs()
    readable = [r for r in records if r.get("status") != "unreadable"]
    with _name_lock:
        names = {r["id"]: saved_name(r["id"]) for r in readable}
        oldest_first = sorted(readable, key=lambda r: (r.get("created") or "", r["id"]))
        for record in oldest_first:
            if names[record["id"]]:
                continue
            installs = record.get("installs") or []
            installed = installs[-1].get("name") if installs else None
            try:
                name = clean_run_name(installed) if installed else None
            except InvalidRunName:
                name = None
            name = name or _next_default_name([n for n in names.values() if n])
            try:
                names[record["id"]] = set_run_name(record["id"], name)
            except OSError:
                names[record["id"]] = name
    return {run_id: name for run_id, name in names.items() if name}


def run_name(record: Dict[str, Any]) -> str:
    """The run's saved name, or its date and seed if it has none yet."""
    return saved_name(record["id"]) or display_name(record)


def display_name(record: Dict[str, Any]) -> str:
    """The latest install name, or the run's date and seed if never installed."""
    installs = record.get("installs") or []
    if installs and installs[-1].get("name"):
        return installs[-1]["name"]
    created = record.get("created") or ""
    try:
        when = datetime.fromisoformat(created).astimezone(timezone.utc)
        stamp = f"{when:%Y-%m-%d %H:%M}"
    except ValueError:
        stamp = record.get("id", "")
    return f"{stamp}, seed {record.get('seed')}"


# What the fit verdict leaves out. The site check counts tiles only.
SITE_NOT_CHECKED = ("station flatness", "path connection", "clearance above ground")


def _site_verdict(site, segments: List[int]) -> Dict[str, Any]:
    from rct2.geometry import _AXES
    from rct2.site import best_fit

    fit = best_fit(site, segments)
    heading = fit.heading.name.lower()
    place_at = None
    if fit.fits:
        x, y = site.anchor
        place_at = {
            "tile": [x, y],
            "heading": heading,
            "text": f"Place the first station piece on tile {x}, {y}, facing {heading}.",
        }
        if site.world_anchor is not None:
            x, y = site.world_anchor
            dx, dy = _AXES[fit.heading][:2]
            vector = f"increasing {'x' if dx else 'y'}" if dx > 0 or dy > 0 else f"decreasing {'x' if dx else 'y'}"
            place_at = {"tile": [x, y], "site_tile": list(site.anchor), "heading": heading,
                        "game_direction": site.game_direction(fit.heading),
                        "base_height": site.ground(*site.anchor),
                        "text": f"First station piece on map tile {x}, {y}, toward {vector}. "
                                "Track-design cursor placement is not verified."}
    return {
        "fits": fit.fits,
        "heading": heading,
        "outside": fit.outside,
        "blocked": fit.blocked,
        "below_ground": fit.below_ground,
        "place_at": place_at,
        "not_checked": list(SITE_NOT_CHECKED),
    }


def ride_summary(
    segments: List[int],
    max_width: Optional[int] = None,
    max_depth: Optional[int] = None,
    site=None,
    rating_model: str = DEFAULT_RATING_MODEL,
) -> Dict[str, Any]:
    """What the result view shows for a track: validity, stats, estimates.

    Everything here is generide's own model, which is not calibrated against
    the game, so every rating lands under "estimated" and never beside a
    game-checked number without that label.

    With a site, the site replaces the width and depth as the space the ride
    must fit, and the summary says whether it does (`site`).
    """
    from rct2 import construction, physics, ratings, render

    validation = construction.validate_for_request(
        segments, site=site, max_width=max_width, max_depth=max_depth,
    )
    lifts = set(validation.lift_indices)
    stats = physics.simulate(segments, lift_indices=lifts)
    rating_values = ratings.estimate(stats, segments, rating_model)
    plan = render.plan_track(segments)
    summary = {
        "segments": len(segments),
        "valid": validation.valid,
        "issues": [{"code": i.code, "message": i.message} for i in validation.issues],
        "completed": stats.completed,
        "stall_index": stats.stall_index,
        "lift_indices": sorted(lifts),
        "stats": asdict(stats),
        "estimated": asdict(rating_values),
        "rating_model": rating_model,
        "footprint": {
            "width": plan.width_tiles if plan.tiles else 0,
            "depth": plan.depth_tiles if plan.tiles else 0,
            "max_width": max_width,
            "max_depth": max_depth,
        },
    }
    if site is not None:
        summary["site"] = _site_verdict(site, segments)
        if not validation.valid or not stats.completed:
            summary["site"]["place_at"] = None
    return summary


def time_remaining(progress: List[Dict[str, Any]], generations_planned: int) -> Optional[float]:
    """Seconds left, from the last few generations' pace. None while estimating.

    A whole-run average would underestimate: genomes grow as a run goes on,
    so late generations are slower than early ones (see
    docs/solutions/performance-issues/genome-bloat-from-uncapped-fitness-rewards.md).
    The mean of the last ETA_WINDOW generation durations follows that drift.
    """
    if len(progress) < ETA_MIN_DURATIONS + 1:
        return None
    times = [p["time"] for p in progress]
    durations = [b - a for a, b in zip(times, times[1:])][-ETA_WINDOW:]
    left = max(0, generations_planned - progress[-1]["generation"])
    return left * (sum(durations) / len(durations))


def stagnation(progress: List[Dict[str, Any]], generations_planned: int) -> Optional[int]:
    """Generations since the best score last changed, once that is worth saying.

    Reported only when the best has held for at least
    STAGNANT_MIN_GENERATIONS generations and at least STAGNANT_MIN_SHARE of
    the planned run, so a long run is not flagged for a pause that is normal
    at its scale. None otherwise.
    """
    if not progress:
        return None
    latest = progress[-1]
    best = latest["best_fitness"]
    since = latest["generation"]
    for entry in reversed(progress):
        if entry["best_fitness"] != best:
            break
        since = entry["generation"]
    flat = latest["generation"] - since
    if flat >= STAGNANT_MIN_GENERATIONS and flat >= STAGNANT_MIN_SHARE * generations_planned:
        return flat
    return None
