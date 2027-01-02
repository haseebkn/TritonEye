"""Synthetic checks for the Phase 9D.1 spatial structure comparison."""

import math
from dataclasses import replace
from itertools import product

import numpy as np
import pytest

from agents import phase9a
from agents import phase9d1_joint as joint
from agents import phase9d1_structure as study
from agents import phase9d1_structure_check as check
from agents import phase9d1_structure_run as run
from agents.artifacts import digest
from agents.phase9b_sample import STRATA
from agents.phase9d1_misses import Forecast, Peak

P = Peak(50, "hh_only", 7, 1, 3, 1, -2, -28)
KEPT = replace(P, hh=12)


def spot(orbit: str, window: int, value: float, **changes: float) -> study.Seen:
    """Every measurement equally strong, apart from the known three."""
    peak = replace(P, **changes)  # type: ignore[arg-type]
    scores = (value,) * 9 + (peak.hh, float(peak.support), peak.margin)
    return study.Seen(window, orbit, peak, scores)


def test_patch_regions_are_separate() -> None:
    flat = np.full((61, 61), 0.01)
    assert study.structure(flat) == pytest.approx((0, 0, 0, 0))
    assert study.BLOCKS.sum() == 112 and study.BOXES.sum() == 59**2 - 13**2
    point = flat.copy()
    point[29:32, 29:32] *= 10
    assert study.structure(point) == pytest.approx((10, 10, 0, 0))
    # The 5x5 shoulder outside the core enters nothing.
    shoulder = point.copy()
    shoulder[28, 28:33] *= 10
    assert study.structure(shoulder) == study.structure(point)
    # A wide return loses concentration only.
    wide = point.copy()
    wide[25:36, 25:36][study.SHELL] *= 10
    assert study.structure(wide) == pytest.approx((0, 10, 0, 0))
    # A bright field fills over 1% of ring boxes and lowers prominence only.
    busy = point.copy()
    busy[2:10, 2:10] *= 10
    assert study.structure(busy) == pytest.approx((10, 0, 0, 0))
    with pytest.raises(ValueError):
        study.structure(flat[:60])
    with pytest.raises(ValueError):
        study.structure(flat - 0.01)


def test_texture_scales() -> None:
    rng = np.random.default_rng(1)
    fine = rng.gamma(4.4, 1 / 4.4, (61, 61)) * 0.01
    # The same pixel spread in 5x5 cells survives block averaging.
    cells = np.pad(rng.gamma(4.4, 1 / 4.4, (11, 11)) * 0.01, 1, mode="wrap")
    coarse = np.kron(cells, np.ones((5, 5)))[2:63, 2:63]
    a, b = study.structure(fine), study.structure(coarse)
    assert abs(a[2] - b[2]) < 0.6
    assert a[3] < 0.6 < 1.5 < b[3]


def test_recalculation_matches_the_frozen_detector() -> None:
    rng = np.random.default_rng(7)
    power = (
        rng.gamma(4.4, 1 / 4.4, (2, 512, 512)) * np.array([0.01, 0.001])[:, None, None]
    )
    for x, y, hh, hv in ((90, 80, 0.4, 0.1), (300, 200, 0.12, 0), (400, 420, 0, 0.05)):
        power[0, y - 1 : y + 2, x - 1 : x + 2] += hh
        power[1, y - 1 : y + 2, x - 1 : x + 2] += hv
    image = (10 * np.log10(power)).astype("<f4")
    ranked = phase9a.rank(image, polarizations=("HH", "HV"))
    refs = ranked["reference"]["rows"]
    assert len(refs) >= 3
    values = study.measure(image, [(r["xy"][0], r["xy"][1]) for r in refs])
    for v, r, d in zip(values, refs, ranked["rows"], strict=True):
        s = v["saved"]
        assert len(v["new"]) == 9 and s["support"] == r["support"]
        assert s["hh"] == pytest.approx(d["hh_contrast_3_db"], abs=1e-9)
        for a, b in (
            ("hv", "contrast_3_db"),
            ("hv5", "contrast_5_db"),
            ("margin", "hv_margin_db"),
            ("spread", "sector_spread_db"),
            ("background", "hv_background_db"),
        ):
            assert s[a] == pytest.approx(r[b], abs=1e-9)


