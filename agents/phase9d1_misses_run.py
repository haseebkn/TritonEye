"""Audit saved extension matches without opening measurements or selecting a rule."""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Any

from agents import phase9b, phase9d
from agents import phase9d1_extension_freeze as freeze
from agents import phase9d1_extension_run as extension
from agents import phase9d1_misses as study
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PLAN = "386118caf2000afea0bca3228f856e537170b8c0ad25baaa0c354f85b5a6cdf5"
PREVIOUS = "ded909f364c7ff20c36221636df5b718050a76f9be91a6f2df467e8e19c5b09b"
PUBLIC = phase9b.EVIDENCE / "phase9d1_misses.json"
SHEET = REPO_ROOT / "reports/phase9d1-misses-20261230/cases.md"


def binding() -> Row:
    if phase9b._hash(phase9b.EVIDENCE.parent / "PHASE9D1_MISSES_PLAN.md") != PLAN:
        raise ValueError("Changed investigation plan")
    return dict(
        schema="phase9d1.misses.v1",
        plan_sha256_lf=PLAN,
        extension_report_sha256=PREVIOUS,
        code_sha256_lf={
            p.name: phase9b._hash(p) for p in (Path(__file__), Path(study.__file__))
        },
        reference="phase75",
        margin_row=2,
        gate_m=100,
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        labels_admitted=0,
        measurements_opened=0,
        recall=None,
        precision=None,
        false_alarms_per_water_km2=None,
    )


def saved(previous: Row) -> list[tuple[Row, Row]]:
    frozen = phase9d._load(freeze.PUBLIC)["plan"]
    roster = phase9d._load(freeze.PRIVATE)
    if (
        digest(frozen) != previous["plan_sha256"]
        or digest(roster) != frozen["roster_sha256"]
    ):
        raise ValueError("Extension plan or roster changed")
    entries = roster["entries"]
    paths = [extension.SCORES / (e["token"] + ".json") for e in entries]
    if (
        len(set(paths)) != len(entries)
        or set(paths) != set(extension.SCORES.iterdir())
        or any(p.resolve() != p for p in paths)
    ):
        raise ValueError("Unexpected ranking files")
    pairs = [(e, phase9d._load(p)) for e, p in zip(entries, paths, strict=True)]
    if (
        any(s["token"] != e["token"] or s["failure"] is not None for e, s in pairs)
        or digest([digest(s) for _, s in pairs]) != previous["scores_sha256"]
    ):
        raise ValueError("Changed ranking or forecast linkage")
    return pairs


def replay(previous: Row) -> tuple[Row, str]:
    pairs = saved(previous)
    # Recount every published denominator before narrowing to small vessels.
    cases = [extension.case(e, s) for e, s in pairs]
    for band, counts in previous["by_size_bin"].items():
        if extension.subset([r for r in cases if r["size"] == band]) != counts:
            raise ValueError("Earlier list counts differ")
    groups = {
        b: [study.forecast(e, s) for e, s in pairs if e["size_bin"] == b]
        for b in study.SMALL
    }
    rows = [r for group in groups.values() for r in group]
    sheet = study.worksheet(rows)
    return (
        dict(
            binding=binding(),
            by_size_bin={k: study.summary(v) for k, v in groups.items()},
            under25=study.summary(rows),
            workload=study.workload(rows),
            worksheet_sha256=sha256(sheet.encode()).hexdigest(),
        ),
        sheet,
    )


def validate(report: Row, previous: Row) -> None:
    if (
        digest(previous) != PREVIOUS
        or report["binding"] != binding()
        or set(report["by_size_bin"]) != set(study.SMALL)
    ):
        raise ValueError("Changed scope or source evidence")
    for key, group in {**report["by_size_bin"], "under25": report["under25"]}.items():
        old = previous["under25"] if key == "under25" else previous["by_size_bin"][key]
        retained, lost = group["retained"], group["lost"]
        if (
            group["forecasts"] != old["scored"]
            or retained["matches"] != old["retained"]["2"]
            or lost["matches"] + retained["matches"] != old["priority"]
            or group["no_raw"] + group["deferred_only"]
            != old["scored"] - old["priority"]
            or sum(group["patterns"].values()) != group["lost_peaks"]
            or not 0
            <= group["one_gate_forecasts"]
            <= lost["matches"]
            <= group["lost_peaks"]
        ):
            raise ValueError("Lost matches do not reconcile")
        for counts in (retained, lost):
            n = counts["matches"]
            by_radius = counts["row2_by_radius_m"]
            increasing = [by_radius[str(d)] for d in study.RADII]
            if (
                increasing != sorted(increasing)
                or not 0 <= min(increasing) <= max(increasing) <= n
                or by_radius["100"] != (n if counts is retained else 0)
                or not by_radius["50"] <= counts["priority_within_50m"] <= n
                or not 0 <= counts["passes"] <= n
                or not 0
                <= counts["largest_pass"]
                <= n
                <= counts["passes"] * counts["largest_pass"]
            ):
                raise ValueError("Inconsistent radius or pass counts")
    groups = report["by_size_bin"].values()
    for field in ("patterns", "failed_gates", "diagnostic_hh_failures"):
        pooled: Counter[str] = Counter()
        for part in groups:
            pooled.update(part[field])
        if dict(pooled) != report["under25"][field]:
            raise ValueError("Inconsistent pooled failures")
    away = report["workload"]
    if (
        set(away["patterns"]) != set(report["under25"]["patterns"])
        or sum(away["patterns"].values()) != away["same_pattern"]
        or not 0
        <= away["passes"]
        <= away["windows"]
        <= away["same_pattern"]
        <= away["excluded_by_row2"]
        <= away["priority_peaks"]
        or away["windows"] > report["under25"]["forecasts"]
    ):
        raise ValueError("Inconsistent distant peak counts")


def verify(*, local: bool = False) -> Row:
    previous = extension.verify()
    data = phase9d._load(PUBLIC)
    report: Row = data["report"]
    if digest(report) != data["report_sha256"]:
        raise ValueError("Changed missed-match evidence")
    validate(report, previous)
    if local:
        result, sheet = replay(previous)
        if result != report or (
            SHEET.exists() and SHEET.read_bytes() != sheet.encode()
        ):
            raise ValueError("Saved rankings disagree with report or worksheet")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--record",
        action="store_true",
        help="Write aggregate evidence and the local case sheet",
    )
    mode.add_argument(
        "--verify", action="store_true", help="Check public evidence only"
    )
    mode.add_argument(
        "--local", action="store_true", help="Recount private saved rankings offline"
    )
    args = parser.parse_args()
    if args.record:
        previous = extension.verify()
        report, sheet = replay(previous)
        validate(report, previous)
        publish_once(SHEET, sheet.encode())
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    print("Report SHA-256", digest(report))
    for band, row in report["by_size_bin"].items():
        print(
            band, "lost", row["lost"]["matches"], "on", row["lost"]["passes"], "passes"
        )
        print("Row 2 failed conditions", row["patterns"])
    print("Other peaks beyond 250 m", report["workload"])


if __name__ == "__main__":
    main()
