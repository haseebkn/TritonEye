# Phase 8G-B · Regional collection and review screen

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026 · [Readiness audit](PHASE8G_A.md) ·
[Aggregate evidence](evidence/phase8gb_screen.json) ·
[Replay code](../agents/phase8gb.py) · [Backlog](IMPLEMENTATION_PLAN_land_mask_and_heads.md)

**Screen complete. Regional scoring remains on hold.** Southwest
Newfoundland and St Lewis shelf can supply two separate development groups
for independent review. All eight windows have previous development
exposure. Their processing footprint covers about 77% of mapped water.
Four new Labrador passes have been shortlisted using sea-ice maps.
No new vessel lead passed the screen.

The [Phase 8G-C follow-up](PHASE8G_C.md) checked native context and
storage, searched historical size records and prepared the two-reader
workflow. Both independent readings remain pending.

The benchmark, original labels, candidate settings, Phase 7.5 ranking and
both test reservations are unchanged. No new Sentinel measurements were
downloaded, no detector ran, and no reviewer was contacted.

## Can the two groups close the gap?

The [reservation](../reservations/hh_hv/v0.1.0/manifest.json) pairs coastal
and offshore windows in each of four acquisitions. All passes descend.
Relative orbit 25 covers southwest Newfoundland and 127 covers St Lewis.
Both winter passes are S1A in January 2025. Both summer passes are S1C
in July 2026. Platform, season and year vary together.

The eight validation footprints clear the 10 km separation rule. The
closest distances in EPSG:3347 are 105.9 km to benchmark validation,
446.8 km to benchmark training, 372.2 km to benchmark test, 130.3 km to
transfer training and 579.7 km between the two transfer sites. No native
acquisition is shared with those other splits or the benchmark.

| Hypothetical review pool | Areas | Sizes of connected blocks | Short of five |
| --- | ---: | --- | ---: |
| Benchmark validation | 10 | 2, 2, 6 | 2 |
| Transfer validation | 8 | 4, 4 | 3 |
| Combined | 18 | 2, 2, 4, 4, 6 | 0 |
| Combined, HH/HV only | 12 | 2, 2, 4, 4 | 1 |
| Combined, VV/VH only | 6 | 2, 4 | 3 |

Each row recomputes [connected groups](../agents/baseline_statistics.py)
from shared native acquisitions or geography. Repeated seasons stay
together. **Zero blocks qualify for scoring.** The existing
[HH/HV study](HH_HV_METRICS.md) uses a ten-pixel matching radius.
The [regional baseline](NL_BASELINE_V020.md) uses a 100 m gate and its
VV/VH model cannot consume HH/HV. Freeze a common spatial matching rule,
detector eligibility by band pair, and water denominator before a combined
study. Do not pool the two historical performance reports.

## How much water can be evaluated?

The local replay rebuilt the eight authorized validation grids from the
original calibrated inputs and matched all calibrated array hashes.
Both bands were valid at 2,097,152 pixel locations. A complete 61 × 61
background window leaves the central 452 × 452 region, or 1,634,432
locations. The full 512 × 512 crop remains the coverage denominator.

| Stratum | Mapped water, km² | Inside processing support, km² | Fraction |
| --- | ---: | ---: | ---: |
| All eight | 157.65 | 121.42 | 77.02% |
| Newfoundland | 85.60 | 66.24 | 77.38% |
| Labrador | 72.04 | 55.18 | 76.60% |
| Coastal | 51.13 | 38.41 | 75.12% |
| Offshore | 106.52 | 83.01 | 77.94% |
| Winter | 78.85 | 60.74 | 77.04% |
| Summer | 78.80 | 60.68 | 77.01% |

Rows overlap. Each visit contributes its own area. The estimate maps the
outer and inset pixel edges through the native HH geolocation grid at
intervals of at most 32 pixels, interpolates half-pixel corners, subtracts
the pinned OpenStreetMap land polygons and sums ellipsoidal WGS84 areas.
Shoreline age, tides, radar displacement and interpolation limit accuracy.
The finer eight strata are in the receipt. **Every stratum falls below
90%. Independently measured water remains 0 km².**

