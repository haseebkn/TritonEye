"""Optional local cache of completed xView3 pixel detections, before dedup."""

import json
import math
import os
import platform
from pathlib import Path
from typing import Any

import numpy as np

from agents import calibration as calibration
from agents import xview3_detector
from agents.artifacts import digest, sha256_file, write_json

_digest = digest

_COUNTERS = {
    "tiles_total",
    "tiles_processed",
    "tiles_nodata",
    "tiles_failed",
    "nodata_detections_rejected",
}
_FIELDS = {"col", "row", "score", "size_raw", "vessel_raw", "tile_id"}


def sample_pixel(point: dict[str, Any]) -> tuple[int, int]:
    """Reproduce tile-local rounding, including ties on odd-origin edge tiles."""
    row, col = point["tile_id"]
    return row + round(point["row"] - row), col + round(point["col"] - col)


def _runtime(requested: str) -> dict[str, Any]:
    import rasterio
    import torch

    device = requested if torch.cuda.is_available() else "cpu"
    runtime: dict[str, Any] = {
        "device": device,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "torch": str(torch.__version__),
        "numpy": np.__version__,
        "rasterio": rasterio.__version__,
        "gdal": rasterio.__gdal_version__,
        "matmul": torch.get_float32_matmul_precision(),
        "deterministic": torch.are_deterministic_algorithms_enabled(),
    }
    if device.startswith("cuda"):
        runtime.update(
            gpu=torch.cuda.get_device_name(device),
            capability=list(torch.cuda.get_device_capability(device)),
            cuda=torch.version.cuda,
            cudnn=torch.backends.cudnn.version(),
            tf32=torch.backends.cudnn.allow_tf32,
            benchmark=torch.backends.cudnn.benchmark,
            deterministic_cudnn=torch.backends.cudnn.deterministic,
        )
    return runtime


def _grid(path: str) -> dict[str, Any]:
    """Also fingerprint effective georeferencing supplied by GDAL sidecars."""
    import rasterio

    with rasterio.open(path) as src:
        points, crs = src.gcps
        return {
            "width": src.width,
            "height": src.height,
            "georef": _digest(
                [
                    str(src.crs),
                    list(src.transform),
                    str(crs),
                    [(p.row, p.col, p.x, p.y, p.z) for p in points],
                ]
            ),
        }


def _precision(device: str) -> str:
    return "cuda_autocast_float16" if device.startswith("cuda") else "float32"


def _snapshot(paths: list[str]) -> list[tuple[int, int, int]]:
    """Catch input replacement during long-running inference without rereading GBs."""
    return [(s.st_ino, s.st_size, s.st_mtime_ns) for s in map(os.stat, paths)]


def _valid(data: Any, manifest: dict[str, Any]) -> bool:
    if not isinstance(data, dict) or set(data) != {"stats", "points"}:
        return False
    stats, points = data["stats"], data["points"]
    if not isinstance(stats, dict) or set(stats) != _COUNTERS:
        return False
    if any(type(count) is not int or count < 0 for count in stats.values()):
        return False
    grid = manifest["grids"]["VV"]
    width, height = grid["width"], grid["height"]
    origins = set(xview3_detector.tile_origins(width, height, manifest["overlap"]))
    if (
        stats["tiles_failed"]
        or stats["tiles_total"] != len(origins)
        or stats["tiles_processed"] + stats["tiles_nodata"] != len(origins)
        or not isinstance(points, list)
    ):
        return False
    seen = set()
    for point in points:
        if not isinstance(point, dict) or set(point) != _FIELDS:
            return False
        tile = point["tile_id"]
        if (
            not isinstance(tile, (tuple, list))
            or len(tile) != 2
            or any(type(i) is not int for i in tile)
            or tuple(tile) not in origins
        ):
            return False
        seen.add(tuple(tile))
        for name in _FIELDS - {"tile_id"}:
            n = point[name]
            if type(n) not in (int, float) or not math.isfinite(n):
                return False
        r, c = tile
        row, col = sample_pixel(point)
        size = manifest["tile_size"]
        if not (
            manifest["threshold"] < point["score"] <= 1
            and r <= row < min(r + size, height)
            and c <= col < min(c + size, width)
        ):
            return False
    return len(seen) <= stats["tiles_processed"]  # type: ignore[no-any-return]


