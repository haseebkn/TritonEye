"""Offline AIS cross-check. Never emit radio identifiers, call signs or positions."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any, BinaryIO

from agents import hh_hv_offshore as historic
from agents import phase8gf_ais as ais
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import read_metadata

ROOT = REPO_ROOT / "data/research/phase8gi/ais"
IDENTITY = "3d141909b473346d0f09aa58ae6528dd5098418f3f02acbe699a76a8fdd59381"
DIAGNOSTIC = "2c387672083ddea65c7c408a3f5d2818948e15c42ffc88de2dd85d24a2e6cc7f"
ROWS = 69_980_522
Row = dict[str, Any]


def public() -> Row:
    return dict(
        archive_sha256=ais.COMPRESSED,
        index_sha256=ais.INDEX,
        inventory_sha256=ais.PLAN,
        identity_sha256=IDENTITY,
        diagnostic_sha256=DIAGNOSTIC,
        days=list(ais.DAYS),
        rows=ROWS,
    )


def _hits(batch: bytes, needles: tuple[bytes, ...]) -> list[bytes]:
    """The batch ends on a row boundary. Parse each matching row once."""
    folded = batch.upper()
    starts = set()
    for needle in needles:
        offset = folded.find(needle)
        while offset >= 0:
            starts.add(folded.rfind(b"\n", 0, offset) + 1)
            end = folded.find(b"\n", offset)
            if end < 0:
                break
            offset = folded.find(needle, end + 1)
    result = []
    for start in sorted(starts):
        stop = batch.find(b"\n", start)
        result.append(batch[start : stop if stop >= 0 else len(batch)])
    return result


def _scan(
    stream: BinaryIO, day: str, imo: str, entry: dict[str, str]
) -> tuple[int, list[tuple[str, str, str]]]:
    if stream.readline(1024).rstrip(b"\r\n") != historic._HEADER:
        raise ValueError("Changed NOAA header")
    call = entry["call_sign"].strip().upper()
    token = entry["token"]
    if not (
        re.fullmatch(r"[A-Z0-9]+", call)
        and re.fullmatch(r"[1-9][0-9]{6}", imo)
        and re.fullmatch(r"[1-9][0-9]{8}", token)
    ):
        raise ValueError("Unexpected comparison fields")
    needles = tuple(k.encode("ascii") for k in (imo, call, token))
    # Phase F validated the timestamp column on each row of these exact bytes.
    # Recount its day markers even for batches without any identity hits.
    day_marker = b"," + day.encode("ascii") + b" "
    count = 0
    hits = []
    while block := stream.read(4 * 1024**2):
        if not block.endswith(b"\n"):
            block += stream.readline()
        rows = block.count(b"\n") + int(not block.endswith(b"\n"))
        if block.count(day_marker) != rows:
            raise ValueError("Unexpected AIS source day")
        count += rows
        for line in _hits(block, needles):
            cells = next(csv.reader([line.decode("latin1")], strict=True))
            if (
                len(cells) != 17
                or cells[1][:10] != day
                or not re.fullmatch("[0-9]{9}", cells[0])
            ):
                raise ValueError("Unexpected candidate day or record")
            radio = cells[0]
            value = cells[8].strip().upper().removeprefix("IMO").strip()
            signal = cells[9].strip().upper()
            if value == imo or radio == token or signal == call:
                hits.append((radio, value, signal))
    if not count:
        raise ValueError("Empty AIS day")
    return count, hits


def _summarize(
    hits: list[tuple[str, str, str]], imo: str, entry: dict[str, str]
) -> Row:
    token = entry["token"]
    call = entry["call_sign"].strip().upper()
    return dict(
        matching_rows=len(hits),
        distinct_radio_numbers=len({m for m, i, c in hits}),
        exact_imo_rows=sum(i == imo for m, i, c in hits),
        exact_call_sign_rows=sum(c == call for m, i, c in hits),
        original_mmsi_rows=sum(m == token for m, i, c in hits),
        all_three_rows=sum((m, i, c) == (token, imo, call) for m, i, c in hits),
        imo_with_other_mmsi=sum(i == imo and m != token for m, i, c in hits),
        call_sign_with_other_mmsi=sum(c == call and m != token for m, i, c in hits),
        mmsi_or_call_with_other_imo=sum(
            (m == token or c == call)
            and i != imo
            and bool(re.fullmatch("[1-9][0-9]{6}", i))
            for m, i, c in hits
        ),
        mmsi_or_imo_with_other_call=sum(
            (m == token or i == imo) and c not in ("", "NULL", "N/A", call)
            for m, i, c in hits
        ),
    )


def _archive() -> None:
    files, _ = ais._inventory(ais.ROOT)
    hashes = {
        d + ".zst": ais._verify(ais.ROOT / (d + ".zst"), files[d]) for d in ais.DAYS
    }
    if digest(hashes) != ais.COMPRESSED:
        raise ValueError("Changed AIS archive")


def _rebuild(imo: str, entry: dict[str, str]) -> Row:
    codec = ais._zstd()
    counts = {}
    records = []
    for day in ais.DAYS:
        with io.BufferedReader(
            codec.open(ais.ROOT / (day + ".zst"), "rb"), buffer_size=1048576
        ) as stream:
            counts[day], matches = _scan(stream, day, imo, entry)
        records.extend(matches)
    if sum(counts.values()) != ROWS:
        raise ValueError("Unexpected AIS row count")
    return dict(
        files=len(counts),
        rows=ROWS,
        daily_counts_sha256=digest(counts),
        comparison=_summarize(records, imo, entry),
        verified_assignments=0,
        independently_measured_lengths=0,
        labels_admitted=0,
    )


def screen(imo: str, entry: dict[str, str], *, rebuild: bool = False) -> Row:
    if digest(dict(entry=entry, imo=imo)) != IDENTITY:
        raise ValueError("Changed private registration lead")
    _archive()
    if rebuild:
        result = _rebuild(imo, entry)
    else:
        path = ROOT / "diagnostic.json"
        if path.resolve() != path:
            raise ValueError("Indirect AIS diagnostic")
        result = json.loads(read_metadata(path))
    if (
        digest(result) != DIAGNOSTIC
        or result["rows"] != ROWS
        or result["files"] != len(ais.DAYS)
    ):
        raise ValueError("Changed AIS diagnostic")
    return result
