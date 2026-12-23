"""Public R2R/NCEI ship navigation for Phase 8A discovery.

Rolling Deck to Repository (R2R) publishes quality-controlled navigation for
US academic research vessels under CC0 through NOAA NCEI. Each r2rnav product
has a one-minute track used here for catalogue searches only, and a
best-resolution (normally 1 Hz) track that supplies the primary fixes.

Primary fix (protocol definition, recorded in every source receipt): a
best-resolution row whose timestamp is a whole UTC second, with finite
coordinates and NMEA GGA quality 1 (GPS) or 2 (DGPS). Rows with any other
quality, fractional timestamps or missing values are kept as non-primary
(flag 0). Gaps are preserved. The minute track is never upsampled.

All downloads go under the Phase 8A Google Drive root. MD5 values come from
the R2R product manifest and the NCEI bag manifest and must agree.
"""

import csv
import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from datetime import UTC, datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from urllib.parse import urljoin, urlsplit

from agents.ais_validation import finite_number, parse_utc, utc_string
from agents.public_cache import publish_once, read_metadata
from agents.public_tracks import Fix

Row = dict[str, Any]

API = "https://service.rvdata.us/api"
NCEI = "https://www.ncei.noaa.gov/data/oceans/archive"
HOSTS = {"service.rvdata.us", "www.ncei.noaa.gov"}
LICENSE = "CC0-1.0 (R2R/NCEI)"
PRIMARY = "R2R bestres row, whole UTC second, finite position, NMEA quality 1 or 2"
QUALITY = {"1", "2"}
# Frozen 14 Dec 2026 from the R2R cruise API: every cruise since 2016 whose
# reported bounding box meets the study-area envelope and has r2rnav. The
# bounding box is only a lead; the minute track decides real coverage.
CRUISES = (
    "AT34 AR7-01 AR7-02 AR7-03 AR21 AT38 AR30-01 AT40-03 AR30-06 AR30-07 "
    "AR35-01 AR35-05 AR45 AR46 AR47 AR60-01 HLY21TD HLY2101 AR60-03 AT48-02 "
    "AT48-03 AT48-04 AT48-05 AR69-01 AR69-03 AR69-05 AR76-01 AR76-03 EN709 "
    "AR84-01 MGL2407 AR84-02 EN721 AR84-04 AR84-06 EN728 RR2504 AE2516 EN736"
).split()
_HEADER_1MIN = [
    "iso_time",
    "ship_longitude",
    "ship_latitude",
    "speed_made_good",
    "course_made_good",
]
_HEADER_BEST = [
    "iso_time",
    "ship_longitude",
    "ship_latitude",
    "nmea_quality",
    "nsv",
    "hdop",
    "antenna_height",
    "speed_made_good",
    "course_made_good",
]
_ID = re.compile(r"[A-Z]{2,3}[0-9]{1,4}(-[0-9]{2})?|HLY[0-9]{2}[A-Z0-9]{2}")
_ACCESSION = re.compile(
    r"https://www\.ncei\.noaa\.gov/archive/accession/(\d{7})/data/0-data/"
    r"([A-Za-z0-9-]+_\d+_r2rnav)/"
)
_LIMIT = 8 * 1024**2
_last = [0.0]


class UnavailableError(ValueError):
    """A public object that is missing or not hosted on an approved endpoint."""


def _get(
    url: str,
    stream_to: Path | None = None,
    limit: int = _LIMIT,
    hosts: Collection[str] = HOSTS,
) -> Any:
    """HTTPS GET on approved hosts only."""
    for _ in range(4):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in hosts:
            raise UnavailableError("Endpoint outside approved public archives")
        for attempt in range(5):
            wait = _last[0] + 1.0 - monotonic()
            if wait > 0:
                sleep(wait)
            _last[0] = monotonic()
            try:
                conn = HTTPSConnection(parts.hostname, timeout=120)  # type: ignore[arg-type]
                try:
                    target = parts.path + ("?" + parts.query if parts.query else "")
                    conn.request(
                        "GET", target, headers={"User-Agent": "TritonEye/public-data"}
                    )
                    r = conn.getresponse()
                    if r.status in (301, 302, 303, 307, 308):
                        url = urljoin(url, r.getheader("Location") or "")
                        break
                    if r.status == 404:
                        raise UnavailableError(f"HTTP 404 {url}")
                    if r.status != 200:
                        raise OSError(f"HTTP {r.status}")
                    if stream_to is None:
                        data = r.read(limit + 1)
                        if not data or len(data) > limit:
                            raise ValueError("Empty or oversized public response")
                        return data
                    length = int(r.getheader("Content-Length") or -1)
                    md5, sha, n = hashlib.md5(), hashlib.sha256(), 0
                    with stream_to.open("wb") as f:
                        while chunk := r.read(1024**2):
                            f.write(chunk)
                            md5.update(chunk)
                            sha.update(chunk)
                            n += len(chunk)
                    if length >= 0 and n != length:
                        raise OSError("Truncated download")
                    return md5.hexdigest(), sha.hexdigest(), n
                finally:
                    conn.close()
            except UnavailableError:
                raise
            except (OSError, HTTPException) as exc:
                if attempt == 4:
                    raise OSError(f"Public download failed: {exc}") from None
                sleep(10 * 2**attempt)
        else:
            continue
    raise UnavailableError("Too many redirects")


