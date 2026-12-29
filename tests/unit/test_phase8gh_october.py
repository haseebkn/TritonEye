"""Synthetic metadata only, including partial and conflicting October releases."""

from __future__ import annotations

import json
import sys
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest

from agents import phase8gf_ais as ais
from agents import phase8gg_october as prior
from agents import phase8gh_october as check


def _html(*days: int) -> bytes:
    calendar = [date(2026, 1, 1) + timedelta(days=n) for n in range(273)]
    calendar.extend(date(2026, 10, d) for d in days)
    index = "".join(f'<a href="ais-{day}.csv.zst"></a>' for day in calendar)
    return (
        "<html><head><title>Index of /ais/csv2/csv2026</title></head><body>"
        f'<a href="../"></a>{index}<a href="index.html"></a></body></html>'
    ).encode()


def _xml(*days: int) -> bytes:
    body = ""
    for day in days:
        name = f"{prior.PREFIX}{day:02}.csv.zst"
        body += (
            f"<Blob><Name>{name}</Name><Url>{prior.CONTAINER}{name}</Url>"
            "<Properties><BlobType>BlockBlob</BlobType><Content-Length>123</Content-Length>"
            "<Etag>tag</Etag><Content-MD5>AAAAAAAAAAAAAAAAAAAAAA==</Content-MD5>"
            "</Properties></Blob>"
        )
    return (
        f'<EnumerationResults ContainerName="{prior.CONTAINER}">'
        f"<Prefix>{prior.PREFIX}</Prefix><Blobs>{body}</Blobs>"
        "<NextMarker/></EnumerationResults>"
    ).encode()


def _put(root: Path, index: bytes, listing: bytes) -> tuple[str, str]:
    (root / "index.html").write_bytes(index)
    (root / "listing.xml").write_bytes(listing)
    return sha256(index).hexdigest(), sha256(listing).hexdigest()


def _targets() -> list[dict[str, datetime]]:
    times = [datetime(2026, 9, 18, tzinfo=UTC)] * 3
    times.extend(datetime(2026, 10, n, tzinfo=UTC) for n in (1, 5, 5))
    return [dict(start=stamp, end=stamp + timedelta(seconds=5)) for stamp in times]


@pytest.mark.parametrize(
    ("shown", "listed", "count", "status"),
    [
        ((), (), 0, "awaiting_october_files"),
        ((7,), (7,), 0, "awaiting_october_files"),
        ((1,), (1,), 1, "some_required_files_listed"),
        ((5,), (5,), 2, "some_required_files_listed"),
        ((1, 5), (1, 5), 3, "all_required_files_listed"),
        ((1, 5), (1,), 1, "publication_disagreement"),
        ((5,), (1, 5), 2, "publication_disagreement"),
        ((1, 5), (1, 5, 6), 3, "publication_disagreement"),
    ],
)
def test_offline_recheck(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shown: tuple[int, ...],
    listed: tuple[int, ...],
    count: int,
    status: str,
) -> None:
    monkeypatch.setattr(ais, "_targets", lambda: ({"secret"}, _targets()))
    pair = _put(tmp_path, _html(*shown), _xml(*listed))
    result = check.recheck(tmp_path, *pair)
    assert result["status"] == status
    assert result["brackets_listed_by_both"] == count
    assert result["pending_october_brackets"] == 3
    assert result["required_october_days"] == 2
    assert result["october_matching_brackets"] is None
    assert result["october_brackets_evaluated"] == 0
    assert "secret" not in json.dumps(result)
    assert "2026-10-" not in json.dumps(result)
    with pytest.raises(ValueError, match="snapshot"):
        check.screen(tmp_path)


@pytest.mark.parametrize(
    "bad",
    [
        _html(1, 1),
        _html(1)[:-6],
        _html().replace(b"2026-06-11", b"2026-06-12"),
        _html(1).replace(b"10-01.csv", b"10-01.txt"),
        _html().replace(b"csv2026", b"csv2025"),
    ],
)
def test_bad_index(bad: bytes) -> None:
    with pytest.raises(ValueError):
        check._index(bad)


@pytest.mark.parametrize(
    "bad",
    [
        _xml(1, 1),
        _xml(32),
        _xml(1).replace(b"123", b"0"),
        _xml(1).replace(b"AAAA", b"?"),
        _xml(1).replace(b"10-01", b"11-01"),
        _xml(1).replace(b"<NextMarker/>", b"<NextMarker>more</NextMarker>"),
        _xml(1).replace(b"<Url>https:", b"<Url>http:"),
        _xml().replace(b"<NextMarker/>", b""),
        _xml().replace(b"10-", b"09-"),
    ],
)
def test_bad_listing(bad: bytes) -> None:
    with pytest.raises(ValueError):
        check._listing(bad)


def test_recheck_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    entries = _targets()
    monkeypatch.setattr(ais, "_targets", lambda: (set(), entries))
    a, b = _put(tmp_path, _html(5), _xml(5))
    argv = ["october", "--snapshot", str(tmp_path), "--index-sha256", a]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit):
        check.main()
    monkeypatch.setattr(sys, "argv", argv + ["--listing-sha256", b])
    check.main()
    assert json.loads(capsys.readouterr().out)["brackets_listed_by_both"] == 2
    entries[-1]["end"] += timedelta(days=1)
    with pytest.raises(ValueError, match="brackets"):
        check.main()
    (tmp_path / "listing.xml").write_bytes(_xml())
    with pytest.raises(ValueError, match="snapshot"):
        check.main()
