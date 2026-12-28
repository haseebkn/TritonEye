import math
from fractions import Fraction
from typing import Any

import numpy as np
import pytest

from agents import phase8f_score as s

Row = dict[str, Any]
TARGET = (255.7, 256.2)


def peak(x: int, y: int, reason: str = "dual") -> Row:
    return {"xy": [x, y], "reason": reason}


def test_gate_is_inclusive_and_only_ranked_peaks_count() -> None:
    target = (256.0, 256.0)
    r = s.window([peak(266, 256)], target)
    assert r["ranked"]["within"] == {"50": 0, "100": 1, "150": 1, "250": 1}
    assert s.window([peak(263, 264)], target)["ranked"]["within"]["100"] == 0
    r = s.window([peak(256, 256, "defer"), peak(290, 256)], target)
    assert r["detector"]["within"]["100"] == 1
    assert r["ranked"]["within"]["100"] == 0
    assert r["ranked"]["nearest_m"] == 340
    r = s.window([peak(256, 256), peak(260, 256, "strong_hv")], target)
    assert r["ranked"]["within"]["100"] == 2


def test_empty_window_is_a_miss() -> None:
    r = s.window([], TARGET)
    assert r["ranked"]["nearest_m"] is None
    assert r["chance"][0] == 0 and r["chance"][1] > 178_000


def test_chance_share_matches_direct_count() -> None:
    rng = np.random.default_rng(4)
    peaks = {(int(a), int(b)) for a, b in rng.integers(30, 482, (40, 2))}
    hits, total = s.window([peak(*p) for p in peaks], TARGET)["chance"]
    expected = seen = 0
    for y in range(40, 472, 3):
        for x in range(40, 472, 3):
            if math.dist((x, y), TARGET) <= 50:
                continue
            seen += 1
            expected += any(math.dist((x, y), p) <= 10 for p in peaks)
    assert total == sum(
        math.dist((x, y), TARGET) > 50 for y in range(40, 472) for x in range(40, 472)
    )
    assert hits / total == pytest.approx(expected / seen, abs=0.01)


def test_away_counts_use_the_ship_zone() -> None:
    r = s.window([peak(256, 256), peak(300, 256), peak(400, 400, "defer")], TARGET)
    assert r["detector"]["away"] == 1 and r["ranked"]["away"] == 0
    full = 452**2 * 100 / 1e6
    assert r["away_km2"] == pytest.approx(full - math.pi * 0.25, abs=0.01)


@pytest.mark.parametrize(
    "rows,target",
    [
        ([peak(29, 100)], TARGET),
        ([peak(100, 100), peak(100, 100)], TARGET),
        ([], (60.0, 256.0)),
        ([], (float("nan"), 256.0)),
    ],
)
def test_invalid_windows(rows: list[Row], target: tuple[float, float]) -> None:
    with pytest.raises(ValueError):
        s.window(rows, target)


def test_published_bounds() -> None:
    # The table in PHASE8F.md.
    assert [round(s.lower_bound(29, k), 2) for k in (25, 26, 28)] == [0.71, 0.75, 0.85]
    assert s.at_least(29, 26, s.MINIMUM) <= s.ALPHA < s.at_least(29, 25, s.MINIMUM)
    for k, p, share in ((26, "0.9", 0.67), (26, "0.95", 0.95), (28, "0.95", 0.57)):
        assert float(s.at_least(29, k, Fraction(p))) == pytest.approx(share, abs=0.006)
    assert s.lower_bound(5, 0) == 0
    with pytest.raises(ValueError):
        s.lower_bound(0, 0)


def test_chance_tail() -> None:
    p = Fraction(1, 5)
    assert s.chance_tail([p] * 6, 3) == s.at_least(6, 3, p)
    shares = [Fraction(1, 2), Fraction(1, 3), Fraction(0)]
    assert s.chance_tail(shares, 2) == Fraction(1, 6)
    assert s.chance_tail(shares, 0) == 1
    assert s.chance_tail([], 1) == 0
    with pytest.raises(ValueError):
        s.chance_tail([Fraction(3, 2)], 1)


def cases(listed: list[bool], ships: int = 5, clutter: int = 0) -> list[Row]:
    noise = [peak(34 + 14 * (i % 32), 34 + 14 * (i // 32)) for i in range(clutter)]
    rows = []
    for i, hit in enumerate(listed):
        found = [peak(256, 256, "dual" if hit else "defer")]
        rows.append(
            {
                "ship": f"ship{i % ships}",
                "voyage": f"v{i % 13}",
                "product": f"p{i}",
                "shore_m": 2000 if i % 2 else 20000,
                "ice": bool(i % 3),
                "speed_m_s": i / 10,
                "pass": "Ascending",
                "ship_in_v7_v8": i % ships == 0,
                "result": s.window(noise + found, TARGET),
            }
        )
    return rows


def test_supported_and_descriptive_counts() -> None:
    r = s.summarize(cases([True] * 27 + [False] * 2, clutter=4))
    assert r["decision"] == "supported" and all(r["tests"].values())
    assert (r["listed"], r["detected"], r["dropped_by_ranking"]) == (27, 29, 2)
    assert sum(g["scored"] for g in r["by_ship"]) == 29
    assert sum(g["listed"] for g in r["by_voyage"]) == 27
    assert {g["near_shore"]: g["scored"] for g in r["by_near_shore"]} == {
        False: 15,
        True: 14,
    }
    assert r["away_candidates_per_100_km2"]["ranked"] == pytest.approx(20.3, abs=0.1)


def test_each_requirement_can_fail_alone() -> None:
    few = s.summarize(cases([True] * 25 + [False] * 4))
    assert few["decision"] == "not_supported"
    assert few["tests"]["lower_bound"] is False and few["tests"]["chance"]
    rows = cases([True] * 29, clutter=32 * 32)
    busy = s.summarize(rows)
    assert busy["tests"] == {
        "lower_bound": True,
        "chance": False,
        "leave_one_ship_out": True,
    }
    assert busy["decision"] == "not_supported"
    # One dominant ship hides a weaker rest: 26 of 29, but 4 of 7 without it.
    rows = cases([i not in (26, 27, 28) for i in range(29)])
    for i, r in enumerate(rows):
        r["ship"] = "big" if i < 22 else f"small{i % 4}"
    uneven = s.summarize(rows)
    assert uneven["tests"]["lower_bound"] and uneven["tests"]["chance"]
    assert uneven["tests"]["leave_one_ship_out"] is False
    assert uneven["decision"] == "not_supported"


def test_too_little_data_is_inconclusive() -> None:
    assert s.summarize(cases([True] * 24))["decision"] == "inconclusive"
    assert s.summarize(cases([True] * 29, ships=4))["decision"] == "inconclusive"
    rows = cases([True] * 27)
    for r in rows[:3]:
        r["result"] = None
    failed = s.summarize(rows)
    assert failed["decision"] == "inconclusive"
    assert (failed["scored"], failed["technical_failures"]) == (24, 3)
    for r in rows:
        r["result"] = None
    assert s.summarize(rows)["decision"] == "inconclusive"
    with pytest.raises(ValueError):
        s.summarize([])
    with pytest.raises(ValueError):
        s.summarize(rows[:1] * 2)