def test_directions_and_groups() -> None:
    s = study.seen(0, "a", P, [1.0] * 9)
    assert s.scores == (1, 1, 1, 1, -1, -1, -1, -1, -1, 7, 3, -2)
    with pytest.raises(ValueError):
        study.seen(0, "a", P, [math.nan] * 9)
    far = replace(P, distance=251)
    rows = [
        Forecast("b", "15to24", 3, [KEPT, replace(KEPT, distance=20), P, far]),
        Forecast("a", "5to14", 4, [P, P, replace(P, distance=250), far]),
        Forecast("c", "25to49", 1, [P]),
    ]
    sample = study.collect([(r, [[0.0] * 9] * len(r.peaks)) for r in rows])
    assert [r.orbit for r in sample.rows] == ["a", "b"]
    assert sample.windows == [0, 0]
    assert len(sample.distant) == 2 and len(sample.other) == 2
    # One matched peak per retained forecast, first in priority order.
    assert [p.peak.distance for p in sample.matched] == [50]


def test_cutoff_is_the_loosest_within_every_room() -> None:
    v = [np.array([5.0, 3.0, 1.0]), np.array([2.0]), np.array([])]
    assert study.cutoff(v, [3, 1, 0]) == -math.inf
    assert study.cutoff(v, [2, 1, 0]) == 1
    assert study.cutoff(v, [2, 0, 0]) == 2
    # Ties at the cutoff are all excluded.
    assert study.cutoff([np.array([4.0, 4.0, 4.0])], [2]) == 4


def test_shares_match_a_direct_count_and_keep_passes() -> None:
    rng = np.random.default_rng(3)

    def random(orbit: str, window: int) -> study.Seen:
        scores = tuple(map(float, rng.integers(0, 4, 12)))
        return study.Seen(window, orbit, P, scores)

    cases = [random(o, i) for i, o in enumerate("aab")]
    others = [random(o, 9) for o in "aaabbbbcc"]
    picks = study.relabel(cases, others, rng)
    assert picks.shape == (study.DRAWS, 3) and (picks[:, 0] != picks[:, 1]).all()
    peaks = cases + others
    orbit = np.array([p.orbit for p in peaks])
    assert (orbit[picks] == ["a", "a", "b"]).all()
    truth = study.ranks(cases, others, same_pass=True)
    first = study.shares(cases, others, np.arange(3)[None])[0]
    assert truth["pairs"] == 10
    assert first == pytest.approx(list(truth["share"].values()))
    draw = picks[17]
    chosen = [peaks[i] for i in draw]
    rest = [p for i, p in enumerate(peaks) if i not in draw]
    direct = study.ranks(chosen, rest, same_pass=True)["share"]
    assert study.shares(cases, others, picks[17:18])[0] == pytest.approx(
        list(direct.values())
    )
    # Every label is equally likely, so the average is one half.
    assert study.shares(cases, others, picks).mean(0) == pytest.approx(0.5, abs=0.02)


def scene() -> tuple[dict[str, study.Sample], study.Water]:
    near, far = [KEPT], [P]
    samples = dict(
        earlier=study.Sample(
            rows=[
                Forecast("a", "5to14", 1, far),
                Forecast("b", "5to14", 1, near),
                Forecast("c", "15to24", 1, near),
            ],
            cases=[spot("a", 0, 5), spot("a", 0, 1)],
            distant=[spot("a", 0, 2), spot("b", 1, 0), spot("a", 0, 4)],
            matched=[spot("b", 1, 5), spot("c", 2, 5)],
            kept_distant=[spot("b", 1, 1), spot("c", 2, 1)],
        ),
        extension=study.Sample(
            rows=[
                Forecast("d", "5to14", 1, far),
                Forecast("e", "5to14", 1, far),
                Forecast("f", "15to24", 1, near),
            ],
            cases=[spot("d", 0, 3.5), spot("e", 1, 2.5)],
            distant=[spot("d", 0, 1), spot("e", 1, 1), spot("d", 0, 0)],
            matched=[spot("f", 2, 5)],
            kept_distant=[spot("f", 2, 1)],
        ),
    )
    water: study.Water = {s: [] for s in STRATA}
    water["ice_context"] = [spot(str(i), i, v) for i, v in enumerate((6, 3, 2, 1))]
    water["coastal"] = [spot("7", 7, 0.5)]
    return samples, water


def test_workload_fixes_the_cutoff_without_forecasts() -> None:
    samples, water = scene()
    room = dict(ice_context=1, coastal=0, offshore=0)
    fitted = study.fit(water, room)
    assert len(fitted.cuts) == 432 and fitted.cuts[0] == 3
    assert fitted.water[0] == dict(ice_context=1, coastal=0, offshore=0)
    rows = study.outcomes(samples["earlier"], fitted)
    assert rows[0]["gained"] == rows[0]["added"] == 0
    assert rows[1] == dict(
        gained=1, gain_passes=1, largest_gain=1, added=2, added_distant=1
    )
    # Dropping window 0 tightens nothing, so its peak is unplanned work.
    assert study.refit(water, room, 1)["ice_context"] == 2
    totals = [0, *(sum(w.values()) for w in fitted.water)]
    assert study.choose(rows, totals) == 1
    result = study.selection(samples["earlier"], fitted, totals)
    assert result["full"]["hits"] == 3 and result["held_hits"] == 2