class Store:
    """Write-once cache of public responses under the G: dataset root."""

    def __init__(self, root: Path, offline: bool) -> None:
        self.root = root / "catalogue" / "r2r"
        self.offline = offline

    def json(self, url: str) -> Any:
        path = self.root / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".json")
        if not path.exists():
            if self.offline:
                raise UnavailableError("R2R metadata cache miss in offline mode")
            body = _get(url)
            json.loads(body)
            publish_once(path, body)
        return json.loads(read_metadata(path))

    def text(self, url: str, name: str) -> str:
        path = self.root / "listings" / name
        if not path.exists():
            if self.offline:
                raise UnavailableError("NCEI listing cache miss in offline mode")
            publish_once(path, _get(url))
        return read_metadata(path).decode("utf-8", "replace")


def product(store: Store, cruise: str) -> Row:
    """Return the vessel record and the NCEI-hosted r2rnav manifest."""
    if not _ID.fullmatch(cruise):
        raise ValueError("Unexpected cruise identifier")
    meta = store.json(f"{API}/cruise/cruise_id/{cruise}")["data"]
    if len(meta) != 1 or meta[0]["cruise_id"] != cruise:
        raise ValueError("Unexpected R2R cruise record")
    meta = meta[0]
    items = [
        x
        for x in store.json(f"{API}/product/?cruise_id={cruise}")["data"]
        if x["product_type"] == "r2rnav" and x["cruise_id"] == cruise
    ]
    if len(items) != 1:
        raise UnavailableError("No single r2rnav product")
    item = items[0]
    match = _ACCESSION.fullmatch(item["actual_url"] or "")
    if not match:
        raise UnavailableError("r2rnav not hosted by NCEI")
    files = {m["path_manifest"]: m for m in item["file_manifest"] or ()}
    for kind in ("1min", "bestres"):
        if f"{cruise}_{kind}.geoCSV" not in files:
            raise UnavailableError(f"Missing {kind} navigation")
    return dict(
        cruise=cruise,
        vessel=meta["vessel_name"].strip(),
        ices=meta["vessel_ices_code"],
        cruise_doi=meta["cruise_doi"],
        product_doi=item["product_doi"],
        productset=item["productset_id"],
        accession=match[1],
        folder=match[2],
        files={k: (v["size"], v["checksum"]) for k, v in files.items()},
    )


def locate(store: Store, accession: str) -> str:
    """Find the NCEI archive directory that holds an accession."""
    index = store.root / "ncei_index.json"
    known: dict[str, str] = json.loads(read_metadata(index)) if index.exists() else {}
    if accession in known:
        return known[accession]
    top = store.text(NCEI + "/", "archive.html")
    arcs = sorted(set(re.findall(r'href="(arc0\d{3})/"', top)), reverse=True)
    for arc in arcs:
        listing = store.text(f"{NCEI}/{arc}/", f"{arc}.html")
        if f'href="{accession}/"' in listing:
            versions = store.text(
                f"{NCEI}/{arc}/{accession}/", f"{arc}_{accession}.html"
            )
            found = sorted(set(re.findall(r'href="(\d+\.\d+)/"', versions)))
            if not found:
                raise UnavailableError("No NCEI accession version")
            location = f"{NCEI}/{arc}/{accession}/{found[-1]}"
            known[accession] = location
            index.unlink(missing_ok=True)
            publish_once(index, json.dumps(known, sort_keys=True).encode())
            return location
    raise UnavailableError("Accession not found in NCEI archive listings")


