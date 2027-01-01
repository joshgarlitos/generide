"""Read a saved OpenRCT2 region into a conservative, portable site file.

The map reader never changes the original park or the normal game profile.
The imported metadata preserves object types and heights for future policies;
the first release treats every non-surface element as an obstacle.
"""
import argparse
import configparser
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from rct2.site import MAX_SITE_SIDE, Site, SiteError

VERSION = 1
OWNED = 1 << 5
DOUBLE_HEIGHT = {23, 27, 29, 30}
MAX_LOG_BYTES = 64 * 1024 * 1024
SUPPORTED_VERSION = re.compile(r"\bv0\.5\.3\b.*\bf503f57\b")
PROBE = Path(__file__).resolve().parents[1] / "tools" / "park_dump.js"


def _integer(value, name, lower=0, upper=None):
    if type(value) is not int or value < lower or (upper is not None and value > upper):
        raise SiteError(f"Invalid {name}: {value!r}")
    return value


def _bounds(bounds, size=None):
    if not isinstance(bounds, (tuple, list)) or len(bounds) != 4:
        raise SiteError("Region needs four tile coordinates: x0 y0 x1 y1.")
    x0, y0, x1, y1 = [_integer(v, "region coordinate") for v in bounds]
    if x1 < x0 or y1 < y0:
        raise SiteError("Region end must follow its start.")
    if x1 - x0 + 1 > MAX_SITE_SIDE or y1 - y0 + 1 > MAX_SITE_SIDE:
        raise SiteError(f"Region may be at most {MAX_SITE_SIDE} tiles on either side.")
    if size and (x1 >= size[0] or y1 >= size[1]):
        raise SiteError("Region is outside the saved park.")
    return x0, y0, x1, y1


