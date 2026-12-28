"""Phase 8E paired diagnostics use synthetic inputs only."""

import json
from typing import Any

import numpy as np
import pytest

from agents import phase8b_score as scoring
from agents import phase8e_score as s
from agents import phase76

Row = dict[str, Any]
BLANK = np.full((2, 512, 512), -20.0, dtype="<f4")


def observation(x: int, label: str = "Probable vessel") -> Row:
    return dict(
        classification=label,
        object_id=f"object-{x}",
        center_xy=[x, 100],
        in_support=30 <= x <= 481,
    )


def case(n: int, kind: str = "weak") -> Row:
    key = f"A{n:02}"
    targets = {"weak": [[100, 100]], "pair": [[100, 100], [115, 100]]}
    return dict(
        id=key,
        group=f"g{n}",
        vessel=f"hull{n % 5}",
        voyage=f"voyage{n}",
        kind=kind,
        targets=targets.get(kind, []),
        image=BLANK,
        ice=n % 2 == 1,
        rough=n % 3 == 2,
        coast=n % 4 == 3,
        reviews=[
            dict(id=key, coverage="full", verified_empty=None, objects=[])
            for _ in range(2)
        ],
    )


def peak(x: int, reason: str = "dual") -> Row:
    return dict(
        xy=[x, 100],
        reason=reason,
        priority=reason != "defer",
        score=5 if reason == "defer" else 1,
        scales=[dict(size=k, joint=3.0) for k in (1, 3, 5)],
    )


def test_no_peak_or_reviewer_observation_still_counts_documented_miss() -> None:
    # Exercise the real guarded ranking including the no-detection path.
    result = s.analyze([case(1)])
    assert result["total"]["missed_by_all"] == 1
    assert result["total"]["previous/reduction"] is None
    assert result["interreader"]["spatial_dice"] is None
    assert result["interreader"]["class_agreement"] is None
    assert result["comparison"]["one_sided_sign_p"] is None
    assert result["comparison"]["decision"] == "inconclusive"
    assert result["labels_admitted"] == 0 and not result["promoted"]
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_pair_loss_and_interreader_agreement(monkeypatch: pytest.MonkeyPatch) -> None:
    # A close return drops in favour of an unrelated stronger candidate.
    peaks = [peak(100), peak(115, "supported_hv"), peak(220, "defer")]
    monkeypatch.setattr(phase76, "rerank", lambda _: peaks)
    w = case(1, "pair")
    a, b = w["reviews"]
    a["objects"] = [observation(100), observation(115), observation(5)]
    b["objects"] = [observation(109, "Uncertain")]
    result = s.analyze([w])
    total = result["total"]
    assert total["baseline/pair_both"] == total["previous/pair_both"] == 1
    assert total["priority/pair_one"] == total["priority/second_missed"] == 1
    assert total["near_changed"] == total["previous/assigned_changed"] == 1
    assert total["pair_losses"] == total["losses"] == 1
    assert total["priority"] == total["previous"] == 2
    assert result["comparison"]["discordant"] == 1
    assert not result["comparison"]["guards"]["retain_pair_members"]
    assert not result["comparison"]["guards"]["retain_probable"]
    agreement = result["interreader"]
    assert agreement["counts"]["pairs"] == 1
    assert agreement["counts"]["reader_1_only"] == 1
    assert agreement["class_agreement"] == 0
    assert agreement["spatial_dice"] == pytest.approx(2 / 3)
    assert total["reader_2/documented"] == 0
    assert result["readers"]["reader_1"]["outside_support"] == 1
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_single_peak_cannot_complete_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phase76, "rerank", lambda _: [peak(110)])
    w = case(1, "pair")
    w["targets"][1][0] = 120
    total = s.analyze([w])["total"]
    assert total["baseline/pair_one"] == total["priority/pair_one"] == 1
    assert total["baseline/missed"] == total["baseline/contested"] == 1


def test_documented_weaker_member(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phase76, "rerank", lambda _: [peak(100)])
    w = case(1, "pair")
    assert "priority/weaker_missed" not in s.analyze([w])["total"]
    w["weaker_index"] = 1
    result = s.analyze([w])
    assert result["total"]["priority/weaker_missed"] == 1
    assert len(result["context_by_pass"][w["group"]]) == 1