def fetch(store: Store, info: Row, kind: str) -> tuple[Path, Row]:
    """Download one navigation file to G:, verifying both MD5 manifests."""
    name = f"{info['cruise']}_{kind}.geoCSV"
    size, md5 = info["files"][name]
    folder = store.root.parent.parent / "sources" / "r2r" / info["cruise"]
    path = folder / name
    receipt = folder / (name + ".json")
    if receipt.exists():
        meta = json.loads(read_metadata(receipt))
        if path.stat().st_size != size:
            raise ValueError("Changed R2R navigation file")
        return path, meta
    if store.offline:
        raise UnavailableError("R2R navigation not cached")
    base = locate(store, info["accession"]) + f"/data/0-data/{info['folder']}"
    bag = store.text(
        base + "/manifest-md5.txt", f"{info['accession']}_manifest-md5.txt"
    )
    if f"{md5}  data/{name}" not in bag.splitlines():
        raise ValueError("R2R and NCEI checksums disagree")
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / (name + ".partial")
    got_md5, sha, n = _get(f"{base}/data/{name}", stream_to=partial)
    if got_md5 != md5 or n != size:
        partial.unlink()
        raise ValueError("R2R navigation checksum mismatch")
    partial.replace(path)
    meta = dict(
        url=f"{base}/data/{name}",
        md5=md5,
        sha256=sha,
        bytes=n,
        retrieved_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    publish_once(receipt, json.dumps(meta, sort_keys=True).encode())
    return path, meta


def _rows(path: Path, header: Sequence[str]) -> Iterator[list[str]]:
    with path.open(encoding="utf-8", newline="") as f:
        lines = (line for line in f if not line.startswith("#"))
        reader = csv.reader(lines, strict=True)
        if next(reader, None) != header:
            raise ValueError("Unexpected R2R GeoCSV columns")
        yield from reader


def minute_track(path: Path) -> list[Fix]:
    """Minute samples for catalogue searches only."""
    fixes, last = [], None
    for row in _rows(path, _HEADER_1MIN):
        t = parse_utc(row[0])
        lon, lat = finite_number(row[1]), finite_number(row[2])
        if t is None or (last and t <= last):
            raise ValueError("Invalid or unordered R2R time")
        last = t
        if lon is None or lat is None:
            continue
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("Invalid R2R position")
        fixes.append(Fix(t.astimezone(UTC), lon, lat))
    return fixes


def seconds(path: Path, wanted: set[datetime]) -> dict[datetime, Any]:
    """Primary flags for requested whole seconds. Absent seconds stay absent."""
    wanted = {t.astimezone(UTC) for t in wanted}
    keys = {utc_string(t)[:19] for t in wanted}
    result, last = {}, None
    for row in _rows(path, _HEADER_BEST):
        # Trailing derived speed/course fields are sometimes absent. Only time,
        # position and NMEA quality are used.
        if not 4 <= len(row) <= len(_HEADER_BEST):
            raise ValueError("Malformed R2R row")
        if row[0][:19] not in keys and last is not None:
            # Cheap ordering check on skipped rows.
            if row[0] <= last:
                raise ValueError("Unordered R2R best-resolution time")
            last = row[0]
            continue
        if last is not None and row[0] <= last:
            raise ValueError("Unordered R2R best-resolution time")
        last = row[0]
        t = parse_utc(row[0])
        if t is None or t.astimezone(UTC) not in wanted:
            continue
        t = t.astimezone(UTC)
        whole = re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.0+)?Z", row[0])
        lon, lat = finite_number(row[1]), finite_number(row[2])
        ok = bool(whole) and lon is not None and lat is not None
        if ok and not (-180 <= lon <= 180 and -90 <= lat <= 90):  # type: ignore[operator]
            raise ValueError("Invalid R2R position")
        if t in result:
            raise ValueError("Repeated R2R second")
        result[t] = dict(
            lon=lon if ok else float("nan"),
            lat=lat if ok else float("nan"),
            flag="1" if ok and row[3] in QUALITY else "0",
        )
    return result


def source(info: Row, meta: Row) -> Row:
    return dict(
        url=meta["url"],
        sha256=meta["sha256"],
        md5=meta["md5"],
        license=LICENSE,
        primary_definition=PRIMARY,
        r2r_cruise=info["cruise"],
        cruise_doi=info["cruise_doi"],
        product_doi=info["product_doi"],
        ncei_accession=info["accession"],
        vessel_ices=info["ices"],
    )


def search(
    root: Path,
    offline: bool,
    hits_for: Callable[[list[Fix]], list[Row]],
    interval: Callable[[Row], Iterable[datetime]],
    cruises: Iterable[str] = CRUISES,
    log: Callable[[str], object] = print,
) -> Iterator[tuple[Row, str, str, Row, dict[datetime, Any]]]:
    """Yield (hit, vessel, voyage, source, fixes) for HH/HV interior slices."""
    store = Store(root, offline)
    for cruise in cruises:
        try:
            info = product(store, cruise)
            path, meta = fetch(store, info, "1min")
        except (UnavailableError, OSError) as exc:
            log(f"R2R {cruise}: skipped ({exc})")
            continue
        hits = hits_for(minute_track(path))
        log(f"R2R {cruise} {info['vessel']}: {len(hits)} HH/HV interior slices")
        if not hits:
            continue
        best, best_meta = fetch(store, info, "bestres")
        fixes = seconds(best, {t for h in hits for t in interval(h)})
        src = source(info, best_meta)
        for h in hits:
            yield h, info["vessel"], cruise, src, fixes
