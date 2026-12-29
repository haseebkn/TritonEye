"""Receive two separately checksummed human readings and stage private adjudication.

The coordinator must verify identities, qualifications and independent delivery.
This checks declarations and packet integrity only. It never promotes a label.
"""

from __future__ import annotations

import argparse
import json
import unicodedata
from pathlib import Path
from typing import Any

from agents import phase8gb_pack as pack
from agents.artifacts import REPO_ROOT
from agents.hh_hv_metrics import _assignment
from agents.public_cache import publish_once

Row = dict[str, Any]
ROLES = ("annotator", "reviewer")
CLASSES = ("vessel", "ice", "fixed_structure", "clutter", "artifact", "unresolved")
QUEUE = "adjudication_queue.json"
ROOT = REPO_ROOT / "data/research"
RADIUS = 10


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _unique(pairs: list[tuple[str, Any]]) -> Row:
    row = dict(pairs)
    _require(len(row) == len(pairs), "Duplicate JSON key")
    return row


def _load(body: bytes) -> Row:
    row = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(row, dict):
        raise ValueError("Expected a JSON object")
    return row


def _packet(packet: Path, returns: Path, expected: str | None) -> tuple[str, Row]:
    for path in (packet, returns):
        _require(path.resolve() == path.absolute(), "Indirect directory")
    _require(
        not returns.absolute().is_relative_to(packet.absolute())
        and not packet.absolute().is_relative_to(returns.absolute()),
        "Keep returns separate from packet",
    )
    manifest = pack._read(packet / "manifest.json")
    checksum = pack._sha(manifest)
    _require(expected is None or checksum == expected, "Wrong packet digest")
    header = _load(manifest)
    hashes = header.get("sha256", {})
    files = {"REVIEW.md", "template.json"} | {
        key + ext for key in pack.IDS for ext in (".npy", ".png")
    }
    _require(
        header.get("schema") == "independent_sar_packet.v1"
        and header.get("bands") == ["HH", "HV"]
        and header.get("shape_chw") == [2, 512, 512]
        and header.get("support_xyxy_half_open") == [30, 30, 482, 482]
        and isinstance(hashes, dict)
        and set(hashes) == files
        and {p.name for p in packet.iterdir()} == files | {"manifest.json"},
        "Unexpected packet inventory",
    )
    for name in files:
        _require(pack._sha(pack._read(packet / name)) == hashes[name], "Changed packet")
    form = pack._template(hashes)
    _require(pack._sha(form) == hashes["template.json"], "Changed blank form")
    return checksum, _load(form)


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _code(reading: Row) -> str:
    raw = unicodedata.normalize("NFKC", reading["reader_code"]).casefold()
    return "".join(c for c in raw if c.isalnum())


def _window(window: Row, blank: Row, fields: Row) -> None:
    coverage = window["coverage"]
    complete = coverage == "full" and window["second_pass_complete"] is True
    _require(
        window.keys() == blank.keys()
        and window["source_sha256"] == blank["source_sha256"]
        and coverage in ("full", "partial", "unreadable")
        and type(window["second_pass_complete"]) is bool
        and isinstance(window["limitations"], str)
        and (complete or _nonempty(window["limitations"]))
        and isinstance(window["absence_evidence"], str)
        and isinstance(window["objects"], list),
        "Incomplete window or incorrect grid hash",
    )
    seen: set[str] = set()
    unresolved = 0
    vessel = uncertain = False
    for obj in window["objects"]:
        _require(
            isinstance(obj, dict)
            and obj.keys() == fields.keys()
            and _nonempty(obj["object_id"])
            and obj["object_id"] not in seen
            and obj["classification"] in CLASSES
            and obj["confidence"] in ("low", "medium", "high")
            and _nonempty(obj["evidence"])
            and isinstance(obj["alternatives"], str),
            "Missing or invalid object evidence",
        )
        seen.add(obj["object_id"])
        xy = obj["center_xy"]
        _require(
            isinstance(xy, list)
            and len(xy) == 2
            and all(type(v) is int and 0 <= v < 512 for v in xy)
            and obj["in_support"] is all(30 <= v < 482 for v in xy),
            "Invalid position or support declaration",
        )
        ambiguous = obj["classification"] == "unresolved"
        if ambiguous:
            _require(_nonempty(obj["alternatives"]), "Missing interpretations")
        if obj["in_support"]:
            unresolved += int(ambiguous)
            vessel |= obj["classification"] == "vessel"
            uncertain |= ambiguous or obj["confidence"] != "high"

    empty = window["verified_vessel_free_support"]
    _require(
        type(window["unresolved_in_support"]) is int
        and window["unresolved_in_support"] == unresolved
        and (
            (empty is None and (not vessel or not complete or uncertain))
            or (empty is False and vessel)
            or (
                empty is True
                and complete
                and not vessel
                and not uncertain
                and _nonempty(window["absence_evidence"])
            )
        ),
        "Unsupported absence or inconsistent unresolved count",
    )


def _reading(body: bytes, expected: str, role: str, checksum: str, form: Row) -> Row:
    _require(pack._sha(body) == expected, "Changed reading or wrong SHA-256")
    try:
        row = _load(body)
        _require(
            row.keys() == form.keys()
            and row["schema"] == form["schema"]
            and row["manifest_sha256"] == checksum
            and row["role"] == role
            and _nonempty(row["reader_code"])
            and bool(_code(row))
            and _nonempty(row["qualifications"])
            and _nonempty(row["method"])
            and row["worked_independently"] is True
            and row["blind_to_predictions"] is True
            and row["prior_exposure"] is False
            and row["object_fields"] == form["object_fields"]
            and isinstance(row["windows"], list)
            and len(row["windows"]) == len(pack.IDS),
            "Invalid reader declaration or incomplete reading",
        )
        windows = {w["id"]: w for w in row["windows"]}
        _require(set(windows) == set(pack.IDS), "Missing or repeated anonymous window")
        for blank in form["windows"]:
            _window(windows[blank["id"]], blank, form["object_fields"])
        return {"code": _code(row), "windows": windows, "sha256": expected}
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed reader form") from exc


