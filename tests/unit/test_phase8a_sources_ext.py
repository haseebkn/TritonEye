"""Synthetic tests for Phase 8A R2R, PANGAEA and external context adapters.

No network requests and no Google Drive writes.
"""

import hashlib
import math
import struct
import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase8a_context as ctx
from agents import phase8a_pangaea as pg
from agents import phase8a_r2r as r2r
from agents import phase8a_sources as s

T0 = datetime(2023, 8, 20, 12, 0, 0, tzinfo=UTC)
BEST = (
    "#dataset: GeoCSV 2.0\n"
    "iso_time,ship_longitude,ship_latitude,nmea_quality,nsv,hdop,"
    "antenna_height,speed_made_good,course_made_good\n"
)


def best_file(tmp_path: Path, rows: list[str]) -> Path:
    path = tmp_path / "X_bestres.geoCSV"
    path.write_text(BEST + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


def test_r2r_primary_definition(tmp_path: Path) -> None:
    path = best_file(
        tmp_path,
        [
            "2023-08-20T12:00:00.00Z,-55.1,52.1,2,11,0.9,10.0,5.0,90.0",
            "2023-08-20T12:00:01.00Z,-55.1,52.1,1,11,0.9,10.0",  # short row
            "2023-08-20T12:00:02.00Z,-55.1,52.1,6,11,0.9,10.0,5.0,90.0",  # DR
            "2023-08-20T12:00:03.00Z,NAN,52.1,2,11,0.9,10.0,5.0,90.0",
            "2023-08-20T12:00:05.00Z,-55.1,52.1,2,11,0.9,10.0,5.0,90.0",
        ],
    )
    wanted = {T0 + timedelta(seconds=i) for i in range(6)}
    got = r2r.seconds(path, wanted)
    assert [got[T0 + timedelta(seconds=i)]["flag"] for i in (0, 1, 2, 3, 5)] == [
        "1",
        "1",
        "0",
        "0",
        "1",
    ]
    # Gaps stay absent. Nothing is interpolated or upsampled.
    assert T0 + timedelta(seconds=4) not in got


def test_r2r_rejects_unordered_and_bad_columns(tmp_path: Path) -> None:
    path = best_file(
        tmp_path,
        [
            "2023-08-20T12:00:01.00Z,-55.1,52.1,2,11,0.9,10.0,5.0,90.0",
            "2023-08-20T12:00:00.00Z,-55.1,52.1,2,11,0.9,10.0,5.0,90.0",
        ],
    )
    with pytest.raises(ValueError):
        r2r.seconds(path, {T0})
    bad = tmp_path / "bad.geoCSV"
    bad.write_text("iso_time,lon,lat\n", encoding="utf-8")
    with pytest.raises(ValueError):
        r2r.seconds(bad, {T0})


def test_r2r_minute_track_and_ids(tmp_path: Path) -> None:
    path = tmp_path / "m.geoCSV"
    path.write_text(
        "#x\n" + ",".join(r2r._HEADER_1MIN) + "\n"
        "2023-08-20T12:00:00.00Z,-55,52,1,1\n"
        "2023-08-20T12:01:00.00Z,NAN,NAN,1,1\n"
        "2023-08-20T12:02:00.00Z,-55,52.01,1,1\n",
        encoding="utf-8",
    )
    fixes = r2r.minute_track(path)
    assert len(fixes) == 2 and fixes[0].time == T0
    assert all(r2r._ID.fullmatch(c) for c in r2r.CRUISES)
    assert not r2r._ID.fullmatch("../AR21")


def test_r2r_rejects_other_hosts() -> None:
    with pytest.raises(r2r.UnavailableError):
        r2r._get("https://example.com/x")
    with pytest.raises(r2r.UnavailableError):
        r2r._get("http://service.rvdata.us/api/")


def pangaea_zip(tmp_path: Path, rows: list[bytes]) -> tuple[Path, str]:
    path = tmp_path / "V_mastertrack.zip"
    body = pg._HEADER + b"\r\n" + b"".join(r + b"\r\n" for r in rows)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("V_mastertrack.txt", body)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_pangaea_flags_and_checksum(tmp_path: Path) -> None:
    path, sha = pangaea_zip(
        tmp_path,
        [
            b"2023-08-20T12:00:00\t52.1\t-55.1\t1",
            b"2023-08-20T12:00:01\t52.1\t-55.1\t2",
            b"2023-08-20T12:00:02\t\t\tGAP",
            b"2023-08-20T12:01:00\t52.2\t-55.0\t1",
        ],
    )
    assert len(pg.minute_track(path, sha)) == 2
    got = pg.seconds(path, sha, {T0 + timedelta(seconds=i) for i in range(3)})
    assert [got[T0 + timedelta(seconds=i)]["flag"] for i in range(3)] == [
        "1",
        "0",
        "0",
    ]
    with pytest.raises(ValueError, match="checksum"):
        pg.minute_track(path, "0" * 64)


def test_pangaea_rejects_repeated_seconds(tmp_path: Path) -> None:
    path, sha = pangaea_zip(
        tmp_path,
        [
            b"2023-08-20T12:00:00\t52.1\t-55.1\t1",
            b"2023-08-20T12:00:00\t52.1\t-55.1\t1",
        ],
    )
    with pytest.raises(ValueError):
        pg.minute_track(path, sha)


def masie_bytes(ice_at: tuple[float, float] | None = None) -> bytes:
    """A synthetic uncompressed MASIE-layout TIFF with one ice cell."""
    side = ctx._SIDE
    entries = []
    extra = bytearray()
    base = 8 + 2 + 12 * 13 + 4

    def add(tag: int, typ: int, values: Sequence[float], fmt: str) -> None:
        nonlocal extra
        packed = struct.pack("<" + fmt * len(values), *values)
        if len(packed) <= 4:
            entries.append(
                struct.pack("<HHI", tag, typ, len(values)) + packed.ljust(4, b"\0")
            )
        else:
            entries.append(
                struct.pack("<HHII", tag, typ, len(values), base + len(extra))
            )
            extra += packed

    pixels = base + 7 * 8 + 4 * side + 3 * 8 + 6 * 8 + 7 * 8 + 64
    add(256, 3, [side], "H")
    add(257, 3, [side], "H")
    add(258, 3, [8], "H")
    add(259, 3, [1], "H")
    add(262, 3, [3], "H")
    add(273, 4, [pixels + r * side for r in range(side)], "I")
    add(277, 3, [1], "H")
    add(278, 3, [1], "H")
    add(279, 4, [side] * 1, "I")
    add(33550, 12, [4000.0, 4000.0, 0.0], "d")
    add(33922, 12, [0.0, 0.0, 0.0, -12288000.0, 12288000.0, 0.0], "d")
    add(34736, 12, [60.0, -80.0, 1.0, 0.0, 0.0, 298.257223563, 6378137.0], "d")
    add(284, 3, [1], "H")
    head = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", len(entries))
    head += b"".join(entries) + b"\0\0\0\0"
    data = bytearray(head + extra)
    data += b"\0" * (pixels - len(data))
    data += bytes(side * side)
    if ice_at:
        x, y = ctx.masie_xy(*ice_at)
        row = int((ctx._ORIGIN - y) // ctx._CELL)
        col = int((x + ctx._ORIGIN) // ctx._CELL)
        data[pixels + row * side + col] = 3
    return bytes(data)


def test_masie_ice_lookup() -> None:
    grid = ctx.Masie(masie_bytes(ice_at=(-57.0, 55.0)))
    assert grid.ice(-57.0, 55.0, 6000)["ice_cells"] == 1
    assert grid.ice(-50.0, 47.0, 6000)["ice_cells"] == 0
    assert grid.ice(-57.0, 55.0, 6000)["cells"] > 1


def test_masie_rejects_other_projection() -> None:
    data = bytearray(masie_bytes())
    i = bytes(data).find(struct.pack("<d", 60.0))
    data[i : i + 8] = struct.pack("<d", 70.0)
    with pytest.raises(ValueError):
        ctx.Masie(bytes(data))


def test_masie_projection_known_points() -> None:
    # True scale latitude 60N on the -80 meridian lies directly below the pole.
    x, y = ctx.masie_xy(-80.0, 90.0)
    assert abs(x) < 1e-6 and abs(y) < 1e-6
    x, y = ctx.masie_xy(10.0, 60.0)
    assert x > 0 and abs(y) < 1e-6


def test_wave_context() -> None:
    nodes = [(-55.0, 52.0, 2.6), (-54.5, 52.0, 1.0)]
    assert ctx.wave_at(nodes, -55.1, 52.05) == 2.6
    assert ctx.wave_at(nodes, -40.0, 52.0) is None
    assert ctx.wave_at(None, -55.0, 52.0) is None
    d = ctx.describe(dict(cells=9, ice_cells=0), 2.6)
    assert d["rough_water"] is True and d["ice"] is False
    assert ctx.describe(dict(cells=9, ice_cells=2), None)["rough_water"] is None
    assert not math.isnan(ctx.ROUGH_HS_M)


def test_wave_unavailable_before_archive(tmp_path: Path) -> None:
    c = ctx.Context(tmp_path, True)
    assert c.waves(datetime(2016, 8, 1, tzinfo=UTC), (-56, 50, -54, 52)) == (None, None)
    with pytest.raises(r2r.UnavailableError):
        c.masie(datetime(2016, 8, 1, tzinfo=UTC))


def test_strata_order() -> None:
    from agents import phase8a as a

    assert a.STRATA["coast"] == (
        "coast",
        "ice",
        "rough_water",
        "incidence",
        "open_water",
    )
    assert a.STRATA["ice_or_rough"][0] == "ice"


def test_resilient_waits_for_mount(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = []
    monkeypatch.setattr(s, "ROOT", tmp_path)
    monkeypatch.setattr(s, "wait_for_drive", lambda: calls.append("wait"))

    def flaky() -> int:
        calls.append("run")
        if len(calls) == 1:
            raise FileNotFoundError("G: vanished")
        return 7

    assert s.resilient(flaky) == 7
    assert calls == ["run", "wait", "run"]

    def broken() -> None:
        raise ValueError("real error")

    with pytest.raises(ValueError, match="real error"):
        s.resilient(broken)


def _scalar_bound(boxes: Any, lon: float, lat: float) -> int:
    from agents import navigation_water as nw

    return math.floor(min(nw._bound(lon, lat, *map(float, b)) for b in boxes))


def _synthetic_boxes(rng: np.random.Generator, count: int) -> list[tuple[Any, ...]]:
    boxes = []
    for _ in range(count):
        w, e = sorted(rng.uniform(-180, 180, 2))
        s, n = sorted(rng.uniform(-90, 90, 2))
        if rng.random() < 0.7:  # mostly small, coastline-like envelopes
            e = min(180.0, w + rng.uniform(0, 0.5))
            n = min(90.0, s + rng.uniform(0, 0.5))
        boxes.append((w, s, e, n))
    return boxes


def test_vectorized_shoreline_bound_matches_scalar_formula() -> None:
    import numpy as np

    from agents.phase8a import nearest_envelope_bound

    rng = np.random.default_rng(8)
    boxes = _synthetic_boxes(rng, 400) + [
        (-53.0, 47.0, -52.5, 47.5),  # Avalon-like box
        (179.5, -1.0, 180.0, 1.0),  # touches the antimeridian
        (-180.0, -1.0, -179.5, 1.0),
        (-10.0, 89.5, 10.0, 90.0),  # touches the pole
        (0.0, 0.0, 0.0, 0.0),  # degenerate point envelope
    ]
    arr = np.array(boxes)
    arr.flags.writeable = False
    edges = []
    for w, so, e, n in boxes[-5:]:
        mid = ((w + e) / 2, (so + n) / 2)
        edges += [(w, mid[1]), (e, mid[1]), (mid[0], so), (mid[0], n), (w, so)]
        edges += [(w - 1e-9, mid[1]), (e + 1e-9, mid[1]), (mid[0], n + 1e-9)]
    special = [(180.0, 0.0), (-180.0, 0.0), (0.0, 90.0), (0.0, -90.0)]
    tie = [(0.0, 10.0)]  # equidistant from the two boxes added below
    random_points = list(
        zip(rng.uniform(-180, 180, 150), rng.uniform(-90, 90, 150), strict=True)
    )
    regional = list(
        zip(rng.uniform(-61.5, -45, 50), rng.uniform(45, 61.5, 50), strict=True)
    )
    tie_boxes = np.vstack([arr, [(1.0, 9.0, 2.0, 11.0), (-2.0, 9.0, -1.0, 11.0)]])
    for lon, lat in edges + special + random_points + regional:
        lon, lat = float(lon), float(lat)
        assert nearest_envelope_bound(arr, lon, lat) == _scalar_bound(
            boxes, lon, lat
        ), (lon, lat)
    for lon, lat in tie:
        assert nearest_envelope_bound(tie_boxes, lon, lat) == _scalar_bound(
            tie_boxes, lon, lat
        )
    inside = nearest_envelope_bound(arr, -52.75, 47.25)
    assert inside == 0


@pytest.mark.skipif(
    not __import__("agents.navigation_water", fromlist=["_LAND"])._LAND.exists(),
    reason="pinned land polygons not present",
)
def test_fast_shoreline_matches_original() -> None:
    from concurrent.futures import ProcessPoolExecutor

    import numpy as np

    from agents import navigation_water as nw
    from agents import phase8a as a

    boxes = a._envelopes()
    assert not boxes.flags.writeable
    rng = np.random.default_rng(80)
    coastal = [(-52.7, 47.6), (-60.9, 56.5), (-57.3, 54.1), (-53.1, 46.7)]
    offshore = [(-55.0, 52.0), (-50.0, 46.0), (-47.0, 58.0)]
    regional = [b for b in boxes if -61.5 <= b[0] and b[2] <= -45 and 45 <= b[1]]
    pick = [regional[i] for i in rng.choice(len(regional), 4, replace=False)]
    boundary = [(float(w), float((s + n) / 2)) for w, s, e, n in pick[:2]] + [
        (float(e) + 1e-7, float(n)) for w, s, e, n in pick[2:]
    ]
    randomized = [
        (float(x), float(y))
        for x, y in zip(
            rng.uniform(-61.5, -45, 4), rng.uniform(45, 61.5, 4), strict=True
        )
    ] + [(float(rng.uniform(-180, 180)), float(rng.uniform(-80, 80)))]
    points = coastal + offshore + boundary + randomized
    with ProcessPoolExecutor(min(len(points), 8)) as pool:
        original = list(pool.map(nw._shore_bound, *zip(*points, strict=True)))
    fast = [a.fast_shore_bound(x, y) for x, y in points]
    assert fast == original
    assert min(original[:4]) < 2_000 and min(original[4:7]) > 10_000
    with a.fast_shoreline():
        assert nw._shore_bound is a.fast_shore_bound
    assert nw._shore_bound is not a.fast_shore_bound
