"""Screen additional public navigation intervals, independently of pixel selection.

Offline unless --download is passed. --queries lists the public inputs.
Only the aggregate is public. Positions and catalogue rows stay in the cache.
"""

import argparse
import csv
import hashlib
import json
import sys
import time as time
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

from agents.acquisition import unique_acquisitions
from agents.ais_validation import parse_utc, utc_string
from agents.artifacts import REPO_ROOT, digest
from agents.historical_catalogue import catalogue_urls, fetch_catalogue
from agents.navigation_amundsen import _navigation, _query, _slice
from agents.navigation_expansion import _exposure, _group, _stem
from agents.navigation_exposure import _inventory, _ring
from agents.navigation_vv_discovery import _eligible, _historical, _sites
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import AREA, ROOT, _footprint
from agents.public_navigation import _json as _json
from agents.public_tracks import Fix, _MatrixParser
from agents.track_geometry import covers
from agents.voyage_overlap import screen

Row = dict[str, Any]
OUTPUT = ROOT / "phase5/observations"
EVIDENCE = REPO_ROOT / "docs/evidence"
VV_RUN = "ac46a06a05c002cd029c438b4699d3d7253068a7a96fc2249dde7bf5fc575251"
_LIMIT = 8 * 1024**2
_NO_ROWS = (
    b'Error { code=404; message="Not Found: Your query produced no matching '
    b'results. (nRows = 0)"; }'
)


def _no_rows(url: str, body: bytes) -> bytes:
    """Normalize only the specific ERDDAP empty result, bound to its query."""
    if (
        not url.startswith(
            "https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.csv?"
        )
        or b" ".join(body.split()) != _NO_ROWS
    ):
        raise ValueError("Unrecognized ERDDAP response")
    return _json({"url": url, "status": 404, "response": _NO_ROWS.decode()})


def _safe(path: Path) -> Path:
    """Reject redirected files and directories, including Windows junctions."""
    absolute = path.absolute()
    if (
        any(
            part.is_symlink() or part.is_junction()
            for part in (*reversed(absolute.parents), absolute)
        )
        or absolute.resolve() != absolute
    ):
        raise ValueError("Unsafe observation path")
    return path


def _publish(path: Path, data: bytes) -> None:
    if not path.is_relative_to(OUTPUT) or ".." in path.parts:
        raise ValueError("Outside observation cache")
    publish_once(_safe(path), data)


def _included(path: Path, recorded: bool | None) -> bool:
    """Discover current inputs, or require precisely the saved subset."""
    if recorded is False:
        return False
    if _safe(path).is_file():
        return True
    if recorded is True or path.exists():
        raise ValueError(f"Missing or invalid observation input: {path.name}")
    return False


def _snapshot(path: Path) -> tuple[str, Row]:
    """Authenticate the saved input selection before using any of its flags."""
    public = json.loads(read_metadata(path))
    key = digest(public)
    folder = OUTPUT / "runs" / key
    private = json.loads(read_metadata(_safe(folder / "private.json")))
    if (
        not isinstance(public, dict)
        or public.get("schema") != "tritoneye.phase5_observations.v1"
        or read_metadata(_safe(folder / "public_summary.json")) != _json(public)
        or not isinstance(private, dict)
        or digest(private) != public["private_evidence_sha256"]
    ):
        raise ValueError("Unverified observation snapshot")
    return key, private


@dataclass(frozen=True)
class Leg:
    dataset: int
    first: str
    last: str
    count: int
    sha256: str
    days: tuple[date, ...]

    @property
    def url(self) -> str:
        return f"https://doi.pangaea.de/10.1594/PANGAEA.{self.dataset}?format=html"


