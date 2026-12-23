"""Additional PANGAEA 1 s master tracks for Phase 8A discovery.

Each release is a single-member ZIP of tab-separated rows
``Date/Time (UTC)  Latitude  Longitude  Flag for data source``. Flag 1 is the
primary sensor (the same definition as the pinned M212/M213 releases). Flags
2 and 3 (secondary sensors), INTERP and GAP are never primary. Minute rows
with flag 1 drive catalogue searches; requested seconds are then read from
the same archive. PANGAEA publishes no checksum, so the SHA-256 and size at
retrieval are recorded and checked on every later read.
"""

import hashlib
import json
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from agents.phase8a_r2r import UnavailableError, _get
from agents.public_cache import publish_once, read_metadata
from agents.public_tracks import Fix

Row = dict[str, Any]

HOSTS = {"download.pangaea.de"}
LICENSE = "CC-BY-4.0 (PANGAEA)"
PRIMARY = "PANGAEA master track flag 1 (primary position sensor), whole UTC second"
_HEADER = b"Date/Time (UTC)\tLatitude\tLongitude\tFlag for data source"
_FLAGS = {b"1", b"2", b"3", b"INTERP", b"GAP"}
# Frozen 14 Dec 2026 from a PANGAEA search for 1 s master tracks within the
# study-area envelope since 2016, excluding releases already pinned in
# expansion_tracks/mastertrack_source and tracks outside the North Atlantic.
RELEASES = {
    "MSM111": (952940, "MSM111_mastertrack.zip", "Maria S. Merian"),
    "M183": (954527, "M183_mastertrack.zip", "Meteor"),
    "MSM112": (957657, "MSM112_1_mastertrack.zip", "Maria S. Merian"),
    "MSM118": (964015, "MSM118_mastertrack.zip", "Maria S. Merian"),
    "MSM119": (964019, "MSM119_mastertrack.zip", "Maria S. Merian"),
    "MSM120": (964021, "MSM120_mastertrack.zip", "Maria S. Merian"),
    "MSM121": (965473, "MSM121_mastertrack.zip", "Maria S. Merian"),
    "MSM-X16": (968685, "MSM-X16_mastertrack.zip", "Maria S. Merian"),
    "MSM129_1": (972525, "MSM129_1_mastertrack.zip", "Maria S. Merian"),
    "MSM-X23": (996929, "MSM-X23_mastertrack.zip", "Maria S. Merian"),
    "MSM142": (996187, "MSM142_mastertrack.zip", "Maria S. Merian"),
    "MSM146": (999013, "MSM146_mastertrack.zip", "Maria S. Merian"),
    "MSM146_2": (999015, "MSM146_2_mastertrack.zip", "Maria S. Merian"),
}


def fetch(root: Path, voyage: str, offline: bool) -> tuple[Path, Row]:
    dataset, name, _ = RELEASES[voyage]
    folder = root / "sources" / "pangaea" / voyage
    path = folder / name
    receipt = folder / (name + ".json")
    if receipt.exists():
        meta = json.loads(read_metadata(receipt))
        if path.stat().st_size != meta["bytes"]:
            raise ValueError("Changed PANGAEA archive")
        return path, meta
    if offline:
        raise UnavailableError("PANGAEA archive not cached")
    folder.mkdir(parents=True, exist_ok=True)
    url = f"https://download.pangaea.de/dataset/{dataset}/files/{name}"
    partial = folder / (name + ".partial")
    _, sha, n = _get(url, stream_to=partial, hosts=HOSTS)
    partial.replace(path)
    meta = dict(
        url=url,
        doi=f"10.1594/PANGAEA.{dataset}",
        sha256=sha,
        bytes=n,
        retrieved_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    publish_once(receipt, json.dumps(meta, sort_keys=True).encode())
    return path, meta


def _stream(path: Path, sha256: str) -> Iterator[list[bytes]]:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024**2):
            digest.update(chunk)
    if digest.hexdigest() != sha256:
        raise ValueError("PANGAEA archive checksum mismatch")
    with ZipFile(path) as z:
        members = z.infolist()
        if len(members) != 1 or not members[0].filename.endswith("_mastertrack.txt"):
            raise ValueError("Unexpected master track archive layout")
        with z.open(members[0]) as f:
            if f.readline().rstrip(b"\r\n") != _HEADER:
                raise ValueError("Unexpected master track header")
            last = None
            for line in f:
                fields = line.rstrip(b"\r\n").split(b"\t")
                if len(fields) != 4 or len(fields[0]) != 19:
                    raise ValueError("Malformed navigation row")
                if fields[3] not in _FLAGS:
                    raise ValueError("Invalid navigation quality flag")
                if last is not None and fields[0] <= last:
                    raise ValueError("Unordered or repeated navigation second")
                last = fields[0]
                yield fields


def minute_track(path: Path, sha256: str) -> list[Fix]:
    fixes = []
    for stamp, lat, lon, flag in _stream(path, sha256):
        if flag == b"1" and stamp.endswith(b":00"):
            t = datetime.fromisoformat(stamp.decode()).replace(tzinfo=UTC)
            x, y = float(lon), float(lat)
            if not (-180 <= x <= 180 and -90 <= y <= 90):
                raise ValueError("Invalid navigation coordinate")
            fixes.append(Fix(t, x, y))
    return fixes


def seconds(path: Path, sha256: str, wanted: set[datetime]) -> dict[datetime, Any]:
    keys = {t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S").encode() for t in wanted}
    result = {}
    for stamp, lat, lon, flag in _stream(path, sha256):
        if stamp in keys:
            t = datetime.fromisoformat(stamp.decode()).replace(tzinfo=UTC)
            primary = flag == b"1"
            result[t] = dict(
                lon=float(lon) if primary else float("nan"),
                lat=float(lat) if primary else float("nan"),
                flag="1" if primary else "0",
            )
    return result


def search(
    root: Path,
    offline: bool,
    hits_for: Callable[[list[Fix]], list[Row]],
    interval: Callable[[Row], Iterable[datetime]],
    voyages: Iterable[str] | None = None,
    log: Callable[[str], object] = print,
) -> Iterator[tuple[Row, str, str, Row, dict[datetime, Any]]]:
    for voyage in voyages or RELEASES:
        try:
            path, meta = fetch(root, voyage, offline)
        except (UnavailableError, OSError) as exc:
            log(f"PANGAEA {voyage}: skipped ({exc})")
            continue
        hits = hits_for(minute_track(path, meta["sha256"]))
        log(f"PANGAEA {voyage}: {len(hits)} HH/HV interior slices")
        if not hits:
            continue
        fixes = seconds(path, meta["sha256"], {t for h in hits for t in interval(h)})
        source = dict(
            url=meta["url"],
            doi=meta["doi"],
            sha256=meta["sha256"],
            license=LICENSE,
            primary_definition=PRIMARY,
        )
        for h in hits:
            yield h, RELEASES[voyage][2], voyage, source, fixes
