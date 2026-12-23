"""Verified regional development imagery and anonymous review handoff."""

import argparse
import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

from agents import phase75 as study
from agents.phase75 import OUT, hh, p

Row = dict[str, Any]
Array = np.ndarray[Any, Any]

PREFIX = (
    "GRD/2023/12/2/IW/DH/"
    "S1A_IW_GRDH_1SDH_20231202T095556_20231202T095621_051474_063678_FC3E/"
)
OBJECTS = """\
annotation/calibration/calibration-iw-hh.xml 1019532 0d9dd0122a2a27ac6c4d2e4f05f53c60
annotation/calibration/calibration-iw-hv.xml 1019532 217ee8b9949ade15cedde190ff247c44
annotation/iw-hh.xml 1762100 68e47289fecaae5b43e6f9809eb51613
annotation/iw-hv.xml 1763179 1c96131088f69c67f8dcc18d2449e06e
measurement/iw-hh.tiff 551113872 7a01f6da57aadb781485c1aeccc2683d
measurement/iw-hv.tiff 425314644 97e12c0c143999b024ce8aec410fa32e"""
SOURCE = OUT / "MSM123"


def stage(folder: Path | None = None, download: bool = False) -> dict[str, str]:
    hashes = {}
    for line in reversed(OBJECTS.splitlines()):
        key, size, etag = line.split()
        item = hh.intake.Measurement(key, int(size), etag)
        path = SOURCE / key
        if not path.exists():
            if folder is not None and (folder / Path(key).name).is_file():
                hh.intake._stage(SOURCE, PREFIX, item, folder / Path(key).name)
            elif download:
                hh.intake._stage(SOURCE, PREFIX, item, None)
            else:
                continue
        hashes[key] = hh.intake._local(path, item)
    return hashes


def parents() -> Iterator[tuple[Path, Row, Row]]:
    receipt = hh.intake.audit("M184")
    if receipt["missing"]:
        raise ValueError("Missing M184 source")
    choice = hh.intake._selection("M184", hh.intake._manifest("M184")[0])
    root = study.check.INTAKE
    meta = p.phase5._checked(
        root / "runs" / study.check.SOURCE / "private.json",
        "6123f08eb6c5851066b592ea1c0160fe1d44e8b320c269696cbcb84ab7e0806a",
    )
    yield root, choice, meta
    meta, _ = hh.fresh.prepare("ocean")
    yield hh.fresh.OUTPUT / "ocean", hh.fresh._selection("ocean"), meta


def adjacent() -> Iterator[tuple[Row, Array]]:
    for root, choice, parent in parents():
        for window in p.collect.adjacent(
            dict(parent, split="unassigned", bands=list(hh._BANDS))
        ):
            row = dict(
                window=window,
                tiles=[],
                read_windows=[],
                group=choice["candidate"]["acquisition_group"],
            )
            for b in hh._BANDS:
                doc, cal = hh.intake._metadata(root, choice["candidate"], b)
                with hh.Raster(root / f"measurement/iw-{b.lower()}.tiff") as raster:
                    tiles, ext = hh.intake._plan(raster, cal, window, doc)
                if ext != parent["read_windows"][len(row["tiles"])]:
                    i, j, w, h = ext
                    a, t, r, s = parent["read_windows"][len(row["tiles"])]
                    if not (a <= i and t <= j and i + w <= a + r and j + h <= t + s):
                        raise ValueError("Outside parent read")
                row["read_windows"].append(ext)
                row["tiles"].append(sorted(map(list, tiles)))
            payload = hh._crop(row, root, choice)
            yield row, np.load(io.BytesIO(payload), allow_pickle=False)


def build(folder: Path, verify: bool = False) -> None:
    pairs = sorted(adjacent(), key=lambda pair: pair[0]["file_sha256"])
    hashes = {r["file_sha256"] for r, _ in pairs}
    if (
        not pairs
        or len(hashes) != len(pairs)
        or hashes.intersection(r["file_sha256"] for r, _ in p.records())
    ):
        raise ValueError("Missing or reused imagery")
    images = {f"A{i:02d}": a for i, (_, a) in enumerate(pairs, 1)}
    private = {
        k: dict(source=r, ranking=study.rank(a))
        for k, (r, a) in zip(images, pairs, strict=True)
    }
    hh._save(OUT / "blind.json", p._json(private), verify)
    if verify:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            other = Path(tmp) / "check"
            seal = p.phase6.pack.build(images, other)
            for path in other.iterdir():
                if path.read_bytes() != (folder / path.name).read_bytes():
                    raise ValueError("Changed review input")
    else:
        seal = p.phase6.pack.build(images, folder)
    report = dict(
        manifest=seal,
        private_sha256=p.digest(private),
        windows=len(images),
        scope="adjacent development crops from previously sampled M184 acquisitions",
        labels_admitted=0,
    )
    hh._save(p.phase5.EVIDENCE / "phase75_blind.json", p._json(report), verify)
    print(report)


def compare(folder: Path) -> None:
    receipt = json.loads(p.phase5._read(p.phase5.EVIDENCE / "phase75_blind.json"))
    private = p.phase5._checked(OUT / "blind.json", receipt["private_sha256"])
    returned = p.phase6.blind.load_review(folder, receipt["manifest"])
    if {k: v["source_sha256"] for k, v in returned.items()} != {
        k: r["source"]["file_sha256"] for k, r in private.items()
    }:
        raise ValueError("Blind source mismatch")
    result = {
        mode: p.phase6.compare(
            returned, {k: study.points(r["ranking"], flag) for k, r in private.items()}
        )
        for mode, flag in (("baseline", False), ("priority", True))
    }
    hh._save(p.phase5.EVIDENCE / "phase75_agreement.json", p._json(result), False)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["build", "verify", "compare", "stage", "download"]
    )
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.action in ("stage", "download"):
        print(stage(args.folder, args.action == "download"))
    elif args.action == "compare":
        compare(args.folder)
    else:
        build(args.folder, args.action == "verify")