# Inclusive excerpts of the 10-minute tables. Keep the last short arrival
# interval as published. These are two voyages of the same previously seen hull.
LEGS = {
    "MSM112": Leg(
        957646,
        "2022-10-06T18:14",
        "2022-10-08T00:14",
        181,
        "3187b43b6ca5c7dc44c27b06ab222b65ddbe8d3d6a361a854026cec6e198e211",
        (date(2022, 10, 6), date(2022, 10, 7)),
    ),
    "MSM129_1": Leg(
        972524,
        "2024-06-02T23:53",
        "2024-06-05T11:46",
        361,
        "1bb831006534a71b6efbf419e3bb1fc2ab0f2d392e8188d077fc0f929a10400d",
        (date(2024, 6, 3), date(2024, 6, 4), date(2024, 6, 5)),
    ),
}
# Archived north-reaching HH/HV passes during Amundsen expeditions,
# chosen from footprint coverage before obtaining the positions.
PASSES = {
    "20221003": {"S1A_045276_05698F"},
    "20230816": {"S1A_049899_06008E"},
    "20240616": {"S1A_054347_069C97", "S1A_054347_069C98"},
    "20240618": {"S1A_054376_069D95"},
    "20240623": {"S1A_054449_06A02B"},
    "20250809": {"S1C_003594_007325"},
}


def _merian(data: bytes, leg: Leg) -> tuple[bytes, list[Fix]]:
    """Accept publisher HTML or a previously normalized, pinned excerpt."""
    if data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
        parser = _MatrixParser()
        parser.feed(data.decode("utf-8-sig"))
        parser.close()
        data = "".join(
            row for row in parser.rows if leg.first <= row[:16] <= leg.last
        ).encode()
    if hashlib.sha256(data).hexdigest() != leg.sha256:
        raise ValueError("PANGAEA excerpt SHA-256 mismatch")
    fixes: list[Fix] = []
    for row in data.decode().splitlines():
        stamp, lat, lon, _, _ = row.split("\t")
        at = datetime.fromisoformat(stamp).replace(tzinfo=UTC)
        if fixes and at <= fixes[-1].time:
            raise ValueError("Out-of-order PANGAEA record")
        fixes.append(Fix(at, float(lon), float(lat)))
    if (
        len(fixes) != leg.count
        or utc_string(fixes[0].time)[:16] != leg.first
        or utc_string(fixes[-1].time)[:16] != leg.last
    ):
        raise ValueError("Partial PANGAEA excerpt")
    return data, fixes


def _page(url: str, data: bytes) -> list[Row]:
    """Expect exactly one complete two- or three-day CDSE result."""

    def replay(target: str) -> bytes:
        if target != url:
            raise ValueError("Incomplete catalogue page")
        return data

    return fetch_catalogue(url, replay)


def _passes(records: list[Row]) -> dict[str, list[Row]]:
    result = {}
    for day, groups in PASSES.items():
        rows = [r for r in records if _group(r) in groups]
        if {_group(r) for r in rows} != groups or any(
            r["Name"].split("_")[3] != "1SDH"
            or not r["Name"].split("_")[4].startswith(day)
            for r in rows
        ):
            raise ValueError("Archived Amundsen pass mismatch")
        result[day] = rows
    return result


def _amundsen(data: bytes, rows: list[Row], area: Row) -> tuple[Row, Row]:
    start, end, url = _query(rows)
    fixes, counts = _navigation(data, start, end)
    products = unique_acquisitions(rows, footprint_validator=_footprint)
    results = []
    variants: dict[str, set[str]] = defaultdict(set)
    groups: dict[str, str] = {}
    for p in products:
        status, hit = _slice(p, fixes, area)
        variants[_stem(p)].add(status)
        groups[_stem(p)] = _group(p)
        results.append({"id": p["Id"], "status": status, "candidate": hit})
    inside = {"interior", "interior_unknown_source", "source_change"}
    stats = {
        **counts,
        "fixes_in_region": sum(covers(area, f.lon, f.lat) for f, _ in fixes.values()),
        "catalogue_records": len(rows),
        "retained_variants": len(products),
        "slice_stems": len(variants),
        "datatakes": len(set(groups.values())),
        "interior_geometry_datatakes": len(
            {groups[s] for s, v in variants.items() if v <= inside}
        ),
        "known_source_interior_datatakes": len(
            {groups[s] for s, v in variants.items() if v == {"interior"}}
        ),
        "variant_disagreements": sum(len(v) > 1 for v in variants.values()),
        "outcomes": dict(Counter(r["status"] for r in results)),
    }
    return stats, {
        "csv_sha256": hashlib.sha256(data).hexdigest(),
        "url": url,
        "slices": results,
    }


