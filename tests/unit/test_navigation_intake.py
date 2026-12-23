"""Synthetic public-object intake. No network or external imagery."""

import hashlib
import io
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import navigation_intake as intake
from agents.navigation_measurements import Measurement

Row = dict[str, Any]


def _item(name: str, data: bytes) -> Measurement:
    return Measurement(
        name, len(data), hashlib.md5(data, usedforsecurity=False).hexdigest()
    )


def test_import_by_digest_immutable_and_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = tmp_path / "first (1).xml", tmp_path / "second.xml"
    a.write_bytes(b"123")
    b.write_bytes(b"789")
    objects = {
        k: _item(k, v)
        for k, v in (("annotation/a.xml", b"123"), ("annotation/b.xml", b"789"))
    }
    assert intake._identify([b, a], objects) == {
        "annotation/a.xml": a,
        "annotation/b.xml": b,
    }
    with pytest.raises(ValueError, match="duplicate"):
        intake._identify([a, a], objects)
    monkeypatch.setattr(intake, "OUTPUT", tmp_path)
    monkeypatch.setattr(intake, "_manifest", lambda site: ("prefix/", objects))
    args = ["--site", "M184", "--import-files", str(a)]
    assert intake.main(args) == 2
    assert intake.main(args) == 2
    assert intake.main(["--site", "M184", "--audit"]) == 2
    report = intake.audit("M184")
    assert report["source_bytes"] == 3 and report["missing"] == ["annotation/b.xml"]
    cached = tmp_path / "M184/annotation/a.xml"
    cached.write_bytes(b"ABC")
    assert intake.main(["--site", "M184", "--audit"]) == 1
    assert intake.main(args) == 1
    assert cached.read_bytes() == b"ABC"


@pytest.mark.parametrize(
    "status,data,expected",
    [
        (200, b"123", True),
        (200, b"124", False),
        (302, b"123", False),
        (200, b"12", False),
    ],
)
def test_network_staging_is_exclusive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    data: bytes,
    expected: bool,
) -> None:
    item = _item("measurement/file.tiff", b"123")

    class Response(io.BytesIO):
        def getheader(self, key: str) -> str:
            return {"ETag": f'"{item.etag}"', "Content-Length": "3"}[key]

    class Connection:
        def request(self, method: str, path: str, headers: dict[str, str]) -> None:
            assert method == "GET" and path == "/test/measurement/file.tiff"
            assert headers == {"If-Match": f'"{item.etag}"'}

        def getresponse(self) -> Response:
            response = Response(data)
            setattr(response, "status", status)
            return response

        def close(self) -> None:
            pass

    monkeypatch.setattr(intake, "HTTPSConnection", lambda *args, **kwargs: Connection())
    if expected:
        intake._stage(tmp_path, "test/", item, None)
        assert (tmp_path / item.filename).read_bytes() == data
    else:
        with pytest.raises(ValueError):
            intake._stage(tmp_path, "test/", item, None)
        assert not list((tmp_path / "measurement").iterdir())


