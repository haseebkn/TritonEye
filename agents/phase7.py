"""NL development study. No test data, model fitting or operational decisions."""

import argparse
import hashlib
import io
import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

from agents import (
    hh_hv_candidates,
    phase7_analysis,
    phase7_collect,
)
from agents import (
    hh_hv_clutter as clutter,
)
from agents import (
    phase5 as phase5,
)
from agents import (
    phase6 as phase6,
)
from agents.artifacts import digest as digest
from agents.public_navigation import _json as _json

generator = hh_hv_candidates

analysis = phase7_analysis
collect = phase7_collect

Row = dict[str, Any]
Array = np.ndarray[Any, Any]

hh = collect.hh
OUT = collect.OUT
INDEX = "c3f8b308d459a04398efc47277fe91994ea85fe1293e88a483574ddcd4c910dc"
OLD = "b4e15ce284dfc8366aec89f1f8fef1b30af183b9f35b5e2505f978157c8c5552"
BLIND_SHA = "2c420731a1081f96269b41b6e470136849baafdb704d039e13d95904c9906670"
ADMITTED: dict[str, str] = {}


def load(path: Path, sha: str) -> bytes:
    body = phase5._read(path)
    if hashlib.sha256(body).hexdigest() != sha:
        raise ValueError("Changed Phase 7 input")
    return body


def records() -> Iterator[tuple[Row, Path]]:
    new = phase5._checked(OUT / "index.json", INDEX)["windows"]
    old = phase5._checked(hh.OUTPUT / "private.json", OLD)["windows"]
    for r in new:
        yield r, OUT / "windows"
    for r in old:
        yield dict(r, group=r["acquisition_group"]), hh.OUTPUT


def image(row: Row, folder: Path) -> Array:
    data = load(folder / row["file"], row["file_sha256"])
    return np.load(io.BytesIO(data), allow_pickle=False)  # type: ignore[no-any-return]


def pack(folder: Path, review: bool = False) -> Row:
    # One per source and anchor, ordered by content hash before detection.
    selected: dict[tuple[str, str], tuple[Row, Path]] = {}
    for r, root in sorted(records(), key=lambda pair: pair[0]["file_sha256"]):
        if root == OUT / "windows":
            selected.setdefault((r["source"], r["site"]), (r, root))
    rows = {f"A{i:02d}": v for i, v in enumerate(selected.values(), 1)}
    mapping = {k: r["file_sha256"] for k, (r, _) in rows.items()}
    path = OUT / "blind.json"
    if not review:
        seal = phase6.pack.build({k: image(*v) for k, v in rows.items()}, folder)
        hh._save(path, _json(dict(manifest=seal, mapping=mapping)), False)
        return dict(manifest=seal, windows=len(rows))
    saved = json.loads(phase5._read(path))
    if saved["manifest"] != BLIND_SHA:
        raise ValueError("Changed V4 receipt")
    returned = phase6.blind.load_review(folder, BLIND_SHA)
    if mapping != saved["mapping"] or mapping != {
        k: r["source_sha256"] for k, r in returned.items()
    }:
        raise ValueError("Blind source mismatch")
    private = phase5._checked(
        OUT / "analysis.json",
        json.loads(phase5._read(phase5.EVIDENCE / "phase7.json"))["analysis_sha256"],
    )
    return {
        mode: phase6.compare(
            returned,
            {
                k: [
                    tuple(x)
                    for x in next(
                        r[mode] for r in private["rows"] if r["file_sha256"] == h
                    )
                ]
                for k, h in mapping.items()
            },
        )
        for mode in ("raw", "retained")
    }


def prior() -> Row:
    a = json.loads(
        load(
            phase5.EVIDENCE / "navigation_motion_20261212.json",
            "913e7d3fd29242cefde8d63705e4515d094e0637968104b7fc33b42442104088",
        )
    )
    b = json.loads(
        load(
            phase5.EVIDENCE / "m184_validation_20261212.json",
            "64fa213975042f61550f1e88926124b947316a740eb6a9ef68fba86377b9a037",
        )
    )
    return dict(
        MSM123=a["original_peak"]["compensated_m"],
        M184=b["comparison"]["unique_peak_offset"]["compensated_m"],
    )