For future acquisitions, plan at least 30 additional valid samples around
each side of the intended evaluation area for this background rule. Check
the resulting 572 × 572 or larger read and its storage bounds before use.
Keep the original evaluation area fixed. A larger read alone cannot
supply independent labels.

## Search for additional observations

The [screen](../agents/phase8gb_screen.py) used five cached
[Copernicus Data Space catalogue](https://documentation.dataspace.copernicus.eu/APIs/OData.html)
pages for 1–28 February and 18 August–4 November 2026. The 3,496 IW GRDH
records yielded 1,756 online physical slices across 206 native acquisition
groups after [variant handling](../agents/acquisition.py). Catalogue
availability describes the retrieval date only.

Screening excluded 169 previously used, staged or reserved platform/orbit
pairs, prior metadata UUIDs including catalogue aliases, and swaths touching
either held benchmark scene. The spatial checks cover 104 registered or
planned areas including quarantine, the held polygons, installation
references and 212 earlier window or site anchors including the Phase 5
east holdout. The projected centre must clear the study and swath edges
by over 20 km, protected areas by over 30 km and prior anchors by over
50 km. These allowances include a 20 km read radius and a 10 km gap.
Check the actual storage footprint and fresh exposure history again
before any acquisition. Third-party pretraining overlap remains unknown.

### Vessel size and traffic

The [AIS screen](../agents/phase8gb_ais.py) compared 1,333 slices with
321,714 reports from 417 identities on 61 recorded days. It treats 19,621
legacy timestamps without a zone as UTC. At each slice midpoint it needs
distinct earlier and later fixes within 200 seconds, at most 240 seconds
apart. It rejects conflicting simultaneous fixes and displacement over
60 knots. WGS84 geodesic interpolation precedes clipping to the study
polygon and swath. The midpoint is a screening approximation. Native
line time, clock quality, motion and radar displacement remain unchecked.

- 85 brackets across 22 slices and 20 acquisition groups cover 55 identities.
  Fourteen identities recur across groups. A repeated identity may link
  different passes and must be reconciled before splitting by hull.
- 60 have another bracket within 1 km on the same slice before motion
  filtering. Sparse reception can hide other competitors.
- 62 fall on mapped water within 500 m of land, five between 500 m and
  4 km, six farther offshore and 12 on mapped land. Across these bins,
  49 fall within 2 km of a registered harbour control. This is a proximity
  check only.
- 79 fail the full-slice bracket or one-knot minimum at both endpoints
  and in displacement. Of the remaining six, five share a prior pass and
  one has a prior metadata match. A metadata hit alone does not establish
  previous image use.
- Eight brackets include Class B messages. No archived report supplies a
  positive vessel length. **Zero small vessels are confirmed.** Obtain
  authorized length records, competing tracks and time-specific reception
  coverage before treating any contact as a size reference.

Keep raw AIS, identities and coordinates private under the
[recording terms](PHASE1.md). Missing reports cannot establish empty water,
a non-broadcasting ship or an area-wide inventory.

### Labrador sea ice

Daily MASIE maps had zero positive cells among 130 cells counted
across the original eight window neighbourhoods. Even the winter St Lewis pass
lacks mapped ice support. This result cannot exclude small ice features.

For February, 126 of 423 slices were HH/HV and intersected the search box
from 60°W to 53°W and 52°N to 59°N. Sixteen touched a held swath.
For the other 110 slices we used a fixed quarter-degree grid of 841
points. The following counts are first outcomes for point–slice pairs
inside the footprint.

| Outcome | Pairs |
| --- | ---: |
| Too close to swath edge | 1,759 |
| Protected area or installation | 184 |
| Prior window or anchor | 518 |
| Mapped land | 530 |
| No nearby mapped ice | 1,626 |
| Nearby mapped ice | 120 |

The 120 leads span 28 slices on 16 platform/orbit pairs. The
[context reader](../agents/phase8a_context.py) counts ice cells within
3.7 km plus one grid-cell diagonal on the UTC acquisition date. The screen
used maps from 26 days in February. These daily observations support sampling only.
They cannot identify an individual reflector or confirm an iceberg.

**Four private collection leads are frozen.** The selection rule takes up
to two coastal centres (over 500 m through 4 km from mapped land), then
up to two offshore centres (over 4 km). Within each stratum the highest fraction
of mapped ice cells comes first, with canonical record digest breaking
ties. Centres must be over 50 km apart and share no platform/orbit pair.
The closest selected pair is 56.2 km apart. The mapped non-land fraction
of the four projected 3.7 km discs ranges
from 97.76% to 100%. Radar validity, area-wide references, exact read
geometry, individual objects and final split eligibility are unknown.
The receipt binds the full candidate list and the private shortlist by
digest. The four entries have no assigned split or imagery authorization.

## Independent review

**Coordinator only.** The old working directory contains a prior AI review.
The eight original chips, template and manifest matched the expected bytes.
That folder was left intact. The new [packet builder](../agents/phase8gb_pack.py)
uses verified arrays with random identifiers, stripped of location, time,
product names, previous interpretations and overlays.

1. Verify the packet locally. Confirm rights to share the derived chips
   with the intended qualified annotator and a distinct qualified reviewer.
   Supply each with a clean copy of only the `review` subfolder and the
   manifest checksum separately. Keep the private key and this report
   with the coordinator. Nothing has been sent.
2. Obtain two separate readings before revealing either one. Each reader
   checks both complete bands twice, including possible misses, records
   coverage, uncertainty and alternative interpretations, and gives
   affirmative evidence for any empty support. Store answers outside the
   packet and bind both by checksum before adjudication.
3. Reconcile disagreements against licensed independent references,
   including dated structure and ice evidence. Keep incomplete or
   unresolved support withheld. The blank template is a reading form.
   Admission requires a separate adjudicated, versioned release.

## Reproduction

Run from the repository root with the project dependencies.

```sh
python -m agents.phase8gb --verify
python -m agents.phase8gb --local --verify
python -m pytest -q tests/unit/test_phase8gb.py tests/unit/test_phase8gb_ais.py tests/unit/test_phase8gb_pack.py
```

Public replay verifies the 8G-A inventory, registered splits, geographic
checks, band-specific grouping, prior review status and expected original
manifest digest. The tests also pin the local aggregate. Only local replay
can check the source bytes, search, selected entries and anonymous packet.

Local replay needs the original validation inputs, land polygons, AIS
archive, prior metadata and Phase 8A and 8F rosters, plus the five catalogue
pages and 30 daily ice grids cached under `data/research/phase8gb`.
It verifies `shortlist.json`, `key.json` and all 19 files in `review` there.
Both verification modes run offline. `--prepare` can initialize missing
local outputs once from the same verified sources. Existing or inconsistent
packets cannot be overwritten. A new random assignment produces a new
private manifest checksum. Do not mix readings across assignments.

## Sources and use

- Contains modified Copernicus Sentinel data (2025 and 2026) and 2026
  catalogue metadata. Preserve source attribution and check
  [project data terms](OPEN_DATA.md) before sharing derived work.
- © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
  ODbL, pinned land polygons. Harbour controls are sparse development
  references.
- U.S. National Ice Center, F. Fetterer, M. Savoie, S. Helfrich and
  P. Clemente-Colón (2010), [MASIE-NH, G02186 version 1](https://doi.org/10.7265/N5GT5K3K),
  NSIDC. Daily 4 km ice-only subset for the acquisition dates recorded
  in the receipt, accessed 28 December 2026. Retain dataset credit,
  subset and access date with any reuse.
