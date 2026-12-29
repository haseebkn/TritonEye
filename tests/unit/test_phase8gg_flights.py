"""Synthetic archive checks without local Canadian data or network access."""

import io
import json
import zipfile

import pytest

from agents import phase8ge_ice
from agents import phase8gg_flights as flights


def _pages(count: int = 1) -> dict[str, bytes]:
    item = dict(
        id="resource",
        name="Index",
        name_translated={"fr": "Trajectoire"},
        url=flights.queries()["index"],
    )
    row = dict(id="dataset", title="Airborne radar", resources=[item])
    page = dict(success=True, result=dict(count=count, results=[row]))
    return dict.fromkeys(flights.TERMS, json.dumps(page).encode())


def test_catalogue_deduplicates_across_languages() -> None:
    result = flights._catalogue(_pages())
    assert result["datasets"] == result["resources"] == result["distinct_urls"] == 1
    assert result["resource_names_or_urls_matching_keywords"] == 1
    assert result["titles_matching_keywords"] == 1


def test_missing_page_is_not_no_match() -> None:
    with pytest.raises(ValueError, match="Incomplete"):
        flights._catalogue(_pages(2))


def test_changed_archive_rejected_before_decoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(flights, "_read", lambda path: b"changed")
    with pytest.raises(ValueError, match="Changed Canadian"):
        flights.screen()


def _archive(coords: str) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(
            "CV-580.kml",
            f'<kml xmlns="urn:test"><Placemark><coordinates>{coords}</coordinates>'
            "</Placemark></kml>",
        )
    return stream.getvalue()


def test_airborne_index_broad_intersection() -> None:
    raw = _archive("-63,51,0 -61,51,0 -61,50,0 -63,51,0")
    assert flights._bounds(raw) == {"footprints": 1, "broad_box_intersections": 1}


def test_invalid_index_cannot_suggest_no_flights() -> None:
    with pytest.raises(ValueError, match="coordinates"):
        flights._bounds(_archive("-64,nan -60,52 -62,52 -64,nan"))


def test_products_are_not_independent_visits() -> None:
    rows = []
    for i in range(1, 45):
        date = "2026/02/22" if i < 3 else "2026/03/22"
        variant = "CT" if i == 1 else "C"
        rows.append(
            f'<td class="numberCol">{i}</td>\n'
            f'<td class="nameCol">Cabot Strait - WIS122{variant}</td>\n'
            f'<td class="timeCol">{date} 06:00:00</td>\n'
        )
    raw = "".join(rows).encode()
    result = flights._east(raw)
    assert result["selected_rows"] == result["selected_cabot_strait_variants"] == 2
    assert result["distinct_selected_timestamps"] == 1
    with pytest.raises(ValueError, match="Incomplete"):
        flights._east("".join(rows[1:]).encode())
    with pytest.raises(ValueError, match="Malformed"):
        flights._east(raw.replace(b">44<", b">43<"))


def test_season_is_not_calendar_year_and_duplicate_is_not_another_report() -> None:
    row = "2026,1,02/05/2026,0001,54,-58,SAT-LOW,S,B,RCM2\n"
    raw = phase8ge_ice.HEADER + "\n" + row + row
    raw += row.replace("02/05/2026", "10/05/2025")
    raw += row.replace("02/05/2026", "02/28/2026").replace("SAT-LOW", "R/V")
    result = flights._methods(raw.encode())
    assert result["february_methods"] == {"SAT-LOW": 1, "R/V": 1}
    assert result["selected_methods"] == {"SAT-LOW": 1}
    assert result["days_with_sightings"] == 1
    assert result["selected_days"] == 4
