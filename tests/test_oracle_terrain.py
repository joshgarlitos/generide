"""Exercise the real generated plugin up to the first track action."""
import json
import shutil
import subprocess

import pytest

from rct2.oracle import _build_plugin_source, _parse_result


def run_fixture(height, fault="", deferred=True):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for generated plugin tests")
    source = _build_plugin_source([2, 1], 100, 90, 1500, 1)
    harness = r"""
const [height, fault, deferred] = INPUT;
const pending = [], tiles = {}, levels = [], placements = [], logs = [];
const console = {log: s => logs.push(s)};
const objectManager = {load: () => ({index: 1})};
let rides = 0;
function registerPlugin(plugin) { plugin.main(); }
const map = {size:{x:128,y:128}, getTile(x,y) {
    if (fault==='missing' && x===100 && y===90) return null;
    const key = [x,y];
    if (!tiles[key]) tiles[key] = {elements:[{type:'surface', baseHeight:height,
        baseZ:height*8, slope:0}]};
    return tiles[key];
}};
const context = {
 getTrackSegment(){return {beginZ:0};},
 subscribe(event,fn){this.tick=fn;return {dispose(){}};},
 executeAction(name,a,cb) {
    if (name==='gamesetspeed') return cb({error:0});
    if (name==='landsetheight') {
        const id=levels.push(a.height);
        function apply() {
            if (fault==='timeout' && id===2) return;
            if (fault==='reject' && id===2) return cb({error:9});
            let t=map.getTile(a.x/32,a.y/32);
            const e={type:'surface',baseHeight:a.height,baseZ:a.height*8,slope:a.style};
            if (id===1 && fault==='z') e.baseZ+=8;
            if (id===1 && fault==='height') e.baseHeight++;
            if (id===1 && fault==='slope') e.slope=1;
            t.elements = id===1 && fault==='surface' ? [] : [{type:'path'},e];
            cb({error:0});
        }
        return deferred ? pending.push(apply) : apply();
    }
    if (name==='ridecreate') {
        if(pending.length) throw Error('ride before terrain callbacks');
        rides++;
        return cb({error:0,ride:7});
    }
    if (name==='trackplace') {placements.push([a.x,a.y,a.z]);return;}
    throw Error(name);
 }};
""".replace("INPUT", json.dumps([height, fault, deferred]))
    end = """
while(pending.length) pending.pop()();
if (fault==='timeout') for(let i=0;i<100;i++) context.tick();
process.stdout.write(JSON.stringify({levels,placements,logs,rides}));
"""
    run = subprocess.run([node], input=harness + source + end, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize("height,deferred", [(16, True), (22, False)])
def test_level_in_height_units_and_place_in_world_z(height, deferred):
    result = run_fixture(height, deferred=deferred)
    assert len(result["levels"]) == 12
    assert set(result["levels"]) == {height}
    assert result["rides"] == 1
    assert result["placements"] == [[3200, 2880, height * 8]]


@pytest.mark.parametrize("fault", ["missing", "reject", "z", "height", "slope", "surface", "timeout"])
def test_invalid_fixture_never_places_or_rates(fault):
    result = run_fixture(16, fault)
    assert result["rides"] == 0
    assert not result["placements"]
    line, = [s for s in result["logs"] if "GENERIDE_RESULT" in s]
    failure = _parse_result(line)
    assert failure.status == "placement_failed"
    assert failure.detail.startswith("fixture_")
    assert failure.excitement is failure.intensity is failure.nausea is None
    assert result["logs"].count("GENERIDE_DONE") == 1


@pytest.mark.parametrize("marker", [
    "",
    "GENERIDE_FIXTURE|tiles=55|baseHeight=16|baseZ=128",
    "GENERIDE_FIXTURE|tiles=56|baseHeight=16|baseZ=1024",
    "GENERIDE_FIXTURE|tiles=56|baseHeight=16|baseZ=128.5",
])
def test_stale_or_incomplete_fixture_log_cannot_supply_a_rating(marker, monkeypatch):
    from rct2 import oracle

    lines = [
        marker,
        "GENERIDE_PROFILE|mode=34|liftHillSpeed=5",
        "GENERIDE_TRAINS|numTrains=1|totalCars=2",
        "GENERIDE_STATIONS|count=1|ids=0",
        'GENERIDE_ACCESS|{"stage":"verified","station":0,"is_exit":false}',
        'GENERIDE_ACCESS|{"stage":"verified","station":0,"is_exit":true}',
        "GENERIDE_ACCESS_COMPLETE|stations=0",
        "GENERIDE_STATS|maxSpeed=42",
        "GENERIDE_RESULT|status=rated|E=577|I=732|N=527",
    ]
    from types import SimpleNamespace
    process = SimpleNamespace(stdout=iter(lines), kill=lambda: None, wait=lambda: None)
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: process)
    result = oracle.score_track([2, 1])
    assert result.failure_stage == "fixture"
    assert result.detail == "fixture_unverified"
    assert result.excitement is result.intensity is result.nausea is result.measurements is None
