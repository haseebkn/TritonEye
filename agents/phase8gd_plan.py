"""Verify the two cohorts, geographic guards and exact ranges before pixel I/O."""

from __future__ import annotations

import argparse
from typing import Any

from agents import phase8ga, phase8gc, phase8gc_archive, phase8gc_halo
from agents import phase8gd_exposure as exposure
from agents import phase8gd_labrador as lab
from agents import phase8gd_transfer as transfer
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_measurements import Measurement
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gd"
PLAN = phase8ga.EVIDENCE / "phase8gd_read_plan.json"
TRANSFER = "7aa072c57ea3b34142db2c9789da9a83d0bc23b0b21bf0dfc676a5cc51bd1fc7"


def public() -> Row:
    prep = phase8ga._read(phase8gc.RECEIPT)
    if digest(prep) != exposure.PREPARATION or digest(phase8gc.public()) != digest(
        prep["public"]
    ):
        raise ValueError("Changed preflight study")
    targets = prep["public"]["regional_targets"]
    if (
        targets["min_coverage"] != 0.9
        or prep["local"]["archive"]["private_plan_sha256"] != lab.PLAN
    ):
        raise ValueError("Reassess coverage or selection")
    return dict(
        schema="tritoneye.phase8gd.plan.v1",
        prior_sha256=exposure.PREPARATION,
        transfer_plan_sha256=TRANSFER,
        labrador_plan_sha256=lab.PLAN,
        scope="development_coverage_only",
        new_split_assignments=0,
        test_access=False,
        detector_run=False,
        independent_readings="pending",
        evaluation_side_px=phase8gc_halo.SIDE,
        context_side_px=phase8gc_halo.READ,
        minimum_processing_fraction=targets["min_coverage"],
    )


def key(prefix: str, item: Measurement, offset: int, length: int) -> str:
    return digest([prefix, item.filename, item.size, item.etag, offset, length])


def ranges(plan: Row) -> dict[str, int]:
    """Bind complete object identity as well as tile offset and byte length."""
    allowed: dict[str, int] = {}
    for entry in plan["entries"]:
        source = entry["archive"]
        if set(entry["plan"]) != set(lab.BANDS):
            raise ValueError("Missing HH/HV layout")
        for pol, layout in entry["plan"].items():
            name = "measurement/iw-" + pol.lower() + ".tiff"
            item = Measurement(name, *source["listing"][name])
            for _, _, offset, length in layout["tile_xy_offset_length"]:
                token = key(source["prefix"], item, offset, length)
                if (
                    token in allowed
                    or min(offset, length) <= 0
                    or offset + length > item.size
                    or length > 4 * 2048**2 + 4096
                ):
                    raise ValueError("Duplicate or invalid tile span")
                allowed[token] = length
    if not allowed:
        raise ValueError("Empty tile plan")
    return allowed


def _summary(rows: Row) -> Row:
    allowed = ranges(rows)
    bands = [b for r in rows["entries"] for b in r["plan"].values()]
    return dict(
        windows=len(rows["entries"]),
        passes=len({r["group"] for r in rows["entries"]}),
        ranges_sha256=digest(allowed),
        tiles=len(allowed),
        compressed_bytes=sum(allowed.values()),
        largest_storage_radius_m=max(b["bound_m"] for b in bands),
    )


def preflight(
    *, online: bool = False, freeze: bool = False
) -> tuple[Row, Row, Row, list[lab._Prepared]]:
    rules = public()
    previous = phase8ga._read(phase8gc.RECEIPT)["local"]
    if digest(phase8gc_halo.plan()) != digest(previous["halo"]):
        raise ValueError("Original validation support changed")
    history = exposure.audit()
    if (
        history["scope"] != rules["scope"]
        or history["external_named_conflicts"]
        or history["fresh_test_eligible"]
    ):
        raise ValueError("Unresolved identity or scope conflict")
    checks, leads = phase8gc_archive.plan(phase8gc.ROOT)
    if (
        digest(checks) != digest(previous["archive"])
        or digest(leads) != lab.PLAN
        or read_metadata(phase8gc.ROOT / "acquisition_plan.json") != _json(leads)
    ):
        raise ValueError("Changed Labrador storage plan")
    old, windows = transfer.plan(ROOT, leads, online=online)
    if (
        digest(old) != TRANSFER
        or digest({e["id"]: e["context_xywh"] for e in old["entries"]})
        != previous["halo"]["planned_extents_sha256"]
    ):
        raise ValueError("Changed validation tile plan")
    if ranges(old).keys() & ranges(leads).keys():
        raise ValueError("Non-disjoint tile plans")
    existing = _summary(old)
    existing["storage_clearance_m_floor"] = min(
        b["clearance_m_floor"] for r in old["entries"] for b in r["plan"].values()
    )
    new = _summary(leads)
    new["storage_clearance_m_floor"] = checks["min_storage_to_protected_m_floor"]
    receipt = dict(public=rules, exposure=history, transfer=existing, labrador=new)
    private = ROOT / "transfer_plan.json"
    if freeze:
        publish_once(private, _json(old))
        publish_once(PLAN, _json(receipt))
    if (
        private.resolve() != private
        or read_metadata(private) != _json(old)
        or digest(phase8ga._read(PLAN)) != digest(receipt)
    ):
        raise ValueError("Read plan changed")
    return receipt, old, leads, windows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--freeze", action="store_true", help="Write missing immutable read plans"
    )
    parser.add_argument(
        "--online", action="store_true", help="Stage missing transfer metadata"
    )
    args = parser.parse_args()
    print(digest(preflight(online=args.online, freeze=args.freeze)[0]))
