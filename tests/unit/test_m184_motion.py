"""Synthetic descending orbit and independent navigation. No image files."""

import hashlib
import math
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agents import m184_motion as m
from agents import navigation_intake as intake
from agents.azimuth_motion import predict_cell
from agents.navigation_measurements import Measurement
from agents.navigation_timing import _time

T = datetime(2022, 8, 18, 9, 32, 30, tzinfo=UTC)


def _stamp(dt: float) -> str:
    return (T + timedelta(seconds=dt)).isoformat()


def _xml(band: str) -> bytes:
    root = ET.Element("product")
    header = ET.SubElement(root, "adsHeader")
    info = ET.SubElement(ET.SubElement(root, "imageAnnotation"), "imageInformation")
    general = ET.SubElement(root, "generalAnnotation")
    ET.SubElement(ET.SubElement(general, "productInformation"), "pass").text = (
        "Descending"
    )
    states = ET.SubElement(general, "orbitList", count="4")
    grid = ET.SubElement(
        ET.SubElement(root, "geolocationGrid"), "geolocationGridPointList", count="16"
    )
    fields = {
        "missionId": "S1A",
        "productType": "GRD",
        "mode": "IW",
        "polarisation": band,
        "absoluteOrbitNumber": "44605",
        "missionDataTakeId": "10",
        "startTime": _stamp(-2.25),
        "stopTime": _stamp(2.25),
    }
    for key, value in fields.items():
        ET.SubElement(header, key).text = value
    for key, value in {
        "productFirstLineUtcTime": _stamp(-2.25),
        "productLastLineUtcTime": _stamp(2.25),
        "azimuthTimeInterval": "0.0015",
        "numberOfLines": "3001",
        "numberOfSamples": "1501",
        "rangePixelSpacing": "10",
        "azimuthPixelSpacing": "10",
    }.items():
        ET.SubElement(info, key).text = value
    for dt in (-15, -5, 5, 15):
        orbit = ET.SubElement(states, "orbit")
        ET.SubElement(orbit, "time").text = _stamp(dt)
        ET.SubElement(orbit, "frame").text = "Earth Fixed"
        p, v = ET.SubElement(orbit, "position"), ET.SubElement(orbit, "velocity")
        for axis, pos, vel in zip(
            "xyz", (6378137 + 720000, -540000, -7500 * dt), (0, 0, -7500), strict=True
        ):
            ET.SubElement(p, axis).text = str(pos)
            ET.SubElement(v, axis).text = str(vel)
    for y in range(0, 3001, 1000):
        for x in range(0, 1501, 500):
            point = ET.SubElement(grid, "geolocationGridPoint")
            for key, field in {
                "pixel": x,
                "line": y,
                "longitude": (x - 750) / 10000,
                "latitude": (1500 - y) / 10000,
                "azimuthTime": _stamp((y - 1500) * 0.0015),
                "height": 0,
                "incidenceAngle": math.degrees(math.acos(0.8)),
                "slantRangeTime": 2 * 900000 / 299792458,
            }.items():
                ET.SubElement(point, key).text = str(field)
    return ET.tostring(root)


def _rows() -> list[m.Row]:
    return [
        {"time": _stamp(i), "lon": math.degrees(5 * i / 6378137), "lat": 0, "flag": "1"}
        for i in range(-11, 12)
    ]


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> m.Row:
    hit = {
        "product_name": (
            "S1A_IW_GRDH_1SDH_20220818T093227_20220818T093232_044605_00000A_ABCD.SAFE"
        ),
        "start_utc": _stamp(-2.25),
        "end_utc": _stamp(2.25),
        "midpoint_utc": _stamp(0),
        "lon": 0.0,
        "lat": 0.0,
    }
    selected = {"candidate": hit, "refined": hit}
    folder = tmp_path / "M184"
    (folder / "annotation").mkdir(parents=True)
    inventory = {}
    hashes = {}
    docs = []
    for band in ("HH", "HV"):
        key = f"annotation/iw-{band.lower()}.xml"
        data = _xml(band)
        (folder / key).write_bytes(data)
        inventory[key] = Measurement(
            key, len(data), hashlib.md5(data, usedforsecurity=False).hexdigest()
        )
        hashes[key] = hashlib.sha256(data).hexdigest()
        docs.append(m._document(data, band, hit)[1])
    doc, *_ = intake._locate(docs[0], docs[1], hit)
    monkeypatch.setattr(intake, "OUTPUT", tmp_path)
    monkeypatch.setattr(intake, "_selection", lambda *args: selected)
    monkeypatch.setattr(intake, "_manifest", lambda site: ("prefix", inventory))
    monkeypatch.setattr(m, "_fixes", lambda hit: _rows())
    return {
        **selected,
        "source_sha256": hashes,
        "prefix": "prefix",
        "annotation": doc,
        "window": [494, 1244, 512, 512],
    }


def test_metadata_preflight_reproduces_after_intake(probe: m.Row) -> None:
    timing, prediction = m.preflight()
    assert m.estimate(probe) == (timing, prediction)
    assert timing["pixel"] == 750 and timing["line"] == 1500
    assert _time(timing["estimated_utc"]) == T
    for model in prediction["models"]:
        assert model["shift_rows"] == pytest.approx(-32, abs=1e-4)


@pytest.mark.parametrize(
    "key", ["window", "prefix", "source_sha256", "annotation", "candidate"]
)
def test_changed_intake_rejected(probe: m.Row, key: str) -> None:
    with pytest.raises(ValueError, match="intake mismatch"):
        m.estimate({**probe, key: {"annotation/iw-hh.xml": "changed"}})


def test_unrecognized_annotation(probe: m.Row, tmp_path: Path) -> None:
    (tmp_path / "M184/annotation/iw-hv.xml").write_bytes(_xml("HH"))
    with pytest.raises(ValueError, match="archive"):
        m.preflight()


@pytest.mark.parametrize(
    "before,after",
    [
        (b"Earth Fixed", b"Inertial"),
        (b"Descending", b"Ascending"),
        (b"09:32:15", b"09:32:16"),
        (b"-7500</z>", b"7500</z>"),
        (b"<height>0", b"<height>nan"),
    ],
)
def test_bad_orbit(probe: m.Row, before: bytes, after: bytes) -> None:
    root = ET.fromstring(_xml("HH").replace(before, after))
    cell = tuple((r, c) for r in (1000, 2000) for c in (500, 1000))
    with pytest.raises(ValueError):
        orbit = m._orbit(root, T, cell)
        timing = m._solve(probe["refined"], probe["annotation"], _rows())
        predict_cell(
            orbit,
            timing,
            probe["annotation"],
            _rows(),
            cell=cell,
            direction="Descending",
        )


def test_refined_midpoint_changed(probe: m.Row) -> None:
    with pytest.raises(ValueError, match="midpoint"):
        m._solve({**probe["refined"], "lon": 0.01}, probe["annotation"], _rows())
