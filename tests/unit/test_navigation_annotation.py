"""Only synthetic public annotation responses. Never use a live connection."""

import io
import json
import xml.etree.ElementTree as ET
from itertools import product
from pathlib import Path

import pytest

from agents import navigation_annotation as ann
from agents.artifacts import digest
from agents.public_cache import PublicCacheError

_HEADER = {
    "missionId": "S1A",
    "productType": "GRD",
    "mode": "IW",
    "absoluteOrbitNumber": "123",
    "missionDataTakeId": "456",
    "startTime": "2020-01-01T00:00:00",
    "stopTime": "2020-01-01T00:00:30",
}
_TIMES = {
    "azimuthPixelSpacing": "1.000000e+01",
    "rangePixelSpacing": "1.000000e+01",
    "azimuthTimeInterval": "1.500000e-03",
    "numberOfLines": "20001",
    "numberOfSamples": "25000",
    "productFirstLineUtcTime": _HEADER["startTime"],
    "productLastLineUtcTime": _HEADER["stopTime"],
}
_POINTS = [
    [str(y), str(x), "5.0000e+01", "-5.5000e+01", "2020-01-01T00:00:15"]
    for y, x in product((8008, 10010, 12012, 14014), (19230, 20512, 21794, 23076))
]
_EXPECTED = {
    "headers": [{**_HEADER, "polarisation": pol} for pol in ("VV", "VH")],
    "timing": _TIMES,
    "points": _POINTS,
}


def _xml(pol: str) -> bytes:
    root = ET.Element("product")
    header = ET.SubElement(root, "adsHeader")
    for k, v in {**_HEADER, "polarisation": pol}.items():
        ET.SubElement(header, k).text = v
    timing = ET.SubElement(ET.SubElement(root, "imageAnnotation"), "imageInformation")
    for k, v in _TIMES.items():
        ET.SubElement(timing, k).text = v
    grid = ET.SubElement(
        ET.SubElement(root, "geolocationGrid"), "geolocationGridPointList", count="17"
    )
    # Reverse input order and include an unused point outside the selected grid.
    for values in [["0", "0", *_POINTS[0][2:]], *reversed(_POINTS)]:
        point = ET.SubElement(grid, "geolocationGridPoint")
        keys = ("line", "pixel", "latitude", "longitude", "azimuthTime")
        for k, v in zip(keys, values, strict=True):
            ET.SubElement(point, k).text = v
    return ET.tostring(root)


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ann, "EXTRACT", digest(_EXPECTED))
    monkeypatch.setattr(
        ann, "HTTPSConnection", lambda *_a, **_k: pytest.fail("network")
    )


class _Response(io.BytesIO):
    status = 200

    def getheader(self, name: str) -> str:
        assert name == "Content-Length"
        return str(len(self.getvalue()))


class _Connection:
    def __init__(self, host: str, timeout: int):
        assert host == "sentinel-s1-l1c.s3.eu-central-1.amazonaws.com"
        assert 0 < timeout <= 60

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        assert method == "GET" and set(headers) == {"User-Agent"}
        self.path = path

    def getresponse(self) -> _Response:
        raise AssertionError("No response configured")

    def close(self) -> None:
        pass


def test_opt_in_exact_xml_pair_then_offline_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requested: list[str] = []
    base = (
        "/GRD/2023/12/24/IW/DV/S1A_IW_GRDH_1SDV_20231224T212449_"
        "20231224T212517_051802_0641E5_A685/annotation/"
    )

    class Connection(_Connection):
        def getresponse(self) -> _Response:
            requested.append(self.path)
            return _Response(_xml("VV" if self.path.endswith("vv.xml") else "VH"))

    monkeypatch.setattr(ann, "HTTPSConnection", Connection)
    path = ann.ensure_annotation(tmp_path, offline=False)
    assert path.name == "MSM123_annotation.json"
    assert json.loads(path.read_bytes()) == _EXPECTED
    assert ann.ensure_annotation(tmp_path) == path
    assert ann.ensure_annotation(tmp_path, offline=False) == path
    assert requested == [base + "iw-vv.xml", base + "iw-vh.xml"]
    assert list(tmp_path.iterdir()) == [path]


def test_missing_or_changed_evidence_never_repaired(tmp_path: Path) -> None:
    with pytest.raises(PublicCacheError, match="offline"):
        ann.ensure_annotation(tmp_path)
    altered = tmp_path / "MSM123_annotation.json"
    altered.write_bytes(b"{}")
    with pytest.raises(PublicCacheError, match="digest"):
        ann.ensure_annotation(tmp_path, offline=False)
    assert altered.read_bytes() == b"{}"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (b">VH<", b">VV<"),
        (b">456<", b">457<"),
        (b">25000<", b">25001<"),
        (b">5.0000e+01<", b">4.9999e+01<"),
        (b'count="17"', b'count="16"'),
        (b">23076<", b">21794<"),
        (b">8008<", b">8009<"),
        (b"<adsHeader>", b"<adsHeader><mode>IW</mode>"),
        (b"<product>", b"<!DOCTYPE product><product>"),
        (b"</product>", b""),
    ],
)
def test_rejects_mismatched_or_incomplete_pair_without_publishing(
    before: bytes, after: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = _xml("VH").replace(before, after)
    monkeypatch.setattr(ann, "_download", lambda pol: _xml(pol) if pol == "VV" else bad)
    with pytest.raises(PublicCacheError):
        ann.ensure_annotation(tmp_path, offline=False)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("failure", ["redirect", "short", "oversized", "timeout"])
def test_bad_transport_stops_before_publication(
    failure: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Response(_Response):
        def getheader(self, name: str) -> str:
            return "12" if failure == "short" else super().getheader(name)

    class Connection(_Connection):
        def getresponse(self) -> Response:
            if failure == "timeout":
                raise TimeoutError
            result = Response(_xml("VV"))
            result.status = 302 if failure == "redirect" else 200
            return result

    if failure == "oversized":
        monkeypatch.setattr(ann, "_MAX_XML", 32)
    monkeypatch.setattr(ann, "HTTPSConnection", Connection)
    with pytest.raises(PublicCacheError):
        ann.ensure_annotation(tmp_path, offline=False)
    assert not list(tmp_path.iterdir())
