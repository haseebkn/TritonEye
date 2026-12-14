"""No imagery needed. Synthetic grids and pinned release metadata only."""

import copy
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_development as dev
from agents import hh_hv_native as native

SAFE = "S1A_IW_GRDH_1SDH_20230912T113000_20230912T113025_011111_00ABCD_1234.SAFE"
WINDOW = [50, 70, 512, 512]
Pair = tuple[native.Band, native.Band]
Row = dict[str, Any]


def _file(folder: Path, pol: str) -> tuple[Path, Path]:
    header = f"""<adsHeader><missionId>S1A</missionId><productType>GRD</productType>
    <polarisation>{pol}</polarisation><mode>IW</mode><swath>IW</swath>
    <absoluteOrbitNumber>11111</absoluteOrbitNumber>
    <missionDataTakeId>43981</missionDataTakeId>
    <startTime>2023-09-12T11:30:00.000001</startTime>
    <stopTime>2023-09-12T11:30:25.000001</stopTime>
    <imageNumber>{"001" if pol == "HH" else "002"}</imageNumber></adsHeader>"""
    grid = "".join(
        f"""<point><line>{y}</line><pixel>{x}</pixel>
        <azimuthTime>2023-09-12T11:30:00</azimuthTime>
        <latitude>47</latitude><longitude>-50</longitude></point>"""
        for x in (0, 999)
        for y in (0, 999)
    )
    ann = folder / f"{pol}.xml"
    ann.write_text(f"""<product>{header}
    <thermalNoiseCorrectionPerformed>false</thermalNoiseCorrectionPerformed>
    <imageAnnotation><imageInformation>
    <rangePixelSpacing>10</rangePixelSpacing><azimuthPixelSpacing>10</azimuthPixelSpacing>
    <azimuthTimeInterval>0.0015</azimuthTimeInterval>
    <numberOfSamples>1000</numberOfSamples><numberOfLines>1000</numberOfLines>
    <productFirstLineUtcTime>2023-09-12T11:30:00</productFirstLineUtcTime>
    <productLastLineUtcTime>2023-09-12T11:30:25</productLastLineUtcTime>
    </imageInformation></imageAnnotation>
    <geolocationGrid><geolocationGridPointList count="4">{grid}
    </geolocationGridPointList></geolocationGrid></product>""")
    cal = folder / f"{pol}-cal.xml"
    cal.write_text(f"""<calibration>{header}<calibrationVectorList count="2">
    <calibrationVector><line>0</line><pixel>0 999</pixel>
    <sigmaNought>100 110</sigmaNought></calibrationVector>
    <calibrationVector><line>999</line><pixel>0 999</pixel>
    <sigmaNought>120 130</sigmaNought></calibrationVector>
    </calibrationVectorList></calibration>""")
    return ann, cal


@pytest.fixture
def bands(tmp_path: Path) -> Pair:
    def make(pol: str) -> native.Band:
        return native.prepare_band(SAFE, pol, *_file(tmp_path, pol))

    return make("HH"), make("HV")


@pytest.mark.parametrize(
    "changed",
    [
        "VV",
        "EW",
        "COG_mismatch",
        "orbit",
        "time",
        "noise",
        "lut",
        "duplicate",
        "spacing",
        "dtd",
    ],
)
def test_reject_header_and_lut_drift(tmp_path: Path, changed: str) -> None:
    ann, cal = _file(tmp_path, "HH")
    name = SAFE
    if changed == "COG_mismatch":
        name = SAFE.replace("1SDH", "1SDV")
    elif changed == "dtd":
        ann.write_text("<!DOCTYPE product>" + ann.read_text())
    else:
        file, old, new = {
            "VV": (ann, ">HH<", ">VV<"),
            "EW": (ann, ">IW<", ">EW<"),
            "orbit": (cal, "11111", "11112"),
            "time": (cal, "00.000001", "00.000002"),
            "noise": (ann, "false", "true"),
            "lut": (cal, "100 110", "0 110"),
            "duplicate": (ann, "<mode>IW</mode>", "<mode>IW</mode>" * 2),
            "spacing": (ann, ">10<", ">20<"),
        }[changed]
        file.write_text(file.read_text().replace(old, new))
    with pytest.raises(ValueError):
        native.prepare_band(name, "HH", ann, cal)


@pytest.mark.parametrize(
    "error",
    [
        "order",
        "grid",
        "height",
        "outside",
        "negative",
        "width",
        "fraction",
        "extrapolate",
    ],
)
def test_native_bounds(bands: Pair, error: str) -> None:
    native.check_window(bands, WINDOW)
    hh, hv = bands
    window = WINDOW.copy()
    if error == "order":
        bands = hv, hh
    elif error == "grid":
        bands = hh, replace(hv, grid="different")
    elif error == "height":
        bands = hh, replace(hv, height=1500)
    elif error == "extrapolate":
        hv.calibration.lut_pixels[-1] = 553
    else:
        window = {
            "outside": [500, 10, 512, 512],
            "negative": [-1, 10, 512, 512],
            "width": [1, 10, 511, 512],
            "fraction": [True, 0, 512, 512],
        }[error]
    with pytest.raises(ValueError):
        native.check_window(bands, window)


