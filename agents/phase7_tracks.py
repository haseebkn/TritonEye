"""Offline public navigation screening, one comparison per window and pass."""

import argparse
from collections import Counter
from datetime import datetime as datetime
from datetime import timedelta

from agents import expansion_tracks as tracks
from agents import mastertrack as mastertrack
from agents import phase7 as p
from agents.mastertrack_source import ensure_archive
from agents.public_tracks import Fix
from agents.track_geometry import distance_m

VOYAGES = {
    "argentia": "M184",
    "ocean": "M184",
    "summer_2023": "MSM120",
    "december_2023": "MSM123",
}


def fixes(key: str, intervals: list[tuple[datetime, datetime]]) -> list[Fix]:
    if key != "MSM123":
        return tracks.read_track(key, intervals)[0]
    path = ensure_archive(key, p.hh.ROOT / "high_rate")
    windows = []
    for start, end in intervals:
        a, b = tracks._bounds(start, end)
        windows.append(
            [a + timedelta(seconds=i) for i in range(int((b - a).total_seconds()) + 1)]
        )
    values = mastertrack.read_seconds(path, key, windows)
    return sorted(
        [
            Fix(t, v["lon"], v["lat"])
            for t, v in values.items()
            if v["flag"] in mastertrack._FLAGS[:3]
        ],
        key=lambda f: f.time,
    )


def run(verify: bool) -> None:
    plan = p.collect.plan()
    intervals = {
        r["source"]: (
            datetime.fromisoformat(r["start_utc"]),
            datetime.fromisoformat(r["end_utc"]),
        )
        for r in plan["windows"]
    }
    result = {}
    for voyage in sorted(set(VOYAGES.values())):
        selected = {k: v for k, v in intervals.items() if VOYAGES[k] == voyage}
        samples = fixes(voyage, sorted(selected.values()))
        for key, span in selected.items():
            status: Counter[str] = Counter()
            root = (
                p.hh.repeats.OUTPUT if key in p.hh.repeats.SITES else p.hh.fresh.OUTPUT
            )
            name = "annotation/iw-hh.xml"
            xml = p.load(root / key / name, plan["sources"][key]["source_sha256"][name])
            start, end = tracks._bounds(*span)
            direct = [f for f in samples if start <= f.time <= end]
            covered = tracks.has_direct_coverage(direct, *span)
            for row, _ in p.records():
                if row["source"] != key:
                    continue
                x, y = row["window"][:2]
                center = p.hh.shore.locate(xml, y + 256, x + 256)
                if not covered:
                    status["gap"] += 1
                else:
                    nearest = min(distance_m(*center, f.lon, f.lat) for f in direct)
                    status[
                        "requires_motion_check" if nearest <= 15000 else "outside_15km"
                    ] += 1
            result[key] = dict(voyage=voyage, seconds=len(direct), windows=dict(status))
    report = dict(
        index=p.INDEX, old=p.OLD, passes=result, labels_admitted=0, verified_empty=None
    )
    p.hh._save(p.phase5.EVIDENCE / "phase7_tracks.json", p._json(report), verify)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    run(parser.parse_args().verify)
