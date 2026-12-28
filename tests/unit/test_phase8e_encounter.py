"""Small synthetic catalogue checks without network or imagery."""

from datetime import datetime
from typing import Any

import pytest

from agents import phase8e_encounter as e

PRODUCT = "S1B_IW_GRDH_1SDH_20200606T154454_20200606T154519_021915_029976_6E26"
FIXES = {datetime(2020, 6, 6, 15, m): (15.6, 78.2) for m in (40, 50)}


def page() -> dict[str, Any]:
    shape = {
        "type": "Polygon",
        "coordinates": [[[15, 78], [16, 78], [16, 79], [15, 79], [15, 78]]],
    }
    return {
        "@odata.count": 2,
        "value": [
            dict(Name=PRODUCT + ext, Online=True, GeoFootprint=shape)
            for ext in (".SAFE", "_COG.SAFE")
        ],
    }


def test_aliases_and_full_fix_bracket() -> None:
    p = page()
    result = e.screen(p, FIXES)
    assert result["records_including_aliases"] == 2
    assert result["iw_grdh_hh_hv_native_slices"] == 1
    assert result["coarse_single_hull_passes"] == 1
    assert result["coarse_dates_utc"] == ["2020-06-06"]
    assert e.screen(p, {})["native_record_outcomes"] == {"no_full_bracket": 1}
    altered = {**FIXES, datetime(2020, 6, 6, 15, 50): (16.5, 78.2)}
    assert e.screen(p, altered)["coarse_single_hull_passes"] == 0
    p["value"][0]["Online"] = False
    assert e.screen(p, FIXES)["online_passes"] == 0


def test_no_incomplete_results() -> None:
    p = page()
    for key, value in [("@odata.count", 3), ("@odata.nextLink", "more")]:
        with pytest.raises(ValueError, match="Incomplete"):
            e.screen({**p, key: value}, FIXES)
    p["value"][1] = p["value"][0]
    with pytest.raises(ValueError, match="duplicated"):
        e.screen(p, FIXES)


def test_reject_empty_positive_control(monkeypatch: pytest.MonkeyPatch) -> None:
    response = b'{"results":[],"totalCount":0,"htmlSummary":"SO275 MSM92 MSM123"}'
    monkeypatch.setattr(e, "_fetch", lambda _: response)
    with pytest.raises(ValueError, match="campaign"):
        e._campaigns()
