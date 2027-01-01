import json
from pathlib import Path

import pytest

from rct2 import parkimport
from rct2.site import Site, SiteError
from rct2.geometry import Heading


def tile(x, y, ownership=32, base=12, slope=0, water=0, objects=()):
    return {"x": x, "y": y, "elements": [
        {"type": "surface", "baseHeight": base, "clearanceHeight": base,
         "ownership": ownership, "slope": slope, "waterHeight": water},
        *[{"type": t, "baseHeight": base, "clearanceHeight": base + 4} for t in objects],
    ]}


def dump(bounds=(2, 3, 4, 5), size=(64, 80)):
    x0, y0, x1, y1 = bounds
    return {"version": 1, "map_size": list(size), "bounds": list(bounds),
            "tiles": [tile(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]}


def test_flat_import_roundtrip_and_world_coordinates(tmp_path):
    raw = dump()
    site = parkimport.site_from_dump(raw, (3, 4), "a" * 64, "OpenRCT2, v0.5.3 (f503f57)", "b" * 64)
    assert site.rows == ("...", "...", "...")
    assert site.heights == ((12, 12, 12),) * 3
    assert site.anchor == (1, 1)
    assert site.park_import["dump"] == raw
    assert site.world_anchor == (3, 4)
    assert [site.game_direction(h) for h in (Heading.NORTH, Heading.EAST, Heading.SOUTH, Heading.WEST)] == [1, 2, 3, 0]
    p = tmp_path / "site.json"
    site.save(p)
    assert Site.load(p) == site


def test_irregular_ownership_paths_water_scenery_unknown():
    raw = dump((10, 20, 14, 21), (100, 200))
    raw["tiles"] = [tile(10, 20, ownership=128), tile(11, 20, ownership=160),
                    tile(12, 20, objects=("footpath",)), tile(13, 20, water=16),
                    tile(14, 20, objects=("small_scenery",)),
                    tile(10, 21, ownership=16), tile(11, 21, objects=("wall",)),
                    tile(12, 21, objects=("track",)), tile(13, 21, objects=("mystery",)),
                    tile(14, 21)]
    site = parkimport.site_from_dump(raw, (14, 21), "a"*64, "v0.5.3", "b"*64)
    assert site.rows == ("#.###", "####.")
    assert site.park_import["dump"]["tiles"][2]["elements"][1]["type"] == "footpath"


def test_larger_sloped_map_and_slope_corners():
    raw = dump((30, 40, 36, 44), (250, 190))
    raw["tiles"][0] = tile(30, 40, base=12, slope=1)
    raw["tiles"][1] = tile(31, 40, base=16, slope=23)
    site = parkimport.site_from_dump(raw, (34, 43), "a"*64, "v0.5.3", "b"*64)
    assert site.width == 7 and site.depth == 5
    assert site.heights[0][:2] == (14, 20)
    assert site.world_anchor == (34, 43)


@pytest.mark.parametrize("mutate", [
    lambda d: d["tiles"].pop(),
    lambda d: d["tiles"].append(d["tiles"][0]),
    lambda d: d["tiles"][0]["elements"][0].pop("ownership"),
    lambda d: d["tiles"][0]["elements"][0].update(ownership="32"),
    lambda d: d["tiles"][0]["elements"][0].update(slope=99),
    lambda d: d["tiles"][0].update(x=0),
])
def test_bad_map_data_fails_closed(mutate):
    raw = dump()
    mutate(raw)
    with pytest.raises(SiteError):
        parkimport.site_from_dump(raw, (3, 4), "a"*64, "v0.5.3", "b"*64)


def test_blocked_sloped_or_outside_anchor():
    raw = dump()
    raw["tiles"][0] = tile(2, 3, slope=1)
    raw["tiles"][1] = tile(3, 3, objects=("wall",))
    for anchor in [(2, 3), (3, 3), (1, 3)]:
        with pytest.raises(SiteError):
            parkimport.site_from_dump(raw, anchor, "a"*64, "v0.5.3", "b"*64)


def test_import_metadata_tamper_fails_closed():
    site = parkimport.site_from_dump(dump(), (3, 4), "a"*64, "v0.5.3", "b"*64)
    d = site.to_dict()
    d["rows"][0] = "###"
    with pytest.raises(SiteError):
        Site.from_dict(d)


def test_parse_requires_completion_and_exact_region():
    raw = dump()
    head = {k: v for k, v in raw.items() if k != "tiles"}
    lines = ["GENERIDE_PARK|" + json.dumps(head),
             *["'GENERIDE_TILE|" + json.dumps(t) + "'" for t in raw["tiles"]],
             "'GENERIDE_PARK_DONE'"]
    assert parkimport.parse_dump("\n".join(lines), tuple(raw["bounds"])) == raw
    with pytest.raises(SiteError):
        parkimport.parse_dump("\n".join(lines[:-1]), tuple(raw["bounds"]))
    with pytest.raises(SiteError):
        parkimport.parse_dump("\n".join(lines), (1, 3, 4, 5))


def fake_game(tmp_path, *, version="OpenRCT2, v0.5.3 (f503f57)", complete=True, mutate=False):
    import sys
    script = tmp_path / "fake-game"
    raw = dump()
    header = {k: v for k, v in raw.items() if k != "tiles"}
    lines = ["GENERIDE_PARK|" + json.dumps(header)]
    lines += ["GENERIDE_TILE|" + json.dumps(t) for t in raw["tiles"]]
    if complete:
        lines.append("GENERIDE_PARK_DONE")
    script.write_text(
        f"#!{sys.executable}\nimport sys,time,pathlib\n"
        f"if '--version' in sys.argv: print({version!r}); sys.exit(0)\n"
        "profile = pathlib.Path(next(a.split('=',1)[1] for a in sys.argv if a.startswith('--user-data-path=')))\n"
        "assert (profile/'plugin'/'generide-park-dump.js').exists()\n"
        "assert 'REGION_PLACEHOLDER' not in (profile/'plugin'/'generide-park-dump.js').read_text()\n"
        "assert pathlib.Path(sys.argv[1]).parent == profile.parent\n"
        "assert pathlib.Path(sys.argv[1]).read_bytes() == b'private park'\n"
        + ("pathlib.Path(sys.argv[1]).write_bytes(b'changed')\n" if mutate else "")
        + f"print({chr(10).join(lines)!r}, flush=True)\ntime.sleep(10)\n")
    script.chmod(0o700)
    return script


def fake_inputs(tmp_path):
    park = tmp_path / "original.park"
    park.write_bytes(b"private park")
    config = tmp_path / "config.ini"
    config.write_text('[general]\ngame_path = "/assets"\nrct1_path = ""\n[network]\nsecret = do-not-copy\n')
    return park, config


def test_reader_isolated_and_source_preserved(tmp_path):
    game = fake_game(tmp_path)
    park, config = fake_inputs(tmp_path)
    config_before = config.read_bytes()
    site = parkimport.import_park(park, (2, 3, 4, 5), (3, 4),
                                 binary=game, config=config, timeout=3)
    assert site.rows == ("...", "...", "...")
    assert site.park_import["source_sha256"] == parkimport._digest(park)
    assert park.read_bytes() == b"private park" and config.read_bytes() == config_before
    assert not (tmp_path / "plugin").exists()


@pytest.mark.parametrize("opts,match", [
    ({"version": "unsupported"}, "currently supports"),
    ({"complete": False}, "timed out"),
    ({"mutate": True}, "changed during reading"),
])
def test_reader_rejects_unsupported_incomplete_or_modified_copy(tmp_path, opts, match):
    game = fake_game(tmp_path, **opts)
    park, config = fake_inputs(tmp_path)
    with pytest.raises(SiteError, match=match):
        parkimport.import_park(park, (2, 3, 4, 5), (3, 4),
                               binary=game, config=config, timeout=.5)
    assert park.read_bytes() == b"private park"
