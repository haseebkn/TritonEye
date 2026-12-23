"""External ship-centred VV/VH diagnostic. No benchmark or training admission."""

import argparse
import csv
import hashlib
import io
import json
import math
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import numpy as np

from agents import navigation_vv_external as source
from agents import phase6_scoring
from agents.public_cache import publish_once
from agents.public_navigation import _json

scoring = phase6_scoring

Row = dict[str, Any]
Array = np.ndarray[Any, Any]

HASHES = """05eec8229d1b40c38f7f62be262bbf7424712e503f3a5d0f696560420967935c
0ac5515c963974eaee51f912eb4477e724895ec2b9ad066267a5d04a8cf0c923
eb0d78b8095c9fb8f6bbb450b9366a736a14f58841981c70cae1a1a8f8e61643
9b8d71160612db3d481720f7e70fef4e21e9bfef26cbccd36ca87f0c6281dbb0
7a78d537922a4b40dc5436d8e0e9b6d0d80fe09ea4f9d6513f883e07c22fb628
4073c6058860156680f4e951f30cc4bc3f4a5260d559cc0a8c726ae08367d0d7
b67fd48ed84dff8c098f8280762d37a43921f0aeaa52d65a49be3ec5711f42d2
b8ac7ed042b5eddd4afa581bbca7129d9d40830bdd5614ba06a5befd05976814
cb917362377f6707d200cc5e45fde4c5ef5dba7ce20072ee62ff2eba0608091f
1470e6172791c9e314b832f08bbbc7e90ab4f31bab93092d6e3aadb4bbb6402d
c1f6f7950de4ead8fe2167bb69a0b8091eb4366b1c2c72abfa9faf129ad073bd
aaf724a0ec19066fd62c59bdcc3313b4f986bada17b66ae4922b1da68923f2b0
fccf9b7ee0a482682cf715e4e39f34def7f0b04c7eee664adb4b4b829b0e68ff
5f8c98b5f2af9e149f0548d3cb3bfaf06e8e7daea4c4d581179020dfca56fee6""".split()
CACHE = source.OUTPUT / "pilot"


def checked(data: bytes, sha: str) -> bytes:
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("Publisher checksum mismatch")
    return data


def samples(download: bool = False) -> Iterator[tuple[dict[str, str], bytes]]:
    def load(name: str, sha: str) -> bytes:
        path = CACHE / Path(name).name
        if download and not path.exists():
            url = f"{source._CARD}/resolve/{source._REVISION}/{name}"
            with urlopen(url, timeout=60) as response:
                data = checked(response.read(1200000), sha)
            publish_once(path, data)
        return checked(path.read_bytes(), sha)

    original = source.OUTPUT / "ship_labels_metadata.csv"
    raw = (
        checked(original.read_bytes(), source._SHA)
        if original.exists()
        else load(original.name, source._SHA)
    )
    rows = sorted(
        csv.DictReader(io.StringIO(raw.decode())), key=lambda r: r["file_name"]
    )[::150]
    for row, sha in zip(rows, HASHES, strict=True):
        yield row, load("data/s1/" + row["file_name"] + ".tif", sha)


def utm(lon: float, lat: float, zone: int) -> tuple[float, float]:
    """WGS84 northern UTM series, restricted to this US sample."""
    if not (24 < lat < 44 and -97 < lon < -69 and abs(lon - (6 * zone - 183)) <= 3):
        raise ValueError("Outside external cohort")
    p = math.radians(lat)
    e = 0.0066943799901413165
    n = 6378137 / math.sqrt(1 - e * math.sin(p) ** 2)
    t = math.tan(p) ** 2
    c = e / (1 - e) * math.cos(p) ** 2
    a = math.radians(lon - 6 * zone + 183) * math.cos(p)
    m = 6378137 * (
        (1 - e / 4 - 3 * e**2 / 64 - 5 * e**3 / 256) * p
        - (3 * e / 8 + 3 * e**2 / 32 + 45 * e**3 / 1024) * math.sin(2 * p)
        + (15 * e**2 / 256 + 45 * e**3 / 1024) * math.sin(4 * p)
        - 35 * e**3 / 3072 * math.sin(6 * p)
    )
    x = 500000 + 0.9996 * n * (
        a
        + (1 - t + c) * a**3 / 6
        + (5 - 18 * t + t * t + 72 * c - 58 * e / (1 - e)) * a**5 / 120
    )
    y = 0.9996 * (
        m
        + n
        * math.tan(p)
        * (
            a * a / 2
            + (5 - t + 9 * c + 4 * c * c) * a**4 / 24
            + (61 - 58 * t + t * t + 600 * c - 330 * e / (1 - e)) * a**6 / 720
        )
    )
    return x, y


