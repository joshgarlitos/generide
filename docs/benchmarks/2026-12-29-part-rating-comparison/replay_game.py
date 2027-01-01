"""Replay the frozen #85 layouts in a fresh, isolated OpenRCT2 park per attempt.

Run from the repository root. Supply the known disposable park and an isolated
profile template (not the player's own profile). The output stays outside the
repository until reviewed; it may contain local paths in diagnostic logs.
"""
import argparse
from contextlib import redirect_stdout
from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from rct2 import checksum, generate, oracle, physics, td6

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TEMPLATE = ROOT / "data/sample_rides/manic_miner_test.td6"
ARCHIVE = HERE / "runs.jsonl"
PROFILE = dict(operating_mode=34, lift_hill_speed=5, num_trains=1, cars_per_train=2)
VERSION = "0.5.3"
BUILD = "f503f57"
MAP_SIZE = 128
LEVEL_MARGIN = 3
ORIGINS = [(100, 90), (90, 90), (90, 80), (100, 100)]
EXPECTED = {(seed, method) for seed in range(1, 26) for method in ("fitted", "ported")}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def key(row):
    return row["seed"], row["method"]


def archived_designs(path=ARCHIVE, expected=EXPECTED):
    raw = read_rows(path)
    if len(raw) != 50 or {key(r) for r in raw} != expected:
        raise ValueError("expected exactly 50 distinct archived designs")
    designs = {}
    known = {(r["seed"], r["method"]):r["sha256"] for r in
             json.loads((HERE/"game-controls-and-exports.json").read_text())["export-checks.json"]}
    for r in sorted(raw, key=key):
        segments = r["segments"]
        ride = generate.generate_ride(segments, TEMPLATE)
        encoded = checksum.append(td6.encode(ride))
        exported = td6.decode(encoded)
        flags = [i for i, el in enumerate(exported.elements) if el.chain_lift]
        if [el.segment_type for el in exported.elements] != segments:
            raise ValueError("export changed archived track")
        sha = digest(encoded)
        if key(r) in known and sha != known[key(r)]:
            raise ValueError(f"archive export hash changed for {key(r)}")
        profile = dict(operating_mode=exported.operating_mode,
                       lift_hill_speed=exported.circuits_and_lift_speed & 0x1f,
                       num_trains=exported.num_trains, cars_per_train=exported.cars_per_train)
        if profile != PROFILE:
            raise ValueError("export profile changed")
        predicted = {k:r["ported_"+k] for k in ("excitement","intensity","nausea")}
        predicted["max_lateral_g"] = physics.simulate(segments).max_lateral_g
        designs[key(r)] = dict(seed=r["seed"], method=r["method"], segments=segments,
                               lift_indices=flags, td6_sha256=sha, predicted=predicted)
    control = td6.load(TEMPLATE)
    designs[(0,"control")] = dict(seed=0,method="control",
        segments=[el.segment_type for el in control.elements],
        lift_indices=[i for i,el in enumerate(control.elements) if el.chain_lift],
        td6_sha256=digest(TEMPLATE.read_bytes()), predicted=None)
    return designs


def footprint_fits(segments, origin, size=MAP_SIZE):
    return all(0 < x < size-1 and 0 < y < size-1
               for x,y in oracle._tiles_to_level(segments,*origin,margin=LEVEL_MARGIN))


def common_origin(designs):
    for origin in ORIGINS:
        if all(footprint_fits(d["segments"],origin) for d in designs.values()):
            return list(origin)
    raise ValueError("no common footprint-safe origin; review before comparing")


def manifest(args, designs, archive=ARCHIVE):
    version = subprocess.run([str(args.binary),"--version"],check=True,
                             capture_output=True,text=True,timeout=15).stdout.strip()
    if VERSION not in version or BUILD not in version:
        raise ValueError(f"wrong OpenRCT2 build: {version}")
    if not args.profile_template.is_dir() or not (args.profile_template/"config.ini").is_file():
        raise ValueError("isolated profile template with config.ini required")
    if args.profile_template.resolve() == oracle.PLUGIN_DIR.parent.resolve():
        raise ValueError("do not use the player's actual profile")
    # Only use the supplied template's config, not its plugins or saves.
    commit = subprocess.run(["git","rev-parse","HEAD"], cwd=ROOT, check=True,
                            capture_output=True,text=True).stdout.strip()
    return dict(schema=1, code_commit=commit, game_version=version,
                binary_sha256=digest(args.binary.read_bytes()), park_sha256=digest(args.park.read_bytes()),
                profile_config_sha256=digest((args.profile_template/"config.ini").read_bytes()),
                archive_sha256=digest(archive.read_bytes()), vehicle=oracle.MINE_TRAIN_OBJECT_IDENTIFIER,
                profile=PROFILE, map_size=MAP_SIZE, level_margin=LEVEL_MARGIN, origin=common_origin(designs),
                design_hashes={f"{s}:{m}":digest(canonical(d).encode()) for (s,m),d in designs.items()})


def validate_record(row, spec, designs):
    k=key(row)
    if k not in designs:
        raise ValueError(f"unknown design {k}")
    if row["manifest_sha256"] != digest(canonical(spec).encode()) or row["origin"] != spec["origin"]:
        raise ValueError("record belongs to another test environment")
    if row["design_sha256"] != spec["design_hashes"][f"{k[0]}:{k[1]}"]:
        raise ValueError("record belongs to another design")
    if row["status"] == "rated":
        if any(not isinstance(row.get(v),(int,float)) or not math.isfinite(row[v])
               for v in ("excitement","intensity","nausea")):
            raise ValueError("rated record missing finite ratings")
        if not row.get("station_access_verified") or any(row.get(k)!=v for k,v in PROFILE.items()):
            raise ValueError("rating lacks verified station access or profile")
        if not row.get("measurements"):
            raise ValueError("rated record lacks game measurements")
    elif any(row.get(v) is not None for v in ("excitement","intensity","nausea")):
        raise ValueError("non-rated record cannot contain ratings")


