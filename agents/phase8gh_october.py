"""Check supplied NOAA publication metadata offline. Never open daily AIS files."""

from __future__ import annotations

import argparse
import json
import re
from base64 import b64decode
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from agents import phase8gf_ais as ais
from agents import phase8gg_october as prior
from agents.artifacts import REPO_ROOT
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gh/october"


def public() -> Row:
    """The two refreshed 8G-H responses were byte-identical to 8G-G."""
    return prior.public()


def _index(raw: bytes) -> set[date]:
    text = raw.decode("utf-8-sig")
    if (
        "<title>Index of /ais/csv2/csv2026</title>" not in text
        or not text.rstrip().endswith("</body></html>")
    ):
        raise ValueError("Wrong or truncated NOAA index")
    days: list[date] = []
    for href in re.findall(r'<a href="([^"]+)"', text):
        if href in {"../", "index.html"}:
            continue
        link = re.fullmatch(r"ais-(2026-\d\d-\d\d)\.csv\.zst", href)
        if not link:
            raise ValueError("Unexpected NOAA link")
        days.append(date.fromisoformat(link[1]))
    if (
        days != sorted(set(days))
        or days[:273] != [date(2026, 1, 1) + timedelta(days=i) for i in range(273)]
        or text.count("<a ") != len(days) + 2
    ):
        raise ValueError("Changed NOAA index structure or baseline")
    return {d for d in days if d.month == 10}


def _listing(raw: bytes) -> set[date]:
    page = ET.fromstring(raw)
    if (
        page.tag != "EnumerationResults"
        or page.get("ContainerName") != prior.CONTAINER
        or [node.tag for node in page] != ["Prefix", "Blobs", "NextMarker"]
        or page.findtext("Prefix") != prior.PREFIX
        or page.findtext("NextMarker") != ""
        or len(page[0])
        or len(page[2])
        or (page[1].text or "").strip()
    ):
        raise ValueError("Incomplete or incorrect October object listing")
    days = set()
    for blob in page[1]:
        name = blob.findtext("Name", "")
        if (
            blob.tag != "Blob"
            or [node.tag for node in blob] != ["Name", "Url", "Properties"]
            or not re.fullmatch(re.escape(prior.PREFIX) + r"\d\d\.csv\.zst", name)
            or blob.findtext("Url") != prior.CONTAINER + name
            or blob.findtext("Properties/BlobType") != "BlockBlob"
            or int(blob.findtext("Properties/Content-Length", "0")) <= 0
            or not blob.findtext("Properties/Etag")
            or len(
                b64decode(blob.findtext("Properties/Content-MD5", ""), validate=True)
            )
            != 16
        ):
            raise ValueError("Invalid NOAA publication metadata")
        day = date.fromisoformat(
            name.removeprefix("csv2/csv2026/ais-").removesuffix(".csv.zst")
        )
        if day in days:
            raise ValueError("Duplicate NOAA object")
        days.add(day)
    return days


def recheck(root: Path, index_sha256: str, listing_sha256: str) -> Row:
    """Hashes protect the supplied pair. Confirm origin separately before use."""
    if root.resolve() != root.absolute():
        raise ValueError("Indirect publication directory")
    index = read_metadata(root / "index.html")
    listing = read_metadata(root / "listing.xml")
    if (
        sha256(index).hexdigest() != index_sha256
        or sha256(listing).hexdigest() != listing_sha256
    ):
        raise ValueError("Changed NOAA publication snapshot")
    html, blobs = _index(index), _listing(listing)
    _, leads = ais._targets()
    dates = [r["start"].date() for r in leads]
    required = [d for d in dates if d.isoformat() not in ais.DAYS]
    if (
        len(dates) != 6
        or len(required) != 3
        or any((d.year, d.month) != (2026, 10) for d in required)
        or any(
            r["start"] > r["end"] or r["start"].date() != r["end"].date() for r in leads
        )
    ):
        raise ValueError("Reassess outstanding motion brackets")
    confirmed = sum(d in html and d in blobs for d in required)
    if html != blobs:
        status = "publication_disagreement"
    elif confirmed == len(required):
        status = "all_required_files_listed"
    elif confirmed:
        status = "some_required_files_listed"
    else:
        status = "awaiting_october_files"
    return dict(
        index_sha256=index_sha256,
        listing_sha256=listing_sha256,
        october_index_files=len(html),
        october_listing_files=len(blobs),
        conflicting_days=len(html ^ blobs),
        required_october_days=len(set(required)),
        pending_october_brackets=len(required),
        brackets_listed_by_both=confirmed,
        status=status,
        october_brackets_evaluated=0,
        october_matching_brackets=None,
    )


def screen(root: Path = ROOT) -> Row:
    """Replay only the frozen 8G-H pair."""
    frozen = public()
    return recheck(root, frozen["index_sha256"], frozen["listing_sha256"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot", type=Path, help="Directory with index.html and listing.xml"
    )
    parser.add_argument("--index-sha256")
    parser.add_argument("--listing-sha256")
    args = parser.parse_args()
    inputs = (args.snapshot, args.index_sha256, args.listing_sha256)
    if all(v is None for v in inputs):
        result = screen()
    elif all(inputs):
        result = recheck(*inputs)
    else:
        parser.error("Supply --snapshot with both separately confirmed SHA-256 hashes")
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
