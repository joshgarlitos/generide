"""Rebuild the static About park with python -m tools.build_park."""
import hashlib
import json
import math
from bisect import bisect_right
from pathlib import Path

from rct2.geometry import Position, is_closed_circuit, track_bounds
from rct2.physics import trace
from rct2.render import ISO_Z_PER_HALF_TILE, _rotate, iso_paint_order
from rct2.trackpath import track_path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
STUDIES = ROOT / "docs/benchmarks"
SOURCE = STUDIES / "2026-12-29-part-rating-comparison/runs.jsonl"
REPLAY = STUDIES / "2026-12-30-verified-rating-replay"
CAMERA = dict(angle=1, half_tile=14, origin=[460, 238], centre=[-2, 2])


def project(point):
    x, y, z = point
    u, v = _rotate(x, y, CAMERA["angle"], *CAMERA["centre"])
    ox, oy = CAMERA["origin"]
    h = CAMERA["half_tile"]
    return round(ox + h*(u-v), 2), round(oy - h*((u+v)/2 + z*ISO_Z_PER_HALF_TILE), 2)


def featured(path):
    with path.open() as rows:
        return next(r for r in map(json.loads, rows) if r["seed"] == 2 and r["method"] == "ported")


def fixture():
    run = featured(SOURCE)
    ids = run["segments"]
    replay = featured(REPLAY / "attempts.jsonl")
    manifest = json.loads((REPLAY / "manifest.json").read_text())
    digest = hashlib.sha256(bytes(ids)).hexdigest()
    bounds = track_bounds(Position(), ids)
    if not (digest == "365112571e90b22f3a462b7e828f2eb5a01227a12d1370b5836b545a8046300a"
            and is_closed_circuit(Position(), ids) and len(ids) == 120
            and (bounds.max_x-bounds.min_x, bounds.max_y-bounds.min_y) == (16, 29)
            and hashlib.sha256(SOURCE.read_bytes()).hexdigest() == manifest["archive_sha256"]
            and replay["design_sha256"] == manifest["design_hashes"]["2:ported"]
            and replay["excitement"] == 5.77):
        raise ValueError("Featured ride or replay changed")

    paths = track_path(ids)
    order = iso_paint_order(paths, CAMERA["angle"], tuple(CAMERA["centre"]))
    ranks = {(c.piece, c.a): i for i, c in enumerate(order)}
    samples = []
    elapsed = 0
    points = trace(ids).points
    if len(points) != len(paths):
        raise ValueError("Incomplete trace")
    for path, p in zip(paths, points):
        if p.stalled:
            raise ValueError("Incomplete circuit")
        for i, a in enumerate(path.points[:-1]):
            f = i / (len(path.points)-1)
            distance = p.distance_start_m + f*(p.distance_m-p.distance_start_m)
            samples.append([round(elapsed+f*p.time_s, 5), round(distance, 5),
                            *project(a), ranks[path.index, a], path.index, a[2]])
        elapsed += p.time_s
    samples.append([round(elapsed, 5), round(p.distance_m, 5), *samples[0][2:]])
    return dict(version=1, camera=CAMERA, seed=2, method="ported", source=run["base_commit"],
                segments_sha256=digest, replay_excitement=replay["excitement"],
                columns="seconds metres x y paint_rank piece height".split(), samples=samples)


def locate(rows, value, column=0):
    """Interpolate on the closed circuit by simulated seconds or physical metres."""
    value %= rows[-1][column]
    i = bisect_right([r[column] for r in rows], value)-1
    a, b = rows[i:i+2]
    f = (value-a[column])/(b[column]-a[column])
    return [x+f*(y-x) for x, y in zip(a[:4], b[:4])] + a[4:]


def cars(rows, seconds):
    lead = locate(rows, seconds)
    return lead, locate(rows, lead[1]-4.36, 1)

