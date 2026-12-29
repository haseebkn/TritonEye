"""Synthetic ITU column checks. No external services or vessel records."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest

from agents import phase8gf_ais as ais
from agents import phase8gh_hulls as itu

A = "9" * 9
B = "8" * 9
C = "7" * 9


def test_match_is_a_token_not_an_assignment() -> None:
    counts = itu._summary([A, A, B], {A, C}, [{"token": A}, {"token": A}, {"token": C}])
    assert counts == dict(
        column_tokens=3,
        distinct_tokens=2,
        matching_tokens=1,
        matching_motion_tokens=1,
        motion_brackets_with_token=2,
    )
    assert A not in json.dumps(counts)


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\n\n",
        b"12345\n\n",
        b"123456789\n",
        b"12345678a\n\n",
        b"123456789\n123456789",
    ],
)
def test_reject_missing_or_malformed_pages(
    raw: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(itu.PROJECTION, "mock", sha256(raw).hexdigest())
    monkeypatch.setitem(itu.PAGES, "mock", 4)
    with pytest.raises(ValueError):
        itu._tokens(raw, "mock")


def test_replay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    tokens = (A + "\n\n").encode()
    doc = b"synthetic pdf"
    monkeypatch.setattr(itu, "PAGES", {"mock": 4})
    monkeypatch.setattr(itu, "PDF", {"mock": sha256(doc).hexdigest()})
    monkeypatch.setattr(itu, "PROJECTION", {"mock": sha256(tokens).hexdigest()})
    monkeypatch.setattr(ais, "_targets", lambda: ({A, B}, [{"token": A}]))
    pdf = tmp_path / "mock.pdf"
    txt = tmp_path / "mock.txt"
    pdf.write_bytes(doc)
    txt.write_bytes(tokens)
    r = itu.screen(tmp_path)
    assert r["combined"]["matching_motion_tokens"] == 1
    assert r["content_pages"] == 2
    assert (
        r["verified_assignments"]
        == r["independently_measured_lengths"]
        == r["labels_admitted"]
        == 0
    )
    assert A not in json.dumps(r)
    pdf.write_bytes(doc + b".")
    with pytest.raises(ValueError, match="compilation"):
        itu.screen(tmp_path)
    pdf.write_bytes(doc)
    txt.write_bytes(tokens + b"\n")
    with pytest.raises(ValueError, match="extraction"):
        itu.screen(tmp_path)
