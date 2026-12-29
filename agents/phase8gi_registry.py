"""Offline check of one ITU registration against a private register copy."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from agents import phase8gf_ais as ais
from agents import phase8gi_station as station
from agents.ais_validation import finite_number
from agents.artifacts import REPO_ROOT
from agents.public_cache import read_metadata

ROOT = REPO_ROOT / "data/research/phase8gi"
BOOK = "a8c4f9edde5b53d2d01c2e1d0873c7f477b6b8779788faa949ea78bc5f903e95"
CATALOGUE = "08b9bad93ef4abce2c1fe97ee4a66bf4d3ee265a6f7a4e879dd8258ec6185057"
DIRECTORY = "4b0f706f03ce5ffbe75801e91a9876d1c96eb97f8afc320ed91327307bc53c85"
METADATA = "b3e79eaadde87aeca511cc63ad7d24eb227cd8250378d52c8e5b59d8f30a65e8"
RESOURCE = "0b5a739d-b01e-43df-8757-7fc1453baec5"
HEADERS = {
    "number": "Official Number",
    "name": "Vessel Name",
    "imo": "IMO Vessel Number",
    "hull": "Hull Number",
    "date": "Certificate Issuing date or Registration date",
    "length": "Length",
}
Row = dict[str, Any]
Fields = dict[str, str]


def public() -> Row:
    return dict(
        workbook_sha256=BOOK,
        catalogue_sha256=CATALOGUE,
        catalogue_resource=RESOURCE,
        fields=HEADERS.copy(),
        pacific_projection_sha256=DIRECTORY,
        pacific_metadata_sha256=METADATA,
        nafo_sha256=ais.REGISTER,
    )


def _read(path: Path, expected: str) -> bytes:
    if path.resolve() != path:
        raise ValueError("Indirect registry source")
    raw = read_metadata(path)
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Changed registry source")
    return raw


def _sheet(book: ZipFile) -> Iterator[Fields]:
    """Read the fixed, hash-checked workbook by cell address, including sparse rows."""
    pr = ET.fromstring(book.read("xl/workbook.xml")).find("{*}workbookPr")
    if pr is not None and pr.get("date1904", "false") not in ("false", "0"):
        raise ValueError("Unexpected workbook date basis")
    strings = [
        "".join(item.itertext())
        for item in ET.fromstring(book.read("xl/sharedStrings.xml"))
    ]
    mapping: Fields = {}
    with book.open("xl/worksheets/sheet1.xml") as stream:
        for _, row in ET.iterparse(stream):
            if not row.tag.endswith("}row"):
                continue
            number = row.attrib["r"]
            cells: Fields = {}
            for cell in row:
                address = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", cell.attrib["r"])
                if not address or address[2] != number or address[1] in cells:
                    raise ValueError("Invalid workbook cell reference")
                v = cell.findtext("{*}v") or ""
                if cell.get("t") == "s":
                    if not v.isdigit() or int(v) >= len(strings):
                        raise ValueError("Invalid shared string index")
                    v = strings[int(v)]
                cells[address[1]] = v.strip()
            row.clear()
            if not mapping:
                if not any(cells.values()):
                    continue
                for key, header in HEADERS.items():
                    cols = [c for c, value in cells.items() if value == header]
                    if len(cols) != 1:
                        raise ValueError("Missing or ambiguous register header")
                    mapping[key] = cols[0]
                continue
            yield {key: cells.get(col, "") for key, col in mapping.items()}
    if not mapping:
        raise ValueError("Missing register header")


def _name(value: str) -> str:
    return " ".join(value.casefold().split())


def _compare(rows: Iterable[Fields], entry: Fields) -> tuple[Row, str]:
    """Ambiguous names, official numbers or IMO numbers cannot select a hull."""
    numbers: Counter[str] = Counter()
    imos: Counter[str] = Counter()
    names = 0
    selected = None
    for r in rows:
        if not re.fullmatch("[0-9]{6}", r["number"]) or not r["name"]:
            raise ValueError("Invalid registry key")
        numbers[r["number"]] += 1
        imos[r["imo"]] += 1
        if _name(r["name"]) == _name(entry["name"]):
            names += 1
            if r["number"] == entry["registration"]:
                selected = r
    if selected is None or numbers[entry["registration"]] != 1 or names != 1:
        raise ValueError("Missing or ambiguous number and name")
    imo = selected["imo"]
    if (
        not re.fullmatch("[1-9][0-9]{6}", imo)
        or len(set(imo)) == 1
        or imos[imo] != 1
        or sum(int(n) * (7 - i) for i, n in enumerate(imo[:6])) % 10 != int(imo[6])
    ):
        raise ValueError("Reassess the IMO lead")
    if not selected["date"].isdigit() or not 60 < int(selected["date"]) < 100000:
        raise ValueError("Invalid certificate or registration date")
    stamp = date(1899, 12, 30) + timedelta(days=int(selected["date"]))
    return (
        dict(
            rows=sum(numbers.values()),
            distinct_official_numbers=len(numbers),
            repeated_numbers=sum(n > 1 for n in numbers.values()),
            exact_number_matches=numbers[entry["registration"]],
            normalized_name_matches=names,
            joint_matches=1,
            unique_imo_with_valid_check_digit=True,
            hull_field_present=bool(selected["hull"]),
            certificate_or_registration_before_september_2026=stamp < date(2026, 9, 1),
            positive_register_length=(finite_number(selected["length"]) or 0) > 0,
        ),
        imo,
    )


def _key(value: str) -> str:
    # Broader discovery comparison only. Never use this key for a registry join.
    return re.sub("[^A-Z0-9]", "", unicodedata.normalize("NFKD", value.upper()))


def _other_sources(root: Path, entry: Fields, imo: str) -> Row:
    meta = json.loads(_read(root / "pacific.json", METADATA))
    if meta["projection_sha256"] != DIRECTORY:
        raise ValueError("Changed directory projection")
    source = _read(root / "pacific.csv", DIRECTORY).decode("utf8")
    reader = csv.DictReader(io.StringIO(source))
    if reader.fieldnames != ["VRN", "VESSEL", "VESSEL_OAL"]:
        raise ValueError("Changed Pacific directory layout")
    rows = list(reader)
    if len(rows) != meta["rows"] or any(
        (finite_number(r["VESSEL_OAL"]) or 0) <= 0 for r in rows
    ):
        raise ValueError("Changed Pacific length fields")
    name = _key(entry["name"])
    raw = _read(ais.ROOT.parent / "notified.txt", ais.REGISTER)
    nafo = ais._notified(raw, [{"imo": imo}])
    table = json.loads(zlib.decompress(base64.b64decode(raw, validate=True), -15))
    records = [s.split("~") for s in table["data"].split("|")]
    return dict(
        pacific=dict(
            source_sha256=meta["source_sha256"],
            rows=len(rows),
            distinct_vrns=len({r["VRN"] for r in rows}),
            distinct_names=len({r["VESSEL"] for r in rows}),
            name_matches=sum(_key(r["VESSEL"]) == name for r in rows),
            numeric_join_used=False,
        ),
        nafo=dict(
            rows=nafo["rows"],
            imo_matches=nafo["matching_rows"],
            name_matches=sum(_key(r[3]) == name for r in records),
            call_sign_matches=sum(
                _key(r[2]) == _key(entry["call_sign"]) for r in records
            ),
        ),
    )


def screen(root: Path = ROOT) -> tuple[Row, str, Fields]:
    """The last two return values are private inputs to the local AIS comparison."""
    stations = station._rows()
    station._summary(stations)
    (entry,) = [r for r in stations if r["registration"]]
    book = _read(root / "drive/large.xlsx", BOOK)
    catalogue = json.loads(_read(root / "registry/large.json", CATALOGUE))
    (resource,) = [r for r in catalogue["result"]["resources"] if r["id"] == RESOURCE]
    with ZipFile(io.BytesIO(book)) as z:
        core = ET.fromstring(z.read("docProps/core.xml"))
        registration, imo = _compare(_sheet(z), entry)
    return (
        dict(
            workbook_bytes=len(book),
            workbook_modified_utc=core.findtext("{*}modified"),
            portal_bytes=resource["size"],
            portal_size_matches=resource["size"] == len(book),
            independently_authenticated_copy=False,
            registration=registration,
            **_other_sources(root / "registry", entry, imo),
            confirmed_by_registrar=False,
            verified_assignments=0,
            independently_measured_lengths=0,
            labels_admitted=0,
        ),
        imo,
        entry,
    )
