"""Synthetic tests for the retrospective V2 navigation check."""

from pathlib import Path

import pytest

from agents import hh_hv_return_context as ctx


def test_pair_must_survive_both_radii_and_arms() -> None:
    arms = {
        s: {
            arm: {"xy": [34, 35], "origin": "baseline"}
            for arm in ("baseline_kept", "shortlist")
        }
        for s in ("3", "10")
    }
    case = {"image_id": "id", "classification": "label", "by_radius": arms}
    assert ctx._stable_peak([case], "id", "label")["xy"] == [34, 35]
    for wrong in (
        None,
        {"xy": [35, 35], "origin": "baseline"},
        {"xy": [34, 35], "origin": "adaptive"},
    ):
        arms["3"]["shortlist"] = wrong  # type: ignore[assignment]
        with pytest.raises(ValueError):
            ctx._stable_peak([case], "id", "label")


def test_reject_replaced_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ctx.fresh, "OUTPUT", tmp_path)
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "grid.xml").write_bytes(b"changed")
    with pytest.raises(ValueError, match="annotation"):
        ctx._annotation(
            {"site": "site", "source_sha256": {"grid.xml": "0" * 64}}, "grid.xml"
        )


def test_aid_distance_uses_unrounded_location(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ctx, "_annotation", lambda *args: b"xml")

    def point(xml: bytes, y: int, x: int) -> tuple[float, float]:
        assert (y, x) == (241, 140)
        return -53.0, 47.0

    monkeypatch.setattr(ctx, "locate", point)
    monkeypatch.setattr(
        ctx.aids,
        "_inventory",
        lambda: [ctx.aids._Aid("test", -53.0, 47.0, "buoy", "seasonal")],
    )
    monkeypatch.setattr(ctx.aids, "_distance", lambda *args: 20.001)
    result = ctx._argentia({"window": [100, 200, 512, 512]}, {"xy": [40, 41]})
    assert result["distance_m"] == 20
    assert result["within_radius"] is False
    assert result["historical_position_verified"] is False


@pytest.mark.parametrize("others,unique", [([], True), ([258], False), ([270], True)])
def test_all_peaks_compete_before_review_lookup(
    monkeypatch: pytest.MonkeyPatch, others: list[int], unique: bool
) -> None:
    monkeypatch.setattr(
        ctx.fresh, "_selection", lambda site: {"candidate": {"product_id": "id"}}
    )
    monkeypatch.setattr(ctx, "_annotation", lambda *args: b"xml")
    monkeypatch.setattr(ctx.motion, "_document", lambda *args: (None, None))
    monkeypatch.setattr(ctx.intake, "_locate", lambda *args: ({}, 256.0, 256.0))
    timing = {
        "pixel": 256.0,
        "line": 256.0,
        "estimated_utc": "now",
        "fix_count": 43,
        "track_sha256": "hash",
        "fixes_sha256": "fix",
    }
    pred = {
        "models": [{"velocity_half_window_s": 5, "shift_rows": 0.0}],
        "primary_half_window_s": 5,
    }
    monkeypatch.setattr(ctx.motion, "forecast", lambda *args: (timing, pred))
    meta = {
        "product_id": "id",
        "source_sha256": {"annotation/iw-hh.xml": "hh", "annotation/iw-hv.xml": "hv"},
        "window": [0, 0, 512, 512],
    }
    rows = [
        {"peak_pixel_xy": [x, 256], "shoreline": {"keep": True}} for x in [255, *others]
    ]
    got = ctx._offshore(meta, rows, {"xy": [255, 256]})
    assert got["paired_peak_is_unique_in_primary_radius"] is unique
    assert got["comparison"]["all_peaks"] == len(rows)
    if others == [270]:
        assert not ctx._offshore(meta, rows, {"xy": [270, 256]})[
            "paired_peak_is_unique_in_primary_radius"
        ]
    with pytest.raises(ValueError, match="crop"):
        ctx._offshore({**meta, "window": [1, 0, 512, 512]}, rows, {"xy": [255, 256]})
