"""Synthetic paired annotations only. Never access the live archive."""

import json
import xml.etree.ElementTree as ET
from itertools import product
from pathlib import Path
from typing import Any

import pytest

from agents import motion_annotation as motion
from agents import navigation_annotation as ann
from agents import navigation_timing
from agents.artifacts import digest
from agents.public_cache import PublicCacheError

_POINTS = list(product((8008, 10010, 12012, 14014), (19230, 20512, 21794, 23076)))
_TIMES = {key: "1" for key in ann._TIMING}
_HEADER = {key: "test" for key in ann._HEADER}
_BASE = {
    "headers": [{**_HEADER, "polarisation": pol} for pol in ("VV", "VH")],
    "timing": _TIMES,
    "points": [[str(r), str(c), "51", "-54", "time"] for r, c in _POINTS],
}
_EXPECTED = {
    "pass": "Ascending",
    "orbits": [
        [f"2020-01-01T00:00:{i:02d}", float(i), 2.0, 3.0, -4.0, 5.0, 6.0]
        for i in range(6, 10)
    ],
    "points": [
        [r, c, 0.006, 43.25, 0.0001] for r, c in product((10010, 12012), (20512, 21794))
    ],
}


def _fields(parent: ET.Element, fields: dict[str, Any]) -> None:
    for tag, value in fields.items():
        ET.SubElement(parent, tag).text = str(value)


def _xml(pol: str) -> bytes:
    root = ET.Element("product")
    _fields(ET.SubElement(root, "adsHeader"), {**_HEADER, "polarisation": pol})
    _fields(
        ET.SubElement(ET.SubElement(root, "imageAnnotation"), "imageInformation"),
        _TIMES,
    )
    general = ET.SubElement(root, "generalAnnotation")
    _fields(ET.SubElement(general, "productInformation"), {"pass": "Ascending"})
    states = ET.SubElement(general, "orbitList", count="16")
    for i in range(16):
        state = ET.SubElement(states, "orbit")
        _fields(state, {"time": f"2020-01-01T00:00:{i:02d}", "frame": "Earth Fixed"})
        _fields(ET.SubElement(state, "position"), {"x": i, "y": 2, "z": 3})
        _fields(ET.SubElement(state, "velocity"), {"x": -4, "y": 5, "z": 6})
    grid = ET.SubElement(
        ET.SubElement(root, "geolocationGrid"), "geolocationGridPointList", count="16"
    )
    for r, c in reversed(_POINTS):
        _fields(
            ET.SubElement(grid, "geolocationGridPoint"),
            {
                "line": r,
                "pixel": c,
                "latitude": 51,
                "longitude": -54,
                "azimuthTime": "time",
                "slantRangeTime": "6.000e-03",
                "incidenceAngle": 43.25,
                "height": "1.000e-04",
            },
        )
    return ET.tostring(root)


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ann, "HTTPSConnection", lambda *_a, **_k: pytest.fail("network")
    )
    monkeypatch.setattr(navigation_timing, "EXTRACT", digest(_BASE))
    monkeypatch.setattr(motion, "ORBIT_SHA256", digest(_EXPECTED))


def test_opt_in_builds_only_normalized_orbit_and_replays_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def download(pol: str) -> bytes:
        calls.append(pol)
        return _xml(pol)

    monkeypatch.setattr(ann, "_download", download)
    assert motion.ensure_orbit(tmp_path, offline=False) == _EXPECTED
    assert motion.ensure_orbit(tmp_path) == _EXPECTED
    assert motion.ensure_orbit(tmp_path, offline=False) == _EXPECTED
    assert calls == ["VV", "VH"]
    path = tmp_path / "MSM123_orbit.json"
    assert list(tmp_path.iterdir()) == [path]
    assert json.loads(path.read_bytes()) == _EXPECTED


def test_no_implicit_download_or_repair(tmp_path: Path) -> None:
    with pytest.raises(PublicCacheError, match="offline"):
        motion.ensure_orbit(tmp_path)
    path = tmp_path / "MSM123_orbit.json"
    path.write_bytes(b"{}")
    with pytest.raises(PublicCacheError, match="digest"):
        motion.ensure_orbit(tmp_path, offline=False)
    assert path.read_bytes() == b"{}"


@pytest.mark.parametrize(
    ("before", "after", "both"),
    [
        (b"Ascending", b"Descending", True),
        (b"Earth Fixed", b"Inertial", True),
        (b'count="16"', b'count="15"', True),
        (b"<x>6</x>", b"<x>7</x>", False),
        (b"<z>6</z>", b"<z>7</z>", True),
        (b"6.000e-03", b"7.000e-03", False),
        (b"43.25", b"43.5", True),
        (b"1.000e-04", b"NaN", False),
        (b"<frame>", b"<frame>Earth Fixed</frame><frame>", False),
        (b">VH<", b">VV<", False),
        (b"<mode>test", b"<mode>other", True),
        (b"<numberOfLines>1", b"<numberOfLines>2", False),
        (b"<longitude>-54", b"<longitude>-53", False),
        (b"<product>", b"<!DOCTYPE product><product>", False),
    ],
)
def test_rejects_unrecognized_or_inconsistent_inputs_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    before: bytes,
    after: bytes,
    both: bool,
) -> None:
    def download(pol: str) -> bytes:
        data = _xml(pol)
        return data.replace(before, after) if both or pol == "VH" else data

    monkeypatch.setattr(ann, "_download", download)
    with pytest.raises(PublicCacheError):
        motion.ensure_orbit(tmp_path, offline=False)
    assert not list(tmp_path.iterdir())
