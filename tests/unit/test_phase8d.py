import random
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest

from agents import phase8d as d
from agents.phase8d_pack import grid
from agents.phase8d_stress import scene

Row = dict[str, Any]


@pytest.mark.skipif(
    d.b.SCORING_VERSIONS
    != {"numpy": d.b.numpy.__version__, "scipy": d.b.scipy.__version__},
    reason="needs the frozen NumPy and SciPy; CI's frozen job installs them",
)
def test_seal() -> None:
    assert (
        d.lock() == "fd484c3964fc2cdd8b603fd64887c4a0b9c870f1bc91c5b5d4aec62587144e04"
    )


def test_grid() -> None:
    cells = list(grid([5000, 5000], random.Random(15)))
    assert cells == list(grid([5000, 5000], random.Random(15)))
    assert cells[0] == [4744, 4744, 512, 512]
    for a, b in combinations(cells, 2):
        assert max(abs(a[i] - b[i]) for i in (0, 1)) >= 700


def row(x: int, reason: str = "dual", priority: bool = True) -> Row:
    return dict(xy=[x, 200], reason=reason, priority=priority)


@pytest.mark.parametrize("gap", [6, 10, 20, 21])
def test_one_peak_cannot_match_two(gap: int) -> None:
    result = d.diagnostic([row(200)], [(200, 200), (200 + gap, 200)], (200, 200))
    assert result["previous/unique"] == 1
    assert result["priority/both"] == 0
    assert result["priority/one"] == int(gap <= 20)


def test_loss_of_pair() -> None:
    rows = [row(200), row(210, "supported_hv", False), row(250, "defer")]
    c = d.diagnostic(rows, [(200, 200), (210, 200)], (200, 200))
    assert c["previous/both"] == 1 and c["priority/one"] == 1
    assert c["previous/ambiguous"] == 1 and c["priority/unique"] == 1


def test_lost_uniqueness() -> None:
    rows = [row(200), row(210, "defer"), row(250, "supported_hv", False)]
    assert d.diagnostic(rows, [], (200, 200))["track_losses"] == 1


def test_real_queue_path() -> None:
    image, centers = scene(4, "15")
    review: Row = dict(
        coverage="full",
        verified_empty=None,
        objects=[
            dict(
                object_id=str(i),
                center_xy=pt,
                in_support=True,
                classification=d.s.PRIMARY[0],
            )
            for i, pt in enumerate(centers)
        ],
    )
    c = d.compare(image, review, centers[0])["counts"]
    assert c["previous"] == c["priority"]
    assert c["close_pairs"] == 1
    assert sum(c["priority/" + k] for k in ("one", "both", "neither")) == 1
    review["verified_empty"] = False
    with pytest.raises(ValueError):
        d.compare(image, review, None)


def test_acceptance_pinned() -> None:
    from agents.phase8d_review import require_acceptance

    pin = dict(review="test", transcript="t")
    record = dict(accepted=True, decision="Audit accepted", handoff=pin)
    require_acceptance(record, pin)
    for edit in (
        dict(accepted=1),
        dict(decision=" "),
        dict(handoff=dict(pin, transcript="changed")),
    ):
        with pytest.raises(ValueError):
            require_acceptance(dict(record, **edit), pin)


def test_second_attempt_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agents import phase8d_review as review

    monkeypatch.setattr(review, "verify", lambda p: None)
    (tmp_path / "operator" / review.NAME).mkdir(parents=True)
    with pytest.raises(ValueError, match="attempt already exists"):
        review.launch(tmp_path)


def test_record_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agents import phase8d_review as review

    expected = dict(review="review", transcript="transcript")
    monkeypatch.setattr(review, "handoff", lambda root: expected)
    (tmp_path / "operator").mkdir()
    with pytest.raises(ValueError, match="Approval"):
        review.accept(tmp_path, "review", "other", "accepted")
    review.accept(tmp_path, "review", "transcript", "accepted")
    with pytest.raises(FileExistsError):
        review.accept(tmp_path, "review", "transcript", "changed")
    assert d.b.read(tmp_path / "operator" / "acceptance.json")["decision"] == "accepted"


def test_no_scoring_before_acceptance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agents import phase8d_review as review

    monkeypatch.setattr(review, "handoff", lambda root: dict(review="review"))
    (tmp_path / "operator").mkdir()
    review.launcher.record(
        tmp_path / "operator" / "acceptance.json", dict(accepted=False)
    )
    with pytest.raises(ValueError, match="Explicit audit"):
        review.score(tmp_path)