def poster(rows):
    from random import Random
    rng = Random(27)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="920" height="420" viewBox="0 0 920 420">',
           '<title>Generide · Seed 2 in the pine valley</title>']
    add = svg.append

    def path(d, color, width=0):
        style = f'fill="none" stroke="#{color}" stroke-width="{width}"' if width else f'fill="#{color}"'
        add(f'<path d="{d}" {style}/>')

    def sprite(name, x, y, scale=1):
        add(f'<use href="#{name}" transform="translate({x} {y}) scale({scale})"/>')

    add('<defs>')
    for i, (light, dark) in enumerate([("8bb644","346842"),("589251","214f42"),("b0be48","517438")]):
        add(f'<g id="pine{i}">')
        path("M-8 0l10-5 17 4-12 5Z", "497b45")
        path("M-2 0v-10h4V0Z", "63462f")
        for y, w in [(-5,11),(-12,9),(-19,6)]:
            path(f"M0 {y-16}l{w} 15-9 4-{w+2} -4Z",dark)
            path(f"M0 {y-16}v13l-4-1v3l-{w-4} -1Z",light)
        add('</g>')
    for i, color in enumerate(["dc4524","25768b","f5be32","fdf0c3"]):
        add(f'<g id="guest{i}">')
        path("M-1 0v-4m3 4v-4","293d40",1.5)
        path("M-2 -3v-5h5v5Z",color)
        path("M-1 -8v-4h4v4Z","ffcd8b")
        path("M-2 -10v-3h5v2h-3v1Z","563f39")
        add('</g>')
    add('</defs><g id="meadow">')
    path("M0 0H920V420H0Z","99bb59")
    for i in range(850):
        x, y = rng.randrange(920), rng.randrange(420)
        path(f"M{x} {y}h4m-2 2h5",rng.choice(["b8cc64","84ad50"]),1)
    add('</g><g id="water">')
    shore = "M-10 146L69 106 169 156 198 156 254 184 254 194 100 271 65 271 -10 309Z"
    for w, c in [(14,"6e9949"),(8,"e7ca77"),(4,"407f69"),(0,"399da0")]:
        path(shore,c,w)
    for i in range(95):
        x, y = rng.randrange(190), rng.randrange(161,245)
        path(f"M{x} {y}h{rng.randrange(3,14)}",rng.choice(["8ad6bd","268994"]),1)
    add('</g><g id="midway">')
    road = "M-20 299L202 410 250 410 475 298 538 298 820 439M506 298L474 282 488 275M610 334L846 216 846 157 940 110"
    for w, color in [(27,"698d44"),(22,"f5d892"),(17,"dcb36e"),(13,"ebc681")]:
        path(road,color,w)
    for x, y in [(489,305),(455,306),(350,362),(362,357),(570,317),(637,319),
                 (743,269),(772,256),(123,372),(170,397),(680,369),(850,204)]:
        for j in range(3):
            sprite("guest"+str(rng.randrange(4)),x+j*5,y+rng.randrange(-4,5))
    add('</g>')

    def forest(x, y, width, height, count):
        for ty, tx in sorted((rng.randrange(y,y+height),rng.randrange(x,x+width)) for _ in range(count)):
            sprite("pine"+str(rng.randrange(3)),tx,ty,rng.choice([0.8,1,1.3,1.6]))

    add('<g id="forest">')
    for area in [(0,0,920,75,335),(0,65,235,43,72),(220,65,135,71,38),
                 (570,60,345,51,80),(12,275,85,28,12),(200,310,66,60,21),
                 (747,112,79,93,31),(870,166,60,96,29),(534,245,71,34,9),
                 (308,224,57,38,8),(410,87,112,20,11)]:
        forest(*area)
    add('</g><g id="wheel" transform="translate(678 82)">')
    path("M-43 50l32 16 53-27-32-16Z","608c47")
    path("M-28 54L0 0 28 42","344c4a",6)
    path("M-28 54L0 0 28 42","fae6ac",3)
    for radius in [42,38,10]:
        add(f'<ellipse rx="{radius*0.83}" ry="{radius}" fill="none" stroke="#a73d25" stroke-width="2"/>')
    for i in range(12):
        a = i*math.pi/6
        x, y = round(35*math.cos(a)), round(42*math.sin(a))
        path(f"M0 0L{x} {y}","fff0bd",1.7)
        path(f"M{x-5} {y}h10v8h-10Z","80392b")
        path(f"M{x-4} {y}h8v6h-8Z",["ef5532","ffd34e","428bb3"][i%3])
        path(f"M{x-5} {y}h10","fff4bf",2)
    add('<circle r="6" fill="#ffcf44"/></g>')

    add('<g id="station" transform="translate(453 270)">')
    path("M-10 0l87-44 31 15-87 44Z","704533")
    path("M-10 -4l87-44 31 15-87 44Z","f8ce80")
    add('</g><g id="track" stroke-linecap="butt">')
    supports = {project(p.points[0]) for p in track_path(featured(SOURCE)["segments"])}
    train = {c[4]: c for c in cars(rows, 58.25)}
    for a, b in sorted(zip(rows,rows[1:]), key=lambda pair: pair[0][4]):
        x,y,rank,piece,z = a[2:]
        dx, dy = b[2]-x,b[3]-y
        if z and (x, y) in supports:
            h = round(z*14*ISO_Z_PER_HALF_TILE,1)
            path(f"M{x} {y}v{h}m-3 0h6","534332",3)
            path(f"M{x-0.6} {y}v{h}","d39c59",1)
        line = f"M{x} {y}L{b[2]} {b[3]}"
        path(line,"452d29",7)
        path(line,"ff933f",4.8)
        path(line,"943727",2.4)
        if rank in train:
            car = train[rank]
            angle = round(math.degrees(math.atan2(dy,dx)))
            add(f'<g transform="translate({car[2]:.2f} {car[3]:.2f}) rotate({angle})">')
            path("M-8 -7h16V5H-8Z","302938")
            path("M-7 -6h14V3H-7Z","ffcf28")
            path("M-4 -3h3v4h-3Zm6 0h3v4H2Z","72332a")
            add('</g>')
    add('</g><g id="platform">')
    for i in range(5):
        path(f"M{474+i*18} {280-i*9}v-17","5d392c",3)
    path("M451 254l90-45 25 13-90 45Z","7c3628")
    path("M451 254l90-45 9 1-89 45Z","ffdb86")
    path("M461 255l89-45 16 10-90 45Z","cf4727")
    path("M462 254l89-45","ff9651",3)
    path("M477 247v-23l15 4-15 6","773526",2)
    path("M478 224l15 4-15 6Z","ffdf38")
    for i in range(1, 10):
        path(f"M{461+i*9} {255-i*4.5}l15 10","ef7440",1)
    path("M482 263l46-23v10l-46 23Z","513727")
    for i in range(5):
        path(f"M{486+9*i} {267-4.5*i}v-4h4v3Z","ffe497")
    add('</g><g id="kiosks">')
    for x,y,c in [(691,273,"b93122"),(730,251,"226980"),(289,355,"c43924")]:
        add(f'<g transform="translate({x} {y})">')
        path("M-25 0l24 12 35-16-24-12Z","699348")
        path("M-18 -16v16l17 9 20-10v-16Z","9b4d2c")
        path("M-18 -16v16l17 9v-16Z","ffcf81")
        path("M4 2v-9l12-6v9Z","482e28")
        path("M-23 -14L0 -26 23-14 0-2Z","fff1b7")
        for j in range(0, 20, 8):
            path(f"M{j} {-2-j/2}l-23-12 4-2 23 12v4l-4 2Z",c)
        path("M-23 -14l23 12v4l-23-12Z",c)
        add('</g>')
    add('</g><g id="foreground">')
    for area in [(0,373,125,70,45),(345,389,278,70,52),(790,279,161,175,102),
                 (714,302,71,43,12),(76,302,49,22,11)]:
        forest(*area)
    add('</g></svg>')
    return "\n".join(svg)


if __name__ == "__main__":
    data = fixture()
    (DEMO / "park.json").write_text(json.dumps(data, separators=(",", ":"))+"\n")
    (DEMO / "park.svg").write_text(poster(data["samples"])+"\n")
