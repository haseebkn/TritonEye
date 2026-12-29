"""Synthetic ITU layouts and station records only."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest

from agents import phase8gi_station as station

TOKEN = "316" + "0" * 6
FIELDS = dict(
    token=TOKEN,
    call_sign="private-signal",
    name="sample",
    administration="CAN",
    registration="0" * 6,
)


class Text:
    header = " ".join(str(i) for i in range(1, 17))
    row = TOKEN
    shift = False
    unstable = False

    def get_text_range(self) -> str:
        return self.header + "\n" + self.row

    def get_charbox(self, index: int) -> tuple[int, int, int, int]:
        if index >= len(self.header):
            return 20, 90, 24, 97
        col = int(self.header[index:].split()[0])
        x = {1: 33, 2: 70, 4: 177, 5: 252, 10: 384}[col]
        if self.shift and col == 10:
            x += 40
        return x, 500, x + 1, 510

    def get_text_bounded(self, left: int, low: float, right: int, high: float) -> str:
        pad = int(low == 89)
        assert high == 97.5 + 0.5 * pad
        for key, (lo, hi) in station.FIELDS.items():
            if (left, right) == (lo - pad, hi + pad):
                if self.unstable and pad and key == "registration":
                    return "drift"
                return FIELDS[key]
        pytest.fail("Unexpected probe")


def test_station_cell_coordinates() -> None:
    result = station._station(Text(), TOKEN)
    assert result == FIELDS
    summary = station._summary([dict(result, edition="3rd")])
    assert summary["administration_of_registered_entry"] == "Canada"
    assert (
        summary["verified_assignments"]
        == summary["independently_measured_lengths"]
        == 0
    )
    assert not summary["separate_flag_field"]
    for v in FIELDS.values():
        assert v not in json.dumps(summary)


@pytest.mark.parametrize("case", ["header", "shift", "duplicate", "absent", "unstable"])
def test_reject_unstable_column(case: str) -> None:
    page = Text()
    if case == "header":
        page.header = "1 2 3"
    elif case == "shift":
        page.shift = True
    elif case == "duplicate":
        page.row += "\n" + TOKEN
    elif case == "absent":
        page.row = "another"
    else:
        page.unstable = True
    with pytest.raises(ValueError):
        station._station(page, TOKEN)


@pytest.mark.parametrize(
    "key,value",
    [
        ("registration", "C00000"),
        ("administration", "OTHER"),
        ("edition", "1st"),
        ("token", "8" * 9),
    ],
)
def test_registration_scope(key: str, value: str) -> None:
    record = dict(FIELDS, edition="3rd")
    record[key] = value
    with pytest.raises(ValueError, match="administration"):
        station._summary([record])


def test_replay_hash_and_mapping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = json.dumps([dict(FIELDS, edition="3rd")]).encode()
    path = tmp_path / "stations.json"
    path.write_bytes(raw)
    monkeypatch.setattr(station, "ROOT", tmp_path)
    monkeypatch.setattr(station, "SNAPSHOT", sha256(raw).hexdigest())
    monkeypatch.setattr(station, "_matches", lambda _: [("3rd", 1, TOKEN)])
    assert station.screen()["entries_with_registration"] == 1
    monkeypatch.setattr(station, "_matches", lambda _: [("2d", 1, TOKEN)])
    with pytest.raises(ValueError, match="mapping"):
        station.screen()
    path.write_bytes(raw + b"\n")
    with pytest.raises(ValueError, match="private"):
        station.screen()