def _sha(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise SiteError(f"Invalid {label} SHA-256.")
    return value


def _digest(path):
    # Keep the reader compatible with the project\'s Python 3.9 CI runtime.
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_dump(data, expected_bounds=None):
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != VERSION:
        raise SiteError("Unsupported park-map schema.")
    size = data.get("map_size")
    if not isinstance(size, list) or len(size) != 2:
        raise SiteError("Map size is missing.")
    size = [_integer(v, "map dimension", 1) for v in size]
    bounds = _bounds(data.get("bounds"), size)
    if expected_bounds is not None and bounds != tuple(expected_bounds):
        raise SiteError("The game returned a different region.")
    x0, y0, x1, y1 = bounds
    records = data.get("tiles")
    if not isinstance(records, list) or len(records) != (x1-x0+1)*(y1-y0+1):
        raise SiteError("Park reader returned incomplete or extra tile records.")
    tiles = {}
    for record in records:
        if not isinstance(record, dict):
            raise SiteError("Malformed park tile.")
        x, y = _integer(record.get("x"), "tile x"), _integer(record.get("y"), "tile y")
        if not (x0 <= x <= x1 and y0 <= y <= y1) or (x, y) in tiles:
            raise SiteError(f"Duplicate or out-of-region tile ({x}, {y}).")
        elements = record.get("elements")
        if not isinstance(elements, list) or not elements:
            raise SiteError(f"Missing elements at tile ({x}, {y}).")
        surfaces = []
        for element in elements:
            if not isinstance(element, dict) or not isinstance(element.get("type"), str) or not element["type"]:
                raise SiteError(f"Unknown element at ({x}, {y}).")
            base = _integer(element.get("baseHeight"), "element base height", 0, 255)
            _integer(element.get("clearanceHeight"), "element clearance height", base, 255)
            if element["type"] == "surface":
                surfaces.append(element)
                slope = _integer(element.get("slope"), "slope", 0, 31)
                if slope > 15 and slope not in DOUBLE_HEIGHT:
                    raise SiteError(f"Unsupported slope encoding {slope}.")
                _integer(element.get("ownership"), "land ownership", 0, 255)
                _integer(element.get("waterHeight"), "water height", 0, 2048)
        if len(surfaces) != 1:
            raise SiteError(f"Expected one surface at tile ({x}, {y}).")
        tiles[x, y] = (surfaces[0], len(elements) > 1)
    return bounds, tiles


def site_from_dump(data, anchor, source_hash, game_version, binary_hash):
    """Derive a mask from verified tile data. Anchor is in world tile coordinates."""
    _sha(source_hash, "source park")
    _sha(binary_hash, "game binary")
    if not isinstance(game_version, str) or not game_version:
        raise SiteError("Missing game version.")
    (x0, y0, x1, y1), tiles = _validate_dump(data)
    if not isinstance(anchor, (list, tuple)) or len(anchor) != 2:
        raise SiteError("Station anchor needs x and y coordinates.")
    ax, ay = [_integer(v, "station anchor") for v in anchor]
    if (ax, ay) not in tiles:
        raise SiteError("Station anchor is outside the selected region.")
    surface, obstacle = tiles[ax, ay]
    if obstacle or not surface["ownership"] & OWNED or surface["waterHeight"] or surface["slope"]:
        raise SiteError("Choose a clear, owned, flat station anchor.")
    rows, heights = [], []
    for y in range(y0, y1+1):
        mask, ground = [], []
        for x in range(x0, x1+1):
            s, occupied = tiles[x, y]
            blocked = not s["ownership"] & OWNED or s["waterHeight"] or occupied
            mask.append("#" if blocked else ".")
            slope = s["slope"]
            ground.append(s["baseHeight"] + (4 if slope in DOUBLE_HEIGHT else 2 if slope else 0))
        rows.append("".join(mask))
        heights.append(ground)
    site = Site.from_rows(rows, (ax-x0, ay-y0), heights)
    metadata = {"version": VERSION, "source_sha256": source_hash,
                "game_version": game_version, "binary_sha256": binary_hash,
                "world_anchor": [ax, ay], "dump": data}
    return replace(site, park_import=metadata)


def parse_dump(output, expected_bounds):
    """Accept one complete, nonduplicated dump; ignore unrelated game logs."""
    header, tiles, done = None, [], False
    for line in output.splitlines():
        line = line.strip()
        # OpenRCT2's console wraps string arguments in single quotes.
        if line.startswith("'") and line.endswith("'"):
            line = line[1:-1]
        if line == "GENERIDE_PARK_DONE":
            if done or header is None:
                raise SiteError("Unexpected park-reader completion marker.")
            done = True
        elif line.startswith(("GENERIDE_PARK|", "GENERIDE_TILE|")):
            if done:
                raise SiteError("Park reader emitted data after completion.")
            prefix, payload = line.split("|", 1)
            try:
                obj = json.loads(payload)
            except ValueError as exc:
                raise SiteError("Invalid JSON from park reader.") from exc
            if prefix == "GENERIDE_PARK":
                if header is not None or not isinstance(obj, dict) or "tiles" in obj:
                    raise SiteError("Duplicate or invalid park reader header.")
                header = obj
            else:
                if header is None:
                    raise SiteError("Missing park reader header.")
                tiles.append(obj)
        elif line.startswith("GENERIDE_PARK_ERROR|"):
            raise SiteError("Game rejected the selected park region.")
    if not done or header is None:
        raise SiteError("Park reader did not complete; no site was created.")
    data = dict(header, tiles=tiles)
    _validate_dump(data, expected_bounds)
    return data


def _private_config(source, target):
    """Copy only the asset paths, never plugins, save paths or other settings."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(source.read_text(encoding="utf-8"))
        game_path = parser.get("general", "game_path")
        rct1_path = parser.get("general", "rct1_path", fallback='""')
        if not game_path.strip('" '):
            raise ValueError("Missing asset path")
    except (OSError, configparser.Error, ValueError) as exc:
        raise SiteError("OpenRCT2 configuration lacks a readable game asset path.") from exc
    target.write_text(f"[general]\ngame_path = {game_path}\nrct1_path = {rct1_path}\n", encoding="utf-8")


def _run_reader(binary, park, config, bounds, timeout=60):
    """Use one owned, isolated process and stop it at its completion marker."""
    bounds = _bounds(bounds)
    if not binary.is_file() or not park.is_file() or not config.is_file():
        raise SiteError("Game executable, saved park or configuration was not found.")
    if park.suffix.lower() not in (".park", ".sv6"):
        raise SiteError("Choose a compatible .park or .sv6 saved park.")
    original_hash, binary_hash = _digest(park), _digest(binary)
    with tempfile.TemporaryDirectory(prefix="generide-park-import-") as directory:
        work = Path(directory)
        profile = work / "profile"
        (profile / "plugin").mkdir(parents=True)
        _private_config(config, profile / "config.ini")
        copy = work / ("source" + park.suffix.lower())
        shutil.copyfile(park, copy)
        if _digest(copy) != original_hash or _digest(park) != original_hash:
            raise SiteError("Source park changed during copying.")
        profile_arg = "--user-data-path=" + str(profile)
        try:
            version = subprocess.run([str(binary), "--version", profile_arg],
                                     capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise SiteError("Could not identify the installed OpenRCT2 version.") from exc
        if not SUPPORTED_VERSION.search(version):
            raise SiteError("Park import currently supports OpenRCT2 0.5.3 (f503f57).")
        source = PROBE.read_text(encoding="utf-8")
        if source.count("REGION_PLACEHOLDER") != 1:
            raise SiteError("Park reader template is invalid.")
        (profile / "plugin" / "generide-park-dump.js").write_text(
            source.replace("REGION_PLACEHOLDER", json.dumps(list(bounds))), encoding="utf-8")
        log = work / "reader.log"
        proc = None
        try:
            with log.open("wb") as out:
                proc = subprocess.Popen([str(binary), str(copy), "--headless", profile_arg],
                                        stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    size = log.stat().st_size
                    if size > MAX_LOG_BYTES:
                        raise SiteError("Park reader output exceeded its limit.")
                    with log.open("rb") as inp:
                        inp.seek(max(0, size-4096))
                        tail = inp.read()
                    if b"GENERIDE_PARK_DONE" in tail or b"GENERIDE_PARK_ERROR|" in tail or proc.poll() is not None:
                        break
                    time.sleep(.1)
                else:
                    raise SiteError("Park reader timed out.")
        except OSError as exc:
            raise SiteError("Could not start the isolated park reader.") from exc
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        if _digest(park) != original_hash or _digest(copy) != original_hash:
            raise SiteError("Source or copied park changed during reading.")
        if _digest(binary) != binary_hash:
            raise SiteError("Game binary changed during reading.")
        if log.stat().st_size > MAX_LOG_BYTES:
            raise SiteError("Park reader output exceeded its limit.")
        data = parse_dump(log.read_text(encoding="utf-8", errors="replace"), bounds)
    return data, original_hash, version, binary_hash


def import_park(park, bounds, anchor, *, binary, config, timeout=60):
    data, source_hash, version, binary_hash = _run_reader(
        Path(binary), Path(park), Path(config), bounds, timeout)
    return site_from_dump(data, anchor, source_hash, version, binary_hash)


def main():
    from rct2.oracle import resolve_binary
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("park", type=Path)
    p.add_argument("--region", nargs=4, type=int, metavar=("X0", "Y0", "X1", "Y1"), required=True)
    p.add_argument("--anchor", nargs=2, type=int, metavar=("X", "Y"), required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--binary", type=Path, default=Path(resolve_binary()))
    p.add_argument("--config", type=Path, default=Path.home()/"Library/Application Support/OpenRCT2/config.ini")
    args = p.parse_args()
    try:
        site = import_park(args.park, args.region, args.anchor, binary=args.binary, config=args.config)
        # Create-only, even if the requested output is accidentally the park.
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(site.to_dict(), stream, indent=2)
            stream.write("\n")
        print(f"Imported {site.width} x {site.depth} tiles; {sum(r.count('.') for r in site.rows)} usable.")
        print(f"World station anchor: {site.world_anchor}; site written to {args.output}")
    except (SiteError, OSError) as exc:
        p.exit(1, f"Park import failed: {exc}\n")


if __name__ == "__main__":
    main()
