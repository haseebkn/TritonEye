"""Pin a full roster before any amplitude read. Recreate images from verified tiles."""

import io
import random
import secrets
from collections.abc import Iterator, Sequence
from contextlib import ExitStack
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np

from agents import hh_hv_blind_pack as pack
from agents import phase8a_audit as audit
from agents.phase8d_collect import a, d, ds, src
from agents.phase8d_sources import metadata

Row = dict[str, Any]


def grid(origin: Sequence[int], rng: random.Random) -> Iterator[list[int]]:
    # At least 7 km between centres. Use inward offsets on scene edges.
    cells = [
        (i, j) for i, j in product(range(-5, 6), repeat=2) if max(abs(i), abs(j)) >= 2
    ]
    rng.shuffle(cells)
    for i, j in [(0, 0), *cells]:
        yield [origin[0] + i * 700 - 256, origin[1] + j * 700 - 256, 512, 512]


def plan(root: Path, g: Row, seed: str) -> tuple[list[Row], Row]:
    rng = random.Random(seed + g["acquisition_group"])
    folder, forecast = metadata(root, g, True)
    hh = a.hh
    hit = g["candidate"]
    docs, cals = zip(
        *(hh.intake._metadata(folder, hit, b) for b in hh._BANDS), strict=True
    )
    _, x, y = hh.intake._locate(*docs, hit)  # type: ignore[call-arg]
    xml = src.read_metadata(folder / "annotation/iw-hh.xml")
    when = src.parse_utc(hit["midpoint_utc"])
    ctx = a.ctx.Context(root, True)
    masie, ice = ctx.masie(when)
    nodes, waves = (
        (None, None)
        if g["acquisition_group"] == d.GROUPS[1]
        else ctx.waves(when, a._footprint_bbox(hit))
    )
    origin = [round(v) + rng.choice([-1, 1]) * rng.randint(60, 140) for v in (x, y)]
    result = []
    with ExitStack() as stack:
        rasters = [
            stack.enter_context(hh.Raster(folder / f"measurement/iw-{b}.tiff"))
            for b in ("hh", "hv")
        ]
        for ix, w in enumerate(grid(origin, rng)):
            try:
                plans = [
                    hh.intake._plan(t, c, w, doc)
                    for t, c, doc in zip(rasters, cals, docs, strict=True)
                ]
                lon, lat = hh.shore.locate(xml, w[1] + 256, w[0] + 256)
            except ValueError:
                if not ix:
                    raise
                continue
            target = None
            if not ix:
                target = src.previous.target(
                    dict(meta=dict(window=w), forecast=forecast)
                )
                d.b.require(
                    all(55 <= v <= 456 for v in target), "Forecast outside support"
                )
            hs = a.ctx.wave_at(nodes, lon, lat)
            result.append(
                dict(
                    group=g["acquisition_group"],
                    window=w,
                    target=target,
                    center_lon_lat=[lon, lat],
                    context=a.ctx.describe(masie.ice(lon, lat, 6000), hs),
                    shore_lower_bound_m=a.fast_shore_bound(lon, lat),
                    tiles=[sorted(map(list, ts)) for ts, _ in plans],
                    read_windows=[ext for _, ext in plans],
                )
            )
            if len(result) == 20:
                return result, dict(ice=ice, waves=waves)
    raise ValueError("Insufficient complete windows")


def build() -> None:
    root = ds.storage()
    seal = d.lock()
    data = d.b.read(root / "sources.json")
    groups = data["groups"]
    d.b.require(
        data["seal"] == seal
        and tuple(g["acquisition_group"] for g in groups) == d.GROUPS,
        "Wrong cohort",
    )
    seedfile = root / "seed.json"
    if not seedfile.exists():
        src.save(seedfile, secrets.token_hex(32))
    seed = d.b.read(seedfile)
    roster = []
    paths = {}
    layers = {}
    for g in groups:
        key = g["acquisition_group"]
        folder, hashes, forecast = a.source_files(root, g, True)
        d.b.require(
            hashes == g["source_sha256"]
            and d.b.digest(forecast) == d.b.digest(g["forecast"]),
            "Source drift",
        )
        rows, layers[key] = plan(root, g, seed)
        roster.extend(rows)
        paths[key] = (folder, g)
    random.Random(seed).shuffle(roster)
    src.save(
        root / "roster.json",
        dict(rows=roster, context=layers, protocol=seal, sources=d.b.digest(data)),
    )
    print("Planned 40", flush=True)
    images = {}
    seen = set()
    for ix, row in enumerate(roster, 1):
        payload = a.hh._crop(row, *paths[row["group"]])
        image = np.load(io.BytesIO(payload), allow_pickle=False)
        d.b.require(
            np.isfinite(image).all()
            and image.min() > -60
            and row["file_sha256"] not in seen,
            "Invalid or duplicate crop",
        )
        seen.add(row["file_sha256"])
        images[f"A{ix:02}"] = image
    source = root / "V8-01"
    if not source.exists():
        pack.build(images, source)
    digest = d.b.sha((source / "manifest.json").read_bytes())
    files = d.b.blind._inputs(source, digest, root / "unused")
    d.b.require(
        files == {k: src.previous._npy(v) for k, v in images.items()}
        and all(
            (source / (k + ".png")).read_bytes() == pack._preview(v)
            for k, v in images.items()
        )
        and (source / "REVIEW.md").read_bytes() == pack.REVIEW.encode(),
        "Pack drift",
    )
    terms = audit.forbidden_terms(groups) + [
        "TritonEye",
        "phase8d",
        "V8-01",
        "Amundsen",
    ]
    findings, n = audit.audit_pack(source, terms)
    d.b.require(not findings and n == 81, str(findings))
    receipt = dict(
        protocol=seal,
        manifest=digest,
        roster=d.b.sha((root / "roster.json").read_bytes()),
        entries=n,
    )
    src.save(root / "receipt.json", receipt)
    print(receipt)


if __name__ == "__main__":
    build()
