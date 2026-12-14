"""Collect and independently replay frozen validation groups on Google Drive."""

import argparse
import contextlib
import functools
import hashlib
import io
import json
import math
import random
import secrets
import shutil
import struct
from collections import Counter
from contextlib import ExitStack
from itertools import product
from pathlib import Path

import numpy as np

from agents import phase8a_context as ctx
from agents import phase8a_sources as src
from agents.phase8a_sources import hh, p, previous, read_metadata, save

SPACE_DRIVES = ("C:/", "G:/")
MIN_FREE = 8 * 1024**3
ROLES = ["track"] + ["background"] * 4 + ["challenge"] * 3
MINIMUM = 15


def counts(entries):
    return dict(
        passes=len({src.orbit(r["acquisition_group"]) for r in entries}),
        vessels=len({r["vessel_group"].casefold() for r in entries}),
        voyages=len(
            {(r["vessel_group"].casefold(), r["voyage"].casefold()) for r in entries}
        ),
    )


def sufficient(entries):
    c = counts(entries)
    return c["passes"] >= MINIMUM and min(c["vessels"], c["voyages"]) >= 5


def order(entries, seed):
    remaining = sorted(entries, key=lambda g: p.digest([seed, g]))
    vessels = Counter()
    voyages = Counter()
    while remaining:

        def priority(g):
            v = g["vessel_group"].casefold()
            return vessels[v], voyages[v, g["voyage"].casefold()]

        entry = min(remaining, key=priority)
        remaining.remove(entry)
        v = entry["vessel_group"].casefold()
        vessels[v] += 1
        voyages[v, entry["voyage"].casefold()] += 1
        yield entry


def source_files(root, g, offline):
    if (
        src.exposure._identity(g["candidate"], "HH/HV")[0] != g["acquisition_group"]
        or hh.archive._prefix(g["candidate"]["product_name"], "DH") != g["prefix"]
    ):
        raise ValueError("Unexpected source identity")
    folder = root / "archive" / g["acquisition_group"] / g["candidate"]["product_id"]
    if folder.resolve() != folder or not folder.is_relative_to(root):
        raise ValueError("Redirected source directory")
    prefix = g["prefix"]
    listing = folder / "listing.json"
    if not listing.exists() and not offline:
        save(listing, hh.archive._live(prefix))
    files = json.loads(read_metadata(listing))
    hh.archive._validate(prefix, files)
    hashes = {}
    for name, (size, tag) in sorted(files.items()):
        if len(tag) != 32:
            raise ValueError("Single-part archive checksum required")
        item = hh.intake.Measurement(name, size, tag)
        if not offline and not (folder / name).exists():
            hh.intake._stage(folder, prefix, item, None)
        hashes[name] = hh.intake._local(folder / name, item)
    annotations = {
        k: hashes[k] for k in ("annotation/iw-hh.xml", "annotation/iw-hv.xml")
    }
    forecast = previous.track.forecast(
        g, g["fixes"], annotations, folder, track_sha256=g["source"]["sha256"]
    )
    return folder, hashes, forecast


def separated(point, radius, prior):
    return all(math.dist(point, xy) > radius + r + hh._GUARD_M for xy, r in prior)