def analyse() -> Row:
    parent = collect.plan()
    settings = generator.frozen_settings()[0]
    rows = []
    coords = []
    xml = {}
    for key, meta in parent["sources"].items():
        root = hh.repeats.OUTPUT if key in hh.repeats.SITES else hh.fresh.OUTPUT
        name = "annotation/iw-hh.xml"
        xml[key] = load(root / key / name, meta["source_sha256"][name])
    for r, folder in records():
        a = image(r, folder)
        peaks, stats = generator.generate(
            a, polarizations=("HH", "HV"), settings=settings
        )
        if stats["evaluated_pixels"] != 452**2:
            raise ValueError("Incomplete support")
        x, y = r["window"][:2]

        def locate(i: int, j: int) -> tuple[float, float]:
            return hh.shore.locate(xml[r["source"]], y + j, x + i)

        grid = [locate(i, j) for i in (32, 256, 480) for j in (32, 256, 480)]
        coords.extend(grid)
        raw = [tuple(p["peak_pixel_xy"]) for p in peaks]
        kept, removed = analysis.suppress(a, raw)
        coords.extend(locate(*p) for p in raw)
        rows.append(
            dict(
                file=r["file"],
                file_sha256=r["file_sha256"],
                season=r["season"],
                site=r["site"],
                group=r["group"],
                date=r["start_utc"],
                raw=raw,
                retained=kept,
                suppressed=removed,
                components=peaks,
                background=[clutter.classify(a, p) for p in peaks],
            )
        )
    screens = iter(hh.shore.screen_points(coords))
    for row in rows:
        land = sum(next(screens)["physical_surface"] == "land" for _ in range(9))
        row["setting"] = (
            "mixed" if 0 < land < 9 else "land" if land else "water_sampled"
        )
        row["shore"] = [next(screens) for _ in row["raw"]]
        row["environment"] = [
            analysis.environment(*args)
            for args in zip(
                row["components"], row["background"], row["shore"], strict=True
            )
        ]
    return dict(rows=rows, config=generator.CONFIG_SHA256, index=INDEX, old=OLD)


def template(rows: list[Row]) -> Row:
    ref = phase6.template(
        {
            r["file"]: dict(
                window=dict(group=r["group"], sha256=r["file_sha256"]),
                candidate=dict(start_utc=r["date"]),
            )
            for r in rows
        }
    )
    ref.update(
        schema="tritoneye.phase7_reference.v1",
        collection_seal_sha256=digest([INDEX, OLD]),
    )
    for w in ref["windows"]:
        w["split"] = "development"
    return ref


def report(private: Row, truth_path: Path | None = None) -> Row:
    rows = private["rows"]
    ref = template(rows)
    truth = None
    if truth_path:
        sha = ADMITTED.get(digest(dict(reference=ref, analysis=digest(private))))
        if not sha:
            raise ValueError("No independently admitted reference")
        truth = analysis.metrics._truth(phase6.blind._parse(load(truth_path, sha)), ref)
    groups = {"all": rows}
    for field in ("season", "setting", "site"):
        for r in rows:
            groups.setdefault(field + "/" + r[field], []).append(r)

    def summarize(batch: list[Row]) -> Row:
        return dict(
            windows=len(batch),
            raw=sum(len(r["raw"]) for r in batch),
            retained=sum(len(r["retained"]) for r in batch),
            metrics=(
                analysis.score_subset(
                    batch, {r["file"]: truth[r["file"]] for r in batch}
                )
                if truth is not None
                else None
            ),
        )

    return dict(
        schema="tritoneye.phase7.v1",
        analysis_sha256=digest(private),
        new_hh_windows=len(rows) - 20,
        independent_new_passes=0,
        sites=len({r["site"] for r in rows}),
        parent_acquisitions=len({r["group"] for r in rows}),
        development={k: summarize(v) for k, v in groups.items()},
        review_reasons=dict(Counter(t for r in rows for t in r["environment"])),
        prior_track_distances_m=prior(),
        external_vv_diagnostic=analysis.external(),
        verified_empty=sum(not points for points in truth.values()) if truth else None,
        labels_admitted=sum(map(len, truth.values())) if truth else 0,
        ice_identity_verified=False,
        training_approved=False,
        test_windows_opened=0,
        operational_release=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ("publish", "verify"):
        mode.add_argument("--" + flag, action="store_true")
    for flag in ("pack", "review", "truth"):
        mode.add_argument("--" + flag, type=Path)
    a = parser.parse_args()
    if a.pack or a.review:
        print(json.dumps(pack(a.pack or a.review, bool(a.review))))
        return
    private = analyse()
    result = report(private, a.truth)
    if not a.truth:
        for path, obj in [
            (OUT / "analysis.json", private),
            (OUT / "reference.json", template(private["rows"])),
            (phase5.EVIDENCE / "phase7.json", result),
        ]:
            hh._save(path, _json(obj), a.verify)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
