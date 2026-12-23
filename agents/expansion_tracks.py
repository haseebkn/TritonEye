"""Stream pinned PANGAEA navigation releases for historical catalogue screening.

The 60-second sample has no interpolated or gap rows. Use a second pass with
candidate intervals, then require has_direct_coverage before a direct match.
"""

import os
import tempfile
from bisect import bisect_left
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from io import BufferedReader
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from agents.ais_validation import utc_string
from agents.artifacts import REPO_ROOT
from agents.ingest.storage import require_space
from agents.mastertrack_source import Archive, _download, _release, _verify
from agents.public_cache import PublicCacheError
from agents.public_tracks import Fix
from agents.track_geometry import distance_m
from agents.voyage_overlap import MAX_SPEED_M_S

ROOT = REPO_ROOT / "data/public_navigation/expansion/tracks"
_SECOND = timedelta(seconds=1)
_HEADER = b"Date/Time (UTC)\tLatitude\tLongitude\tFlag for data source"
_FLAGS = (b"1", b"2", b"3", b"INTERP", b"GAP")
_Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class Track(Archive):
    vessel_group: str
    first_utc: str
    counts: tuple[int, ...]
    license: str = "CC-BY-4.0"


def _track(
    voyage: str,
    dataset: int,
    size: int,
    sha256: str,
    first: str,
    counts: tuple[int, ...],
) -> Track:
    release = _release(voyage, dataset, size, sha256)
    return Track(
        release.filename,
        release.doi,
        release.url,
        size,
        sha256,
        "Maria S. Merian" if voyage.startswith("MSM") else "Meteor",
        first,
        counts,
    )


# UTC start and observed counts in _FLAGS order, from each full-file scan.
TRACKS = {
    "MSM129_2": _track(
        "MSM129_2",
        972534,
        112421632,
        "dfa138871bb5736b6140af710157c4c6044bf1bea1c32aca6078ee36da2036c2",
        "2024-06-07T10:49:40Z",
        (2497221, 23, 1010, 0, 0),
    ),
    "M184": _track(
        "M184",
        954821,
        16692407,
        "a59bdd641a5d18547db73e11ad261dc19da7c3c859494d4f95ab39e57ba740ba",
        "2022-08-12T08:00:00Z",
        (2926544, 2527, 44, 66, 484),
    ),
    "MSM120": _track(
        "MSM120",
        964021,
        139147173,
        "fef5c22811c8496923ab3d55b70b2d2038eee47318148fdb13487516907ebbc5",
        "2023-08-15T16:00:03Z",
        (3091879, 1, 275, 0, 0),
    ),
    "MSM111": _track(
        "MSM111",
        952940,
        15361568,
        "44aadc21ec05b164b7ee0de5cb35b63ccd483a9f8b4c6037de7124aff6f135f6",
        "2022-09-02T08:00:00Z",
        (2775758, 0, 498, 3, 0),
    ),
}


def _member(archive: ZipFile, voyage: str) -> ZipInfo:
    entries = archive.infolist()
    if (
        len(entries) != 1
        or entries[0].filename != f"{voyage}_mastertrack.txt"
        or entries[0].compress_type not in (ZIP_STORED, ZIP_DEFLATED)
        or entries[0].flag_bits & 1
        or not 0 < entries[0].file_size <= 256 * 1024**2
    ):
        raise ValueError("Invalid mastertrack archive layout")
    return entries[0]


def ensure_track(voyage: str, *, offline: bool = True) -> Path:
    """Reuse a verified ZIP. Only an explicit opt-in fetches a missing release."""
    if voyage not in TRACKS or ROOT.is_symlink():
        raise PublicCacheError("Unknown voyage or unsafe mastertrack directory")
    release = TRACKS[voyage]
    path = ROOT / release.filename
    try:
        _verify(path, release)
    except FileNotFoundError:
        if offline is not False:
            raise PublicCacheError(f"Missing offline track for {voyage}") from None
        ROOT.mkdir(parents=True, exist_ok=True)
        require_space(ROOT, release.size, phase="PANGAEA track download")
        fd, name = tempfile.mkstemp(dir=ROOT, suffix=".part")
        staged = Path(name)
        try:
            with os.fdopen(fd, "wb") as out, closing(_download(release)) as chunks:
                for chunk in chunks:
                    out.write(chunk)
            _verify(staged, release)
            with ZipFile(staged) as archive:
                _member(archive, voyage)
            try:
                if os.name == "nt":
                    os.rename(staged, path)
                else:
                    os.link(staged, path)
            except FileExistsError:
                _verify(path, release)
        finally:
            staged.unlink(missing_ok=True)
    return path


