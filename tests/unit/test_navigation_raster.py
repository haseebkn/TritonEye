"""Synthetic tiled TIFFs, no image datasets or third-party codecs."""

import struct
import zlib
from itertools import accumulate
from pathlib import Path
from unittest.mock import patch

import pytest

from agents.navigation_raster import Raster, _decode


def _literals(data: bytes) -> bytes:
    # Emit literal TIFF LZW codes with the standard early width changes.
    codes = ["100000000"]
    for i, value in enumerate([*data, 257]):
        width = 9 + (i >= 254) + (i >= 766) + (i >= 1790)
        codes.append(f"{value:0{width}b}")
    bits = "".join(codes)
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8, "big")


def _pixel(x: int, y: int) -> int:
    return (65523 + 501 * x + 7221 * y) & 65535


def _tiff(
    path: Path,
    compression: int = 1,
    predictor: int = 1,
    *,
    big: bool = False,
    order: str = "<",
    overrides: dict[int, int] | None = None,
) -> list[int]:
    tiles = []
    for y in (0, 16):
        for x in (0, 16):
            values = []
            for row in range(y, y + 16):
                previous = 0
                for col in range(x, x + 16):
                    sample = _pixel(col, row)
                    values.append((sample - previous) & 65535)
                    previous = sample if predictor == 2 else 0
            raw = struct.pack(order + "256H", *values)
            if compression == 5:
                raw = _literals(raw)
            elif compression in (8, 32946):
                raw = zlib.compress(raw)
            tiles.append(raw)
    tags = {
        256: 27,
        257: 25,
        258: 16,
        259: compression,
        262: 1,
        277: 1,
        317: predictor,
        322: 16,
        323: 16,
        339: 1,
    }
    tags.update(overrides or {})
    prefix = b"II" if order == "<" else b"MM"
    count = len(tags) + 2
    if big:
        header = prefix + struct.pack(order + "HHHQQ", 43, 8, 0, 16, count)
        fmt, pointer, kind, size = "HHQ8s", "Q", 16, 8
    else:
        header = prefix + struct.pack(order + "HIH", 42, 8, count)
        fmt, pointer, kind, size = "HHI4s", "I", 4, 4
    entry = struct.Struct(order + fmt)
    start = len(header) + count * entry.size + size
    records = {
        key: entry.pack(key, 3, 1, struct.pack(order + "H", v))
        for key, v in tags.items()
    }
    for i, tag in enumerate((324, 325)):
        records[tag] = entry.pack(
            tag, kind, 4, struct.pack(order + pointer, start + i * 4 * size)
        )
    lengths = list(map(len, tiles))
    offsets = list(accumulate(lengths[:-1], initial=start + 8 * size))
    # The next IFD pointer deliberately points outside the file. Never follow it.
    path.write_bytes(
        header
        + b"".join(records[k] for k in sorted(records))
        + struct.pack(order + "9" + pointer, 10_000_000, *offsets, *lengths)
        + b"".join(tiles)
    )
    return offsets


@pytest.mark.parametrize("compression", [1, 5, 8, 32946])
@pytest.mark.parametrize(
    ("big", "order", "predictor"), [(False, "<", 1), (True, "<", 2), (False, ">", 2)]
)
def test_native_window(
    tmp_path: Path, compression: int, big: bool, order: str, predictor: int
) -> None:
    path = tmp_path / "synthetic.tif"
    _tiff(path, compression, predictor, big=big, order=order)
    with Raster(path) as image:
        assert (image.width, image.height, image.tile_width, image.tile_height) == (
            27,
            25,
            16,
            16,
        )
        pixels = image.read_window(
            12, 14, 15, 11, allowed_tiles={(0, 0), (1, 0), (0, 1), (1, 1)}
        )
        assert pixels == [[_pixel(x, y) for x in range(12, 27)] for y in range(14, 25)]


def test_pixel_access(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.tif"
    starts = _tiff(path)
    raster = Raster(path)
    with patch.object(raster, "_read", wraps=raster._read) as calls, raster:
        assert all(sum(call.args) <= starts[0] for call in calls.call_args_list)
        calls.reset_mock()
        for allowed in ({(0, 0)}, {(0, 0), (1, 0), (0, 1)}):
            with pytest.raises(ValueError, match="Unauthorized"):
                raster.read_window(15, 2, 3, 4, allowed_tiles=allowed)
        for window in [(-1, 0, 3, 4), (0, 0, 0, 1), (26, 0, 2, 1), (0, 24, 1, 2)]:
            with pytest.raises(ValueError, match="window"):
                raster.read_window(*window, allowed_tiles={(0, 0)})
        calls.assert_not_called()
        assert raster.read_window(24, 5, 1, 1, allowed_tiles={(1, 0)}) == [
            [_pixel(24, 5)]
        ]
        calls.assert_called_once_with(starts[1], 512)


@pytest.mark.parametrize(
    "invalid",
    [
        {254: 1},
        {255: 2},
        {258: 8},
        {277: 2},
        {317: 3},
        {339: 2},
        {259: 7},
        {322: 2049},
        {256: 60},
    ],
)
def test_reject_layout(tmp_path: Path, invalid: dict[int, int]) -> None:
    path = tmp_path / "synthetic.tif"
    _tiff(path, overrides=invalid)
    with pytest.raises(ValueError), Raster(path):
        pytest.fail("Read unsupported TIFF")


def test_reject_truncated_extent(tmp_path: Path) -> None:
    path = tmp_path / "synthetic.tif"
    _tiff(path)
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(ValueError, match="extent"), Raster(path):
        pytest.fail("Read truncated TIFF")


def test_bounded_codecs() -> None:
    raw = bytes(range(256)) * 9
    assert _decode(_literals(raw), 5, len(raw)) == raw
    # Clear, 'A', dictionary entry 258 (AA), end.
    assert _decode(bytes.fromhex("8010605010"), 5, 3) == b"AAA"
    for compressed in (_literals(raw), _literals(raw)[:-1], b"\xff\xff"):
        with pytest.raises(ValueError):
            _decode(compressed, 5, 10)
    for compressed in (
        zlib.compress(raw),
        zlib.compress(b"0123456789") + b"!",
        zlib.compress(b"0123456789")[:-1],
        b"bad",
    ):
        with pytest.raises(ValueError):
            _decode(compressed, 8, 10)