def _fake(folder: Path, pol: str) -> Row:
    start = datetime(2022, 8, 18, 9, 32, 15)

    def stamp(y: int) -> str:
        return (start + timedelta(seconds=y * 0.0015)).isoformat()

    header = f"""<adsHeader><absoluteOrbitNumber>44605</absoluteOrbitNumber>
    <missionDataTakeId>{int("0552FF", 16)}</missionDataTakeId>
    <missionId>S1A</missionId><mode>IW</mode><polarisation>{pol}</polarisation>
    <imageNumber>{1 if pol in ("VV", "HH") else 2}</imageNumber>
    <productType>GRD</productType><swath>IW</swath>
    <startTime>{stamp(0)}</startTime><stopTime>{stamp(4095)}</stopTime></adsHeader>"""
    grid = "".join(
        f"""<geolocationGridPoint><line>{y}</line><pixel>{x}</pixel>
        <latitude>{53 + y * 0.00009}</latitude>
        <longitude>{-51 + x * 0.00015}</longitude>
        <azimuthTime>{stamp(y)}</azimuthTime></geolocationGridPoint>"""
        for y in range(0, 4096, 1365)
        for x in range(0, 4096, 1365)
    )
    raw = f"""<product>{header}
    <thermalNoiseCorrectionPerformed>false</thermalNoiseCorrectionPerformed>
    <imageAnnotation><imageInformation><numberOfSamples>4096</numberOfSamples>
    <numberOfLines>4096</numberOfLines><azimuthPixelSpacing>10</azimuthPixelSpacing>
    <rangePixelSpacing>10</rangePixelSpacing><azimuthTimeInterval>0.0015</azimuthTimeInterval>
    <productFirstLineUtcTime>{stamp(0)}</productFirstLineUtcTime>
    <productLastLineUtcTime>{stamp(4095)}</productLastLineUtcTime>
    </imageInformation></imageAnnotation>
    <geolocationGrid><geolocationGridPointList count="16">
    {grid}</geolocationGridPointList></geolocationGrid></product>"""
    lut = f"""<calibration>{header}<calibrationVectorList count="2">
    <calibrationVector><line>0</line><pixel>0 4095</pixel>
    <sigmaNought>100 130</sigmaNought></calibrationVector>
    <calibrationVector><line>4095</line><pixel>0 4095</pixel>
    <sigmaNought>120 150</sigmaNought></calibrationVector>
    </calibrationVectorList></calibration>"""
    ann = folder / "annotation"
    (ann / "calibration").mkdir(parents=True, exist_ok=True)
    (ann / f"iw-{pol.lower()}.xml").write_text(raw)
    (ann / f"calibration/calibration-iw-{pol.lower()}.xml").write_text(lut)
    return {
        "lon": -51 + 2049 * 0.00015,
        "lat": 53 + 2081 * 0.00009,
        "product_name": f"S1A_IW_GRDH_1SD{pol[0]}_20220818T093215_"
        "20220818T093221_044605_0552FF_ED63.SAFE",
        "start_utc": stamp(0) + "Z",
        "end_utc": stamp(4095) + "Z",
    }


@pytest.mark.parametrize(
    "change", ["orbit", "noise", "header", "spacing", "lut", "grid", "line"]
)
def test_bad_xml_is_refused(tmp_path: Path, change: str) -> None:
    hit = _fake(tmp_path, "HH")
    path = tmp_path / "annotation/iw-hh.xml"
    if change == "lut":
        path = tmp_path / "annotation/calibration/calibration-iw-hh.xml"
    before, after = {
        "orbit": ("44605", "44604"),
        "noise": ("false", "true"),
        "header": (">HH<", ">HV<"),
        "spacing": (">10<", ">20<"),
        "lut": ("100 130", "100 0"),
        "grid": ('count="16"', 'count="17"'),
        "line": ("0.0015", "0.0017"),
    }[change]
    path.write_text(path.read_text().replace(before, after))
    with pytest.raises(ValueError):
        intake._metadata(tmp_path, hit, "HH")


@pytest.mark.parametrize("bands", [["HH", "HV"], ["VV", "VH"]])
def test_order_and_geolocation(tmp_path: Path, bands: list[str]) -> None:
    hit = _fake(tmp_path, bands[0])
    _fake(tmp_path, bands[1])
    a, cal = intake._metadata(tmp_path, hit, bands[0])
    b, _ = intake._metadata(tmp_path, hit, bands[1])
    doc, x, y = intake._locate(a, b, hit)
    assert (x, y) == pytest.approx((2049, 2081))
    assert len(doc["points"]) == 16
    b["points"].pop((0, 0))
    with pytest.raises(ValueError, match="registered"):
        intake._locate(a, b, hit)
    with pytest.raises(ValueError, match="digital"):
        intake._calibrate(np.zeros((512, 512), dtype=np.uint16), cal, 10, 20)
    dn = np.full((512, 512), 32, dtype=np.uint16)
    values, stats = intake._calibrate(dn, cal, 1793, 1825)
    assert stats["checked_pixels"] > 250
    assert values[0, 0] == pytest.approx(
        20 * np.log10(32 / (100 + 30 * 1793 / 4095 + 20 * 1825 / 4095)), abs=1e-5
    )