def replay(args, d, spec, repeat, log_path):
    # One brand-new copy of the park and config per attempt. Game receives no
    # real user paths except installation and asset locations from config.
    with tempfile.TemporaryDirectory(prefix="generide-replay-") as temp:
        work=Path(temp)
        profile=work/"profile"
        profile.mkdir()
        shutil.copyfile(args.profile_template/"config.ini",profile/"config.ini")
        park=work/"controlled.park"
        shutil.copyfile(args.park,park)
        if digest(park.read_bytes()) != spec["park_sha256"] or digest((profile/"config.ini").read_bytes()) != spec["profile_config_sha256"]:
            raise ValueError("test fixture changed")
        wrapper=work/"openrct2"
        wrapper.write_text("#!/bin/sh\nexec "+shlex.quote(str(args.binary.resolve()))+
                           ' "$@" '+shlex.quote("--user-data-path="+str(profile))+"\n")
        wrapper.chmod(0o700)
        start=time.monotonic()
        with log_path.open("w") as output, redirect_stdout(output):
            try:
                result=asdict(oracle.score_track(d["segments"], park=park, binary=str(wrapper),
                     plugin_dir=profile/"plugin", lift_indices=set(d["lift_indices"]),
                     base_x_tile=spec["origin"][0],base_y_tile=spec["origin"][1],
                     level_radius=spec["level_margin"],process_timeout_s=90,**PROFILE))
            except Exception as e:
                result=dict(status="oracle_error",detail=type(e).__name__,failure_stage="process",
                            excitement=None,intensity=None,nausea=None)
        row=dict(seed=d["seed"],method=d["method"],repeat=repeat,
                 predicted=d["predicted"],origin=spec["origin"],
                 manifest_sha256=digest(canonical(spec).encode()),
                 design_sha256=spec["design_hashes"][f'{d["seed"]}:{d["method"]}'],
                 elapsed_s=round(time.monotonic()-start,3), **result)
        validate_record(row,spec,{key(d):d})
        return row


def jobs(stage, expected=EXPECTED, smoke_seeds=(9,22)):
    first, second = smoke_seeds
    smoke=[((0,"control"),1),((first,"fitted"),1),((first,"ported"),1),
           ((second,"fitted"),1),((second,"ported"),1),
           ((0,"control"),2),((first,"fitted"),2),((first,"ported"),2)]
    return smoke if stage=="smoke" else [(k,1) for k in sorted(expected)]


def load_completed(path,spec,designs):
    completed={}
    for row in read_rows(path):
        validate_record(row,spec,designs)
        identity=(key(row),row["repeat"])
        if identity in completed:
            raise ValueError("duplicate attempt")
        completed[identity]=row
    return completed


def smoke_passed(completed, smoke_seeds=(9,22)):
    first, _ = smoke_seeds
    return all(completed.get(j,{}).get("status")=="rated" for j in jobs("smoke", smoke_seeds=smoke_seeds)) and all(
        all(abs(completed[k,1][metric]-completed[k,2][metric])<=0.05
            for metric in ("excitement","intensity","nausea"))
        for k in ((0,"control"),(first,"fitted"),(first,"ported")))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",type=Path,required=True)
    p.add_argument("--park",type=Path,required=True)
    p.add_argument("--profile-template",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--stage",choices=("smoke","full"),default="smoke")
    p.add_argument("--archive",type=Path,default=ARCHIVE)
    p.add_argument("--first-seed",type=int,default=1)
    args=p.parse_args()
    expected={(seed, method) for seed in range(args.first_seed,args.first_seed+25)
              for method in ("fitted","ported")}
    smoke_seeds=(9,22) if args.first_seed==1 else (args.first_seed,args.first_seed+1)
    designs=archived_designs(args.archive,expected)
    spec=manifest(args,designs,args.archive)
    args.output.mkdir(parents=True,exist_ok=True)
    mpath=args.output/"manifest.json"
    if mpath.exists() and json.loads(mpath.read_text()) != spec:
        raise ValueError("resume rejected: test manifest changed")
    mpath.write_text(json.dumps(spec,indent=2)+"\n")
    attempts=args.output/"attempts.jsonl"
    completed=load_completed(attempts,spec,designs)
    if args.stage=="full" and not smoke_passed(completed,smoke_seeds):
        raise ValueError("full replay blocked until smoke tests pass and repeat consistently")
    logs=args.output/"logs"
    logs.mkdir(exist_ok=True)
    for k,repeat in jobs(args.stage,expected,smoke_seeds):
        if (k,repeat) in completed:
            continue
        row=replay(args,designs[k],spec,repeat,logs/f"{k[0]}-{k[1]}-{repeat}.log")
        with attempts.open("a") as out:
            out.write(canonical(row)+"\n")
            out.flush()
            os.fsync(out.fileno())
        print(k,repeat,row["status"],row.get("detail"),row.get("excitement"),flush=True)
    if args.stage=="smoke" and not smoke_passed(load_completed(attempts,spec,designs),smoke_seeds):
        raise SystemExit("Smoke gate failed; inspect raw logs before full replay.")


if __name__=="__main__":
    main()
