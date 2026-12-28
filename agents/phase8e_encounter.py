"""Historical Svalbard exchange screen. Reads only public catalogue and track text."""

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import urlopen

from agents.public_cache import publish_once
from agents.track_geometry import covers

Row = dict[str, Any]
OUTPUT = Path(__file__).resolve().parents[1] / "docs/evidence/phase8e_encounter.json"
CATALOGUE = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
TRACK = "https://doi.pangaea.de/10.1594/PANGAEA.926829?format=textfile"
SEARCH = (
    "https://www.pangaea.de/advanced/search.php?q=campaign:label:%22{}%22&format=json"
)
FILTER = (
    "Collection/Name eq 'SENTINEL-1' and contains(Name,'_GRD') and "
    "OData.CSC.Intersects(area=geography'SRID=4326;POLYGON(("
    "11 77.5,17 77.5,17 78.6,11 78.6,11 77.5))') and "
    "ContentDate/Start ge 2020-06-01T00:00:00.000Z and "
    "ContentDate/Start lt 2020-06-10T00:00:00.000Z"
)
QUERY = (
    CATALOGUE
    + "?"
    + urlencode(
        {
            "$filter": FILTER,
            "$select": "Name,Online,GeoFootprint,ContentDate",
            "$top": 1000,
            "$count": "true",
        }
    )
)
PRODUCT = re.compile(
    r"(S1[AB])_(\w{2}_GRD[HMF]_1S[DS][HV])_(\d{8}T\d{6})_(\d{8}T\d{6})_"
    r"(\d{6}_[A-F0-9]{6})_[A-F0-9]{4}(_COG)?\.SAFE"
)