@functools.cache
def _envelopes():
    """Land-polygon envelopes, verified and parsed exactly as the screen does.

    Repeats every navigation_water._shore_bound check (path, CRS and polygon
    hashes, header, record order, shape type, sizes, ranges and record count),
    once per process instead of once per call. The array is read-only.
    """
    from agents import navigation_water as nw

    land, prj = nw._LAND, nw._LAND.with_suffix(".prj")
    if any(q.resolve() != q for q in (land, prj)):
        raise ValueError("Unexpected shoreline reference path")
    if hashlib.sha256(prj.read_bytes()).hexdigest() != nw._PRJ_SHA:
        raise ValueError("Unverified shoreline CRS")
    data = land.read_bytes()
    if hashlib.sha256(data).hexdigest() != nw._LAND_SHA:
        raise ValueError("Unverified shoreline polygons")
    if (
        len(data) < 100
        or struct.unpack_from(">i", data)[0] != 9994
        or 2 * struct.unpack_from(">i", data, 24)[0] != len(data)
        or struct.unpack_from("<2i", data, 28) != (1000, 5)
    ):
        raise ValueError("Malformed polygon shapefile")
    boxes = np.empty((nw._POLYGONS, 4))
    offset = 100
    for expected in range(1, nw._POLYGONS + 1):
        if offset + 52 > len(data):
            raise ValueError("Truncated shoreline polygons")
        index, words = struct.unpack_from(">2i", data, offset)
        kind, w, s_, e, n, parts, points = struct.unpack_from(
            "<i4d2i", data, offset + 8
        )
        if not (
            index == expected
            and kind == 5
            and 2 * words == 44 + 4 * parts + 16 * points
            and points >= 4 * parts > 0
            and -180 <= w <= e <= 180
            and -90 <= s_ <= n <= 90
        ):
            raise ValueError("Malformed shoreline polygon")
        boxes[expected - 1] = (w, s_, e, n)
        offset += 8 + 2 * words
    if offset != len(data):
        raise ValueError("Unexpected shoreline record count")
    boxes.flags.writeable = False
    return boxes


def nearest_envelope_bound(boxes, lon, lat):
    """floor(min navigation_water._bound(lon, lat, *box)) over all boxes.

    A vectorized copy of _bound ranks the boxes. Every box within 1 m of the
    vectorized minimum is then recomputed with the original scalar _bound, so
    float differences between numpy and math (far below 1 m) cannot change
    the result.
    """
    from agents import navigation_water as nw

    w, s_, e, n = np.asarray(boxes, dtype=float).T
    a, b = np.abs(lon - w), np.abs(lon - e)
    dx = np.where(
        (w <= lon) & (lon <= e),
        0.0,
        np.minimum(np.minimum(a, b), np.minimum(360 - a, 360 - b)),
    )
    dy = np.maximum(0.0, np.maximum(s_ - lat, lat - n))
    h = np.sin(np.radians(dy) / 2) ** 2 + (
        math.cos(math.radians(lat))
        * np.cos(np.radians(np.maximum(np.abs(s_), np.abs(n))))
        * np.sin(np.radians(dx) / 2) ** 2
    )
    d = 2 * 6_300_000 * np.arcsin(np.sqrt(np.minimum(1.0, h)))
    near = np.flatnonzero(d <= d.min() + 1.0)
    return math.floor(min(nw._bound(lon, lat, *map(float, boxes[i])) for i in near))


@functools.cache
def fast_shore_bound(lon, lat):
    """Same value as navigation_water._shore_bound(lon, lat), much faster."""
    return nearest_envelope_bound(_envelopes(), lon, lat)


@contextlib.contextmanager
def fast_shoreline():
    from agents import navigation_water as nw

    original = nw._shore_bound
    nw._shore_bound = fast_shore_bound
    try:
        yield
    finally:
        nw._shore_bound = original


STRATA = {
    "coast": ("coast", "ice", "rough_water", "incidence", "open_water"),
    "ice_or_rough": ("ice", "rough_water", "incidence", "open_water"),
    "incidence": ("incidence", "open_water"),
}


def _footprint_bbox(hit):
    geom = hit["catalogue_record"]["GeoFootprint"]
    ring = (
        geom["coordinates"][0]
        if geom["type"] == "Polygon"
        else geom["coordinates"][0][0]
    )
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    return min(lons), min(lats), max(lons), max(lats)


