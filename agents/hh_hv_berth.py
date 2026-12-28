"""Flag strong seasonal changes at mixed land/water returns for manual review.

Only the two previously exposed coastal pairs are eligible. No attempt is
made to infer a stationary vessel or to register unrelated acquisitions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from typing import Any

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import fftconvolve

from agents import hh_hv_trial as trial
from agents.artifacts import digest
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
RADIUS = 24
PAIRS = ("southwest_newfoundland", "st_lewis_shelf")


def _offset(source: trial.Image, other: trial.Image) -> tuple[int, int, float] | None:
    """Bounded normalized correlation with constant support for all shifts."""

    def surface(image: trial.Image) -> trial.Image:
        if (
            image.shape != (2, 512, 512)
            or not np.isfinite(image).all()
            or np.any(image <= -60)
        ):
            raise ValueError("Require complete paired imagery")
        return np.clip(image.astype(float), -30, 0).mean(axis=0)  # type: ignore[no-any-return]

    a = surface(source)[RADIUS:-RADIUS, RADIUS:-RADIUS]
    b = surface(other)
    a -= a.mean()
    energy = (a * a).sum()
    if energy < 1e-6:
        return None

    def sums(v: trial.Image) -> trial.Image:
        s = np.pad(v.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        n = a.shape[0]
        return s[n:, n:] + s[:-n, :-n] - s[:-n, n:] - s[n:, :-n]  # type: ignore[no-any-return]

    norm = np.sqrt(energy * np.maximum(0, sums(b * b) - sums(b) ** 2 / a.size))
    match = fftconvolve(b, a[::-1, ::-1], mode="valid")
    corr = np.divide(match, norm, out=np.zeros_like(match), where=norm > 1e-6)
    y, x = map(int, np.unravel_index(corr.argmax(), corr.shape))
    peak = float(corr[y, x])
    if peak < 0.4 or max(abs(x - RADIUS), abs(y - RADIUS)) >= RADIUS:
        return None
    # Ambiguous repeated texture cannot resolve the displacement.
    corr[max(y - 3, 0) : y + 4, max(x - 3, 0) : x + 4] = -1
    if peak - float(corr.max()) < 0.02:
        return None
    return x - RADIUS, y - RADIUS, round(peak, 4)


def _change(
    a: trial.Image, b: trial.Image, x: int, y: int, dx: int, dy: int
) -> list[float]:
    """Require a brighter core even against the brightest nearby median."""
    primary = np.median(a[:, y - 2 : y + 3, x - 2 : x + 3], axis=(1, 2))
    u, v = x + dx, y + dy
    other = b[:, v - 5 : v + 6, u - 5 : u + 6]
    if other.shape != (2, 11, 11):
        raise ValueError("Incomplete seasonal support")
    alt = median_filter(other, size=(1, 5, 5))[:, 2:-2, 2:-2].max(axis=(1, 2))
    return [round(float(i), 3) for i in primary - alt]


def screen(a: trial.Image, b: trial.Image, peaks: list[Row]) -> Row:
    forward, reverse = _offset(a, b), _offset(b, a)
    if (
        not forward
        or not reverse
        or math.hypot(forward[0] + reverse[0], forward[1] + reverse[1]) > 2
    ):
        return {"status": "unregistered", "checks": []}
    dx, dy, score = forward
    checks = []
    for p in peaks:
        if (
            p.get("probe_radius_px") != 20
            or not p["water_probes"]
            or p["route"] not in ("harbour_review", "withheld")
            or p["shoreline"]["infrastructure_proximity"]
            or p["aid"]["nearby"]
        ):
            continue
        xy = p["peak_pixel_xy"]
        delta = _change(a, b, *xy, dx, dy)  # type: ignore[call-arg]
        checks.append(
            {
                "xy": xy,
                "original_route": p["route"],
                "change_db_hh_hv": delta,
                "seasonal_review": min(delta) >= 6.0,
                "operational_alert": False,
            }
        )
    return {
        "status": "aligned",
        "shift_xy": [dx, dy],
        "correlation": score,
        "checks": checks,
    }


def assess() -> tuple[Row, Row]:
    published = json.loads(
        read_metadata(trial.metrics.EVIDENCE / "hh_hv_trial_20261212.json")
    )
    private = json.loads(
        read_metadata(trial.OUTPUT / "development_v1.json", 32 * 1024**2)
    )
    windows = private["windows"]
    if digest(windows) != published["predictions_sha256"]:
        raise ValueError("Changed candidate population")
    images = trial.old._images()
    details = {}
    for region in PAIRS:
        keys = [f"{region}_{season}_coastal" for season in ("summer", "winter")]
        for key in keys:
            if (
                hashlib.sha256(images[key].tobytes()).hexdigest()
                != published["windows"][key]["sigma0_sha256"]
            ):
                raise ValueError("Changed seasonal source")
        for i, key in enumerate(keys):
            details[key] = screen(images[key], images[keys[1 - i]], windows[key])
    summary = {}
    for key, r in details.items():
        flagged = [c for c in r["checks"] if c["seasonal_review"]]
        summary[key] = {
            **{k: v for k, v in r.items() if k != "checks"},
            "checked": len(r["checks"]),
            "seasonal_review": len(flagged),
            "additional_review": sum(
                c["original_route"] == "withheld" for c in flagged
            ),
        }
    return {
        "schema": "tritoneye.hh_hv_berth.v1",
        "scope": "exposed_development",
        "predictions_sha256": published["predictions_sha256"],
        "results_sha256": digest(details),
        "windows": summary,
        "accuracy_truth_admitted": False,
        "promotion_eligible": False,
        "operational_alerts": 0,
    }, details


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    public, private = assess()
    if args.publish:
        publish_once(trial.OUTPUT / "berth_v1.json", _json(private))
        publish_once(
            trial.metrics.EVIDENCE / "hh_hv_berth_20261212.json", _json(public)
        )
    print(json.dumps(public))


if __name__ == "__main__":
    main()