def _bounds(start: datetime, end: datetime) -> _Interval:
    if start.utcoffset() is None or end.utcoffset() is None or start > end:
        raise ValueError("Expected ordered timezone-aware interval")
    a, b = start.astimezone(UTC), end.astimezone(UTC)
    return a.replace(microsecond=0), b.replace(microsecond=0) + _SECOND * bool(
        b.microsecond
    )


def has_direct_coverage(fixes: list[Fix], start: datetime, end: datetime) -> bool:
    """Require every whole-second bracket and check each step against 15 m/s."""
    first, last = _bounds(start, end)
    index = bisect_left(fixes, first, key=lambda f: f.time)
    previous: Fix | None = None
    while first <= last:
        if index >= len(fixes) or fixes[index].time != first:
            return False
        current = fixes[index]
        if (
            previous
            and distance_m(previous.lon, previous.lat, current.lon, current.lat)
            > MAX_SPEED_M_S
        ):
            return False
        previous = current
        first += _SECOND
        index += 1
    return True


def read_track(
    voyage: str, intervals: list[tuple[datetime, datetime]] | None = None
) -> tuple[list[Fix], dict[str, Any]]:
    """Read direct fixes at +60 s steps from departure and every requested second.

    Both ends of each requested interval are rounded outward. Only flags 1–3
    contribute fixes. GAP and INTERP create holes even within a requested range.
    """
    windows = sorted(_bounds(a, b) for a, b in intervals or [])
    path = ensure_track(voyage)
    release = TRACKS[voyage]
    first = datetime.fromisoformat(release.first_utc)
    # Keep the hot loop naive UTC. Convert retained fixes to aware times.
    spans = [(a.replace(tzinfo=None), b.replace(tzinfo=None)) for a, b in windows]
    last = first.replace(tzinfo=None) - _SECOND
    fixes: list[Fix] = []
    counts = dict.fromkeys(_FLAGS, 0)
    cursor = sampled = 0
    with ZipFile(path) as archive:
        member = _member(archive, voyage)
        with archive.open(member) as src, BufferedReader(src, 1024**2) as stream:  # type: ignore[type-var]
            if stream.readline(128).rstrip(b"\r\n") != _HEADER:
                raise ValueError("Unexpected mastertrack header")
            for n, row in enumerate(stream):
                fields = row.rstrip(b"\r\n").split(b"\t")
                if len(fields) != 4 or len(fields[0]) != 19 or fields[0][10:11] != b"T":
                    raise ValueError("Malformed mastertrack row")
                stamp, lat, lon, flag = fields
                t = datetime.fromisoformat(stamp.decode("ascii"))
                if t != last + _SECOND:
                    raise ValueError(
                        "Missing, repeated or unexpected navigation second"
                    )
                last = t
                if flag not in counts:
                    raise ValueError("Invalid mastertrack quality flag")
                counts[flag] += 1
                if flag == b"GAP":
                    if lat or lon:
                        raise ValueError("A GAP cannot carry coordinates")
                    continue
                x, y = float(lon), float(lat)
                if not (-180 <= x <= 180 and -90 <= y <= 90):
                    raise ValueError("Invalid navigation coordinates")
                if flag == b"INTERP":
                    continue
                while cursor < len(spans) and spans[cursor][1] < t:
                    cursor += 1
                minute = n % 60 == 0
                if minute or (cursor < len(spans) and spans[cursor][0] <= t):
                    fixes.append(Fix(t.replace(tzinfo=UTC), x, y))
                    sampled += minute
    if tuple(counts.values()) != release.counts:
        raise ValueError("Mastertrack row or quality totals differ from the release")
    return fixes, {
        "source": release.url,
        "doi": release.doi,
        "license": release.license,
        "vessel_group": release.vessel_group,
        "archive_bytes": release.size,
        "archive_sha256": release.sha256,
        "first_utc": utc_string(first),
        "last_utc": utc_string(last.replace(tzinfo=UTC)),
        "rows": sum(counts.values()),
        "flag_counts": {flag.decode("ascii"): count for flag, count in counts.items()},
        "minute_fixes": sampled,
    }
