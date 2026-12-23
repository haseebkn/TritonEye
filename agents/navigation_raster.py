"""Bounded native windows from local single-band uint16 tiled TIFFs.

Only IFD0 is parsed. No image library, resampling, overviews or read-ahead.
The caller supplies the approved native tile coordinates for each window.
"""

import os
import struct
import zlib
from itertools import accumulate
from pathlib import Path
from typing import Literal, Self


def _lzw(data: bytes, limit: int) -> bytes:
    """TIFF LZW uses MSB-first codes and increases code widths one code early."""
    initial = [bytes([i]) for i in range(256)] + [b"", b""]
    table: list[bytes] = []
    out = bytearray()
    previous = b""
    bits = value = 0
    width = 9
    for index, byte in enumerate(data):
        value = (value << 8) | byte
        bits += 8
        if bits < width:
            continue
        bits -= width
        code = value >> bits
        value &= (1 << bits) - 1
        if code == 256:
            table, previous, width = initial.copy(), b"", 9
            continue
        if code == 257:
            if index != len(data) - 1 or len(out) != limit:
                raise ValueError("Invalid TIFF LZW output length")
            return bytes(out)
        if code < len(table):
            entry = table[code]
        elif code == len(table) and previous:
            entry = previous + previous[:1]
        else:
            raise ValueError("Invalid TIFF LZW code")
        if len(out) + len(entry) > limit:
            raise ValueError("TIFF LZW tile exceeds decoded size")
        out.extend(entry)
        if previous and len(table) < 4096:
            table.append(previous + entry[:1])
            if width < 12 and len(table) == (1 << width) - 1:
                width += 1
        previous = entry
    raise ValueError("Truncated TIFF LZW tile")


def _decode(data: bytes, compression: int, expected: int) -> bytes:
    if compression == 5:
        return _lzw(data, expected)
    if compression in (8, 32946):
        stream = zlib.decompressobj()
        try:
            data = stream.decompress(data, expected + 1)
        except zlib.error as exc:
            raise ValueError("Invalid TIFF Deflate tile") from exc
        if not stream.eof or stream.unused_data:
            raise ValueError("Incomplete or excessive TIFF Deflate data")
    if len(data) != expected:
        raise ValueError("Unexpected decoded TIFF tile size")
    return data