def _check_proposals(hits: list[Row], products: list[Row]) -> Row:
    """Keep ambiguous or conflicting variants on hold, including spatial conflicts."""
    by_id = {row["Id"]: row for row in products}
    counts = Counter(_stem(row) for row in products)
    by_stem: dict[str, list[Row]] = defaultdict(list)
    for hit in hits:
        record = by_id[hit["product_id"]]
        by_stem[_stem(record)].append(hit)
        if hit["classification"] == "interior" and hit["polarization"] != "single":
            hit["exposure"] = _exposure({**hit, "catalogue_record": record})
    consensus = conflicts = 0
    for stem, matches in by_stem.items():
        consensus += len(matches) == counts[stem] and all(
            hit["classification"] == "interior" for hit in matches
        )
        conflicts += any(
            "exposure" in hit
            and (
                hit["exposure"]["proposed_roi_conflict"]
                or hit["exposure"]["full_scene_intersects_held_out_scene"]
            )
            for hit in matches
        )
    return {
        "candidate_slice_stems": len(by_stem),
        "unanimous_interior_stems": consensus,
        "spatial_hold_stems": conflicts,
    }


def _additional_coverage(
    area: Row, archive: list[Row], rows: list[Row], proposals: list[Row]
) -> tuple[Row, Row]:
    """Keep new coverage separate from the already selected survey population."""
    priors, tests, groups, _ = _inventory(set())
    held = [_ring(geom) for geom in tests]
    protected = {hit["acquisition_group"] for hit in proposals}
    protected.update(_group(item) for item in archive)
    totals, leads = _eligible(rows, protected, groups, held)
    sites = _sites(area, priors, held, proposals)
    counts = {
        name: len({r["group"] for r in leads if name in r["sites"]}) for name in sites
    }
    return {
        "additional_vv_vh_datatakes": totals["coverage_only_datatakes"],
        "by_site": counts,
        "assigned_to_survey": False,
    }, {"sites": sites, "totals": totals, "leads": leads}


def _optical(
    data: bytes, stamp: datetime, lon: float, lat: float, delta: timedelta
) -> Row:
    """Count footprint support only. Never retrieve asset or continuation URLs."""
    response = json.loads(data)
    if (
        not isinstance(response, dict)
        or response.get("type") != "FeatureCollection"
        or not isinstance(response.get("features"), list)
        or not isinstance(response.get("links"), list)
        or not isinstance(response.get("context", {}), dict)
        or any(
            not isinstance(link, dict) or link.get("rel") == "next"
            for link in response["links"]
        )
    ):
        raise ValueError("Incomplete Sentinel-2 catalogue page")
    features = response["features"]
    count = response.get("numberMatched", response.get("context", {}).get("matched"))
    if type(count) is not int or count != len(features) or count > 100:
        raise ValueError("Inconsistent Sentinel-2 count")
    offsets = []
    seen = set()
    for item in features:
        at = parse_utc(item["properties"]["datetime"])
        if (
            item["collection"] != "sentinel-2-l2a"
            or item.get("type") != "Feature"
            or not isinstance(item["id"], str)
            or not item["id"]
            or item["id"] in seen
            or not at
            or abs(at - stamp) > delta
        ):
            raise ValueError("Invalid, duplicate or out-of-time optical metadata")
        seen.add(item["id"])
        _footprint(item["geometry"])
        if covers(item["geometry"], lon, lat):
            offsets.append(abs((at - stamp).total_seconds()))
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "items": count,
        "anchor_covering_items": len(offsets),
        "nearest_seconds": min(offsets, default=None),
    }


