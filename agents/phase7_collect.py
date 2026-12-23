"""Regional development crops inside the sealed HH/HV storage footprints."""

import argparse
import json
from collections.abc import Iterator
from typing import Any

from agents import phase5_hh
from agents.public_navigation import ROOT, _json

hh = phase5_hh

Row = dict[str, Any]

OUT = ROOT / "phase7"
PLAN = "8f9824faf647a2252ce5fa402e1b04097ad175df0c632fa25938136094c16c1d"


def adjacent(row: Row) -> Iterator[list[int]]:
    x, y, w, h = row["window"]
    if (
        w != 512
        or h != 512
        or row["split"] != "unassigned"
        or row["bands"] != ["HH", "HV"]
    ):
        raise ValueError("Unexpected parent")
    a, b, width, height = row["read_windows"][0]
    for j in range(b, b + height - 511, 512):
        for i in range(a, a + width - 511, 512):
            if abs(i - x) < 512 and abs(j - y) < 512:
                continue
            if all(
                left <= i and t <= j and i + 512 <= left + r and j + 512 <= t + s
                for left, t, r, s in row["read_windows"]
            ):
                yield [i, j, 512, 512]


def plan() -> Row:
    raw = hh.read_metadata(hh.OUTPUT / "plan.json")
    if hh.digest(json.loads(raw)) != PLAN:
        raise ValueError("Changed parent plan")
    return json.loads(raw)  # type: ignore[no-any-return]


def run(verify: bool = False) -> None:
    parent = plan()
    rows = []
    for key, expected in parent["sources"].items():
        folder, choice, receipt = hh._source(key)
        if receipt != expected:
            raise ValueError("Changed public source")
        for old in parent["windows"]:
            if old["source"] != key:
                continue
            for window in adjacent(old):
                x, y = window[:2]
                name = f"{key}_{x}_{y}.npy"
                row = dict(
                    source=key,
                    site=old["site"],
                    season=old["season"],
                    start_utc=old["start_utc"],
                    group=old["acquisition_group"],
                    window=window,
                    file=name,
                    read_windows=[],
                    tiles=[],
                )
                for idx, band in enumerate(hh._BANDS):
                    meta, cal = hh.intake._metadata(folder, choice["candidate"], band)
                    with hh.Raster(
                        folder / f"measurement/iw-{band.lower()}.tiff"
                    ) as raster:
                        tiles, ext = hh.intake._plan(raster, cal, window, meta)
                    if not tiles or not set(tiles).issubset(
                        map(tuple, old["tiles"][idx])
                    ):
                        raise ValueError("Outside approved storage")
                    row["tiles"].append(sorted(map(list, tiles)))
                    row["read_windows"].append(ext)
                target = OUT / "windows" / name
                payload = hh._crop(row, folder, choice)
                hh._save(target, payload, verify)
                rows.append(row)
        print(key, len(rows), flush=True)
    if len({r["sigma0_sha256"] for r in rows}) != len(rows) or not rows:
        raise ValueError("Missing or duplicate imagery")
    index = dict(
        parent=PLAN, windows=rows, split="development_only", bands=["HH", "HV"]
    )
    hh._save(OUT / "index.json", _json(index), verify)
    print(hh.digest(index))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    run(parser.parse_args().verify)
