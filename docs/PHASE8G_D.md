# Phase 8G-D · Radar coverage on fixed evaluation areas

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026 · [Backlog](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[Preparation](PHASE8G_C.md) · [Frozen reads](evidence/phase8gd_read_plan.json) ·
[Coverage evidence](evidence/phase8gd_coverage.json)

**The extra radar context restored processing support across all eight
HH/HV validation windows.** It added 36.2228 km² of supported mapped water
without changing the evaluation areas. All eight original centres matched
byte for byte. Every represented stratum cleared the 90% processing target.

**Independent measurement remains at 0 km².** Human review remains pending.
No detector ran. Detection precision, recall and false alarms per km² remain
unmeasured. Both test reservations stayed closed. No split, label, model,
threshold or reader file changed.

## Results

Each row counts mapped water per visit. Repeated visits to a location can
cover the same geography. The four new winter passes remain unassigned and
are reported separately from the existing validation areas.

| Areas | Windows | Acquisitions | Support with 512 × 512 input | Support with 572 × 572 input |
| --- | ---: | ---: | ---: | ---: |
| Existing transfer windows | 8 | 4 | 121.4238 km² (77.02%) | 157.6466 km² (100%) |
| Additional Labrador winter windows | 4 | 4 | 82.5127 km² (78.21%) | 105.5070 km² (100%) |

For the second row the smaller input is a calculation on the newly
acquired centres. The [8G-C plan](PHASE8G_C.md#four-labrador-passes)
had only a map estimate. The coastal and offshore pairs contribute
52.4840 and 53.0230 km² respectively. The four passes are descending.
Proximity to mapped ice supplies sampling context only. No individual
ice object or vessel was identified.

### Existing validation strata

| Region | Season | Zone | Mapped water (km²) | Original support | Expanded support |
| --- | --- | --- | ---: | ---: | ---: |
| Labrador | Winter | Coastal | 9.4082 | 72.82% | 100% |
| Labrador | Winter | Offshore | 26.6306 | 77.94% | 100% |
| Labrador | Summer | Coastal | 9.3756 | 72.76% | 100% |
| Labrador | Summer | Offshore | 26.6293 | 77.94% | 100% |
| Newfoundland | Winter | Coastal | 16.2054 | 76.54% | 100% |
| Newfoundland | Winter | Offshore | 26.6022 | 77.94% | 100% |
| Newfoundland | Summer | Coastal | 16.1417 | 76.41% | 100% |
| Newfoundland | Summer | Offshore | 26.6535 | 77.94% | 100% |

The [measurement code](../agents/phase8gd_coverage.py) checks the same
512 × 512 evaluation grid in both cases. It uses the 8G-B native
geolocation, shoreline mask and WGS84 area calculation. Unsupported
locations stay in the denominator. Each stratum uses the ratio of summed
areas before rounding. All 15 existing totals, including region, season
and coastal or offshore subtotals, reproduce the
[8G-B denominators and original support](evidence/phase8gb_screen.json).

The 30-pixel margin supplies the outer background samples. A supported
location needs a valid centre and every sample of the 61 × 61 ring outside
the 11 × 11 guard in both bands. Valid calibrated samples are finite and
above −60 dB. All 2,617,472 dual-band context locations in the eight
windows passed. Supported evaluation locations increased from 1,634,432 to
2,097,152. All 1,308,736 dual-band context locations in the four additional
windows passed, supporting 1,048,576 evaluation locations. Support measures
available inputs to that rule. It says nothing about classification accuracy
or the coverage of other detectors.

## What was read

The [planner](../agents/phase8gd_plan.py) froze the permitted spans before
pixel acquisition. Its canonical SHA-256 is
`35b4702558b11cc96c8f8b92fa54e7b8229af957dfc7603b1dfd0d19e251d3f4`.
The 8G-C preparation record remains unchanged. This follow-up limits the
reads to development coverage.

- For the [eight centres](../agents/phase8gd_transfer.py), tiled copies of
  the original four products matched the catalogue identities, acquisition
  groups and footprints. All 16 annotation and calibration digests matched.
  The reader requested 42 tiles totalling 41,786,625 compressed bytes.
  The earlier full-row plan would have needed an estimated 372,556,004 bytes.
  The maximum storage radius was 17,838 m. The smallest clearance to
  protected geography was at least 13,669 m.
- Both native unsigned 16-bit samples and calibrated 32-bit sigma-zero
  arrays matched the original SHA-256 commitments at all eight centres.
  The [runner](../agents/phase8gd.py) checked the baseline before reading
  the [four Labrador windows](../agents/phase8gd_labrador.py). Those
  required the 12 planned tiles totalling 11,356,428 compressed bytes.
  The maximum storage radius was 14,441 m with at least 29,962 m clearance.
- Each conditional range binds the object, size, ETag, offset and length.
  The private manifest binds all 54 compressed tiles, decoded samples,
  calibration outputs and validity masks. Total planned tile payload was
  53,143,053 bytes, excluding metadata and transport overhead. The public
  record contains aggregates and digests. The measurement cache, exact
  locations and product details stay outside Git.

## Prior use and reference data

The [exposure audit](../agents/phase8gd_exposure.py) checked four orbits
and eight catalogue UUIDs against visible names in the local data and
workspace trees. It found no match outside the verified 8G-C metadata.
**Contents of 82 directories remained inaccessible.** Sixteen names
identified 12 other registered acquisition groups. Of the remaining 66,
two paths have separately documented roles and 64 have only descriptive
names. Directory dates cannot establish their contents. Prior local use
and third-party pretraining overlap remain uncertain. The new acquisitions
are restricted to development and cannot support an unseen-test claim.

The [previous size search](PHASE8G_C.md#vessel-size-at-observation-time)
found no verified observation-time lengths. The Canadian
[National Maritime Information Database](https://ised-isde.canada.ca/site/spectrum-management-system/en/maritime-information)
offers an MMSI search and identifies a secure Coast Guard download.
[Transport Canada](https://tc.canada.ca/en/marine-transportation/vessel-licensing-registration/request-transcript-historical-research-vessel/how-apply)
describes historical vessel records available by request. Neither source
provided a licensed, dated link between a tracked identity, a hull and
its length for these observations. No private identifiers were submitted
and no historical records were ordered. No vessel lead was reinstated.

## Review and next work

The original anonymous archive still matches the 8G-C handoff. The
[reader protocol](PHASE8G_C.md#independent-readings) remains pending
with zero of two readings, zero adjudications and zero admitted labels.
Keep the packet unsent. It still describes the original 30-pixel border.
Do not reinterpret those support flags as independent review of the newly
supported area.

Before regional scoring, define how the expanded support and border
annotations will be adjudicated, obtain dated reference evidence and meet
the [regional requirements](PHASE8G_A.md) for independently measured
water, vessels and acquisition or location blocks. The four additional
windows carry no reference labels and contribute no independent blocks.

## Reproduction

```sh
python -m agents.phase8gd --verify
python -m agents.phase8gd_plan
python -m agents.phase8gd --local --verify
python -m pytest -q tests/unit/test_phase8gd.py tests/unit/test_phase8gd_coverage.py tests/unit/test_phase8gd_exposure.py tests/unit/test_phase8gd_labrador.py
```

The first command runs offline on public records. It checks prior
commitments, the frozen read plan, the original denominator and the
published result digest. The next two commands require the original
Windows host inventory, [8G-C private inputs](PHASE8G_C.md#reproduction),
the pinned shoreline data and the ignored `data/research/phase8gd/`
cache. The planner repeats selection and geographic checks. Local
verification also reads, decodes and remeasures the frozen data offline.

The explicit `phase8gd_plan --online --freeze` options can stage missing
transfer metadata and reproduce the private plan. Only
`python -m agents.phase8gd --acquire --verify` enables retrieval of missing
planned pixel ranges. Reproduction requires the original object identities
and digests. Conflicting cache entries stop the run.

## Attribution

Contains modified Copernicus Sentinel data 2025 and 2026.
[Sentinel-1 archive](https://registry.opendata.aws/sentinel-1/) ·
[Copernicus Sentinel data licence](https://cds.climate.copernicus.eu/licences/ec-sentinel).
Land polygons © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
ODbL. Retain the [8G-B sampling data attribution](PHASE8G_B.md#sources-and-use).
