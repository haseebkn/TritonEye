# Phase 8G-E · Border adjudication and independent references

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026 · [Backlog](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[Processing coverage](PHASE8G_D.md) · [Frozen aggregate](evidence/phase8ge_references.json)

**The coordinator protocol is frozen. Human review remains pending at the
owner's request.** Neither reader has submitted a return. The original
archive and handoff still match their commitments. No worklist was created
from real data. The search found no independent area reference or verified
vessel length at radar line time. Independently measured water remains
**0 km²**. No reference labels, new split assignments, model runs, threshold
changes or test access resulted.

## Border protocol v1

The [coordinator rules](../agents/phase8ge_border.py) cover the original
eight anonymous evaluation windows. The 30-pixel margin acquired in
8G-D supplies background samples only. It does not change a reader's
coordinates, object classification, original support flag or absence
declaration. The four new Labrador passes remain outside the reader packet.

All coordinates below are zero-based native pixel indices. The grid covers
each 512 × 512 evaluation window once, including its four corners.

| Rows / columns | 0–29 | 30–481 | 482–511 |
| --- | --- | --- | --- |
| 0–29 | Top left | Top | Top right |
| 30–481 | Left | Original core | Right |
| 482–511 | Bottom left | Bottom | Bottom right |

Across the eight windows the original cores contain 1,634,432 pixels.
The four edge strips and four corners per window account for the other
462,720. That gives **72 separate area checks**, including 64 border checks.

1. Keep the [8G-C instructions and blind packet](PHASE8G_C.md#independent-readings)
   unchanged and unsent until review resumes. Separately verify both
   readers, their independence, permissions and return digests. Readers do
   not receive this document, the source searches, keys or predictions.
2. After both commitments, verify the 8G-C queue. Match observations over
   the entire window before assigning zones. Preserve its one-to-one
   ten-pixel pairing rule. A pair spanning two zones stays one pair. Flag
   both zones and any disagreement about original support. Review all
   unmatched objects, competing matches, uncertain classifications and
   incomplete inspections.
3. A separate adjudicator must check every zone, including those with
   exact agreement or no reported objects. Record the independent source,
   licence and permitted uses, digest, observation time and uncertainty,
   footprint, visibility limits, competing interpretations and decision.
   Resolve a boundary object once at its adjudicated centre. If the centre
   or identity remains uncertain, withhold the affected zones. Preserve
   conflicting observations and record the reason for withholding.
4. A core absence declaration covers only the original support. A claim
   of vessel-free water requires complete independent coverage of the
   claimed area at the observation time, including checks for obscuration
   and unresolved returns. Missing transmissions, missing sightings and
   agreement on an empty form cannot establish absence.
5. Each area starts withheld. An incomplete or unresolved area earns
   zero independent coverage and stays in the mapped-water denominator.
   Any later admission requires a separate versioned decision and a
   checked geographic intersection with valid water. Count area once per
   visit. The worklist alone cannot authorize scoring.

Only after the 8G-C queue exists, the coordinator can run
`python -m agents.phase8ge --worklist`. It checks the original manifest,
blank form, both readings and exact comparison queue before creating
`data/research/phase8ge/border_worklist.json`. It refuses conflicting
output. Keep the blank worklist immutable and store eventual decisions
separately. This phase tested that command's logic on synthetic returns
only.

## Radar time and search scope

The [timing extractor](../agents/phase8ge_timing.py) checks the frozen
plans, all 16 HH/HV annotation files, line clocks, original centres,
geolocation grids and context bounds. For an object at row *y*, use the
product's first line time plus the native line interval multiplied by
the crop's vertical offset plus *y*. Round once to the nearest microsecond.
Line 256 supplies the representative time. The full interval extends from
line 0 to line 511 and spans 0.766–0.767 seconds in these windows.
These are nominal sampling times. Motion, radar displacement, clock error
and geolocation uncertainty still need review.

### Independent optical coverage

The [metadata screen](../agents/phase8ge_optical.py) searched the
[Sentinel-2 L2A](https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a)
and [Landsat Collection 2 Level-2](https://earth-search.aws.element84.com/v1/collections/landsat-c2-l2)
collections through Element 84 Earth Search. Eight broad requests covered
62°W–50°W and 51°N–60°N on 5, 6, 7 and 22 February 2026 UTC. Each response
contained all matches reported by the catalogue. Intersections with the
four private Labrador footprints were calculated locally.

| Collection | Catalogue items | Windows intersected | Windows fully covered |
| --- | ---: | ---: | ---: |
| Sentinel-2 | 132 | 1 | 0 |
| Landsat 8 and 9 | 13 | 0 | 0 |

The single intersection covered **1.79% of one window's geographic
footprint**. Its nominal time was about 5 h 13 min from the radar interval.
No optical image was opened. Neither local cloud visibility nor object
correspondence was established. Other sensors and dates remain unsearched.

### Iceberg sightings

The [18 December archive update](https://nsidc.org/data/user-resources/data-announcements/data-set-update-noaansidc-international-ice-patrol-iceberg-sightings-database)
extends the archive beyond the [October inventory](NL_RECEPTION_AND_ICEBERG_SEARCH.md).
The [point search](../agents/phase8ge_ice.py) used the
[2025](https://noaadata.apps.nsidc.org/NOAA/G00807/IIP_2025IcebergSeason.csv)
and [2026](https://noaadata.apps.nsidc.org/NOAA/G00807/IIP_2026IcebergSeason.csv)
files. It parsed their two different year formats using the observation
date and UTC minute. Of 16,776 rows, 63 exact duplicates were excluded.
The remaining 16,713 records can include repeated observations of a single
iceberg or reports derived from the same satellite.

| Evaluation areas | Same-day sighting–window pairs | Inside footprint | Nearest same-day report, approximately |
| --- | ---: | ---: | ---: |
| Eight transfer windows | 20 | 0 | 34.8 km |
| Four Labrador windows | 8 | 0 | 118.3 km |

The extra discovery screen used the prior one-hour and 3,900 m allowances
around each radar interval and footprint. It considered each full sighting
minute and found zero pairs. Approximate distances use the closest point
on the longitude/latitude polygon and WGS84 geodesic distance to that
point. Point reports provide no survey completeness guarantee.

Source credit goes to International Ice Patrol (1995), *International Ice
Patrol (IIP) Iceberg Sightings Database*, G00807, Version 1, NSIDC,
[DOI 10.7265/N56Q1V5R](https://doi.org/10.7265/N56Q1V5R), accessed
28 December 2026. The [dataset description](https://nsidc.org/data/g00807/versions/1)
and published hashes identify the two seasons used here.

### Vessel identity and length

The [vessel evidence check](../agents/phase8ge_hulls.py) reconfirmed
85 timing brackets for 55 identities with four older length matches.
Those 2026 AIS recordings start after all twelve radar windows. The
separate [historical AIS coverage archive](HH_HV_OFFSHORE.md) has one
coincident day, 6 January 2025, for two transfer windows. The combined
row intervals with five minutes on either side yielded 48,643 valid fixes
from 6,453,187 records. The existing centre-based search allows 6 km plus
30 m per second of time difference. It found zero nearby reports and
zero bracketing tracks. The archive lacks original publisher receipts.

A separate manual source check found a copy of the
[Small Commercial Vessel Registry](https://open.canada.ca/data/en/dataset/5cb32773-e7b1-4681-b82a-43cc39778c1a).
Its fields include official number, first registration date, hull number
and vessel length. They lack MMSI and an effective assignment interval.
[Global Fishing Watch](https://globalfishingwatch.org/datasets-and-code-vessel-identity/)
also describes registry matching and estimated dimensions. No modelled
length was used. Neither source supplied a verified identity history for
these observations. The manual source check is separate from the
reproducible archive counts. No tracked identifier was submitted to an
external lookup.

Before using any length, require licensed observation-time records for
both the MMSI-to-hull assignment and measured length with units and
definition. Both effective intervals must contain the relevant radar
line time. Withhold conflicting assignments, reassigned identifiers or
ambiguous tracks. Preserve all prior timing and exposure exclusions.

## Verification and next work

```sh
python -m agents.phase8ge --verify
python -m agents.phase8ge --local --verify
python -m pytest -q tests/unit/test_phase8ge.py tests/unit/test_phase8ge_border.py tests/unit/test_phase8ge_timing.py
```

The [public verifier](../agents/phase8ge.py) checks the previous phase,
geometry, rules and aggregate receipt digest. Offline local replay also
requires the [8G-C inputs](PHASE8G_C.md#reproduction), the two frozen
acquisition plans and their annotations, and the original eight catalogue
pages and two Ice Patrol files under `data/research/phase8ge/`. The
`queries()` function lists the public requests. Later catalogue responses
may differ. Reader status is checked separately from the frozen results.
Raw records, locations and identifiers stay outside Git.

The next collection priority is time-matched independent survey coverage
and a licensed history linking identities to hulls. Keep the four Labrador
passes development-only and both test reservations closed. The original
[regional targets](PHASE8G_A.md) still apply. Human review remains pending.

Contains modified Copernicus Sentinel data 2025 and 2026. Retain the
[8G-D source credits](PHASE8G_D.md#attribution).