def test_boundaries_before_decoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = "M184"
    folder = tmp_path / site
    hit = _fake(folder, "HH")
    _fake(folder, "HV")
    objects = {
        p.relative_to(folder).as_posix(): _item(p.name, p.read_bytes())
        for p in folder.rglob("*.xml")
    }
    monkeypatch.setattr(intake, "OUTPUT", tmp_path)
    monkeypatch.setattr(intake, "_manifest", lambda s: ("existing/", objects))
    monkeypatch.setattr(
        intake, "_selection", lambda s, p: {"candidate": hit, "bands": ["HH", "HV"]}
    )

    class FakeRaster:
        width = height = 4096
        tile_width = tile_height = 1024

        def __init__(self, path: Path) -> None:
            pass

        def __enter__(self) -> "FakeRaster":
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def read_window(
            self, *window: int, allowed_tiles: set[tuple[int, int]]
        ) -> np.ndarray[Any, Any]:
            assert window == (1793, 1825, 512, 512)
            assert allowed_tiles == {(1, 1), (1, 2), (2, 1), (2, 2)}
            return np.full((512, 512), 42, dtype=np.uint16)

    monkeypatch.setattr(intake, "Raster", FakeRaster)
    with pytest.raises(ValueError, match="scope"):
        intake._guard({"candidate": hit, "radius_m": 6000}, 20000, 3600)
    monkeypatch.setattr(intake, "_guard", lambda *args: {"dependent_groups": []})
    assert intake.main(["--site", site]) == 0
    (report,) = list(folder.rglob("public_summary.json"))
    pub = json.loads(report.read_bytes())
    assert pub["shape"] == [2, 512, 512] and pub["labels_admitted"] == 0
    assert "lon" not in pub and "window" not in pub
    args = ["--site", site, "--verify", str(report)]
    assert intake.main(args) == 0
    report.with_name("sigma0.npy").write_bytes(b"drift")
    assert intake.main(args) == 1


def test_storage_guard_distinguishes_review_from_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def box(lon: float, lat: float, r: float) -> Row:
        return {
            "type": "Polygon",
            "coordinates": [
                [
                    [lon - r, lat - r],
                    [lon + r, lat - r],
                    [lon + r, lat + r],
                    [lon - r, lat + r],
                    [lon - r, lat - r],
                ]
            ],
        }

    scene = box(-51, 53, 1)
    nearby = box(-51, 53.15, 0.03)
    test = [box(-54, 51, 0.2)]
    proposal = {
        "acquisition_group": "other",
        "lat": 53.2,
        "lon": -51,
        "polarization": "HH/HV",
        "movement_buffer_m": 1200,
    }
    chosen = {
        "radius_m": 6000,
        "ids": ["record"],
        "candidate": {
            "lon": -51,
            "lat": 53,
            "acquisition_group": "chosen",
            "catalogue_record": {"GeoFootprint": scene},
        },
    }
    monkeypatch.setattr(intake, "_historical", lambda area: ({}, [proposal]))
    priors = [{"geometry": box(-53, 54, 0.2)}]
    known: set[str] = set()
    monkeypatch.setattr(
        intake,
        "_inventory",
        lambda ids: (priors, test, known, {"prior_metadata_uuid_match": False}),
    )
    monkeypatch.setattr(intake, "check_water", lambda *args: {"water_eligible": True})
    assert intake._guard(chosen, 12000, 3800)["dependent_groups"] == ["other"]
    known.add("chosen")
    with pytest.raises(ValueError, match="exposed"):
        intake._guard(chosen, 12000, 3800)
    known.clear()
    priors.append({"geometry": nearby})
    with pytest.raises(ValueError, match="conflicts"):
        intake._guard(chosen, 12000, 3800)
    priors.pop()
    test.append(nearby)
    with pytest.raises(ValueError, match="overlap"):
        intake._guard(chosen, 12000, 3800)
