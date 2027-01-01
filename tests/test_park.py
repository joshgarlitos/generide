import json
from xml.etree import ElementTree

from tools.build_park import DEMO, cars, fixture, locate, poster


def test_poster_matches_archived_fixture():
    data = fixture()
    assert data == json.loads((DEMO / "park.json").read_text())
    rows = data["samples"]
    assert rows[0][2:] == rows[-1][2:]
    assert all(a[0] < b[0] and a[1] < b[1] for a, b in zip(rows, rows[1:]))
    assert sorted(r[4] for r in rows[:-1]) == list(range(len(rows)-1))
    assert all(130+8 < r[2] < 790-8 and 8 < r[3] < 412 for r in rows)
    svg = poster(rows)
    assert svg == (DEMO / "park.svg").read_text().strip()
    assert "<animate" not in svg and "<script" not in svg
    ElementTree.fromstring(svg)


def test_two_laps_drop_and_crossing():
    rows = fixture()["samples"]
    time, length = rows[-1][:2]
    for step in range(2001):
        front, rear = cars(rows, step*time/1000)
        assert abs((front[1]-rear[1]) % length - 4.36) < 1e-6
        for car in (front, rear):
            expected = locate(rows, car[1], 1)
            assert all(abs(a-b) < 1e-6 for a,b in zip(expected[2:4], car[2:4]))
    assert cars(rows, 0) == cars(rows, 2*time)
    # The elevated return crosses in front of the early outbound stretch.
    low, high = [locate(rows, t) for t in (25.98585, 129.61151)]
    assert low[2] == high[2] and abs(low[3]-high[3]) < 0.5
    assert low[4] < high[4] and low[6] < high[6]
    crest = max(rows, key=lambda r: r[6])
    front, rear = cars(rows, crest[0]+1.5)
    assert front[6] < rear[6]
