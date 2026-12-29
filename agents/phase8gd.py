"""Phase 8G-D. Measure development processing coverage without running a detector."""

from __future__ import annotations

import argparse
import hashlib
from http.client import HTTPException
from typing import Any

from shapely import STRtree

from agents import phase8ga, phase8gb, phase8gc
from agents import phase8gd_coverage as coverage
from agents import phase8gd_labrador as lab
from agents import phase8gd_plan as plan
from agents import phase8gd_transfer as transfer
from agents.artifacts import digest
from agents.navigation_measurements import Measurement
from agents.phase5_vv import _range
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
READ_PLAN = "35b4702558b11cc96c8f8b92fa54e7b8229af957dfc7603b1dfd0d19e251d3f4"
RECEIPT = phase8ga.EVIDENCE / "phase8gd_coverage.json"
RESULT = "4323ae20515d02ebd9a3e39fc01e54369bcf01394979665d289849cd72990346"


def _published() -> Row:
    receipt = phase8ga._read(RECEIPT)
    if digest(receipt) != RESULT:
        raise ValueError("Changed published coverage evidence")
    _baseline(
        receipt["local"]["transfer"],
        phase8ga._read(phase8gb.RECEIPT)["local"]["transfer"],
    )
    return receipt


def public() -> Row:
    frozen = phase8ga._read(plan.PLAN)
    if (
        digest(frozen) != READ_PLAN
        or digest(frozen["public"]) != digest(plan.public())
        or coverage.TARGET != frozen["public"]["minimum_processing_fraction"]
    ):
        raise ValueError("Changed Phase 8G-D read plan or processing target")
    return dict(
        read_plan_sha256=READ_PLAN,
        scope=frozen["public"]["scope"],
        test_access=False,
        pretraining_overlap="unknown",
        new_split_assignments=0,
        detector_run=False,
        independent_readings="pending",
        new_reference_labels=0,
        regional_scoring=False,
    )


class _Cache:
    """One conditional request per approved span, with resumable offline replay."""

    def __init__(self, allowed: dict[str, int], acquire: bool, manifest_sha256: str):
        self.allowed = allowed
        self.acquire = acquire
        self.hashes: dict[str, str] = {}
        self.manifest_sha256 = manifest_sha256
        self.expected: dict[str, str] | None = None
        self.manifest = plan.ROOT / "pixels.json"
        if self.manifest.exists() or not acquire:
            frozen = phase8ga._read(self.manifest)
            if (
                digest(frozen) != manifest_sha256
                or frozen["tiles"].keys() != allowed.keys()
            ):
                raise ValueError("Changed private manifest")
            self.expected = frozen["tiles"]
        self.root = plan.ROOT / "tiles"
        if self.root.resolve() != self.root:
            raise ValueError("Indirect tile directory")
        if self.root.exists():
            for file in self.root.iterdir():
                if (
                    file.stem not in allowed
                    or file.suffix not in (".bin", ".json")
                    or not file.is_file()
                    or file.resolve() != file
                ):
                    raise ValueError("Unexpected tile cache entry")

    def read(self, prefix: str, item: Measurement, offset: int, length: int) -> bytes:
        token = plan.key(prefix, item, offset, length)
        if token in self.hashes or self.allowed.get(token) != length:
            raise ValueError("Unplanned or repeated tile")
        path = self.root / (token + ".bin")
        proof = path.with_suffix(".json")
        if self.acquire and not proof.exists():
            for attempt in range(3):
                try:
                    body = _range(prefix, item, offset, length)
                    break
                except (OSError, HTTPException):
                    if attempt == 2:
                        raise
            if len(body) != length:
                raise ValueError("Wrong tile length")
            publish_once(path, body)
            publish_once(
                proof,
                _json(
                    dict(
                        token=token,
                        length=length,
                        sha256=hashlib.sha256(body).hexdigest(),
                    )
                ),
            )
        data = read_metadata(path, length)
        checksum = hashlib.sha256(data).hexdigest()
        if (
            len(data) != length
            or (self.expected is not None and self.expected[token] != checksum)
            or read_metadata(proof)
            != _json(dict(token=token, length=length, sha256=checksum))
        ):
            raise ValueError("Changed tile evidence")
        self.hashes[token] = checksum
        return data

    def finish(self, rows: list[Row]) -> str:
        if self.hashes.keys() != self.allowed.keys():
            raise ValueError("Incomplete tile coverage")
        manifest = dict(
            plan_sha256=READ_PLAN,
            tiles=self.hashes,
            grids=[
                dict(
                    dn=r["dn_sha256"],
                    sigma=r["sigma_sha256"],
                    valid=hashlib.sha256(r["valid"].tobytes()).hexdigest(),
                )
                for r in rows
            ],
        )
        if digest(manifest) != self.manifest_sha256:
            raise ValueError("Changed tile or decoded grid")
        if self.acquire:
            publish_once(self.manifest, _json(manifest))
        if read_metadata(self.manifest) != _json(manifest):
            raise ValueError("Changed cached radar data")
        return digest(manifest)