def windows(g, folder, forecast, prior, seed, traffic, context=None):
    """Plan on grids and external maps only. Never read image amplitudes here.

    Slots: one offset track window, three challenge windows chosen by the
    fixed stratum order in STRATA from external layers and acquisition
    metadata, then four seeded offshore backgrounds from the remaining cells.
    """
    hit = g["candidate"]
    rng = random.Random(p.digest([seed, g["acquisition_group"]]))
    xml = read_metadata(folder / "annotation/iw-hh.xml")
    docs, cals = zip(
        *(hh.intake._metadata(folder, hit, b) for b in hh._BANDS), strict=True
    )
    _, x, y = hh.intake._locate(*docs, hit)
    dx, dy = 0, 0
    while max(abs(dx), abs(dy)) < 60:
        dx, dy = rng.randint(-150, 150), rng.randint(-150, 150)
    origin = (round(x) + dx, round(y) + dy)
    # Separate, shuffled grid cells. The centre is reserved for the offset track.
    cells = [
        (i, j)
        for i, j in product(range(-6, 7), repeat=2)
        if 2 <= max(abs(i), abs(j)) <= 6
    ]
    rng.shuffle(cells)
    grid = [origin] + [(origin[0] + i * 640, origin[1] + j * 640) for i, j in cells]
    angle_grid = {
        (int(pt.findtext("line")), int(pt.findtext("pixel"))): float(
            pt.findtext("incidenceAngle")
        )
        for pt in hh.intake._xml(folder / "annotation/iw-hh.xml").findall(
            ".//geolocationGridPoint"
        )
    }

    def angle(cx, cy):
        return min(
            angle_grid.items(),
            key=lambda item: (item[0][0] - cy) ** 2 + (item[0][1] - cx) ** 2,
        )[1]

    reference = angle(*origin)
    layers = dict(ice=None, waves=None)
    masie = nodes = None
    if context is not None:
        when = src.parse_utc(hit["midpoint_utc"])
        masie, layers["ice"] = context.masie(when)
        nodes, layers["waves"] = context.waves(when, _footprint_bbox(hit))
    evaluated = {}
    failures = Counter()
    with ExitStack() as stack:
        stack.enter_context(fast_shoreline())
        rasters = [
            stack.enter_context(hh.Raster(folder / f"measurement/iw-{b}.tiff"))
            for b in ("hh", "hv")
        ]

        def evaluate(ix):
            if ix in evaluated:
                return evaluated[ix]
            cx, cy = grid[ix]
            try:
                point = hh.shore.locate(xml, cy, cx)
                xy = hh._xy(*point)
                if not separated(xy, 0, prior):
                    raise ValueError("prior clearance")
                if ix and any(math.dist(xy, t) < 8000 for t in traffic):
                    raise ValueError("known track")
                choice = dict(g, candidate=dict(hit, lon=point[0], lat=point[1]))
                doc, _, _ = hh.intake._locate(*docs, choice["candidate"])
                window = [cx - 256, cy - 256, 512, 512]
                plans = [
                    hh.intake._plan(t, c, window, doc)
                    for t, c in zip(rasters, cals, strict=True)
                ]
                radius = max(hh._extent_m(ext, doc, xy) for _, ext in plans)
                if not separated(xy, radius, prior):
                    raise ValueError("storage clearance")
                guard = hh.intake._spatial_guard(
                    choice, radius, hh._extent_m(window, doc, xy)
                )
                if guard["dependent_groups"]:
                    raise ValueError("other navigation proposal")
                water = hh.check_water(*point, 6000)
                if not ix:
                    if not water["water_eligible"]:
                        raise ValueError("offshore screen")
                    tx, ty = previous.target(
                        dict(meta=dict(window=window), forecast=forecast)
                    )
                    if not all(55 <= a <= 456 for a in (tx, ty)):
                        raise ValueError("Track forecast outside sensitivity support")
                centre = hh.check_water(*point, 1000)
                external = None
                if masie is not None:
                    hs = ctx.wave_at(nodes, *point) if nodes is not None else None
                    external = ctx.describe(masie.ice(*point, 6000), hs)
                row = dict(
                    center_lon_lat=list(point),
                    window=window,
                    guard=guard,
                    water=water,
                    centre_water_1km=centre["window_shore_clearance_lower_bound_m"] > 0,
                    external=external,
                    local_grid_incidence_deg=angle(cx, cy),
                    tiles=[sorted(map(list, ts)) for ts, _ in plans],
                    read_windows=[ext for _, ext in plans],
                    verified_empty=None,
                )
            except ValueError as exc:
                if not ix:
                    raise
                failures[str(exc)] += 1
                row = None
            evaluated[ix] = row
            return row

        def matches(stratum, row):
            ext = row["external"] or {}
            if stratum == "coast":
                return (
                    not row["water"]["water_eligible"]
                    and row["water"]["fixed_reference_clear"]
                    and row["centre_water_1km"]
                )
            if stratum == "ice":
                return bool(ext.get("ice"))
            if stratum == "rough_water":
                return bool(ext.get("rough_water"))
            if stratum == "open_water":
                return row["water"]["water_eligible"]
            raise ValueError(stratum)

        used = {0}
        track = evaluate(0)
        chosen = []
        for requested in ("coast", "ice_or_rough", "incidence"):
            pick = None
            for stratum in STRATA[requested]:
                if stratum == "incidence":
                    order_ix = sorted(
                        (i for i in range(1, len(grid)) if i not in used),
                        key=lambda i: (-abs(angle(*grid[i]) - reference), i),
                    )
                    for i in order_ix:
                        if evaluate(i) is not None:
                            pick = (i, stratum)
                            break
                else:
                    for i in range(1, len(grid)):
                        if i not in used and evaluate(i) is not None:
                            if matches(stratum, evaluated[i]):
                                pick = (i, stratum)
                                break
                if pick:
                    break
            if pick is None:
                raise ValueError(f"No challenge cell: {dict(failures)}")
            used.add(pick[0])
            chosen.append((requested, pick))
        backgrounds = []
        for i in range(1, len(grid)):
            if len(backgrounds) == 4:
                break
            if i not in used and evaluate(i) is not None:
                if evaluated[i]["water"]["water_eligible"]:
                    used.add(i)
                    backgrounds.append(i)
    if len(backgrounds) != 4:
        raise ValueError(f"Only {len(backgrounds)} backgrounds: {dict(failures)}")

    def context_label(row):
        if row["water"]["water_eligible"]:
            return "open_water"
        if not row["water"]["fixed_reference_clear"]:
            return "infrastructure_proximity"
        if row["water"]["window_shore_clearance_lower_bound_m"] == 0:
            return "coastal_candidate"
        return "mixed_or_unconfirmed"

    rows = [dict(track, role="track", requested="track", stratum="track")]
    rows += [
        dict(
            evaluated[i],
            role="background",
            requested="background",
            stratum="background",
        )
        for i in backgrounds
    ]
    rows += [
        dict(evaluated[i], role="challenge", requested=req, stratum=stratum)
        for req, (i, stratum) in chosen
    ]
    for r in rows:
        r["context"] = context_label(r)
        r["layers"] = layers
    return rows


