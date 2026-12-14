"""Public Amundsen Science navigation subsets for original IW HH/HV products."""

from datetime import date, timedelta
from hashlib import sha256
from http.client import HTTPSConnection
from time import sleep
from urllib.parse import urlsplit

from agents import navigation_amundsen as am
from agents.phase8a_sources import nav, parse_utc, read_metadata, utc_string
from agents.public_cache import publish_once


def subset(root, hit, offline):
    start, end = am._interval(hit)
    margin = timedelta(seconds=10)
    start -= margin
    end += margin
    url = (
        f"{am.ENDPOINT}?{','.join(am.FIELDS)}"
        f"&time%3E={utc_string(start)}&time%3C={utc_string(end)}"
    )
    cache = (
        root / "catalogue" / "amundsen" / (sha256(url.encode()).hexdigest() + ".csv")
    )
    empty = cache.with_suffix(".empty")
    if empty.exists():
        return None
    if not cache.exists() and not offline:
        parsed = urlsplit(url)
        conn = HTTPSConnection(parsed.hostname, timeout=45)
        try:
            sleep(1)
            conn.request("GET", parsed.path + "?" + parsed.query)
            response = conn.getresponse()
            data = response.read(1024**2 + 1)
            if response.status == 404 and b"no matching results" in data.lower():
                # Record the public negative answer so replays stay offline.
                publish_once(empty, data)
                return None
            if response.status != 200 or len(data) > 1024**2:
                raise ValueError(f"Amundsen source HTTP {response.status} or oversized")
            am._navigation(data, start, end)
            publish_once(cache, data)
        finally:
            conn.close()
    data = read_metadata(cache)
    samples, _ = am._navigation(data, start, end)
    if len(samples) != (end - start).seconds + 1 or any(
        gps != 1 for _, gps in samples.values()
    ):
        return None
    source = dict(
        url=url,
        sha256=sha256(data).hexdigest(),
        license="CC BY 4.0",
        primary_definition="POS MV only, GPS=1",
    )
    return samples, source


def coarse(root, start, end, offline):
    """10-minute decimated positions, used only to skip distant slices."""
    url = (
        f"{am.ENDPOINT}?time,latitude,longitude"
        f"&time%3E={start:%Y-%m-%d}T00:00:00Z&time%3C{end:%Y-%m-%d}T00:00:00Z"
        "&orderByClosest(%22time/10minutes%22)"
    )
    path = root / "catalogue" / "amundsen" / "coarse"
    path = path / (sha256(url.encode()).hexdigest() + ".csv")
    if not path.exists():
        if offline:
            raise ValueError("Amundsen coarse track not cached")
        parsed = urlsplit(url)
        conn = HTTPSConnection(parsed.hostname, timeout=120)
        try:
            conn.request("GET", parsed.path + "?" + parsed.query)
            response = conn.getresponse()
            data = response.read(16 * 1024**2)
            if response.status == 404 and b"no matching results" in data.lower():
                data = b"time,latitude,longitude\nUTC,degrees_north,degrees_east\n"
            elif response.status != 200:
                raise ValueError(f"Amundsen coarse track HTTP {response.status}")
        finally:
            conn.close()
        publish_once(path, data)
    rows = read_metadata(path, 16 * 1024**2).decode().splitlines()[2:]
    track = []
    for row in rows:
        t, lat, lon = row.split(",")
        if "NaN" not in (lat, lon):
            track.append((parse_utc(t), float(lon), float(lat)))
    return track


def near(track, record):
    """Coarse prefilter: a 10-minute fix within 20 min and ~0.5 deg of the slice."""
    start, end = am._interval(record)
    ring = record["GeoFootprint"]["coordinates"][0]
    if record["GeoFootprint"]["type"] == "MultiPolygon":
        ring = ring[0]
    lon0 = min(p[0] for p in ring) - 0.5
    lon1 = max(p[0] for p in ring) + 0.5
    lat0 = min(p[1] for p in ring) - 0.25
    lat1 = max(p[1] for p in ring) + 0.25
    lo, hi = start - timedelta(minutes=20), end + timedelta(minutes=20)
    return any(
        lo <= t <= hi and lon0 <= x <= lon1 and lat0 <= y <= lat1 for t, x, y in track
    )


def search(root, cache, area, offline, year):
    # One conservative annual voyage grouping per hull. Do not split legs.
    start = date(year, 6, 1)
    while start < date(year, 11, 1):
        end = min(start + timedelta(days=14), date(year, 11, 1))
        days = [start + timedelta(days=i) for i in range((end - start).days)]
        items, _ = nav._catalogue(nav.voyage_url(days, area), cache, None)
        track = coarse(root, start, end, offline)
        for record in nav.unique_acquisitions(
            items, footprint_validator=nav._footprint
        ):
            if (
                "_IW_GRDH_1SDH_" not in record["Name"]
                or "_COG." in record["Name"]
                or not record.get("Online")
            ):
                continue
            if not start <= am._interval(record)[0].date() < end:
                continue
            if not near(track, record):
                continue
            data = subset(root, record, offline)
            if data is None:
                continue
            samples, source = data
            state, h = am._slice(record, samples, area)
            if state != "interior":
                continue
            h["catalogue_record"] = record
            fixes = {
                t: dict(lon=f.lon, lat=f.lat, flag="1") for t, (f, _) in samples.items()
            }
            yield h, "CCGS Amundsen", f"Amundsen-{year}", source, fixes
        start = end
