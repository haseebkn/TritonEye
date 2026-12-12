# Phase 3 – One-second navigation and a bounded radar review

12 December 2026, St. John's · [Phase 2](PHASE2.md) ·
[Navigation](evidence/navigation_refinement_20261212.json) ·
[Preflight](evidence/navigation_preflight_20261212.json) ·
[Radar result](evidence/navigation_review_20261212.json)

**One candidate warrants further review.** One compact return appeared in
both native radar bands about 330 m from the MSM123 navigation estimate.
All 65,536 pixels passed the two-band amplitude validity check. The ship's
identity remains unresolved. The pipeline admitted zero labels and did
not run a trained detector, assign splits or change any benchmark.

The [subsequent motion and data study](NAVIGATION_MOTION.md) reuses this
frozen result and adds four voyages. The measurements below describe the
original review before compensation.

## What the higher-frequency tracks changed

The three open PANGAEA archives contain 8,466,366 one-second records.
All 246 observations bracketing the nine Phase 2 acquisitions had source
flag 1. No required sample was missing or marked as interpolated. The
reader rejects unknown releases, malformed records and duplicate times.
It interpolates sub-second positions only between direct readings.

| Voyage | Archive records | Acquisitions | Bracketing samples | Median shift from Phase 2 |
| --- | ---: | ---: | ---: | ---: |
| MSM123 | 2,845,771 | 6 | 165 | 78.5 m |
| M212 | 2,937,596 | 2 | 54 | 7.8 m |
| M213 | 2,682,999 | 1 | 27 | 217.1 m |
| All | 8,466,366 | 9 | 246 | 66.5 m |

The maximum midpoint shift was 259.1 m. For the sole VV/VH acquisition,
the midpoint moved 256.9 m and the vessel travelled an estimated 146.5 m
between the slice endpoints. Solving for the nominal line time from the
geolocation grid and moving navigation position gave a time 2.224 seconds
after the midpoint, another 11.6 m of movement. These are changes to the
estimate. They do not measure absolute position error.

## What was reviewed

- The public Sentinel-1 swath intersects a held-out swath. The product and
  datatake are distinct. In the project's regional projection, the 5 km
  review area lies at least 214 km from that held-out footprint and at least
  197 km from any existing study or reserved area. The checks retain the
  original Phase 2 centre for the area guard. See the
  [development rules](HH_HV_DEVELOPMENT.md).
- The metadata preflight used a provisional 512-pixel block. Both actual
  TIFFs have 1,024 × 1,024 blocks. The reader rechecked the complete
  storage footprint inside a 15 km envelope before decoding. This left
  at least 187 km of separation against a 10 km minimum. Only one block
  per band was decoded. The screen received a 256 × 256 native crop at
  nominal 10 m spacing. Whole files were downloaded and hashed.
- The larger envelope cleared all 871,125 mapped land polygon bounds by
  at least 203.7 km and both provisional fixed-installation exclusions.
  There were no local shoreline controls. The fixed list is incomplete
  and the map does not establish ice conditions at acquisition time.
- The [frozen screen](../configs/navigation_review_v1.json) treats zero
  and saturated values as invalid. It requires at least 99% joint coverage
  and full coverage within the 750 m search disk. All 17,663 disk pixels
  passed. The disk is a search heuristic, with no calibrated confidence level.
- Each band uses its median valid raw amplitude across the crop. Pixels
  must reach 2.5 times the median in **both** bands, with a co-located
  peak of at least four times the median. Eight-connected groups need
  3–500 pixels. Oversized or clipped strong groups flag a confounded crop.
  Peaks closer than 10 pixels are suppressed in descending strength order.
  The screen measures raw amplitude ratios without backscatter calibration.
- A single group passed in the entire crop. A separate blind visual
  software check of the two unmarked panels also found one dominant
  bright spot. Speckle and streaks may hide weaker returns. At the selected
  peak, the grid timestamp was 49.44 ms earlier than the navigation-based
  estimate. It agreed with the first-line clock to 0.174 ms. Both clocks
  derive from the same source. No moving-target Doppler correction was
  applied. The nominal 330 m offset is the distance to the brightest
  joint pixel, with no claim that it is a ship centre.

An independent human assessment of possible alternate reflectors and
motion remains outstanding. The software cannot approve a label. There
is no complete inventory of other vessels, no independent AIS match,
and no evidence here of AIS silence, vessel identity, recall or precision.

