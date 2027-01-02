"""Verify the HH-only comparison or replay it from development rankings offline."""

from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
from typing import Any

from agents import phase9b, phase9d, phase9d_run
from agents import phase9d1_extension_run as extension
from agents import phase9d1_hh as study
from agents import phase9d1_margin_run as margin
from agents import phase9d1_misses as missed
from agents import phase9d1_misses_run as previous
from agents import phase9d1_run as earlier
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PLAN = "717c417f97112576c864cf8453171aa95db77c40031bfacaaaf4f448e96364ee"
MISSES = "b545ee8434c20b10c2d854cdd4993cf44a2eee97bb03e5fe787a74dfd1fc181b"
MARGIN = "9b575ba9b192937f500f42f1870e2593a4f84a6456b05aed19a5a4431ea39f72"
PUBLIC = phase9b.EVIDENCE / "phase9d1_hh.json"
SHEET = REPO_ROOT / "reports/phase9d1-hh-20261230/cases.md"


def binding() -> Row:
    if phase9b._hash(phase9b.EVIDENCE.parent / "PHASE9D1_HH_PLAN.md") != PLAN:
        raise ValueError("HH study plan changed")
    return dict(
        schema="phase9d1.hh.v1",
        plan_sha256_lf=PLAN,
        misses_sha256=MISSES,
        earlier_margin_sha256=MARGIN,
        earlier_phase9d_sha256=earlier.NE,
        code_sha256_lf={
            p.name: phase9b._hash(p) for p in (Path(__file__), Path(study.__file__))
        },
        reference="phase75",
        margin_row=2,
        case_radius_m=100,
        distant_beyond_m=250,
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        measurements_opened=0,
        labels_admitted=0,
        thresholds_changed=False,
        precision=None,
        recall=None,
        false_alarms_per_water_km2=None,
    )


def evidence(path: Path, expected: str) -> Row:
    data = phase9d._load(path)
    report: Row = data["report"]
    if data["report_sha256"] != expected or digest(report) != expected:
        raise ValueError("Source report changed")
    return report


def expected_counts() -> Row:
    losses = previous.verify()
    if digest(losses) != MISSES:
        raise ValueError("Changed loss investigation")
    counts = losses["under25"]
    base = evidence(phase9d_run.REPORT, earlier.NE)["bins"]["under25"]
    grid = evidence(margin.PUBLIC, MARGIN)["grid"]
    return dict(
        extension=dict(
            windows=counts["forecasts"],
            priority=counts["lost"]["matches"] + counts["retained"]["matches"],
            retained=evidence(extension.PUBLIC, previous.PREVIOUS)["under25"][
                "retained"
            ],
            cases=counts["patterns"][study.PATTERN],
            distant=losses["workload"]["patterns"][study.PATTERN],
            distant_row2=losses["workload"]["priority_peaks"]
            - losses["workload"]["excluded_by_row2"],
        ),
        earlier=dict(
            windows=base["scored"],
            priority=base["primary"]["hits"]["priority"],
            retained={str(k): grid[k]["under25"] for k in (0, 2, 20)},
        ),
    )


def replay() -> tuple[Row, str]:
    current = study.collect(
        previous.saved(evidence(extension.PUBLIC, previous.PREVIOUS))
    )
    original = study.collect(
        earlier.saved(
            evidence(phase9d_run.REPORT, earlier.NE),
            phase9d.PRIVATE,
            phase9d_run.SCORES,
        )
    )
    if (
        {r.orbit for r in current.forecasts} & {r.orbit for r in original.forecasts}
        or [p.letter for p in current.cases] != ["A", "C", "G"]
        or sha256(missed.worksheet(current.forecasts).encode()).hexdigest()
        != evidence(previous.PUBLIC, MISSES)["worksheet_sha256"]
    ):
        raise ValueError("Sample overlap or changed case membership")
    sheet = study.worksheet(current)
    return (
        dict(
            binding=binding(),
            extension=study.compare(current),
            earlier=study.compare(original),
            worksheet_sha256=sha256(sheet.encode()).hexdigest(),
        ),
        sheet,
    )


def validate(report: Row, expected: Row) -> None:
    if report["binding"] != binding():
        raise ValueError("Changed scope or code")
    for name, counts in expected.items():
        sample = report[name]
        for k, v in counts.items():
            actual = (
                sample[k]["peaks"]
                if k in ("cases", "distant")
                else sample["accounting"][k]
            )
            if actual != v:
                raise ValueError("Counts differ from earlier work")
        a, b = sample["cases"], sample["distant"]
        if name == "extension" and a["windows"] != a["peaks"]:
            raise ValueError("Repeated case forecast")
        for g in (a, b):
            n = g["peaks"]
            if (
                not 0 <= g["passes"] <= g["windows"] <= n
                or not 0 <= g["full_row20"] <= g["four_non_hh"] <= n
                or not 0 <= g["largest_pass"] <= n <= g["largest_pass"] * g["passes"]
            ):
                raise ValueError("Inconsistent group counts")
        if set(sample["features"]) != set(study.FEATURES):
            raise ValueError("Changed feature list")
        for feature in sample["features"].values():
            if (
                feature["pooled"]["pairs"] != a["peaks"] * b["peaks"]
                or not 0
                <= feature["within_pass"]["pairs"]
                <= feature["pooled"]["pairs"]
            ):
                raise ValueError("Comparison counts differ")
            for key in ("pooled", "within_pass"):
                rank = feature[key]
                value = rank["share"]
                bounds = rank["leave_one_pass_out"]
                if (
                    (value is None) != (rank["pairs"] == 0)
                    or (value is not None and not 0 <= value <= 1)
                    or (bounds is not None and not 0 <= bounds[0] <= bounds[1] <= 1)
                ):
                    raise ValueError("Invalid pairwise rank")
        limit = b["peaks"]
        for scope in ("all", "pass", "window"):
            overlap = sample["overlap"][scope]
            if (
                not 0
                <= overlap["all_five_at_least"]
                <= overlap["hh_at_least"]
                <= overlap["eligible"]
                <= limit
            ):
                raise ValueError("Inconsistent overlap")
            limit = overlap["eligible"]


def verify(*, local: bool = False) -> Row:
    payload = phase9d._load(PUBLIC)
    report: Row = payload["report"]
    if digest(report) != payload["report_sha256"]:
        raise ValueError("HH report changed")
    validate(report, expected_counts())
    if local:
        repeated, sheet = replay()
        if repeated != report or (
            SHEET.exists() and SHEET.read_bytes() != sheet.encode()
        ):
            raise ValueError("Offline recount differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--record", action="store_true", help="Save evidence and anonymous worksheet"
    )
    modes.add_argument(
        "--verify", action="store_true", help="Check public evidence only"
    )
    modes.add_argument(
        "--local", action="store_true", help="Verify and repeat using saved scores"
    )
    args = parser.parse_args()
    if args.record:
        counts = expected_counts()
        report, sheet = replay()
        validate(report, counts)
        publish_once(SHEET, sheet.encode())
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    print("HH report SHA-256", digest(report))
    for name in ("extension", "earlier"):
        data = report[name]
        print(name, data["accounting"])
        for key in ("cases", "distant"):
            print(key, data[key])
        print("Distant overlaps", data["overlap"]["all"])


if __name__ == "__main__":
    main()