def _sha(bands: Pair, raw: tuple[native.Array, native.Array]) -> str:
    stack = [
        b.calibration.to_sigma0_db(p, 70, 50) for b, p in zip(bands, raw, strict=True)
    ]
    return hashlib.sha256(
        np.ascontiguousarray(stack, dtype="<f4").tobytes()
    ).hexdigest()


@pytest.mark.parametrize("index", [0, 1])
def test_calibrated_detector_honours_offsets_and_band_identity(
    bands: Pair, index: int
) -> None:
    raw = (
        np.full((512, 512), 10, dtype=np.uint16),
        np.full((512, 512), 10, dtype=np.uint16),
    )
    raw[index][180, 123] = 1000
    sha = _sha(bands, raw)
    result = native.detect(bands, WINDOW, raw, expected_sha256=sha)
    assert result["support"]["evaluated_pixels"] == 452**2
    (peak,) = result["candidates"]
    assert peak["triggered_polarizations"] == [native.BANDS[index]]
    assert peak["peak_pixel_xy"] == [123, 180]
    assert not result["classifier_scored"] and not peak["operational_alert"]
    with pytest.raises(ValueError, match="digest"):
        native.detect(bands, [0, 0, 512, 512], raw, expected_sha256=sha)
    with pytest.raises(ValueError, match="digest"):
        native.detect(bands, WINDOW, (raw[1], raw[0]), expected_sha256=sha)
    with pytest.raises(ValueError, match="unsigned"):
        native.detect(
            bands, WINDOW, (raw[0].astype(float), raw[1]), expected_sha256=sha
        )


def test_no_valid_background_is_not_a_negative(bands: Pair) -> None:
    raw = (np.zeros((512, 512), dtype=np.uint16), np.ones((512, 512), dtype=np.uint16))
    with pytest.raises(ValueError, match="support"):
        native.detect(bands, WINDOW, raw, expected_sha256=_sha(bands, raw))


def _prepared(release: Row, reservation: Row) -> Row:
    records = []
    for scene in reservation["scenes"]:
        areas = [a for a in release["areas"] if a["product_id"] == scene["product_id"]]
        rois = [
            {**a, "regime": a["id"].split("_")[-1], "bands": [{}, {}]} for a in areas
        ]
        records.append(
            {
                "scene": scene,
                "native_bands": areas[0]["native_bands"],
                "scored": False,
                "resampled": False,
                "rois": rois,
            }
        )
    return copy.deepcopy({"scenes": records, "failures": [], "scored": False})


@pytest.mark.parametrize(
    "change",
    [
        "split",
        "resampled",
        "scored",
        "offset",
        "geometry",
        "bands",
        "repeated",
        "missing",
    ],
)
def test_release_scopes_all_windows_before_arrays(change: str) -> None:
    release, reservation, hashes = dev._release()
    prepared = _prepared(release, reservation)
    assert len(dev._plan(release, reservation, prepared, hashes)) == 8
    row = prepared["scenes"][-1]
    roi = row["rois"][0]
    if change == "split":
        row["scene"]["split"] = "test"
    elif change in ("resampled", "scored"):
        row[change] = True
    elif change == "offset":
        roi["window"][0] += 1
    elif change == "geometry":
        roi["geometry"] = {}
    elif change == "bands":
        row["native_bands"].reverse()
    elif change == "repeated":
        row["rois"][1]["id"] = roi["id"]
    else:
        prepared["scenes"].pop()
    with pytest.raises(ValueError):
        dev._plan(release, reservation, prepared, hashes)


def test_replay_and_private_tampering(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(dev, "OUTPUT", tmp_path)
    monkeypatch.setattr(
        dev, "assess", lambda: ({"totals": {"windows": 16}}, {"windows": []})
    )
    assert dev.main([]) == 0
    (receipt,) = tmp_path.glob("*/public_summary.json")
    assert dev.main(["--verify", str(receipt)]) == 0
    receipt.with_name("private.json").write_text("{}")
    assert dev.main(["--verify", str(receipt)]) == 1
    assert dev.main([]) == 1


def test_published_aggregate() -> None:
    result = json.loads(
        (dev.REPO_ROOT / "docs/evidence/hh_hv_development_20261212.json").read_bytes()
    )
    assert result["collection_seal_sha256"] == dev.SEAL
    assert result["verified_calibrated_bands"] == 32
    assert result["totals"]["evaluated_pixels"] == 16 * 452**2
    assert sum(r["candidate_count"] for r in result["by_regime"].values()) == 2845
    assert not result["classifier_scored"] and not result["xview3_run"]
    assert not result["promotion_eligible"] and not result["labels_admitted"]
    for key in (
        "id",
        "window",
        "peak_pixel_xy",
        "product_id",
        "acquisition_group",
        "geometry",
    ):
        assert f'"{key}":' not in json.dumps(result)
