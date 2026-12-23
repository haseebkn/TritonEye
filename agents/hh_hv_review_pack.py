"""Assemble or verify the detector-blind eight-window HH/HV validation pack."""

import argparse
import hashlib
import struct
import sys

from agents.hh_hv_development import _bound, _release
from agents.hh_hv_metrics import review_template as review_template
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json

PACK = ROOT / "hh_review/validation_v1"
_BANDS = (
    b"<GDALMetadata>\n"
    b'  <Item name="DESCRIPTION" sample="0" role="description">sigma0_db_hh</Item>\n'
    b'  <Item name="DESCRIPTION" sample="1" role="description">sigma0_db_hv</Item>\n'
    b"</GDALMetadata>\n\0"
)


def _inspect(data: bytes) -> None:
    """Only accept the exact tag layout of the pinned two-band validation TIFFs."""
    if data[:4] != b"II*\0":
        raise ValueError("Expected little-endian classic TIFF")
    active = int.from_bytes(data[4:8], "little")
    # GDAL left an earlier unlinked directory at byte 8 before naming bands.
    for start, named in [(8, False), (active, True)]:
        text = {34737: b"WGS 84|\0", 42113: b"-60\0"}
        if named:
            text[42112] = _BANDS
        numeric = {
            256,
            257,
            258,
            259,
            262,
            273,
            277,
            278,
            279,
            284,
            317,
            338,
            339,
            33922,
            34735,
            34736,
        }
        (count,) = struct.unpack_from("<H", data, start)
        end = start + 2 + 12 * count
        if count != len(numeric) + len(text) or data[end : end + 4] != bytes(4):
            raise ValueError("Unexpected TIFF directory")
        for at in range(start + 2, end, 12):
            tag, kind, n, value = struct.unpack_from("<HHII", data, at)
            if kind == 2:
                pos = at + 8 if n <= 4 else value
                if text.pop(tag, None) != data[pos : pos + n]:
                    raise ValueError("Unexpected TIFF description")
            elif kind in (3, 4, 12) and tag in numeric:
                numeric.remove(tag)
            else:
                raise ValueError("Unexpected TIFF tag")
        if numeric or text:
            raise ValueError("Incomplete TIFF metadata")


def _files() -> dict[str, bytes]:
    template = review_template()
    files = {"template.json": _json(template)}
    areas = {a["id"]: a for a in _release()[0]["areas"] if a["split"] == "validation"}
    for w in template["windows"]:
        key = w["id"]
        area = areas.pop(key)
        if (
            w["split"] != "validation"
            or w["source_chip_sha256"] != area["chip"]["sha256"]
        ):
            raise ValueError("Review inventory mismatch")
        _, data = _bound(area["chip"])
        _inspect(data)
        files[key + ".tif"] = data
    if areas or len(files) != 9:
        raise ValueError("Incomplete validation pack")
    files["manifest.json"] = _json(
        {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    )
    return files


def run(*, verify: bool) -> str:
    files = _files()
    if PACK.resolve() != PACK.absolute():
        raise ValueError("Unexpected review path")
    if not verify:
        PACK.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            publish_once(PACK / name, data)
    if {p.name for p in PACK.iterdir()} != files.keys() or any(
        read_metadata(PACK / name) != data for name, data in files.items()
    ):
        raise ValueError("Review pack differs from pinned inputs")
    return hashlib.sha256(files["manifest.json"]).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    try:
        print(run(verify=args.verify))
        return 0
    except (OSError, ValueError, KeyError, struct.error) as exc:
        print(f"Review pack refused ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
