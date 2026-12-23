"""Replay the frozen Phase 7.6 ranking on every development window and control.

No labels exist for the 120 development windows. The replay reports queue
sizes and turnover only. The three track controls test whether the queues
keep the open-water peak nearest a public navigation prediction. They share
two vessels and were selected by track, so they cannot measure accuracy.
"""

import argparse
import json
import math
from collections import Counter
from typing import Any

import numpy as np

from agents import phase75 as old
from agents import phase75_collect as collect75
from agents import phase75_track as track75
from agents import phase76 as model

Row = dict[str, Any]
Array = np.ndarray[Any, Any]

p = old.p
hh = old.hh
MODES = ("baseline", "previous", "priority")


def queues(rows: list[Row]) -> dict[str, list[tuple[int, int]]]:
    return dict(
        baseline=[tuple(r["xy"]) for r in rows],
        previous=[tuple(r["xy"]) for r in rows if r["reason"] != "defer"],
        priority=[tuple(r["xy"]) for r in rows if r["priority"]],
    )


def turnover(rows: list[Row]) -> Counter[str]:
    q = queues(rows)
    a, b = set(q["previous"]), set(q["priority"])
    return Counter(
        windows=1,
        baseline=len(q["baseline"]),
        previous=len(a),
        priority=len(b),
        promoted_from_defer=len(b - a),
        demoted_supported_hv=len(a - b),
        windows_changed=int(a != b),
    )


def development() -> Row:
    baseline = p.phase5._checked(p.OUT / "analysis.json", old.v4.ANALYSIS)
    setting = {r["file_sha256"]: r["setting"] for r in baseline["rows"]}
    by_setting: dict[str, Counter[str]] = {}
    results = {}
    for row, root in p.records():
        key = row["file_sha256"]
        rows = model.rerank(p.image(row, root))
        if key in results:
            raise ValueError("Repeated development window")
        results[key] = rows
        by_setting.setdefault(setting[key], Counter()).update(turnover(rows))
    if results.keys() != setting.keys():
        raise ValueError("Missing development windows")
    total: Counter[str] = sum(by_setting.values(), Counter())
    return dict(
        by_setting={k: dict(v) for k, v in sorted(by_setting.items())},
        total=dict(total),
        results_sha256=p.digest(
            {
                k: [[r["xy"], r["reason"], r["priority"]] for r in v]
                for k, v in results.items()
            }
        ),
    )


def association(image: Array, protocol: Row, window: list[int], xml: bytes) -> Row:
    rows = model.rerank(image)
    pts = [tuple(r["xy"]) for r in rows]
    water = hh.shore.screen_points(
        [hh.shore.locate(xml, window[1] + y, window[0] + x) for x, y in pts]
    )
    peaks: dict[Any, Row] = {
        pt: dict(peak_pixel_xy=list(pt), shoreline=s)
        for pt, s in zip(pts, water, strict=True)
    }
    result = {
        m: old.check.evaluate(protocol, window, [peaks[pt] for pt in sel])
        for m, sel in queues(rows).items()
    }
    timing, pred = protocol["timing"], protocol["prediction"]
    (shift,) = [
        m["shift_rows"]
        for m in pred["models"]
        if m["velocity_half_window_s"] == pred["primary_half_window_s"]
    ]
    target = timing["pixel"] - window[0], timing["line"] - window[1] + shift
    kept = [
        r for r, pt in zip(rows, pts, strict=True) if peaks[pt]["shoreline"]["keep"]
    ]
    near = min(kept, key=lambda r: math.dist(r["xy"], target))
    result["nearest_peak"] = dict(
        reason=near["reason"],
        experimental_priority=near["priority"],
        score=round(near["score"], 3),
        hv_margin_db=round(near["hv_margin_db"], 2),
        distance_m=round(10 * math.dist(near["xy"], target), 1),
    )
    return result


def controls() -> Row:
    _, evidence = old.check.assess(verify=True)
    root = old.check.INTAKE / "runs" / old.check.SOURCE
    private = p.phase5._checked(
        root / "private.json",
        "6123f08eb6c5851066b592ea1c0160fe1d44e8b320c269696cbcb84ab7e0806a",
    )
    a = np.load(root / "sigma0.npy", allow_pickle=False)
    out = {
        "M184_first": association(
            a,
            evidence["protocol"],
            private["window"],
            (old.check.INTAKE / "annotation/iw-hh.xml").read_bytes(),
        )
    }
    meta, a = hh.fresh.prepare("ocean")
    choice = hh.fresh._selection("ocean")
    hashes = {
        f"annotation/iw-{b}.xml": meta["source_sha256"][f"annotation/iw-{b}.xml"]
        for b in ("hh", "hv")
    }
    roots, docs = zip(
        *(
            old.ctx.motion._document(
                old.ctx._annotation(meta, k), b, choice["candidate"]
            )
            for k, b in zip(hashes, hh._BANDS, strict=True)
        ),
        strict=True,
    )
    doc, _, _ = hh.intake._locate(*docs, choice["candidate"])  # type: ignore[call-arg]
    timing, prediction = old.ctx.motion.forecast(choice, roots, doc, hashes)  # type: ignore[arg-type]
    protocol = dict(
        timing=timing,
        prediction=prediction,
        primary_radius_m=100,
        sensitivity_radii_m=[50, 150, 250],
    )
    out["M184_second"] = association(
        a, protocol, meta["window"], old.ctx._annotation(meta, "annotation/iw-hh.xml")
    )
    result = json.loads(
        hh.read_metadata(p.phase5.EVIDENCE / "phase75_track_result.json")
    )
    protocol = p.phase5._checked(old.OUT / "forecast.json", result["forecast_sha256"])
    choice = track75.selection()
    hashes = collect75.stage()
    receipt = dict(
        source_sha256=hashes,
        source_url=f"https://{hh.archive.HOST}/{collect75.PREFIX}",
        source_bytes=sum(int(s.split()[1]) for s in collect75.OBJECTS.splitlines()),
    )
    meta, a = hh.fresh._calibrated_crop(
        "ocean", collect75.SOURCE, choice, receipt, hh.archive.HH
    )
    if meta["sigma0_sha256"] != result["sigma0_sha256"]:
        raise ValueError("Changed MSM123 control")
    out["MSM123_2023-12-02"] = association(
        a,
        protocol,
        meta["window"],
        (collect75.SOURCE / "annotation/iw-hh.xml").read_bytes(),
    )
    return out


def run(verify: bool = False) -> Row:
    report = dict(
        schema="tritoneye.phase76.development.v1",
        ranking_sha256=p.digest(
            {
                "phase75": hh.read_metadata(old.Path(old.__file__)).decode(),
                "phase76": hh.read_metadata(old.Path(model.__file__)).decode(),
            }
        ),
        development=development(),
        controls=controls(),
        labels_admitted=0,
        precision=None,
        recall=None,
        operational_alerts=0,
    )
    hh._save(p.phase5.EVIDENCE / "phase76_development.json", p._json(report), verify)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    report = run(args.verify)
    print(report["development"]["by_setting"], report["development"]["total"])
    for k, v in report["controls"].items():
        print(k, {m: v[m]["decision"] for m in MODES}, v["nearest_peak"])
