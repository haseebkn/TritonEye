"""Local search of ITU List V amendments, never a historical assignment."""

from __future__ import annotations

import hashlib
import importlib
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from agents.artifacts import REPO_ROOT, sha256_file
from agents.public_cache import publish_once, read_metadata

ROOT = REPO_ROOT / "data/research/phase8gh/hulls"
SOURCE = "https://www.itu.int/en/ITU-R/terrestrial/mars/Pages/UpdatesListV.aspx"
PAGES = {"1st": 3173, "2d": 4151, "3rd": 5674}
PDF = {
    "1st": "4c250ed46082f205d556d73fc97f731eebad32a6f81b71c38c4661c9131ee4af",
    "2d": "d9b9f09b947450ab7fddfc51283d1849fbe31e7fe42ed221401a8d3e8ec4a0b6",
    "3rd": "a7ab95a4c38dba8252e31471957029c1f27349216dfbbcc25bc791d35a85050e",
}
BOX = (14, 12, 54, 542)
PROJECTION = {
    "1st": "b5f3b826fda186bbb7bb5017cc34aad719d966bd21e049a4135ff80ac62c7203",
    "2d": "ad7944778d490c0dec1e60d6a981cedfa26fb2bfde3a722720d962caceb65d0f",
    "3rd": "d4dbd9351c7a21153152e926b540b129dc3f94442f4618ddb9cff9eb9ef41ea6",
}
Row = dict[str, Any]


def public() -> Row:
    return dict(
        source=SOURCE,
        pdf_sha256=PDF.copy(),
        pages=PAGES.copy(),
        first_column_box_pt=list(BOX),
        projection_sha256=PROJECTION.copy(),
        reader="pypdfium2 5.13.0",
        introductory_pages_skipped=2,
        source_scope="2026_amendments_only",
    )


def _source(root: Path, key: str) -> Path:
    path = root / (key + ".pdf")
    if path.resolve() != path or sha256_file(path) != PDF[key]:
        raise ValueError("Changed ITU compilation")
    return path


def _pages(task: tuple[Path, int, int]) -> bytes:
    """Read only the candidate MMSI column, below the running range header."""
    pdf = importlib.import_module("pypdfium2")
    path, start, stop = task
    with pdf.PdfDocument(path) as doc:
        if len(doc) != PAGES[path.stem]:
            raise ValueError("Changed page count")
        out = []
        for n in range(start, stop):
            p = doc[n]
            try:
                raw = p.get_textpage().get_text_bounded(*BOX)
                tokens = [
                    t.strip()
                    for t in raw.splitlines()
                    if re.fullmatch(r"[0-9]{9}", t.strip())
                ]
                out.append(" ".join(tokens) + "\n")
            finally:
                p.close()
        return "".join(out).encode("ascii")


def extract(root: Path = ROOT, workers: int = 4) -> None:
    """One line per page after the two introductory pages. Private files only."""
    paths = {k: _source(root, k) for k in PAGES}
    jobs = [
        (path, start, min(start + 250, PAGES[k]))
        for k, path in paths.items()
        for start in range(2, PAGES[k], 250)
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        parts = list(pool.map(_pages, jobs))
    for key in paths:
        data = b"".join(
            b for (p, _, _), b in zip(jobs, parts, strict=True) if p.stem == key
        )
        _tokens(data, key)
        publish_once(root / (key + ".txt"), data)


def _tokens(data: bytes, key: str) -> list[str]:
    if hashlib.sha256(data).hexdigest() != PROJECTION[key]:
        raise ValueError("Changed ITU column extraction")
    lines = data.splitlines()
    if len(lines) != PAGES[key] - 2 or not data.endswith(b"\n"):
        raise ValueError("Incomplete page projection")
    tokens = data.decode("ascii").split()
    if not tokens or any(not re.fullmatch(r"[0-9]{9}", x) for x in tokens):
        raise ValueError("Unexpected column value")
    return tokens


def _summary(tokens: list[str], wanted: set[str], leads: list[Row]) -> Row:
    candidates = wanted.intersection(tokens)
    return dict(
        column_tokens=len(tokens),
        distinct_tokens=len(set(tokens)),
        matching_tokens=len(candidates),
        matching_motion_tokens=len(candidates.intersection(r["token"] for r in leads)),
        motion_brackets_with_token=sum(r["token"] in candidates for r in leads),
    )


def screen(root: Path = ROOT) -> Row:
    """Count leads for manual investigation only. A reissued number can change hands."""
    from agents.phase8gf_ais import _targets

    material = {}
    for key in PAGES:
        _source(root, key)
        material[key] = _tokens(read_metadata(root / (key + ".txt")), key)
    wanted, leads = _targets()
    return dict(
        identities_checked=len(wanted),
        motion_brackets=len(leads),
        content_pages=sum(count - 2 for count in PAGES.values()),
        by_compilation={
            key: _summary(values, wanted, leads) for key, values in material.items()
        },
        combined=_summary(
            [v for values in material.values() for v in values], wanted, leads
        ),
        verified_assignments=0,
        independently_measured_lengths=0,
        labels_admitted=0,
    )
