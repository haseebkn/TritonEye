"""Metadata-only Arctic search. Never open measurement files during discovery."""

from datetime import date, timedelta
from collections import Counter


from agents import phase8a_amundsen as am
from agents import phase8a_sources as src

ROOT = src.ROOT.parent / "phase8d"
AREA = dict(
    type="Polygon",
    coordinates=[[[-100, 63], [-50, 63], [-50, 79], [-100, 79], [-100, 63]]],
)


def storage():
    src.storage()
    for p in (ROOT, ROOT / "catalogue", ROOT / "archive"):
        if p.resolve() != p or p.is_junction() or p.is_symlink():
            raise ValueError("Redirected storage")
    ROOT.mkdir(exist_ok=True)
    return ROOT


def discover(offline=True):
    root = storage()
    cache = src.PublicCache(root / "catalogue", offline=offline)
    counts = Counter()
    accepted = []
    for year in range(2016, 2021):
        start = date(year, 6, 1)
        while start < date(year, 11, 1):
            end = min(start + timedelta(days=14), date(year, 11, 1))
            track = am.coarse(src.ROOT, start, end, True)
            days = sorted(
                {t.date() for t, x, y in track if -100 <= x <= -50 and 63 <= y <= 79}
            )
            start = end
            if not days:
                continue
            url = src.nav.voyage_url(days, AREA)
            items, _ = src.nav._catalogue(url, cache, None)
            counts["records"] += len(items)
            for rec in src.nav.unique_acquisitions(
                items, footprint_validator=src.nav._footprint
            ):
                if (
                    "_IW_GRDH_1SDH_" not in rec["Name"]
                    or "_COG." in rec["Name"]
                    or not rec.get("Online")
                ):
                    continue
                if not am.near(track, rec):
                    continue
                counts["near"] += 1
                data = am.subset(root, rec, offline)
                if data is None:
                    counts["no_primary"] += 1
                    continue
                samples, source = data
                state, h = am.am._slice(rec, samples, AREA)
                counts[state] += 1
                if state != "interior":
                    continue
                fixes = {
                    t: dict(lon=f.lon, lat=f.lat, flag="1")
                    for t, (f, _) in samples.items()
                }
                try:
                    g = arctic(
                        dict(h, catalogue_record=rec),
                        "CCGS Amundsen",
                        f"Amundsen-{year}",
                        source,
                        fixes,
                    )
                except ValueError as exc:
                    counts[str(exc)] += 1
                    continue
                accepted.append(g)
                src.save(
                    root / "arctic_hits" / (g["candidate"]["product_id"] + ".json"), g
                )
            print(days[0], dict(counts), len(accepted), flush=True)
    report = dict(counts=dict(counts), hits=accepted)
    src.save(root / "arctic.json", report)
    return report


def arctic(hit, vessel, voyage, source, fixes):
    """Use strict north/south separation on whole scenes outside the NL projection."""
    from itertools import pairwise

    e = src.exposure
    group, ids = e._identity(hit, "HH/HV")
    footprint = hit["catalogue_record"]["GeoFootprint"]
    if footprint["type"] == "MultiPolygon" and len(footprint["coordinates"]) == 1:
        footprint = dict(type="Polygon", coordinates=footprint["coordinates"][0])
    if footprint["type"] != "Polygon" or len(footprint["coordinates"]) != 1:
        raise ValueError("Complex footprint")
    e.validate_geometry(footprint)
    areas, held, groups, summary = e._inventory(ids)
    north = max(
        y
        for poly in [*held, *(a["geometry"] for a in areas)]
        for ring in poly["coordinates"]
        for x, y in ring
    )
    x, y = hit["lon"], hit["lat"]
    if (
        group in groups
        or summary["prior_metadata_uuid_match"]
        or min(lat for lon, lat in footprint["coordinates"][0]) <= max(63, north + 1)
        or not e.covers(footprint, x, y)
        or e.boundary_distance_m(footprint, x, y)
        <= max(10000, e.proposal_radius(hit["movement_buffer_m"]))
    ):
        raise ValueError("Protected region or edge")
    times = list(src.interval(hit))
    if any(t not in fixes or fixes[t]["flag"] != "1" for t in times):
        raise ValueError("Incomplete primary fixes")
    rows = [dict(time=src.utc_string(t), **fixes[t]) for t in times]
    lon, lat = src.mastertrack.position(fixes, src.parse_utc(hit["midpoint_utc"]))
    if (
        any(
            src.mastertrack.distance_m(a["lon"], a["lat"], b["lon"], b["lat"]) > 15
            for a, b in pairwise(rows)
        )
        or src.mastertrack.distance_m(lon, lat, x, y) > hit["movement_buffer_m"]
    ):
        raise ValueError("Discontinuous fixes")
    return dict(
        candidate=hit,
        vessel_group=vessel,
        voyage=voyage,
        source=source,
        fixes=rows,
        refined=dict(lon=lon, lat=lat, midpoint_utc=hit["midpoint_utc"]),
        acquisition_group=group,
        prefix=src.hh.archive._prefix(hit["product_name"], "DH"),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true")
    discover(not parser.parse_args().online)


def metadata(root, g, offline):
    """Verify both annotations and primary forecast before staging large rasters."""
    import json

    hh = src.hh
    hit = g["candidate"]
    key, _ = src.exposure._identity(hit, "HH/HV")
    prefix = hh.archive._prefix(hit["product_name"], "DH")
    folder = root / "archive" / key / hit["product_id"]
    if (
        folder.resolve() != folder
        or not folder.is_relative_to(root)
        or prefix != g["prefix"]
    ):
        raise ValueError("Unsafe directory or prefix")
    listing = folder / "listing.json"
    if not offline and not listing.exists():
        src.save(listing, hh.archive._live(prefix))
    files = json.loads(src.read_metadata(listing))
    hh.archive._validate(prefix, files)
    hashes = {}
    for name, (size, tag) in sorted(files.items()):
        if not name.startswith("annotation/"):
            continue
        item = hh.intake.Measurement(name, size, tag)
        if not offline:
            hh.intake._stage(folder, prefix, item, None)
        hashes[name] = hh.intake._local(folder / name, item)
    annotations = {
        k: hashes[k] for k in ("annotation/iw-hh.xml", "annotation/iw-hv.xml")
    }
    forecast = src.previous.track.forecast(
        g, g["fixes"], annotations, folder, track_sha256=g["source"]["sha256"]
    )
    return folder, forecast
