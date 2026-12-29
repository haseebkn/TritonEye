"""Public commitments, synthetic register layouts and ambiguous entries."""

from __future__ import annotations

import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from agents import phase8ga
from agents import phase8gi as study
from agents import phase8gi_registry as reg

ENTRY = {"registration": "000001", "name": "Fictional Survey"}
ROW = dict(
    number="000001",
    name="fictional  SURVEY",
    imo="1234567",
    hull="",
    date="45000",
    length="25",
)


def _sheet(*, duplicate: bool = False, epoch: str = "0") -> list[reg.Fields]:
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr(
            "xl/workbook.xml", f'<workbook><workbookPr date1904="{epoch}"/></workbook>'
        )
        strings = list(reg.HEADERS.values()) + [ROW["name"]]
        z.writestr(
            "xl/sharedStrings.xml",
            "<sst>" + "".join(f"<si><t>{x}</t></si>" for x in strings) + "</sst>",
        )
        headers = "".join(
            f'<c r="{c}2" t="s"><v>{i}</v></c>'
            for i, c in enumerate(("B", "C", "D", "E", "I", "AA"))
        )
        if duplicate:
            headers += '<c r="AB2" t="s"><v>0</v></c>'
        z.writestr(
            "xl/worksheets/sheet1.xml",
            f"""
            <worksheet xmlns="urn:sample"><sheetData>
              <row r="1"/><row r="2">{headers}</row>
              <row r="3"><c r="B3"><v>000001</v></c><c r="C3" t="s"><v>6</v></c>
              <c r="D3"><v>1234567</v></c><c r="I3"><v>45000</v></c>
              <c r="AA3"><v>25</v></c></row>
            </sheetData></worksheet>""",
        )
    with ZipFile(data) as workbook:
        return list(reg._sheet(workbook))


def test_shifted_header_and_sparse_rows() -> None:
    rows = _sheet()
    assert rows == [ROW]
    summary, imo = reg._compare(rows, ENTRY)
    assert summary["joint_matches"] == 1
    assert summary["positive_register_length"]
    assert not summary["hull_field_present"]
    assert summary["certificate_or_registration_before_september_2026"]
    assert imo == ROW["imo"]
    assert all(k not in json.dumps(summary) for k in (imo, ROW["name"], ROW["number"]))


def test_reject_ambiguous_layout_and_wrong_date_basis() -> None:
    with pytest.raises(ValueError, match="ambiguous register header"):
        _sheet(duplicate=True)
    with pytest.raises(ValueError, match="date basis"):
        _sheet(epoch="1")


@pytest.mark.parametrize(
    "changes",
    [
        {"number": "1"},
        {"number": "001001"},
        {"name": "Fictional-Survey"},
        {"date": "unavailable"},
        {"imo": "1234560"},
        {"imo": "1111111"},
        {"imo": ""},
    ],
)
def test_no_lossy_or_invalid_join(changes: reg.Fields) -> None:
    with pytest.raises(ValueError):
        reg._compare([ROW | changes], ENTRY)


@pytest.mark.parametrize(
    "changes",
    [{"name": "Other"}, {"number": "000002"}, {"name": "Other", "number": "000002"}],
)
def test_duplicate_number_name_or_imo_stops_selection(changes: reg.Fields) -> None:
    with pytest.raises(ValueError, match="ambiguous|IMO"):
        reg._compare([ROW, ROW | changes], ENTRY)


def test_missing_length_is_unknown() -> None:
    assert not reg._compare([ROW | {"length": ""}], ENTRY)[0][
        "positive_register_length"
    ]


def test_reject_replaced_workbook_before_parsing(tmp_path: Path) -> None:
    path = tmp_path / "large.xlsx"
    path.write_bytes(b"not a workbook")
    with pytest.raises(ValueError, match="Changed registry source"):
        reg._read(path, reg.BOOK)


def test_public_verification_needs_no_private_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(reg, "ROOT", tmp_path)
    monkeypatch.setattr(reg, "screen", lambda: pytest.fail("Unexpected local access"))
    r = study.report()
    study.verify(r)
    assert r["public"]["reader_status_at_freeze"] == "pending"
    assert not any(
        r["public"][key]
        for key in (
            "new_reference_labels",
            "test_access",
            "regional_scoring",
            "detector_run",
            "independent_water_km2",
            "external_inquiries_sent",
            "new_split_assignments",
            "reinstated_passes",
        )
    )
    with pytest.raises(ValueError, match="local"):
        study.report(rebuild=True)
    r["public"]["new_reference_labels"] = 1
    with pytest.raises(ValueError, match="protocol"):
        study.verify(r)


def test_unknown_coverage_and_unevaluated_are_preserved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    report = phase8ga._read(study.RECEIPT)
    study.verify(report)
    local = report["local"]
    assert local["registry"]["registration"]["joint_matches"] == 1
    assert local["registry"]["verified_assignments"] == 0
    assert local["registry"]["independently_measured_lengths"] == 0
    assert local["flight_discovery"]["flight_occurrence"] == "unknown"
    assert local["october"]["october_matching_brackets"] is None
    local["october"]["october_matching_brackets"] = 0
    with pytest.raises(ValueError, match="results"):
        study.verify(report)
    altered = tmp_path / "replaced.json"
    altered.write_text(json.dumps(report), encoding="utf8")
    monkeypatch.setattr(study, "RECEIPT", altered)
    with pytest.raises(ValueError, match="frozen"):
        study.verify(study.report())