## Eight HH/HV acquisitions stay separate

All eight have direct navigation. Seven are from Sentinel-1A and one
from Sentinel-1C. None is eligible for the active VV/VH detector.
One M212 proposal is within the prior quarantine buffer and a pair of
MSM123 proposals falls within the separation guard. Keep M212 and M213
together in any ship-level split because they share the same vessel.
HH/HV compatibility is limited to catalogue fields. No HH/HV measurement
was decoded, scored or placed in a split.

## Reproduce the evidence

Use the repository environment with Python 3.12 or newer and NumPy.
The snapshot binds to the exact [Phase 2 inputs](PHASE2.md#reproduce-the-saved-result-in-this-checkout),
existing exposure records and the 24 August 2026 OSM land snapshot
under `data/reference/land-polygons-split-4326/`. These large and
location-bearing inputs stay local. A fresh online Phase 2 run can have
different catalogue provenance. It must be reviewed as a separate release
if its digest differs. The code stops on drift.

Run from the repository root. The two commands below opt into separate
public downloads when their inputs are missing. Navigation uses about
381 MB of ZIPs plus two XML annotations. Radar uses 1,116,199,613 bytes.
Omit `--download` for offline processing. The preflight never reads pixels.

```sh
python -m agents.navigation_refinement --download
python -m agents.navigation_review --preflight
python -m agents.navigation_review --download
```

For the verified snapshot, a browser retrieved the public archives and
TIFFs. Both TIFF byte counts and MD5s matched the object listings, and
the [measurement reader](../agents/navigation_measurements.py) also
pins the local SHA-256 values. The annotation receipt covers the selected
header, timing and grid fields transcribed from the public XML. It cannot
attest to the full XML bytes. The Python network clients were tested with
fixtures. Direct Python DNS resolution was unavailable during this run.

Replay all three receipts offline with the original local data and outputs.

```sh
python -m agents.navigation_refinement --verify docs/evidence/navigation_refinement_20261212.json
python -m agents.navigation_review --preflight --verify docs/evidence/navigation_preflight_20261212.json
python -m agents.navigation_review --verify docs/evidence/navigation_review_20261212.json
```

Each run prints its content hash. Under `data/public_navigation/`, the
`refinement/<hash>/` and `review/<hash>/` folders contain an aggregate
and a private record. Share only `public_summary.json`. The review also
writes a private `review.png` when valid support exists, with VV on the
left and VH on the right. Missing inputs, altered evidence or a failed
area check stop the command. A completed screen can legitimately return
no peak, multiple competing returns, insufficient support or a confounded
window. None establishes absence.

## Verification on 12 December 2026

On Windows with Python 3.14, all 205 Phase 3 tests passed. The combined
Phase 1–3 regression selection passed 416 tests, including the 205. One
Windows symlink test was skipped and four MLflow tests were deselected.
The full GIS and MLflow suite was outside this run. Ruff passed for the
26 Phase 3 Python files. The Phase 1 collection receipt, Phase 2 screen
and all three receipts above replayed offline.

Run the Phase 3 tests from PowerShell without downloading the private inputs.

```powershell
$tests = (Get-ChildItem tests/unit/test_navigation*.py, tests/unit/test_mastertrack*.py).FullName
python -m pytest -q $tests
```

## Public sources and attribution

Navigation data are from PANGAEA under CC BY 4.0. The pipeline extracts
time windows, interpolates positions and computes aggregate distances.

- Marandino, Christa A (2024). [Master track of MARIA S. MERIAN cruise MSM123 in 1 sec resolution](https://doi.org/10.1594/PANGAEA.967498). GEOMAR – Helmholtz Centre for Ocean Research Kiel, PANGAEA.
- Mertens, Christian (2025). [Master track of METEOR cruise M212 in 1 sec resolution](https://doi.org/10.1594/PANGAEA.987139). Institute of Environmental Physics, University of Bremen, PANGAEA.
- Zabel, Matthias (2026). [Master track of METEOR cruise M213 in 1 sec resolution](https://doi.org/10.1594/PANGAEA.993377). MARUM – Center for Marine Environmental Sciences, University Bremen, PANGAEA.
- Contains modified Copernicus Sentinel data 2023, accessed through the
  [Sentinel-1 open archive](https://registry.opendata.aws/sentinel-1/).
- [Land polygons](https://osmdata.openstreetmap.de/data/land-polygons.html)
  © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright).
