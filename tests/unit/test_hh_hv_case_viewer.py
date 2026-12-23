"""Synthetic rendering checks, no local data required."""

import base64
import json
from typing import Any

import numpy as np
import pytest

from agents.hh_hv_case_viewer import render


def _case(name: str) -> dict[str, Any]:
    return {
        "image_id": "img",
        "object_id": name,
        "classification": name,
        "confidence": "low",
        "xy": [30, 481],
        "note": "</script><script>alert(1)</script>",
    }


def test_original_samples_at_supported_edge_and_safe_script() -> None:
    data = np.zeros((2, 512, 512), dtype=np.float32)
    data[:, 481, 30] = [-20.125, -31.625]
    cases = [_case("Uncertain"), _case("Probable vessel")]
    html = render(cases, {"img": data}).decode()
    assert "<script>alert" not in html
    payload = html.split('type="application/json">')[1].split("</script>")[0]
    first, second = json.loads(payload)
    assert first["object_id"] == "Probable vessel"
    assert second["object_id"] == "Uncertain"
    values = np.frombuffer(base64.b64decode(first["pixels"]), dtype="<f4")
    crop = values.reshape(2, 81, 81)
    x, y = 30 - first["left"], 481 - first["top"]
    np.testing.assert_array_equal(crop[:, y, x], data[:, 481, 30])


def test_invalid_crop_rejected() -> None:
    data = np.zeros((2, 512, 512), dtype=np.float32)
    data[:, 481, 30] = -60
    with pytest.raises(ValueError, match="backscatter"):
        render([_case("Uncertain")], {"img": data})
    with pytest.raises(ValueError, match="in-support"):
        render([dict(_case("Uncertain"), xy=[29, 30])], {"img": data})