def _bound(returns: Path, checksum: str, form: Row) -> dict[str, Row]:
    if not returns.exists():
        return {}
    files = {p.name for p in returns.iterdir()}
    rows = {}
    for role in ROLES:
        name, receipt = role + ".json", role + ".sha256"
        if name in files and receipt in files:
            expected = pack._read(returns / receipt).decode("ascii")
            rows[role] = _reading(
                pack._read(returns / name), expected, role, checksum, form
            )
            files -= {name, receipt}
    _require(
        len({r["code"] for r in rows.values()}) == len(rows),
        "The two roles require distinct readers",
    )
    if len(rows) == 2:
        files.discard(QUEUE)
    _require(not files, "Unexpected return file or incomplete commitment")
    return rows


def receive(
    packet: Path,
    returns: Path,
    role: str,
    source: Path,
    expected: str,
    *,
    packet_sha256: str,
) -> None:
    """Bind one return to its separately supplied SHA-256 without comparing it."""
    _require(role in ROLES, "Unknown reader role")
    checksum, form = _packet(packet, returns, packet_sha256)
    bound = _bound(returns, checksum, form)
    _require(role not in bound, "Role already bound")
    body = pack._read(source)
    row = _reading(body, expected, role, checksum, form)
    _require(
        all(r["code"] != row["code"] for r in bound.values()),
        "The two roles require distinct readers",
    )
    publish_once(returns / (role + ".sha256"), expected.encode("ascii"))
    publish_once(returns / (role + ".json"), body)
    _bound(returns, checksum, form)


def _compare(left: Row, right: Row) -> Row:
    a, b = left["objects"], right["objects"]
    pairs, contested = _assignment(
        [tuple(o["center_xy"]) for o in a],
        [tuple(o["center_xy"]) for o in b],
        RADIUS,
    )
    issues = set()
    if contested:
        issues.add("competing_matches")
    if len(pairs) != len(a) or len(pairs) != len(b):
        issues.add("unmatched")
    for w in (left, right):
        if w["coverage"] != "full" or not w["second_pass_complete"]:
            issues.add("incomplete")
        if w["verified_vessel_free_support"] is None:
            issues.add("presence_unknown")
        for obj in w["objects"]:
            if obj["classification"] == "unresolved" or obj["confidence"] != "high":
                issues.add("uncertain")
    if left["verified_vessel_free_support"] != right["verified_vessel_free_support"]:
        issues.add("presence_disagreement")
    for i, j in pairs.items():
        for key in ("center_xy", "classification", "in_support", "confidence"):
            if a[i][key] != b[j][key]:
                issues.add(key)
    used = set(pairs.values())
    return {
        "id": left["id"],
        "flags": sorted(issues),
        "pairs": [[a[i]["object_id"], b[j]["object_id"]] for i, j in pairs.items()],
        "annotator_only": [o["object_id"] for i, o in enumerate(a) if i not in pairs],
        "reviewer_only": [o["object_id"] for j, o in enumerate(b) if j not in used],
        "adjudication": None,
    }


def assess(
    packet: Path,
    returns: Path,
    *,
    prepare: bool = False,
    packet_sha256: str | None = None,
) -> Row:
    """Report only aggregate progress. Caller supplies a verified 8G-B packet."""
    checksum, form = _packet(packet, returns, packet_sha256)
    rows = _bound(returns, checksum, form)
    report: Row = dict(
        status="awaiting_readers",
        readings_bound=len(rows),
        readings_required=2,
        windows=len(pack.IDS),
        adjudicated_windows=0,
        labels_admitted=0,
        regional_scoring=False,
    )
    if len(rows) != 2:
        return report
    report["status"] = "both_bound"
    path = returns / QUEUE
    if not prepare and not path.exists() and not path.is_symlink():
        return report
    windows = [
        _compare(rows["annotator"]["windows"][key], rows["reviewer"]["windows"][key])
        for key in pack.IDS
    ]
    data = pack._json(
        dict(
            schema="tritoneye.phase8gc.adjudication.v1",
            manifest_sha256=checksum,
            readings={role: r["sha256"] for role, r in rows.items()},
            radius_px=RADIUS,
            windows=windows,
            labels_admitted=0,
        )
    )
    if prepare and not path.exists() and not path.is_symlink():
        publish_once(path, data)
    _require(pack._read(path) == data, "Changed adjudication queue")
    report.update(
        status="adjudication_required",
        windows_flagged=sum(bool(w["flags"]) for w in windows),
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("receive", "verify", "prepare"):
        sub = actions.add_parser(action)
        sub.add_argument("--packet", type=Path, default=ROOT / "phase8gb/review")
        sub.add_argument("--returns", type=Path, default=ROOT / "phase8gc/returns")
        sub.add_argument("--packet-sha256", required=True)
        if action == "receive":
            sub.add_argument("role", choices=ROLES)
            sub.add_argument("source", type=Path)
            sub.add_argument("sha256", help="Expected digest supplied independently")
    args = parser.parse_args()
    if args.action == "receive":
        receive(
            args.packet,
            args.returns,
            args.role,
            args.source,
            args.sha256,
            packet_sha256=args.packet_sha256,
        )
    result = assess(
        args.packet,
        args.returns,
        prepare=args.action == "prepare",
        packet_sha256=args.packet_sha256,
    )
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