def fingerprint():
    return {
        Path(m.__file__).stem: previous._source_sha256(m)
        for m in (previous.ranking, previous.ranking.old, p.generator)
    }


def select(root, pool, points, seed, target, offline, rejected, context=None):
    prior = [(point, 20000) for point in points]
    accepted = []
    orbits = set()
    for g in order(pool, seed):
        key = g["acquisition_group"]
        if src.orbit(key) in orbits:
            continue
        low = [d for d in SPACE_DRIVES if shutil.disk_usage(d).free < MIN_FREE]
        if low:
            # Drive for desktop caches uploads on C:. Stop rather than fill it.
            rejected.append(dict(group=key, status=f"stopped: low space on {low}"))
            print("Stopping collection: low free space on", low, flush=True)
            break
        try:
            folder, hashes, forecast = source_files(root, g, offline)
            traffic = [
                previous.center(other)
                for other in pool
                if src.orbit(other["acquisition_group"]) == src.orbit(key)
            ]
            rows = windows(g, folder, forecast, prior, seed, traffic, context)
        except ValueError as exc:
            rejected.append(dict(group=key, status=str(exc)))
            continue
        prior.extend(
            (hh._xy(*w["center_lon_lat"]), w["guard"]["read_bound_m"]) for w in rows
        )
        orbits.add(src.orbit(key))
        accepted.append(
            dict(**g, source_sha256=hashes, forecast=forecast, windows=rows)
        )
        print("Planned", counts(accepted), flush=True)
        if len(accepted) >= target:
            break
    return accepted