class Raster:
    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> Self:
        self._file = self.path.open("rb", buffering=0)
        try:
            self._size = os.fstat(self._file.fileno()).st_size
            self._metadata()
        except BaseException:
            self._file.close()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self._file.close()

    def _read(self, offset: int, length: int) -> bytes:
        if offset < 0 or length < 1 or offset + length > self._size:
            raise ValueError("Invalid TIFF byte range")
        self._file.seek(offset)
        data = self._file.read(length)
        if len(data) != length:
            raise ValueError("Short TIFF read")
        return data

    def _metadata(self) -> None:
        header = self._read(0, 8)
        self._order = {b"II": "<", b"MM": ">"}.get(header[:2], "")
        if not self._order:
            raise ValueError("Missing TIFF byte order")
        endian: Literal["little", "big"] = "little" if self._order == "<" else "big"
        version = int.from_bytes(header[2:4], endian)
        if version == 42:
            offset = int.from_bytes(header[4:], endian)
            count_size, value_size, layout = 2, 4, "HHI4s"
        elif (
            version == 43
            and int.from_bytes(header[4:6], endian) == 8
            and not any(header[6:])
        ):
            offset = int.from_bytes(self._read(8, 8), endian)
            count_size, value_size, layout = 8, 8, "HHQ8s"
        else:
            raise ValueError("Invalid TIFF header")
        count = int.from_bytes(self._read(offset, count_size), endian)
        if not 1 <= count <= 256:
            raise ValueError("Invalid TIFF directory count")
        entry = struct.Struct(self._order + layout)
        directory = self._read(offset + count_size, count * entry.size)
        metadata_end = offset + count_size + len(directory) + value_size
        tags: dict[int, tuple[int, ...]] = {}
        for tag, kind, n, raw in entry.iter_unpack(directory):
            if tag in (273, 279):
                raise ValueError("TIFF strips unsupported")
            if tag not in {
                254,
                255,
                256,
                257,
                258,
                259,
                262,
                266,
                274,
                277,
                284,
                317,
                322,
                323,
                324,
                325,
                339,
            }:
                continue
            fmt = {3: "H", 4: "I", 16: "Q"}.get(kind)
            limit = 100000 if tag in (324, 325) else 1
            if not fmt or not 1 <= n <= limit or tag in tags:
                raise ValueError("Invalid TIFF numeric tag")
            field = struct.Struct(f"{self._order}{n}{fmt}")
            if field.size > value_size:
                start = int.from_bytes(raw, endian)
                raw = self._read(start, field.size)
                metadata_end = max(metadata_end, start + field.size)
            tags[tag] = field.unpack_from(raw)
        if tags.get(254, (0,)) != (0,) or tags.get(255, (1,)) != (1,):
            raise ValueError("TIFF IFD0 cannot be an overview or mask")
        if (
            tags.get(258) != (16,)
            or tags.get(262) != (1,)
            or any(tags.get(tag, (1,)) != (1,) for tag in (266, 274, 277, 284, 339))
        ):
            raise ValueError("Expected a native unsigned uint16 single-band TIFF")
        self._compression = tags.get(259, (1,))[0]
        self._predictor = tags.get(317, (1,))[0]
        if self._compression not in (1, 5, 8, 32946) or self._predictor not in (1, 2):
            raise ValueError("Unsupported TIFF compression or predictor")
        if not all(k in tags for k in (256, 257, 322, 323, 324, 325)):
            raise ValueError("Missing TIFF dimensions or tile inventory")
        self.width, self.height = tags[256][0], tags[257][0]
        self.tile_width, self.tile_height = tags[322][0], tags[323][0]
        tw, th = self.tile_width, self.tile_height
        if not (
            1 <= self.width <= 100000
            and 1 <= self.height <= 100000
            and 1 <= tw <= 2048
            and 1 <= th <= 2048
        ):
            raise ValueError("Invalid TIFF dimensions")
        self._columns = (self.width + tw - 1) // tw
        total = self._columns * ((self.height + th - 1) // th)
        if len(tags[324]) != total or len(tags[325]) != total:
            raise ValueError("Invalid TIFF tile inventory")
        self._tiles = list(zip(tags[324], tags[325], strict=True))
        end = metadata_end
        for start, length in sorted(self._tiles):
            if (
                start < end
                or not 1 <= length <= 4 * tw * th + 4096
                or start + length > self._size
            ):
                raise ValueError("Invalid TIFF tile extent")
            end = start + length

    def read_window(
        self,
        col: int,
        row: int,
        width: int,
        height: int,
        *,
        allowed_tiles: set[tuple[int, int]],
    ) -> list[list[int]]:
        if (
            any(type(v) is not int for v in (col, row, width, height))
            or not 1 <= width <= 1024
            or not 1 <= height <= 1024
            or min(col, row) < 0
            or col + width > self.width
            or row + height > self.height
        ):
            raise ValueError("Invalid native TIFF window")
        tw, th = self.tile_width, self.tile_height
        xs = range(col // tw, (col + width - 1) // tw + 1)
        ys = range(row // th, (row + height - 1) // th + 1)
        if len(xs) * len(ys) > 16 or {(x, y) for y in ys for x in xs} != allowed_tiles:
            raise ValueError("Unauthorized TIFF tile set")
        result: list[list[int]] = [[] for _ in range(height)]
        for y in ys:
            for x in xs:
                data = _decode(
                    self._read(*self._tiles[y * self._columns + x]),
                    self._compression,
                    2 * tw * th,
                )
                left = max(0, col - x * tw)
                right = min(tw, col + width - x * tw)
                line = struct.Struct(f"{self._order}{right}H")
                for j in range(max(row, y * th), min(row + height, (y + 1) * th)):
                    values = line.unpack_from(data, (j - y * th) * tw * 2)
                    if self._predictor == 2:
                        values = tuple(v & 65535 for v in accumulate(values))
                    result[j - row].extend(values[left:])
        return result