def test_transfer_and_bounds_match_direct_enumeration() -> None:
    samples, water = scene()
    room = dict(ice_context=1, coastal=0, offshore=0)
    report = study.compare(samples, water, room)
    assert report["transfer"]["earlier_to_extension"]["gained"] == 1
    assert report["needed"] == dict(earlier=1, extension=2)
    # Labels swap within a pass, so chance is computable by hand. The
    # carried rule accepts one of three on d, and none of two on e.
    chance = report["transfer"]["earlier_to_extension"]["chance_any_gain"]
    direct = 0.0
    fitted = study.fit(water, room)
    totals = [0, *(sum(w.values()) for w in fitted.water)]
    a, b = samples["earlier"], samples["extension"]
    options = list(product((0, 1, 2, 4), repeat=2))
    options = [o for o in options if o[0] != o[1]]
    for one in options:
        pool = a.pool
        cases = [replace(pool[i], window=0) for i in one]
        rest = [p for i, p in enumerate(pool) if i not in one]
        pick = study.choose(
            study.outcomes(study.Sample(cases=cases, distant=rest), fitted), totals
        )
        accept = fitted.accept(b.pool)[pick]
        for x, y in product((0, 2, 4), (1, 3)):
            direct += bool(accept[x] or accept[y]) / len(options) / 6
    assert chance == pytest.approx(direct, abs=0.02)
    limits = report["bounds"]["nine"]
    # The strongest water peak dominates both cases. The next one only the weaker.
    assert limits["extension"]["gained"] == 1
    assert limits["all_extension_minimum"]["added_water"]["ice_context"] == 2
    assert limits["both_targets"]["possible"] is False
    wide = study.compare(samples, water, dict(room, ice_context=2))["bounds"]["nine"]
    assert wide["extension"]["gained"] == 2 and wide["both_targets"]["possible"]
    assert 0 < wide["extension"]["chance"] < 1


def test_rules_only_extend_the_existing_group() -> None:
    peaks = [spot("a", 0, 9), spot("a", 0, 9, hh=11), spot("a", 0, 9, spread=2.5)]
    open_rules = study.Fitted([-math.inf] * 432, [])
    accept = open_rules.accept(peaks)
    assert accept.shape == (433, 3) and not accept[0].any()
    assert accept[1:, 0].any() and not accept[:, 1:].any()
    assert (accept[1:, 0].reshape(48, 9) == study.gate(peaks)[:, :1]).all()
    assert len(joint.GRID) == 49


def test_follow_up_applies_the_registered_limit_to_active_water() -> None:
    assert check.MINIMUM_KM2 == pytest.approx(40.943, abs=0.001)
    assert not check.verdict(0, 40.9)["within_limit"]
    assert check.verdict(0, 41.0)["within_limit"]
    none = check.verdict(0, 0)
    assert not none["testable"] and none["upper_per_km2"] is None
    image = np.full((2, 512, 512), -20.0)
    image[0, :, 256:] += np.tile([[-4.0, 4.0], [4.0, -4.0]], (256, 128))
    grid = check.texture(image)
    assert grid.shape == (23, 23)
    assert grid[:, :10] == pytest.approx(0, abs=1e-9)
    assert grid[:, -9:] == pytest.approx(4)


def test_published_comparison() -> None:
    report = run.verify()
    assert digest(report) == check.STRUCTURE
    assert report["binding"]["reference"] == "phase75"
    assert report["binding"]["independent_testing"] is False
    assert report["measurements"]["peaks"] == 3179
    assert report["needed"] == dict(earlier=1, extension=3)
    assert report["selection"]["earlier"]["rule"] == 50
    assert report["selection"]["extension"]["rule"] == 50
    assert report["transfer"]["earlier_to_extension"]["gained"] == 3
    assert report["refit"]["earlier"]["coastal"] == 1
    assert not report["selection"]["extension"]["screens"]["reselection"]
    assert not report["bounds"]["concentration"]["both_targets"]["possible"]
    assert report["bounds"]["nine"]["extension"]["chance"] == 1


def test_published_follow_up() -> None:
    report = check.verify()
    assert (
        digest(report)
        == "a9fba45ede7d72deb46556d295d0abe2c355c8c6a8c94ebe87c755eb79ec6c09"
    )
    assert report["binding"]["after_selection"] is True
    assert report["supports_independent_test"] is False
    passed = {s: r["within_limit"] for s, r in report["nl"].items()}
    assert passed == dict(ice_context=False, coastal=True, offshore=False)
    assert not report["nl"]["ice_context"]["testable"]
    assert report["extension"]["matches_when_tighter"]["0.10"] == 0