def verify_roster(entries):
    if (
        not sufficient(entries)
        or counts(entries)["passes"] != len(entries)
        or len(entries) > 25
    ):
        raise ValueError("Pass or diversity requirements unmet")
    for g in entries:
        rows = g["windows"]
        if [r["role"] for r in rows] != ROLES or any(
            r["verified_empty"] is not None for r in rows
        ):
            raise ValueError("Bad roles or unverified truth claim")
        for i, r in enumerate(rows):
            if r["role"] != "challenge" and not r["water"]["water_eligible"]:
                raise ValueError("Missing offshore clearance")
            x, y, w, h = r["window"]
            if (w, h) != (512, 512) or any(
                abs(x - b["window"][0]) < 512 and abs(y - b["window"][1]) < 512
                for b in rows[:i]
            ):
                raise ValueError("Invalid or overlapping window")


def replay_context(root, g):
    """Re-read every external context file offline and recompute the strata."""
    layers = g["windows"][0].get("layers") or {}
    if layers.get("ice") is None:
        return
    context = ctx.Context(root, True)
    when = src.parse_utc(g["candidate"]["midpoint_utc"])
    masie, ice = context.masie(when)
    nodes, waves = context.waves(when, _footprint_bbox(g["candidate"]))
    if ice["sha256"] != layers["ice"]["sha256"] or (waves or {}).get("sha256") != (
        layers["waves"] or {}
    ).get("sha256"):
        raise ValueError("Changed external context")
    for w in g["windows"]:
        hs = ctx.wave_at(nodes, *w["center_lon_lat"])
        if ctx.describe(masie.ice(*w["center_lon_lat"], 6000), hs) != w["external"]:
            raise ValueError("External context replay mismatch")


def materialize(root, run, entries, seed, prior_hashes):
    verify_roster(entries)
    seen = set(prior_hashes)
    mapping = []
    for i, g in enumerate(entries, 1):
        folder, hashes, forecast = source_files(root, g, True)
        if hashes != g["source_sha256"] or p.digest(forecast) != p.digest(
            g["forecast"]
        ):
            raise ValueError("Changed sources or forecast")
        replay_context(root, g)
        for j, w in enumerate(g["windows"]):
            row = dict(w)
            payload = hh._crop(row, folder, g)
            if {row["file_sha256"], row["sigma0_sha256"]} & seen:
                raise ValueError("Duplicate or previously exposed crop")
            seen.update((row["file_sha256"], row["sigma0_sha256"]))
            image = np.load(io.BytesIO(payload), allow_pickle=False)
            peaks = previous.ranking.rerank(image)
            if hh._crop(dict(w), folder, g) != payload:
                raise ValueError("Offline crop replay mismatch")
            token = f"{i:02d}-{j}"
            save(run / "predictions" / (token + ".json"), dict(row=row, peaks=peaks))
            mapping.append(
                dict(
                    token=token,
                    group=g["acquisition_group"],
                    sha256=row["file_sha256"],
                    predictions=p.digest(peaks),
                )
            )
        if i % 5 == 0 or i == len(entries):
            save(
                run / f"batch-{i:02d}.json",
                dict(
                    **counts(entries[:i]),
                    windows=len(mapping),
                    backgrounds=4 * i,
                    contexts=Counter(
                        w["context"] for e in entries[:i] for w in e["windows"]
                    ),
                ),
            )
    mapping.sort(key=lambda m: p.digest([seed, m["token"]]))
    save(run / "private.json", mapping)
    by_group = {g["acquisition_group"]: g for g in entries}
    seals = []
    for start in range(0, len(mapping), 40):
        images = {}
        folder = run / "packs" / f"V7-{start // 40 + 1:02d}"
        for idx, m in enumerate(mapping[start : start + 40], 1):
            g = by_group[m["group"]]
            path = root / "archive" / m["group"] / g["candidate"]["product_id"]
            payload = hh._crop(
                dict(g["windows"][int(m["token"].split("-")[1])]), path, g
            )
            if hashlib.sha256(payload).hexdigest() != m["sha256"]:
                raise ValueError("Changed crop")
            images[f"A{idx:02d}"] = np.load(io.BytesIO(payload), allow_pickle=False)
        if not folder.exists():
            p.phase6.pack.build(images, folder)
        digest = hashlib.sha256(read_metadata(folder / "manifest.json")).hexdigest()
        files = previous.ranking.old.v4.blind._inputs(folder, digest, run / "external")
        if (
            files != {k: previous._npy(a) for k, a in images.items()}
            or any(
                read_metadata(folder / (k + ".png")) != p.phase6.pack._preview(a)
                for k, a in images.items()
            )
            or read_metadata(folder / "REVIEW.md") != p.phase6.pack.REVIEW.encode()
        ):
            raise ValueError("Anonymous pack replay mismatch")
        seals.append(digest)
    return dict(
        **counts(entries),
        windows=len(mapping),
        backgrounds=len(entries) * 4,
        packs=seals,
        private_sha256=p.digest(mapping),
        labels_admitted=0,
        verified_empty=0,
    )