def decode(
    row: dict[str, str], data: bytes
) -> tuple[Array, tuple[float, float], float, int]:
    # Fixed layout ONLY for the 14 byte-pinned little-endian GeoTIFFs.
    if (
        len(data) != 1117092
        or data[:4] != b"II*\x00"
        or not np.array_equal(
            np.frombuffer(data, "<u4", 264, 734), 1956 + 4224 * np.arange(264)
        )
    ):
        raise ValueError("Unexpected TIFF layout")
    scale = np.frombuffer(data, "<f8", 9, 1790)
    if list(scale[:6]) != [10, 10, 0, 0, 0, 0]:
        raise ValueError("Unexpected pixel grid")
    zone = int(np.frombuffer(data, "<u2", 32, 1862)[27]) - 32600
    east, north = utm(
        float(row["vessel_longitude"]), float(row["vessel_latitude"]), zone
    )
    x, y = int(row["vessel_x"]), int(row["vessel_y"])
    delta = math.hypot(
        (east - scale[6]) / 10 - x - 0.5, (scale[7] - north) / 10 - y - 0.5
    )
    image = (
        np.frombuffer(data, "<f8", offset=1956).reshape(264, 264, 2).transpose(2, 0, 1)
    )
    return image, (x, y), delta, zone


def analyse(records: Iterable[tuple[dict[str, str], bytes]]) -> Row:
    years: Counter[str] = Counter()
    zones = set()
    errors = []
    matched = []
    candidates = []
    tokens = set()
    times = set()
    background = []
    distances = []
    yy, xx = np.ogrid[30:234, 30:234]
    for row, data in records:
        image, point, error, zone = decode(row, data)
        if error > 0.71 or not all(30 <= v < 234 for v in point):
            raise ValueError("Unaligned reference or insufficient support")
        stamp = int(row["timestamp_s1"])
        if row["vessel_mmsi"] in tokens or stamp in times:
            raise ValueError("Repeated vessel or timestamp")
        tokens.add(row["vessel_mmsi"])
        times.add(stamp)
        years[str(datetime.fromtimestamp(stamp, UTC).year)] += 1
        zones.add(zone)
        errors.append(error)
        peaks = scoring._detect_grid(image, 264)
        outside = (xx - point[0]) ** 2 + (yy - point[1]) ** 2 > 30**2
        low, high = np.percentile(image[:, 30:-30, 30:-30][:, outside], [5, 95], axis=1)
        background.append(np.round(high - low, 2).tolist())
        distances.append(
            round(min(math.dist(point, p) for p in peaks), 3) if peaks else None
        )
        candidates.append(peaks)
        matched.append(
            any(math.dist(point, p) <= scoring.BASELINE["radius_px"] for p in peaks)
        )
    if len(errors) != len(HASHES):
        raise ValueError("Incomplete pilot")
    return dict(
        schema="tritoneye.external_positive.v1",
        revision=source._REVISION,
        csv_sha256=source._SHA,
        images_sha256=HASHES,
        baseline=scoring.BASELINE,
        by_year=dict(years),
        utm_zones=sorted(zones),
        windows=len(errors),
        max_reference_residual_px=round(max(errors), 4),
        candidates=sum(map(len, candidates)),
        candidates_per_sample=list(map(len, candidates)),
        background_p95_minus_p05=background,
        nearest_px=distances,
        paired_windows=sum(matched),
        paired_by_sample=matched,
        predictions_sha256=hashlib.sha256(_json(candidates)).hexdigest(),
        metrics=None,
        verified_empty_windows=0,
        labels_admitted=0,
        training_approved=False,
        test_windows_opened=0,
        radiometry_verified=False,
        regional_accuracy_accepted=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    report = analyse(samples(args.download))
    if args.verify and args.verify.read_bytes() != _json(report):
        raise ValueError("External replay mismatch")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
