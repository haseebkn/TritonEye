"""Public PANGAEA voyage tables for overlap screening, independent of AIS.

Processing reports timestamp the master records in UTC. The ten-minute
tables expose minute precision. Preserve gaps and check one-second fixes
before precise localization.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from html.parser import HTMLParser


@dataclass(frozen=True)
class Source:
    url: str
    doi: str
    attribution: str
    license: str
    start: date
    end: date


@dataclass(frozen=True)
class Fix:
    time: datetime
    lon: float
    lat: float


def _source(number: int, citation: str, start: date, end: date) -> Source:
    doi = f"10.1594/PANGAEA.{number}"
    return Source(
        f"https://doi.pangaea.de/{doi}?format=textfile",
        doi,
        f"{citation}, PANGAEA, https://doi.org/{doi}",
        "CC-BY-4.0",
        start,
        end,
    )


SOURCES: dict[str, Source] = {
    "MSM123": _source(
        967497,
        "Marandino, Christa A (2024). Master tracks in different resolutions of "
        "MARIA S. MERIAN cruise MSM123, Halifax - St. John's, 2023-11-24 - "
        "2023-12-27 [dataset]. GEOMAR - Helmholtz Centre for Ocean Research Kiel",
        date(2023, 11, 24),
        date(2023, 12, 27),
    ),
    "M212": _source(
        987138,
        "Mertens, Christian (2025). Master tracks in different resolutions of "
        "METEOR cruise M212, Ponta Delgada - St. John's, 2025-07-30 - "
        "2025-09-02 [dataset]. Institute of Environmental Physics, University "
        "of Bremen",
        date(2025, 7, 30),
        date(2025, 9, 2),
    ),
    "M213": _source(
        993376,
        "Zabel, Matthias (2026). Master tracks in different resolutions of METEOR "
        "cruise M213, St. John's - Las Palmas, 2025-09-06 - 2025-10-07 [dataset]. "
        "MARUM - Center for Marine Environmental Sciences, University Bremen",
        date(2025, 9, 6),
        date(2025, 10, 7),
    ),
}


@dataclass(frozen=True)
class _Table:
    rows: int
    first: str
    last: str
    bounds: tuple[int, int, int, int]
    matrix_sha256: str


# Local hashes and counts from the full publisher HTML tables. PANGAEA's
# "Size" counts nonempty values of speed and course only. Bounds round the
# publisher's coverage outwards to whole degrees and include non-NL legs.
_TABLES = {
    SOURCES["MSM123"]: _Table(
        4717,
        "14:15",
        "12:25",
        (-64, 44, -48, 58),
        "48916ec2e4ebdf4195b72e046600d9a98f1abd0e17596fa37b5fc09b45d376e7",
    ),
    SOURCES["M212"]: _Table(
        4895,
        "08:20",
        "07:59",
        (-54, 37, -25, 51),
        "8659197d35a34f00b19d2e509821dfe29abc6a86e580e070590f08990c87e1dc",
    ),
    SOURCES["M213"]: _Table(
        4466,
        "13:46",
        "14:43",
        (-53, 28, -14, 58),
        "dfbc195ff3fa00f3913a8841b988704d2c49a26965543140d68dbba9ae167ad1",
    ),
}
_HEADER = "Date/Time\tLatitude\tLongitude\tSpeed [kn]\tCourse [deg]"
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?Z?")
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


def _table(source: Source) -> _Table:
    if source not in _TABLES:
        raise ValueError("Unrecognized navigation source")
    return _TABLES[source]


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Expected UTF-8 navigation table") from None


def _number(value: str) -> float:
    if not _NUMBER.fullmatch(value):
        raise ValueError("Invalid navigation number")
    return float(value)


def _parse_rows(lines: list[str], source: Source) -> list[Fix]:
    table = _table(source)
    if len(lines) != table.rows:
        raise ValueError("Incomplete navigation table")
    west, south, east, north = table.bounds
    fixes: list[Fix] = []
    for line in lines:
        row = line.split("\t")
        if len(row) != 5:
            raise ValueError("Invalid navigation column count")
        timestamp, latitude, longitude, speed, course = row
        if not _DATE.fullmatch(timestamp):
            raise ValueError("Invalid navigation timestamp")
        try:
            time = datetime.fromisoformat(timestamp).replace(tzinfo=UTC)
        except ValueError:
            raise ValueError("Invalid navigation timestamp") from None
        if not source.start <= time.date() <= source.end:
            raise ValueError("Fix outside voyage dates")
        if fixes and time <= fixes[-1].time:
            raise ValueError("Repeated or out-of-order navigation timestamp")
        lon, lat = _number(longitude), _number(latitude)
        if not (west <= lon <= east and south <= lat <= north):
            raise ValueError("Fix outside voyage bounds")
        # The first position following a gap can lack both derived values.
        if speed or course:
            if not (0 <= _number(speed) <= 100 and 0 <= _number(course) <= 360):
                raise ValueError("Invalid speed or course")
        fixes.append(Fix(time, lon, lat))
    if (
        fixes[0].time.strftime("%Y-%m-%dT%H:%M") != f"{source.start}T{table.first}"
        or fixes[-1].time.strftime("%Y-%m-%dT%H:%M") != f"{source.end}T{table.last}"
    ):
        raise ValueError("Incomplete voyage coverage")
    return fixes


def parse_matrix(data: bytes, source: Source) -> list[Fix]:
    """Validate a normalized, headerless rendering of the full HTML table."""
    if hashlib.sha256(data).hexdigest() != _table(source).matrix_sha256:
        raise ValueError("Navigation matrix SHA-256 mismatch")
    return _parse_rows(_decode(data).splitlines(), source)


def parse_track(data: bytes, source: Source) -> list[Fix]:
    """Read PANGAEA textfile. Only the primary citation establishes identity."""
    _table(source)
    metadata, sep, body = _decode(data).partition("*/")
    if not sep or not metadata.startswith("/* DATA DESCRIPTION:"):
        raise ValueError("Missing PANGAEA metadata")
    citations = re.findall(r"^Citation:[^\r\n]*", metadata, re.MULTILINE)
    if len(citations) != 1 or re.findall(
        r"\b10\.1594/PANGAEA\.\d+\b", citations[0]
    ) != [source.doi]:
        raise ValueError("PANGAEA citation DOI mismatch")
    licenses = re.findall(r"^License:[^\r\n]*", metadata, re.MULTILINE)
    if len(licenses) != 1 or not re.search(
        r"\bCC-BY-4\.0\b|creativecommons\.org/licenses/by/4\.0/", licenses[0]
    ):
        raise ValueError("Unexpected navigation license")
    lines = body.lstrip("\r\n").splitlines()
    if not lines or lines[0] != _HEADER:
        raise ValueError("Unexpected navigation header")
    return _parse_rows(lines[1:], source)


class _MatrixParser(HTMLParser):
    """Extract five-cell date rows. Only the pinned digest admits the result."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[str] = []
        self.cells: list[str] = []
        self.in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.cells = []
            self.in_cell = False
        elif tag == "td":
            self.cells.append("")
            self.in_cell = True

    def handle_data(self, data: str) -> None:
        if self.in_cell:
            self.cells[-1] += data

    def handle_endtag(self, tag: str) -> None:
        if (
            tag == "tr"
            and len(self.cells) == 5
            and _DATE.fullmatch(self.cells[0].strip())
        ):
            self.rows.append("\t".join(cell.strip() for cell in self.cells) + "\n")
        if tag in {"td", "tr"}:
            self.in_cell = False


def normalize_html(data: bytes, source: Source) -> bytes:
    """For ?format=html&full=yes, retain five trimmed cells and LF per row."""
    _table(source)
    parser = _MatrixParser()
    try:
        parser.feed(_decode(data))
        parser.close()
    except (AssertionError, ValueError):
        raise ValueError("Malformed navigation HTML") from None
    matrix = "".join(parser.rows).encode()
    parse_matrix(matrix, source)
    return matrix
