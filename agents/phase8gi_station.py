"""Recheck the two motion-qualified ITU matches. Never emit station details."""

from __future__ import annotations

import hashlib
import importlib
import json
import re
from typing import Any

from agents import phase8gh_hulls as itu
from agents import phase8gh_references as refs
from agents.artifacts import REPO_ROOT
from agents.public_cache import publish_once, read_metadata

ROOT = REPO_ROOT / "data/research/phase8gi/station"
SNAPSHOT = "4ff4688d71e790cc0575e1b020af90507d6ebf9433013a4454f4cc5040a13bfb"
FIELDS = {
    "token": (14, 54),
    "call_sign": (55, 89),
    "name": (120, 243),
    "administration": (244, 262),
    "registration": (365, 416),
}
Row = dict[str, str]


def public() -> dict[str, Any]:
    return dict(
        station_sha256=SNAPSHOT,
        roster_sha256=refs.ROSTER,
        columns=[1, 2, 4, 5, 10],
        column_bounds_pt=[list(bounds) for bounds in FIELDS.values()],
        reader=itu.public()["reader"],
        source=itu.SOURCE,
        evidence="notification_amendments_only",
    )


def _matches(tokens: set[str]) -> list[tuple[str, int, str]]:
    hits: list[tuple[str, int, str]] = []
    for edition in itu.PAGES:
        itu._source(itu.ROOT, edition)
        raw = read_metadata(itu.ROOT / (edition + ".txt"))
        itu._tokens(raw, edition)
        for page, line in enumerate(raw.decode("ascii").splitlines(), 2):
            hits.extend((edition, page, t) for t in line.split() if t in tokens)
    if len(hits) != 4 or len({t for _, _, t in hits}) != 2:
        raise ValueError("Changed ITU motion matches")
    return hits


def _station(text: Any, token: str) -> Row:
    """Use the same printed baseline across columns, including blank cells."""
    raw: str = text.get_text_range()
    header = list(re.finditer(r"\b[0-9]{1,2}\b", raw.splitlines()[0]))
    if len(header) != 16 or any(
        int(match[0]) != i for i, match in enumerate(header, 1)
    ):
        raise ValueError("Unexpected station column order")
    for column, (left, right) in zip((1, 2, 4, 5, 10), FIELDS.values(), strict=True):
        if not left < text.get_charbox(header[column - 1].start())[0] < right:
            raise ValueError("Unexpected station column alignment")
    boxes = [
        text.get_charbox(m.start())
        for m in re.finditer(r"\b" + re.escape(token) + r"\b", raw)
    ]
    anchors = [b for b in boxes if 14 < b[0] < 25 and 12 < b[1] < b[3] < 542]
    if len(anchors) != 1:
        raise ValueError("Missing or ambiguous station anchor")
    _, low, _, high = anchors[0]

    def band(pad: int) -> Row:
        return {
            field: text.get_text_bounded(
                left - pad, low - 0.5 - 0.5 * pad, right + pad, high + 0.5 + 0.5 * pad
            ).strip()
            for field, (left, right) in FIELDS.items()
        }

    cells = band(0)
    if (
        cells != band(1)
        or cells["token"] != token
        or not cells["call_sign"]
        or not cells["name"]
        or not re.fullmatch("[A-Z]{3}", cells["administration"])
        or any("\n" in s or "\r" in s for s in cells.values())
    ):
        raise ValueError("Inconsistent ITU station cells")
    return cells


def _projection() -> bytes:
    pdf = importlib.import_module("pypdfium2")
    if str(pdf.PYPDFIUM_INFO) != "5.13.0":
        raise ValueError("Recheck the PDF text engine")
    records = []
    for edition, page, token in _matches({r["token"] for r in refs.cases()}):
        with pdf.PdfDocument(itu.ROOT / (edition + ".pdf")) as doc:
            if len(doc) != itu.PAGES[edition]:
                raise ValueError("Changed station page count")
            p = doc[page]
            records.append(dict(edition=edition, **_station(p.get_textpage(), token)))
    return json.dumps(records, separators=(",", ":"), sort_keys=True).encode()


def _decode(raw: bytes) -> list[Row]:
    if hashlib.sha256(raw).hexdigest() != SNAPSHOT:
        raise ValueError("Changed private station record")
    rows: list[Row] = json.loads(raw)
    return rows


def extract() -> None:
    """Reconstruct the private projection using the original three PDFs."""
    raw = _projection()
    _decode(raw)
    publish_once(ROOT / "stations.json", raw)


def _rows() -> list[Row]:
    """Private local joins only. Never report these rows or use in network calls."""
    path = ROOT / "stations.json"
    if path.resolve() != path:
        raise ValueError("Indirect station records")
    rows = _decode(read_metadata(path))
    matches = _matches({r["token"] for r in rows})
    if [(r["edition"], r["token"]) for r in rows] != [(k, t) for k, _, t in matches]:
        raise ValueError("Changed ITU row mapping")
    return rows


def _summary(rows: list[Row]) -> dict[str, Any]:
    registered = [r for r in rows if r["registration"]]
    if (
        len(registered) != 1
        or registered[0]["edition"] != "3rd"
        or not re.fullmatch("[0-9]{6}", registered[0]["registration"])
        or registered[0]["administration"] != "CAN"
        or not registered[0]["token"].startswith("316")
    ):
        raise ValueError("Reassess the issuing administration and number format")
    return dict(
        appearances=len(rows),
        distinct_motion_identifiers=len({r["token"] for r in rows}),
        entries_with_registration=len(registered),
        registration_digits=6,
        registration_first_compilation="December 2026",
        administration_of_registered_entry="Canada",
        administration_matches_radio_prefix=True,
        separate_flag_field=False,
        verified_assignments=0,
        independently_measured_lengths=0,
        labels_admitted=0,
    )


def screen() -> dict[str, Any]:
    return _summary(_rows())