def run(action, target=20, years=()):
    if action == "inventory":
        rows = src.screen(*src.prior())
        print(json.dumps(dict(**src.summary(rows), groups_checked=rows), indent=2))
        return
    if action == "local":
        pool, rejected, _ = src.discover()
        print(
            counts(pool),
            [(g["voyage"], len(g["fixes"])) for g in pool],
            len(rejected),
            "excluded",
        )
        return
    root = src.storage()
    if not 15 <= target <= 25:
        raise ValueError("Expected 15-25 passes")
    if action == "verify":
        path = root / "validation" / "current.json"
        study = json.loads(read_metadata(path))
    else:
        pool, rejected, points = src.resilient(
            lambda: src.discover(root, offline=False, years=years)
        )
        inventory = dict(
            pool=pool, rejected=rejected, target=target, ranking=fingerprint()
        )
        run_dir = root / "validation" / p.digest(inventory)
        save(run_dir / "inventory.json", inventory)
        print("Navigation coverage", counts(pool))
        if action == "discover" or not sufficient(pool):
            return action == "discover"
        path = root / "validation" / "current.json"
        if path.exists():
            raise ValueError("Roster already sealed. Use verify.")
        seedfile = run_dir / "seed.json"
        if not seedfile.exists():
            save(seedfile, secrets.token_hex(32))
        seed = json.loads(read_metadata(seedfile))
        exclusions = rejected.copy()
        entries = select(
            root,
            pool,
            points,
            seed,
            target,
            False,
            exclusions,
            ctx.Context(root, False),
        )
        study = dict(
            seed=seed,
            entries=entries,
            ranking=fingerprint(),
            inventory=p.digest(inventory),
            exclusions=exclusions,
        )
        save(run_dir / ("roster-" + p.digest(study) + ".json"), study)
        verify_roster(entries)
        save(path, study)
    if study["ranking"] != fingerprint():
        raise ValueError("Frozen ranking changed")
    run_dir = root / "validation" / study["inventory"]
    if (
        run_dir.resolve() != run_dir
        or run_dir.parent != root / "validation"
        or len(study["inventory"]) != 64
    ):
        raise ValueError("Unexpected inventory path")
    if read_metadata(
        run_dir / ("roster-" + p.digest(study) + ".json")
    ) != src.nav._json(study):
        raise ValueError("Changed sealed roster")
    p.phase5._checked(run_dir / "inventory.json", study["inventory"])
    prior = previous.prior_inputs(Path("D:/workspace/SAR-Blind-V7"))
    report = materialize(root, run_dir, study["entries"], study["seed"], prior)
    report["roster_sha256"] = p.digest(study)
    save(run_dir / "receipt.json", report)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("inventory", "local", "discover", "collect", "verify")
    )
    parser.add_argument("--target", type=int, default=20)
    parser.add_argument(
        "--amundsen", type=int, nargs="+", choices=range(2015, 2026), default=[]
    )
    args = parser.parse_args()
    if run(args.action, args.target, args.amundsen) is False:
        raise SystemExit("Insufficient tracks. No imagery requested.")