def _fetch(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        data: bytes = response.read(2_000_001)
        if response.status != 200 or len(data) > 2_000_000:
            raise ValueError("Unexpected or oversized metadata response")
        return data


def _track(raw: bytes) -> dict[datetime, tuple[float, float]]:
    lines = raw.decode("utf-8-sig").splitlines()
    head = lines.index("Date/Time\tLatitude\tLongitude\tSpeed [kn]\tCourse [deg]")
    fixes: dict[datetime, tuple[float, float]] = {}
    for line in lines[head + 1 :]:
        stamp, lat, lon, _, _ = line.split("\t")
        t = datetime.strptime(stamp, "%Y-%m-%dT%H:%M")
        if t in fixes or not (-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180):
            raise ValueError("Duplicate or invalid track fix")
        fixes[t] = (float(lon), float(lat))
    if len(fixes) != 9956 or "PANGAEA.926829" not in raw.decode():
        raise ValueError("Unexpected PS122/4 table")
    return fixes


def screen(page: Row, fixes: dict[datetime, tuple[float, float]]) -> Row:
    """Find online native slices containing the complete bracketing fix pair."""
    records = page["value"]
    if (
        not records
        or page.get("@odata.count") != len(records)
        or page.get("@odata.nextLink")
        or len({r["Name"] for r in records}) != len(records)
    ):
        raise ValueError("Incomplete, empty or duplicated OData page")
    modes: Counter[str] = Counter()
    native = set()
    groups = set()
    leads = set()
    days = set()
    reasons: Counter[str] = Counter()
    for row in records:
        match = PRODUCT.fullmatch(row["Name"])
        if not match:
            raise ValueError("Unknown catalogue product")
        satellite, mode, start, end, orbit, cog = match.groups()
        modes[mode] += 1
        if mode != "IW_GRDH_1SDH" or cog:
            continue
        native.add((satellite, start, end, orbit))
        if row["Online"] is not True:
            reasons["offline"] += 1
            continue
        group = (satellite, orbit)
        groups.add(group)
        t = datetime.strptime(start, "%Y%m%dT%H%M%S")
        stop = datetime.strptime(end, "%Y%m%dT%H%M%S")
        before = t.replace(second=0, minute=t.minute // 10 * 10)
        after = before + timedelta(minutes=10)
        if before not in fixes or after not in fixes or not t < stop < after:
            reasons["no_full_bracket"] += 1
        elif all(covers(row["GeoFootprint"], *fixes[k]) for k in (before, after)):
            leads.add(group)
            days.add(t.date().isoformat())
            reasons["both_fixes_inside"] += 1
        else:
            reasons["outside"] += 1
    return dict(
        records_including_aliases=len(records),
        by_mode_including_aliases=dict(modes),
        iw_grdh_hh_hv_native_slices=len(native),
        online_passes=len(groups),
        native_record_outcomes=dict(reasons),
        coarse_single_hull_passes=len(leads),
        coarse_dates_utc=sorted(days),
    )


def _campaigns() -> Row:
    """Search by the two exchange cruise IDs and check a known nonempty campaign."""
    counts: dict[str, int] = {}
    for key in ("MSM92", "SO275", "MSM123"):
        result = json.loads(_fetch(SEARCH.format(key)))
        n = result.get("totalCount")
        if (
            type(n) is not int
            or n < 0
            or key not in result["htmlSummary"]
            or (not n and result["results"] != [])
            or (key == "MSM123" and not n)
        ):
            raise ValueError("Unexpected campaign query response")
        counts[key] = n
    return dict(
        campaign_query=SEARCH,
        partner_dataset_counts={k: counts[k] for k in ("MSM92", "SO275")},
        positive_control_msm123=counts["MSM123"],
        separation_m=None,
        decision="No synchronized second hull established. Catalogue scope only.",
    )


def run() -> Row:
    page = json.loads(_fetch(QUERY))
    fixes = _track(_fetch(TRACK))
    result = screen(page, fixes)
    inputs = dict(
        products=sorted(
            [(r["Name"], r["Online"], r["GeoFootprint"]) for r in page["value"]]
        ),
        fixes=sorted((t.isoformat(), xy) for t, xy in fixes.items()),
    )
    return dict(
        schema="phase8e.encounter.v1",
        event="MOSAiC Svalbard exchange, June 2020",
        sources=[
            "https://www.tropos.de/en/current-issues/campaigns/blogs-and-reports/"
            "mosaic-2919-2020",
            "https://www.pangaea.de/expeditions/bybasis/Maria%20S.%20Merian",
            "https://www.pangaea.de/expeditions/bybasis/Sonne_2",
            "https://dataspace.copernicus.eu/gallery/"
            "2020-6-4-polarstern-resupplied-during-covid-seen-sentinel-1",
            "Rex, Markus (2021). Master tracks in different resolutions of "
            "POLARSTERN cruise PS122/4, Longyearbyen - Arctic Ocean, "
            "2020-06-04 - 2020-08-12 [dataset]. Alfred Wegener Institute, "
            "Helmholtz Centre for Polar and Marine Research, Bremerhaven, "
            "PANGAEA, https://doi.org/10.1594/PANGAEA.926829 (CC BY 4.0).",
            "Copernicus Sentinel-1 catalogue metadata (2020).",
        ],
        catalogue=CATALOGUE,
        query_filter=FILTER,
        track=TRACK,
        track_rows=len(fixes),
        normalized_inputs_sha256=hashlib.sha256(
            json.dumps(inputs, sort_keys=True, allow_nan=False).encode()
        ).hexdigest(),
        summary=result,
        partners=_campaigns(),
        limitations=(
            "One complete bounded catalogue page. Only PS122/4 ten-minute fixes "
            "bracketing a whole native online slice were tested. The published "
            "June 4 rendezvous cannot establish spacing on another date. No "
            "synchronous second track, motion correction or pixel evidence."
        ),
        imagery_read=False,
        admitted_pairs=0,
        labels_admitted=0,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    report = run()
    if args.publish:
        publish_once(
            OUTPUT, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
        )
    elif report != json.loads(OUTPUT.read_bytes()):
        raise ValueError("Live metadata differs from the frozen receipt")
    print(json.dumps(report["summary"], sort_keys=True))


if __name__ == "__main__":
    main()
