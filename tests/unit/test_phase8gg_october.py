"""Offline controls for the NOAA availability check. All inputs are synthetic."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest

from agents import phase8gf_ais as ais
from agents import phase8gg_october as oct_check

INDEX = "".join(
    f'<a href="ais-{date(2026, 1, 1) + timedelta(days=n)}.csv.zst"></a>'
    for n in range(273)
).encode()
LISTING = (
    f'<EnumerationResults ContainerName="{oct_check.CONTAINER}">'
    f"<Prefix>{oct_check.PREFIX}</Prefix><Blobs/><NextMarker/></EnumerationResults>"
).encode()


@pytest.mark.parametrize(
    ("source", "replacement"),
    [
        (b"<NextMarker/>", b""),
        (b"<NextMarker/>", b"<NextMarker>more</NextMarker>"),
        (b"<Blobs/>", b""),
        (b"<Blobs/>", b"<Blobs><Blob/></Blobs>"),
        (b"2026-10-", b"2026-11-"),
        (b"net/ais/", b"net/other/"),
    ],
)
def test_unknown_or_nonempty_listing_is_not_empty(
    source: bytes, replacement: bytes
) -> None:
    with pytest.raises(ValueError, match="listing"):
        oct_check._archive(INDEX, LISTING.replace(source, replacement))


def test_duplicate_day_hiding_a_gap() -> None:
    with pytest.raises(ValueError, match="calendar"):
        oct_check._archive(INDEX.replace(b"08-22", b"08-21"), LISTING)


def test_pending_is_not_a_negative_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "index.html").write_bytes(INDEX)
    (tmp_path / "listing.xml").write_bytes(LISTING)
    monkeypatch.setattr(oct_check, "LISTING", sha256(LISTING).hexdigest())
    monkeypatch.setattr(ais, "INDEX", sha256(INDEX).hexdigest())
    leads = []
    for month, day in [(9, 18), (9, 18), (9, 22), (10, 4), (10, 4), (10, 8)]:
        stamp = datetime(2026, month, day, 13, 42, tzinfo=UTC)
        leads.append(
            dict(start=stamp, end=stamp + timedelta(seconds=10), token="private")
        )
    monkeypatch.setattr(ais, "_targets", lambda: ({"private"}, leads))
    result = oct_check.screen(tmp_path)
    assert result["pending_october_days"] == 2
    assert result["pending_october_brackets"] == 3
    assert result["previously_screened"] == 3
    assert result["october_brackets_evaluated"] == 0
    assert result["october_matching_brackets"] is None
    assert "private" not in json.dumps(result)
    assert "2026-10-" not in json.dumps(result)
    leads[-1]["end"] = stamp + timedelta(days=1)
    with pytest.raises(ValueError, match="bracket"):
        oct_check.screen(tmp_path)
    (tmp_path / "listing.xml").write_bytes(LISTING + b"\n")
    with pytest.raises(ValueError, match="snapshot"):
        oct_check.screen(tmp_path)