def _context(
    area: Row, *, download: bool = False, snapshot: Row | None = None
) -> tuple[Row, Row]:
    """Plan optical checks and inventory local daily AIS dates without identities."""
    if download and snapshot is not None:
        raise ValueError("Observation replay is offline")
    summary = json.loads(
        read_metadata(EVIDENCE / "navigation_vv_discovery_20261212.json")
    )
    local = json.loads(
        read_metadata(ROOT / "vv_discovery/runs" / VV_RUN / "private.json")
    )
    if (
        digest(summary) != VV_RUN
        or digest(local) != summary["private_evidence_sha256"]
        or digest(area) != summary["area_sha256"]
    ):
        raise ValueError("Changed survey inventory")
    queries: Row = {}
    delta = timedelta(hours=6)
    for lead in local["leads"]:
        (site,) = lead["sites"]
        lon, lat = local["anchors"][site]
        stamp = parse_utc(lead["representative"]["ContentDate"]["Start"])
        if stamp is None or lead["group"] in queries:
            raise ValueError("Bad or repeated survey acquisition")
        params = {
            "collections": "sentinel-2-l2a",
            "datetime": f"{utc_string(stamp - delta)}/{utc_string(stamp + delta)}",
            "bbox": f"{lon - 0.1:.3f},{lat - 0.1:.3f},{lon + 0.1:.3f},{lat + 0.1:.3f}",
            "limit": 100,
        }
        file = f"ais-{stamp.date()}"
        url = "https://earth-search.aws.element84.com/v1/search?" + urlencode(params)
        path = OUTPUT / "optical" / (digest(url) + ".json")
        optical = ais = None
        if snapshot is not None:
            saved = snapshot["survey"][lead["group"]]
            optical = saved["optical"] is not None
            ais = saved["ais_day_on_disk"]
            if type(ais) is not bool:
                raise ValueError("Invalid AIS inventory flag")
        available = _included(path, optical)
        if download and not available:
            raw = _request(url)
            _optical(raw, stamp, lon, lat, delta)
            _publish(path, raw)
            available = True
            time.sleep(1)
        queries[lead["group"]] = {
            "site": site,
            "utc_date": stamp.date().isoformat(),
            "optical_url": url,
            "optical": (
                _optical(read_metadata(path), stamp, lon, lat, delta)
                if available
                else None
            ),
            "ais_day_on_disk": _included(REPO_ROOT / "data/raw" / file / file, ais),
        }
    checked = [q["optical"] for q in queries.values() if q["optical"] is not None]
    return {
        "vv_vh_groups": len(queries),
        "calendar_days": len({q["utc_date"] for q in queries.values()}),
        "groups_with_daily_ais_file": sum(
            q["ais_day_on_disk"] for q in queries.values()
        ),
        "optical_queries_prepared": len(queries),
        "optical_queries_executed": len(checked),
        "groups_with_optical_coverage": (
            sum(item["anchor_covering_items"] > 0 for item in checked)
            if checked
            else None
        ),
        "optical_pixels_checked": False,
        "ais_tracks_reviewed": 0,
    }, queries


