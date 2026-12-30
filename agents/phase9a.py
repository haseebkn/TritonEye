"""Side-by-side HH/HV research lists for a calibrated native window."""

from __future__ import annotations

from typing import Any

import numpy as np

from agents import phase75

Array = np.ndarray[Any, Any]
Row = dict[str, Any]
RULE = "phase9a.dual_hh3.v1"
# Maximum over all 964 Phase 7 water-sampled peaks, including deferred peaks.
# Fixed at development time. Never estimate a threshold from the input window.
HH_CUTOFF_DB = 8.293354823142675


def _hh_contrast(image: Array, x: int, y: int) -> float:
    """3x3 mean HH power relative to the capped 61x61 ring, in dB."""
    patch = image[0, y - 30 : y + 31, x - 30 : x + 31]
    power = 10 ** (patch.astype(float) / 10)
    sample = power[phase75.RING]  # Excludes the central 11x11 guard.
    background = np.minimum(sample, np.quantile(sample, 0.99)).mean()
    core = power[29:32, 29:32].mean()
    contrast = float(10 * np.log10(core / background))
    if not np.isfinite(contrast):
        raise ValueError("Invalid HH power contrast")
    return contrast


def rank(image: Array, *, polarizations: tuple[str, str]) -> Row:
    """Return the complete Phase 7.5 result and two ordered pixel lists.

    Input is calibrated sigma0 in dB. Phase 7.5 checks the full 512x512
    support and defines dual at the component peak. No second detection,
    suppression, shore exclusion, vessel classification or alerting occurs.
    """
    if polarizations != ("HH", "HV"):
        raise ValueError("Native HH then HV required")
    reference = phase75.rank(image)
    diagnostics = []
    for row in reference["rows"]:
        hh = _hh_contrast(image, *row["xy"])
        diagnostics.append(
            dict(
                xy=list(row["xy"]),
                reason=row["reason"],
                hh_contrast_3_db=hh,
                strict=row["reason"] == "dual" and hh > HH_CUTOFF_DB,
            )
        )
    return dict(
        rule=RULE,
        hh_cutoff_db=HH_CUTOFF_DB,
        reference=reference,
        rows=diagnostics,
        priority_xy=[list(xy) for xy in phase75.points(reference, True)],
        strict_xy=[list(r["xy"]) for r in diagnostics if r["strict"]],
    )
