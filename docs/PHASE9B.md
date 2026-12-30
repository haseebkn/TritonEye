# Phase 9B · Bounding false alarms on unseen NL radar windows

**Test plan v1 · 30 December 2026 · Awaiting a frozen sample and separate
imagery approval.** No Phase 9B radar pixels have been requested, opened
or scored. No sample has been assigned. [Phase 8G remains closed](PHASE8G_CLOSURE.md)
and both existing test sets stay sealed.

## Question and scope

Can we rule out more than **0.1 false alarms per evaluated water km²**
on the [Phase 9A strict list](PHASE9A.md) by counting *every* listed peak
on mapped water, including possible vessels?

For a fixed list and area, let K be the number of listed water peaks, F
the unknown number of false alarms among them, and A the evaluated
mapped-water area in km². Since `0 ≤ F ≤ K`, the observed density obeys
**F/A ≤ K/A** when A is positive. No independence assumption is needed for
this inequality. If K/A is above the target, the true false-alarm density
could still be below it. No AIS absence, missing label or model judgement
can turn a candidate into a known false alarm.

This is a workload screen on selected visits. It cannot estimate the
actual false-alarm rate, certify empty water, detect misses or satisfy the
[regional operating objective](NL_BASELINE.md#provisional-operating-objective).
That objective also needs independent labels, coverage and recall.

## 1. Choose the sample without looking at radar data

Use the [Phase 8G-B catalogue snapshot](evidence/phase8gb_screen.json)
and its study polygon, online Sentinel-1 IW GRDH HH/HV slices, alias
handling and [prior-use checks](../agents/phase8gb_screen.py). Hold one
512 × 512 input per distinct platform and absolute orbit across all three
strata. Use **up to ten** separated visits per stratum, taking the
scarcer strata first. This cap limits the proposed study to 30 windows.

| Selection order | UTC dates in 2026 | Centre eligibility | Preliminary spaced examples |
| --- | --- | --- | ---: |
| 1. Labrador ice season | 1–28 February | 60°W–53°W, 52°N–59°N, >500 m from mapped land, nearby mapped ice | 7 |
| 2. Coastal | 18 August–4 November | >500 m through 4 km from mapped land | 8 |
| 3. Offshore open-water proxy | 18 August–4 November | >4 km from mapped land | 10 |

The preliminary counts are a feasibility check using saved geography,
catalogue records and previously used winter maps. They precede full
clearance. The earlier estimate of 140 passes allowed overlapping sites
and was not a sample size. The two late-season groups use calendar and
geography as proxies. Record daily ice context where available and flag
unknowns. Neither season nor a map identifies individual icebergs or
guarantees ice-free water. Report coastal and offshore winter counts
separately as descriptive breakdowns.

### Deterministic selection

1. For winter use the inclusive quarter-degree grid in the table and
   the original [MASIE reader](../agents/phase8a_context.py). Require at
   least one ice cell on the UTC acquisition date within 3.7 km plus one
   cell diagonal. For the late season start at the polygon's west and
   south bounds, step east by 0.5° and north by 0.25°, excluding the
   east and north bounds. In both grids, enumerate west to east then
   south to north. Keep points strictly inside the study polygon and
   number them from zero before filtering by swath. Use EPSG:3347 for
   shore distances and separation.
2. Refresh the acquisition, alias, prior metadata and footprint inventory.
   Exclude all earlier development, calibration, exposed, reserved and
   quarantined passes, including the 20 Phase 8A passes, Phase 8F, the
   four Phase 8G-D Labrador passes and any later access. Reject swaths
   touching held scenes. Check every pass alias and actual storage tile,
   including context. Unresolved prior use, unreadable histories that
   could conceal overlap, or uncertain geometry disqualify the affected
   entry. Report exclusions by reason. Third-party pretraining overlap
   remains unknown.
3. Require the centre inside the swath, over 20 km from both swath and
   study edges, over 30 km from protected areas and installations, and
   over 50 km from prior anchors including the four Labrador centres.
   The actual read must fit a 20 km radius and leave a gap over 10 km
   to protected areas and other reads. Check again after snapping the
   centre to the native grid.
4. Within each stratum sort ascending by the repository's
   [canonical SHA-256 digest](../agents/artifacts.py) of
   `["phase9b.v1", stratum, product_uuid, grid_index]`, using
   `ice_context`, `coastal`, `offshore` in that order and the catalogue
   `Id` as stored. Keep the first eligible points, requiring different
   orbits and centre spacing over 50 km from every accepted point.
   Select on metadata alone. Never use counts, browse images, AIS
   traffic, or expected vessel locations to choose or replace windows.
5. Map each point to the nearest HH sample centre by geodesic distance,
   breaking ties by line then column. Put it at zero-based (256, 256).
   Check HH/HV registration, calibration, grid coverage, acquisition
   identity and exact byte ranges from metadata. Reject an invalid plan
   before selection. Continue down the fixed order only before the freeze.

## 2. Freeze before any new pixel access

Keep the private roster with UUIDs and aliases, acquisition times and
groups, locations, native extents, band order, context and tile ranges,
planned water polygons, area, exclusion log, and block assignments.
Hash the catalogue pages, geography, prior inventory, ice maps, native
metadata, private roster, this protocol, analysis code, dependency
versions and [Phase 9A receipt](evidence/phase9a_development.json).
Check that the reference, detector configuration, strict code and
threshold match that receipt. Replay the selection offline and require
the same roster digest.

Group visits transitively by shared native acquisition or geographic
site using [connected blocks](../agents/baseline_statistics.py). Treat
overlapping storage or centres within 50 km as a selection error. Include
registered site links even if they connect otherwise separate visits.
Retain the same block identities after failures.

Before freezing a stratum require at least five distinct blocks and
enough planned water to clear the conditional limit even with zero
candidates (at least `ln(60) / 0.1 ≈ 40.944 km²`). Otherwise record
insufficient supply and leave it unopened. Keep all three comparisons
in the multiplicity correction. Publish only the aggregate plan, counts,
exclusions and hashes. **Obtain owner approval for that exact digest
before any radar preview, measurement download, decode or scoring.**
Any change requires a new version and fresh clearance. No sample was
frozen by writing this plan.

## 3. Count both lists over identical water

- The predeclared evaluation footprint is the **central 452 × 452**
  supported pixels (indices 30–481 inclusive). The outer 30 pixels on
  each side supply context only. Do not score a padded image or apply
  the ranking to a 572 × 572 input. Record the full 512 × 512 water
  area and support fraction separately so the unused border is visible.
- Use the [native footprint and area functions](../agents/phase8gb.py)
  with insets 0 and 30. Map half-pixel edges with spacing at most 32
  pixels, subtract the pinned OSM land polygons and compute ellipsoidal
  WGS84 area in km². Freeze positive planned core water per visit before
  reading pixels. No nominal pixel-area approximation. Each visit counts
  once, with no overlapping windows from the same pass.
- After approval verify source integrity and calibration, then run
  [Phase 9A](../agents/phase9a.py) once per window. A bad read, invalid
  sample, incomplete support, registration error or unresolved peak
  location fails the whole window for both lists. Preserve its planned
  area in coverage, with no candidate count and no evaluated area.
  Never substitute a visit, shift the crop, shrink its denominator or
  count a failed window as an empty one. A protocol or hash mismatch
  halts the run for investigation.
- Geolocate each peak centre on the native HH grid. Count it once if
  inside the core on mapped water. Count exact shoreline ties as water
  conservatively. Record land peaks separately. Include near-shore
  water, infrastructure returns, plausible ships and ice with no
  coastal buffer, AIS exemption, extra suppression or manual deletion.
  Check that every strict peak also appears in the reference list.
  Report water candidates within 500 m of land separately as a diagnostic.
- For each stratum sum successful core water areas to obtain A. Divide
  by the full planned core water area for processing coverage. Report
  failures, raw peaks, Phase 7.5 priority and strict counts, both
  densities, and the per-block breakdown. Use ratios of sums. Do not
  average per-window rates or use pooled results to rescue a stratum.

## 4. Decide what the evidence supports

**Primary comparison.** Use the strict list only. Require at least
five successfully evaluated blocks, positive A and ≥90% processing
coverage in each stratum being assessed. Otherwise report
`insufficient coverage`. Publish the observed ceiling K/A on processed
water whenever A is positive, even if the gate fails.

For each eligible stratum compute a one-sided, Bonferroni-adjusted
Poisson upper limit on the **candidate** density with family error 0.05
across three strata. Use full precision for decisions.

```text
U = chi2.ppf(1 - 0.05 / 3, 2 * (K + 1)) / (2 * A)
U at K = 0 equals ln(60) / A
```

| Result | Interpretation for the strict list |
| --- | --- |
| U ≤ 0.1 | The selected water meets the observed ceiling and clears the conditional count screen. |
| K/A ≤ 0.1 but U > 0.1 | The observed ceiling holds. The sample is too uncertain to clear the conditional screen. |
| K/A > 0.1 | The list is too long to establish the target without labels. The actual false-alarm rate is unresolved. |

For example, on a hypothetical 100 km², three candidates give U ≈ 0.0934
and four give U ≈ 0.1085. Both observed ceilings are below 0.1.

**Clustering check.** The Poisson calculation assumes independent events
at a common rate within each stratum. Bursts near shore and in ice can
violate that assumption. Report each block's rate, the range after
leaving one block out, and the paired block bootstrap for K/A with
10,000 resamples, seed 20261230 and two-sided alpha `2 * 0.05 / 3`.
Use the [project implementation](../agents/baseline_statistics.py).
Report undefined or degenerate intervals as unavailable, including
all-zero samples. Flag sensitivity if any leave-one-out rate or available
bootstrap upper endpoint exceeds 0.1. None of these diagnostics provides
a province-wide guarantee. Phase 7.5 is a paired descriptive comparator
only. No threshold search, optional stopping or automatic promotion.

## 5. Report and preserve the test

Publish a checksum-bound aggregate report with the frozen plan digest,
planned and processed visits and areas, failure reasons, block counts,
both lists' counts, uncertainty summaries and a separate outcome for
each stratum. Keep imagery, coordinates, individual predictions and
identifiers private. Record actual false-alarm density, precision and
recall as **unmeasured**. A zero list is compatible with missing every ship.

Mark every opened acquisition as exposed, including failed attempts.
Any later rule change needs new windows. Use a separate, preregistered
known-ship cohort to check retention in Phase 9C, including smaller
vessels when available. Keep Phase 7.5 as the reference in all outcomes.