def test_track_replacement_is_a_loss_despite_equal_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    peaks = [peak(95, "supported_hv"), peak(105, "defer")]
    monkeypatch.setattr(phase76, "rerank", lambda _: peaks)
    result = s.analyze([case(2)])
    c = result["total"]
    assert c["gains"] == c["losses"] == 0
    assert c["previous/track_unique"] == c["priority/track_unique"] == 1
    assert c["track_losses"] == 1
    assert not result["comparison"]["guards"]["preserve_tracks"]


def test_chance_counts_overlap_once_and_clips_edges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert s._covered([(100, 100)]) == 317
    assert s._covered([(30, 30)]) == s._covered([(481, 481)]) == 90
    assert s._covered([(100, 100), (120, 100)]) == 633
    monkeypatch.setattr(phase76, "rerank", lambda _: [peak(100), peak(120)])
    ice = case(1, "pair")
    ice["reviews"][0]["objects"] = [observation(100), observation(300)]
    report = s.analyze([ice, case(2, "background")])
    chance = 2 * 633 / 452**2
    assert report["by_stratum"]["ice"]["baseline/chance_targets"] == chance
    assert report["by_stratum"]["no_ice"]["baseline/chance_targets"] == 0
    assert report["total"]["priority/chance_reader_1"] == chance
    assert report["total"]["priority/chance_reader_2"] == 0
    assert report["windows"][0]["counts"]["priority/chance_reader_1"] == chance


def test_paired_evidence_floors_and_reader_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    peaks = [peak(100, "defer"), peak(350, "supported_hv")]
    monkeypatch.setattr(phase76, "rerank", lambda _: peaks)
    cases = [case(1, "pair"), *(case(i) for i in range(2, 11))]
    for w in cases:
        for reader in w["reviews"]:
            reader["objects"] = [observation(100)]
    trial = s.analyze(cases[:-1])["comparison"]
    assert trial["discordant"] == 9 and not trial["adequate"]
    trial = s.analyze(cases)["comparison"]
    assert not trial["guards"]["required_cases"]
    assert trial["decision"] == "retain_reference"
    cases.append(case(11, "control"))
    trial = s.analyze(cases)["comparison"]
    assert trial["decision"] == "eligible_for_independent_replication"
    assert trial["informative_hulls"] == 5 and trial["discordant"] == 10
    assert trial["one_sided_sign_p"] == 1 / 32
    cases[0]["reviews"][1]["objects"] = [observation(100, scoring.ARTIFACT)]
    trial = s.analyze(cases)["comparison"]
    assert trial["decision"] == "retain_reference"
    assert not trial["guards"]["no_extra_artifacts"]
    for w in cases:
        w["vessel"] = "single"
    trial = s.analyze(cases)["comparison"]
    assert trial["discordant"] == 10 and not trial["adequate"]
    assert trial["informative_hulls"] == 1 and trial["one_sided_sign_p"] == 0.5


@pytest.mark.parametrize(
    "updates",
    [
        dict(kind="control"),
        dict(kind="pair", targets=[[100, 100], [121, 100]]),
        dict(kind="pair", targets=[[100, 100], [100, 100]]),
        dict(targets=[[29, 101]]),
        dict(targets=[[100, float("nan")]]),
        dict(ice=None),
        dict(reviews=[dict(id="A01")]),
        dict(reviews=[dict(id="A01"), dict(id="A02")]),
    ],
)
def test_invalid_case_rejected(updates: Row) -> None:
    with pytest.raises(ValueError):
        s.analyze([{**case(1), **updates}])


def test_incomplete_review_and_repeated_windows_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(phase76, "rerank", lambda _: [])
    with pytest.raises(ValueError, match="unique"):
        s.analyze([case(1), case(1)])
    with pytest.raises(ValueError, match="Inconsistent"):
        s.analyze([case(1), dict(case(2), group="g1")])
    w = case(1)
    w["reviews"][1]["coverage"] = "partial"
    with pytest.raises(ValueError, match="coverage"):
        s.analyze([w])