def _request(url: str) -> bytes:
    """Only called for internally generated, read-only publisher requests."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in {
        "doi.pangaea.de",
        "erddap.amundsenscience.com",
        "catalogue.dataspace.copernicus.eu",
        "earth-search.aws.element84.com",
    }:
        raise ValueError("Unexpected publisher")
    with closing(HTTPSConnection(parts.netloc, timeout=120)) as connection:
        connection.request("GET", f"{parts.path}?{parts.query}")
        response = connection.getresponse()
        if response.status == 404 and parts.netloc == "erddap.amundsenscience.com":
            return _no_rows(url, response.read(4097))
        if response.status != 200:
            raise ValueError(f"Metadata HTTP {response.status}")
        raw = response.read(_LIMIT + 1)
        if not 0 < len(raw) <= _LIMIT:
            raise ValueError("Invalid metadata size")
        return raw


def _inputs() -> tuple[Row, dict[str, list[Row]], dict[str, str], list[Row], list[Row]]:
    area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    sources, proposals = _historical(area)
    archive = [r for source in sources.values() for r in source]
    passes = _passes(archive)
    urls = {f"{day}.csv": _query(rows)[2] for day, rows in passes.items()}
    for name, leg in LEGS.items():
        urls[f"{name}.tsv"] = leg.url
        (urls[f"{name}.json"],) = catalogue_urls(list(leg.days), area)
    return area, passes, urls, archive, proposals


def _stage(path: Path, data: bytes, area: Row, passes: Row, urls: Row) -> None:
    if path.parent != OUTPUT or path.name not in urls:
        raise ValueError("Unknown observation input")
    if path.suffix == ".tsv":
        data, _ = _merian(data, LEGS[path.stem])
    elif path.suffix == ".json":
        _page(urls[path.name], data)
        data = _json(json.loads(data))
    elif data == _no_rows(urls[path.name], _NO_ROWS):
        path = path.with_suffix(".no_rows.json")
    else:
        _amundsen(data, passes[path.stem], area)
    _publish(path, data)


def assess(
    area: Row,
    passes: Row,
    urls: Row,
    archive: list[Row],
    proposals: list[Row],
    *,
    snapshot: Row | None = None,
) -> tuple[Row, Row]:
    context, queries = _context(area, snapshot=snapshot)
    private: Row = {"survey": queries, "amundsen": {}, "merian": {}}
    results: Row = {}
    totals: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    missing = []
    extension: list[Row] = []
    proposed = list(proposals)
    for day, rows in passes.items():
        path = OUTPUT / f"{day}.csv"
        prior = None if snapshot is None else snapshot["amundsen"].get(day, {})
        if not _included(path, None if prior is None else "csv_sha256" in prior):
            empty = path.with_suffix(".no_rows.json")
            if _included(empty, None if prior is None else "no_rows_sha256" in prior):
                marker = read_metadata(empty, 4096)
                if marker != _no_rows(urls[path.name], _NO_ROWS):
                    raise ValueError("Changed navigation gap evidence")
                private["amundsen"][day] = {
                    "url": urls[path.name],
                    "no_rows_sha256": hashlib.sha256(marker).hexdigest(),
                }
            else:
                missing.append(path.name)
            continue
        stats, record = _amundsen(read_metadata(path, 128 * 1024), rows, area)
        private["amundsen"][day] = record
        outcomes.update(stats.pop("outcomes"))
        totals.update(stats)
    for name, leg in LEGS.items():
        path = OUTPUT / f"{name}.tsv"
        data, fixes = _merian(read_metadata(_safe(path)), leg)
        in_time = []
        for product in archive:
            start = parse_utc(product["ContentDate"]["Start"])
            end = parse_utc(product["ContentDate"]["End"])
            if not start or not end or end <= start:
                raise ValueError("Invalid archived time")
            if fixes[0].time <= start and end <= fixes[-1].time:
                in_time.append(product)
        info: Row = {
            "fixes": len(fixes),
            "fixes_in_region": sum(covers(area, f.lon, f.lat) for f in fixes),
            "dataset": f"10.1594/PANGAEA.{leg.dataset}",
            "matrix_sha256": leg.sha256,
            "prior_catalogue_records": len(archive),
            "prior_records_in_time": len(in_time),
            "screen": None,
        }
        path = OUTPUT / f"{name}.json"
        detail: Row = {
            "matrix_url": leg.url,
            "matrix_bytes": len(data),
            "query": urls[path.name],
        }
        if _included(
            path,
            None if snapshot is None else "page_sha256" in snapshot["merian"][name],
        ):
            page = read_metadata(path)
            rows = _page(urls[path.name], page)
            products = unique_acquisitions(rows, footprint_validator=_footprint)
            info["screen"], detail["candidates"] = screen(fixes, products, area)
            info["exposure"] = _check_proposals(detail["candidates"], products)
            proposed.extend(detail["candidates"])
            extension.extend(rows)
            info["catalogue_records"] = len(rows)
            detail["page_sha256"] = digest(json.loads(page))
        else:
            missing.append(path.name)
        if in_time:
            prior = unique_acquisitions(in_time, footprint_validator=_footprint)
            info["prior_screen"], detail["prior_hits"] = screen(fixes, prior, area)
        private["merian"][name] = detail
        results[name] = info
    extra = None
    if all(v["screen"] is not None for v in results.values()):
        extra, private["extension"] = _additional_coverage(
            area, archive, extension, proposed
        )
    empty_count = sum("no_rows_sha256" in r for r in private["amundsen"].values())
    return {
        "schema": "tritoneye.phase5_observations.v1",
        "status": "partial" if missing else "screened",
        "missing_inputs": sorted(missing),
        "survey_run": VV_RUN,
        "survey_context": context,
        "additional_coverage": extra,
        "amundsen": {
            "dataset": "10.5884/12447",
            "intervals_screened": len(private["amundsen"]) - empty_count,
            **({"intervals_without_rows": empty_count} if empty_count else {}),
            "intervals_planned": len(passes),
            "totals": dict(totals),
            "variant_outcomes": dict(outcomes),
        },
        "merian": results,
        "navigation_licence": "CC-BY-4.0",
        "private_evidence_sha256": digest(private),
        "labels_admitted": 0,
        "identity_verified": False,
        "imagery_cleared": False,
        "training_approved": False,
        "evaluation_approved": False,
    }, private


def run(
    area: Row,
    passes: Row,
    urls: Row,
    archive: list[Row],
    proposals: list[Row],
    *,
    download: bool = False,
    verify: Path | None = None,
) -> Row:
    """Publish an observation snapshot or verify its original inputs offline."""
    if download and verify is not None:
        raise ValueError("Observation replay is offline")
    if download:
        for name, url in urls.items():
            if not _included(OUTPUT / name, None):
                if name.endswith(".csv") and _included(
                    (OUTPUT / name).with_suffix(".no_rows.json"), None
                ):
                    continue
                try:
                    data = _request(url)
                except (HTTPException, OSError, ValueError) as exc:
                    print(f"{name} unavailable ({exc})", file=sys.stderr)
                else:
                    _stage(OUTPUT / name, data, area, passes, urls)
                time.sleep(1)
    expected, snapshot = _snapshot(verify) if verify else (None, None)
    public, private = assess(area, passes, urls, archive, proposals, snapshot=snapshot)
    key = digest(public)
    if expected is not None and key != expected:
        raise ValueError("Published observation summary mismatch")
    folder = OUTPUT / "runs" / key
    records = [
        (_safe(folder / "private.json"), private),
        (_safe(folder / "public_summary.json"), public),
    ]
    for path, value in records:
        if not verify:
            _publish(path, _json(value))
        elif read_metadata(path) != _json(value):
            raise ValueError("Observation cache replay mismatch")
    return public


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--queries", action="store_true")
    mode.add_argument("--optical-queries", action="store_true")
    mode.add_argument("--download-optical", action="store_true")
    mode.add_argument("--download", action="store_true")
    mode.add_argument("--import-file", type=Path, nargs=2, metavar=("NAME", "FILE"))
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    try:
        area, passes, urls, archive, proposals = _inputs()
        if args.queries:
            print(json.dumps(urls, indent=2))
            return 0
        if args.optical_queries:
            print(json.dumps(_context(area)[1], indent=2))
            return 0
        if args.download_optical:
            _context(area, download=True)
        if args.import_file:
            key, path = args.import_file
            if str(key) not in urls:
                raise ValueError("Unknown input name")
            _stage(OUTPUT / key, read_metadata(path), area, passes, urls)
            return 0
        public = run(
            area,
            passes,
            urls,
            archive,
            proposals,
            download=args.download,
            verify=args.verify,
        )
        key = digest(public)
        print(json.dumps({"run": key, "verified": bool(args.verify), **public}))
        return 0 if not public["missing_inputs"] or args.verify else 2
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        IndexError,
        csv.Error,
        HTTPException,
    ) as exc:
        print(f"Observation audit failed ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