def _load(path: Path, key: str, manifest: dict[str, Any]) -> dict[str, Any] | None:
    try:
        entry = json.loads(path.read_bytes())
        if not isinstance(entry, dict) or set(entry) != {
            "key",
            "complete",
            "data",
            "sha256",
        }:
            return None
        data = entry["data"]
        if (
            entry["key"] != key
            or entry["complete"] is not True
            or entry["sha256"] != _digest([key, data])
            or not _valid(data, manifest)
        ):
            return None
        for point in data["points"]:
            point["tile_id"] = tuple(point["tile_id"])
        return dict(data)
    except (OSError, ValueError, OverflowError, RecursionError):
        return None


def detect_points(
    base_dir: str,
    vv_path: str,
    vh_path: str,
    weights: str,
    expected: str,
    threshold: float,
    overlap: int,
    device: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Verify the pinned artifact even on hits. Never cache downstream products."""
    enabled = os.getenv("TRITONEYE_INFERENCE_CACHE") == "1"
    paths = {"VV": vv_path, "VH": vh_path}
    xml = {k: calibration.find_calibration_xml(v) for k, v in paths.items()}
    if enabled:
        sources = [weights, vv_path, vh_path, *(v for v in xml.values() if v)]
        before = _snapshot(sources)
    if not expected or sha256_file(weights) != expected:
        raise ValueError(
            "xView3 weights SHA-256 mismatch or absent; "
            "use the pinned reference artifact"
        )
    stats: dict[str, Any] = {
        "cache_enabled": enabled,
        "cache_hit": False,
        "calibration_sha256": {
            k: sha256_file(v) if v else None for k, v in xml.items()
        },
    }
    if enabled or all(Path(p).is_file() for p in paths.values()):
        stats["input_sha256"] = {k: sha256_file(v) for k, v in paths.items()}
    if enabled:
        if not all(xml.values()):
            raise xview3_detector.XView3Unavailable("Missing calibration LUT")
        runtime = _runtime(device)
        stats.update(
            compute_device=runtime["device"],
            compute_precision=_precision(runtime["device"]),
        )
        manifest = {
            "schema": 1,
            "input": stats["input_sha256"],
            "calibration": stats["calibration_sha256"],
            "grids": {k: _grid(v) for k, v in paths.items()},
            "weights": expected,
            "code": [
                sha256_file(p)
                for p in (xview3_detector.__file__, calibration.__file__, __file__)
            ],
            "runtime": runtime,
            "precision": stats["compute_precision"],
            "tile_size": xview3_detector.TILE_SIZE,
            "threshold": threshold,
            "overlap": overlap,
        }
        key = stats["cache_key"] = _digest(manifest)
        path = Path(base_dir) / "data" / "cache" / "xview3" / f"{key}.json"
        cached = _load(path, key, manifest)
        if cached is not None:
            if _snapshot(sources) != before:
                raise RuntimeError("xView3 inputs changed during cache lookup")
            stats.update(cached["stats"], cache_hit=True)
            return cached["points"], stats

    detector = xview3_detector.XView3Detector(
        weights, threshold=threshold, device=device
    )
    if enabled and detector.device != stats["compute_device"]:
        raise RuntimeError("xView3 compute device changed during initialization")
    raw = list(detector.detect_scene(vv_path, vh_path, overlap=overlap, progress=True))
    counters = getattr(detector, "scene_stats", {})
    stats.update(
        counters,
        compute_device=detector.device,
        compute_precision=_precision(detector.device),
    )
    if enabled:
        if _snapshot(sources) != before:
            raise RuntimeError("xView3 inputs changed during inference")
        data = {"points": raw, "stats": counters}
        if not _valid(data, manifest):
            raise ValueError("Incomplete or invalid xView3 scene")
        write_json(
            path,
            {
                "key": key,
                "complete": True,
                "data": data,
                "sha256": _digest([key, data]),
            },
        )
    return raw, stats