def _baseline(result: Row, previous: Row) -> None:
    original = {
        label: dict(
            windows=s["windows"],
            water_km2=s["water_km2"],
            supported_water_km2=s["original_supported_water_km2"],
            fraction=s["original_fraction"],
        )
        for label, s in result["estimated_water"].items()
    }
    prior = previous["estimated_water"]
    if (
        original.keys() != prior.keys()
        or any(s != {k: prior[label][k] for k in s} for label, s in original.items())
        or result["original_supported_pixels"] != previous["supported_pixels"]
        or result["valid_dual_band_pixels"] != previous["valid_dual_band_pixels"]
    ):
        raise ValueError("Changed 8G-B support or denominator")


def _local(acquire: bool) -> Row:
    expected = _published()["local"]["private_manifest_sha256"]
    checks, old, leads, windows = plan.preflight()
    if digest(checks) != READ_PLAN:
        raise ValueError("Preflight differs from approved plan")
    land = STRtree(phase8gb._land().values)
    cache = _Cache(plan.ranges(old) | plan.ranges(leads), acquire, expected)
    centres = transfer.load(old, windows, cache.read)
    existing = coverage.measure(centres, land)
    _baseline(existing, phase8ga._read(phase8gb.RECEIPT)["local"]["transfer"])
    additional = lab.load(leads, cache.read)
    new = coverage.measure(additional, land)
    planned = phase8ga._read(phase8gc.RECEIPT)["local"]["archive"]
    if (
        abs(
            new["estimated_water"]["overall"]["water_km2"] - planned["mapped_water_km2"]
        )
        > 0.0002
    ):
        raise ValueError("Changed Labrador denominator")
    return dict(
        private_manifest_sha256=cache.finish(centres + additional),
        compressed_bytes=sum(cache.allowed.values()),
        tiles=len(cache.allowed),
        centres_verified_dn_and_sigma=len(centres),
        transfer=existing,
        labrador=new,
    )


def report(*, local: bool = False, acquire: bool = False) -> Row:
    result: Row = dict(schema="tritoneye.phase8gd.v1", public=public())
    if local or acquire:
        result["local"] = _local(acquire)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="Compare with published evidence"
    )
    parser.add_argument(
        "--local", action="store_true", help="Replay frozen private data offline"
    )
    parser.add_argument(
        "--acquire", action="store_true", help="Allow missing planned tile downloads"
    )
    args = parser.parse_args()
    result = report(local=args.local, acquire=args.acquire)
    if not args.verify:
        print(_json(result).decode(), end="")
        return
    expected = _published()
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Phase 8G-D evidence changed")
    print(
        "Verified public rules and local processing coverage"
        if "local" in result
        else "Verified public read plan, baseline and coverage receipt"
    )


if __name__ == "__main__":
    main()
