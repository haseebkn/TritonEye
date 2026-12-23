"""Acquire only the two pinned passes, on the mounted Drive."""

import shutil
from typing import Any

from agents import phase8a, phase8d, phase8d_sources
from agents.phase8d_sources import src as src

a = phase8a
d = phase8d
ds = phase8d_sources

Row = dict[str, Any]


def acquire(online: bool) -> list[Row]:
    seal = d.lock()
    root = ds.storage()
    report = ds.discover(True)
    old = d.b.read(src.ROOT / "validation/current.json")["entries"]
    known = {src.orbit(g["acquisition_group"]) for g in old}
    known.update(src.orbit(k) for k in src.prior()[1])
    known.update(src.orbit(p.name) for p in (src.ROOT / "archive").iterdir())
    groups = []
    for key in d.GROUPS:
        (g,) = [g for g in report["hits"] if g["acquisition_group"] == key]
        if (
            src.orbit(key) in known
            or g["voyage"] != "Amundsen-2017"
            or any(h["voyage"] == g["voyage"] for h in old)
        ):
            raise ValueError("Previous exposure")
        known.add(src.orbit(key))
        folder, forecast = ds.metadata(root, g, True)
        if any(
            shutil.disk_usage(p).free < a.MIN_FREE + 2 * 1024**3 for p in a.SPACE_DRIVES
        ):
            raise ValueError("Insufficient space for staging")
        print("Staging", key, flush=True)
        path, hashes, check = a.source_files(root, g, not online)
        if folder != path or forecast != check:
            raise ValueError("Forecast drift")
        groups.append(dict(**g, forecast=forecast, source_sha256=hashes))
        print("Verified", key, flush=True)
    src.save(root / "sources.json", dict(seal=seal, groups=groups))
    return groups


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true")
    acquire(parser.parse_args().online)
