# Phase 9D · Vessel-size retention on New England HH/HV passes

**Test plan v1 · 30 December 2026 · Awaiting owner approval before
downloading AIS files or freezing the sample, and separate approval before
opening any radar measurement tiles.** No Phase 9D AIS archive has been
downloaded, no radar pixel has been requested, opened or scored, and no
sample has been frozen. [Phase 7.5](PHASE75.md) remains the reference,
[Phase 8G remains closed](PHASE8G_CLOSURE.md) and both existing test sets
stay sealed.

## Question and scope

In [Phase 9B](PHASE9B_RESULTS.md), the [Phase 9A strict list](PHASE9A.md)
reduced mapped-water candidates from 541 to 8 across 471.025 km² of
Newfoundland and Labrador (NL) water, clearing the conditional 0.1/km²
screen in all three groups. In [Phase 9C](PHASE9C_RESULTS.md), the direct
research-ship retention test was inconclusive (4/4 on a single ship), while
the two-pass New England AIS diagnostic retained 23 of 25 Phase 7.5 priority
matches and dropped two tracks reporting lengths below 50 m. Because none of
the Phase 9B groups failed, small-boat retention is now the main open
question before evaluating any rule between Phase 7.5 and Phase 9A or moving
to NL ice and coastal diagnostics (Phase 9E) and human-reader accuracy
testing (Phase 9F).

Phase 9D addresses two questions on previously unopened Sentinel-1 IW GRDH
HH/HV passes over US New England waters paired with independent
[NOAA AccessAIS](https://coast.noaa.gov/accessais/) tracks:

1. **Retention by reported vessel length.** Among forecasts where Phase 7.5
   lists at least one priority peak within 100 m, what fraction does the
   fixed Phase 9A strict rule retain in each length band?
2. **List match rates and loss causes.** How often do the raw detector,
   Phase 7.5 priority list and Phase 9A strict list match isolated AIS
   forecasts across vessel sizes, and which strict filter gate
   (`dual_trigger` or `contrast`) accounts for each lost match?

Keep the [frozen detector](../configs/candidates/hh_hv_local_contrast_v010.json),
Phase 7.5 ranking, Phase 9A strict rule (`phase9a.dual_hh3.v1`, HH 3 × 3
contrast `> 8.293354823142675 dB`) and all matching gates unchanged.

### What this test cannot establish

- **Newfoundland and Labrador accuracy.** New England has different traffic,
  sea state and geometry, and no sea ice or icebergs. Results do not
  transfer directly to NL waters.
- **Boats without AIS.** Many small craft do not carry AIS or do not
  transmit continuously; non-transmitting vessels are unobserved.
- **Verified hull lengths.** AIS static length is self-reported and can be
  inaccurate or stale. Cross-checking against
  [NOAA GARFO vessel permits](https://apps-garfo.fisheries.noaa.gov/permits/)
  supplies a descriptive corroboration subgroup, not verified
  observation-time physical length. Name matching alone does not prove
  identity.
- **True false-alarm density or precision.** Unmatched peaks away from an
  AIS forecast may be real non-AIS vessels, fishing gear, buoys, offshore
  wind structures or clutter. Proximity within 100 m is consistent with a
  vessel return and does not prove identity.
- **Direct-navigation equivalence.** Interpolated AIS tracks are modelled
  positions, never direct 1 Hz primary GPS fixes. Never pool Phase 9D with
  Phase 8F or Phase 9C direct-navigation groups.

## 1. Pass pool, clearance and unopened reserve

Select passes from metadata alone before downloading any AIS archive or
requesting any radar measurement tile.

### Eligible catalogue scope

- Query online, non-COG original Sentinel-1 IW GRDH HH/HV (`1SDH`) products
  intersecting the New England search box (`40.1–44.0° N, 73.0–68.0° W`)
  from **1 January 2025 through 30 September 2026 UTC**. That interval
  matches the 638 daily AIS files published by NOAA (365 days in 2025 and
  273 days in 2026 through 30 September).
- Group slices by distinct satellite pass `(platform, absolute_orbit)` using
  [the repository orbit helper](../agents/phase8e_screen.py). Deduplicate
  catalogue aliases via `unique_acquisitions`.
- Trim each slice footprint inward by 20 km in EPSG:5070, take the per-pass
  union, and require at least **1,000 km²** inside two offshore US screening
  polygons (verified to have 0.00 km² overlap with mapped OSM land):
  - **Gulf of Maine** (24,841.9 km²): `(-70.2, 42.2)`, `(-70.2, 42.9)`,
    `(-69.2, 43.5)`, `(-68.0, 43.8)`, `(-68.0, 42.2)`.
  - **South of New England** (37,058.2 km²): `(-73.0, 40.1)`,
    `(-72.6, 40.6)`, `(-71.0, 41.1)`, `(-68.0, 40.9)`, `(-68.0, 40.1)`.
- Refresh full prior-use clearance across all catalogue aliases, held
  scenes, exposed/reserved/quarantined/development orbits from Phases 1–9C
  (explicitly including all 24 Phase 9B orbits and all 18 Phase 9C orbits),
  watcher processing attempts, older raw folders, all seven project roots
  and the Windows directory inventory supplement. Unresolved prior use or
  unreadable history disqualifies the affected orbit. Log exclusions by
  reason. Third-party pretraining overlap remains unknown.

### Preliminary pool check

A read-only metadata screen of the cached New England catalogue pages found
406 online non-COG HH/HV orbits in the wider box and 94 covering at least
1,000 km² of open US water after the 20 km edge trim. None touched held
scenes and all 94 fell inside NOAA's published AIS window. Prior-use checks
excluded five orbits (one Phase 9B orbit, three Phase 9C orbits and one
orbit present in an external archive root), leaving **89 cleared orbits**
across **89 distinct UTC calendar days**:

| Season (UTC) | Preliminary cleared orbits | Planned Phase 9D sample | Planned unopened reserve |
| --- | ---: | ---: | ---: |
| Warm (`Apr–Sep`) | 72 | 16 | 56 |
| Cool (`Oct–Mar`) | 17 | 4 | 13 |
| **Total** | **89** | **20** | **69** |

All 89 preliminary orbits are Sentinel-1C (57) or Sentinel-1D (32); both
platforms have already been calibrated and scored cleanly in Phases 9B and
9C. All 89 cover at least 1,000 km² of South of New England and 54 also
cover at least 1,000 km² of the Gulf of Maine (median open US water
26,023.5 km² per orbit). These counts precede live metadata refresh and
original-SAFE archive checks.

### Deterministic 20-pass draw and sealed reserve

1. Partition cleared orbits into `apr_sep` (April through September) and
   `oct_mar` (October through March). Within each season sort ascending by
   the repository's [canonical SHA-256 digest](../agents/artifacts.py) of
   `["phase9d.v1", "pass", season, orbit]`, where `orbit` uses the canonical
   `S1X_NNNNNN` form.
2. Take the first **16** `apr_sep` orbits and first **4** `oct_mar` orbits
   whose original SAFE archives and HH/HV annotations/calibrations verify
   cleanly from metadata. If an orbit lacks an original SAFE product or
   valid metadata, log the exclusion and advance down the fixed digest order
   *before* downloading any AIS file or freezing. Never inspect AIS traffic,
   browse images or radar pixels when choosing passes.
3. Freeze the remaining cleared orbits (~69 passes) as the **unopened New
   England reserve**. Do not download their AIS or radar measurements during
   Phase 9D. They are preserved untouched so any future rule designed from
   Phase 9D diagnostics has a clean holdout evaluation pool.

Downloading daily NOAA AIS files for 20 distinct UTC dates requires roughly
**5 GB** of transfer.

## 2. AIS track filtering and native forecasts (zero radar access)

After Gate 1 approval, download only the daily NOAA AccessAIS CSV archives
for the 20 selected UTC dates, verify published MD5/SHA-256 hashes and keep
all raw and filtered AIS files private under git-ignored
`data/research/phase9d/`. If a daily NOAA file is missing or corrupt, record
it as an AIS acquisition failure; do not replace the pass after AIS staging
begins.

Apply the deterministic [Phase 9C AIS track filter](../agents/phase9c_ais.py)
and [native forecast model](../agents/phase9c_native.py):

1. **Geographic eligibility.** Forecast midpoint strictly inside the slice
   footprint, more than 20 km from the slice edge, inside
   `40.1–44.0° N, 73.0–68.0° W` (west of the Canadian maritime line), at
   least 1 km from mapped OSM land (`phase8f_shore.clearance`), and clear of
   protected areas and prior non-9D study anchors (> 50 km from prior
   research windows; Phase 9C New England orbits are excluded at the orbit
   level). Using the box with a 1 km land buffer (rather than only the
   coarse offshore pass-selection polygons) retains smaller nearshore vessels
   operating 1–15 km offshore while still selecting passes without peeking
   at AIS.
2. **Track quality.** Valid MMSI (`valid_mmsi`), unique timestamps, complete
   slice bracket (`t_left ≤ slice_start` and `t_right ≥ slice_end`) with
   `0 < dt ≤ 120 s`; constant nonempty `vessel_name`, `length` and
   `transceiver` (`A` or `B`) across the track window; `5 ≤ length ≤ 400 m`
   (log missing or out-of-range lengths separately); geodesic bracket speed
   `1–12 m/s`; valid reported SOG/COG (`0 ≤ cog < 360`, `0 ≤ sog < 60` kn)
   with vector velocity error `≤ 0.5 m/s` and intermediate geodesic
   deviation `≤ 25 m`.
3. **Isolation.** Exclude any target when another AIS transmitter reports
   within `1 km` and `±180 s` of the slice midpoint, checking against *all*
   AIS reports in the area regardless of whether the neighbour qualifies as
   a target.
4. **Deduplication, spacing and cap.** Sort all qualifying targets across
   the 20 passes ascending by the canonical SHA-256 digest of
   `["phase9d.v1", "target", product_id, mmsi_sha256]`. Accept targets
   greedily in that fixed order subject to:
   - **At most one window per distinct transmitter (MMSI)** across the entire
     20-pass study, maximizing distinct vessels and avoiding repeat-hull
     dominance.
   - **Within-pass centre spacing > 8 km**, guaranteeing non-overlapping
     452 × 452 evaluation cores.
   - **Per-pass cap of 30 windows** (hard study ceiling 600 windows),
     preventing one high-traffic summer pass from dominating the sample or
     compressed byte budget.
5. **Reported-length bins.** Assign every accepted target before radar
   access to one primary length bin:
   - `5–14 m` (`5 ≤ L < 15`)
   - `15–24 m` (`15 ≤ L < 25`)
   - `25–49 m` (`25 ≤ L < 50`)
   - `50–400 m` (`50 ≤ L ≤ 400`)

   Also report the combined `5–24 m` roll-up for direct comparison with
   Phase 9C and the all-sizes total.
6. **Permit-corroborated length sensitivity flag.** Snapshot public
   [NOAA GARFO vessel permit records](https://apps-garfo.fisheries.noaa.gov/permits/)
   once before freezing, record the file's SHA-256 locally and keep the CSV
   strictly private and git-ignored (it contains owner names and addresses).
   Normalize vessel names (uppercase, strip leading `F/V`, `M/V`, `S/V` and
   non-alphanumeric characters). Set `permit_corroborated = true` only when
   a target's normalized name matches **exactly one** permitted hull with a
   numeric length and `|L_ais - L_permit| ≤ max(2 m, 0.10 × L_permit)`.
7. **Native forecast and byte ranges.** Fit constant velocity along the
   WGS84 bracket, solve native line time across both HH and HV annotations,
   apply orbital Doppler azimuth displacement and EGM96 sea-level range, and
   centre one unpadded 512 × 512 crop on the rounded target while retaining
   the fractional target. Read only TIFF directory headers to bound storage
   radius (`≤ 20 km`) and exact compressed tile byte ranges. Exclude
   unusable native metadata before freezing and log the reason.

## 3. Two-stage freeze and approval gates

- **Gate 1 (before downloading ~5 GB of NOAA AIS).** Commit and push this
  protocol (`docs/PHASE9D.md`) before staging any Phase 9D AIS archive.
  Obtain owner approval to run clearance, draw the 20 passes, download
  their daily AIS files, filter tracks and stage native metadata. Zero
  Sentinel-1 measurement tiles are requested in Gate 1.
- **Gate 2 (before opening any Sentinel-1 measurement tiles).** Replay the
  offline selection twice and require identical private roster digests.
  Publish only the aggregate preregistration receipt
  (`docs/evidence/phase9d_preregistration.json`) binding this protocol's LF
  SHA-256, all analysis code hashes, Phase 9A/9B/9C commitments, numerical
  environment versions, pass counts by season, planned window counts by
  length bin / transceiver class / permit-corroboration flag, unique byte
  ranges, compressed byte total, unopened reserve digest and private roster
  SHA-256. Commit and push the freeze record and obtain **separate owner
  approval for its exact `plan_sha256` digest** before fetching any radar
  measurement range.

No pass substitution, target replacement, crop shift or threshold edit is
permitted after freezing.

## 4. Controlled acquisition, scoring and uncertainty

- **Exposure-before-read acquisition.** Record every pass as exposed before
  its first measurement request, including failures. Fetch each unique
  approved byte range at most once using conditional range requests and
  verifying byte counts, ETags and SHA-256 hashes. Any plan or integrity
  mismatch halts the run.
- **Calibration and validity.** Decode only approved windows, verify both
  HH and HV calibrations and require finite calibrated samples above −60 dB
  across the full 512 × 512 window. Technical failures (transport,
  short read, decode, invalid sample, calibration or incomplete support)
  remain in the ledger with no score; never replace them or count them as
  misses.
- **Single scoring run.** Run [Phase 9A](../agents/phase9a.py) once per
  valid window. Verify that `strict_xy` is an ordered subset of
  `priority_xy` and that both match the unchanged rule and threshold.
- **Proximity matching.** Use the [Phase 8F scorer](../agents/phase8f_score.py)
  on the central 452 × 452 supported core (no shoreline suppression, 10 m
  nominal pixel spacing). Count at most one match per forecast and list at
  each radius. The inclusive **100 m** gate is primary; report **50, 150 and
  250 m** descriptively. Record ambiguity (> 1 peak in gate) and misses.
- **Loss attribution.** For every Phase 7.5 priority match dropped by the
  strict rule at 100 m, attribute the loss to `contrast` if at least one
  in-gate priority peak had `reason == "dual"`, and otherwise to
  `dual_trigger` (further reporting whether the in-gate priority peak(s)
  were `hh_only` or `strong_hv`).
- **Cluster-aware uncertainty.** Multiple vessels in the same satellite pass
  share wind, sea state and incidence geometry. For each length bin
  (`5–14 m`, `15–24 m`, `25–49 m`, `50–400 m`, the `5–24 m` roll-up and all
  sizes) report:
  - `planned`, `scored`, `failures` by reason, `distinct_orbits` and
    `distinct_transmitters`.
  - Raw, priority and strict match rates (`hits / scored`) and
    strict-over-priority retention (`strict_hits / priority_hits`, undefined
    when the denominator is zero).
  - **Pass-level cluster bootstrap** on retention and match rates: resample
    whole contributing passes with replacement (`10,000` resamples, seed
    `20261230`, using [the project bootstrap helpers](../agents/baseline_statistics.py))
    to report both two-sided 95% intervals and one-sided 95% lower bounds.
    Mark intervals `unavailable` when fewer than 5 passes contribute or the
    sample is degenerate (all 0% or all 100%).
  - **Leave-one-pass-out range** for every bin with at least 2 contributing
    passes.
  - Exact one-sided 95% binomial lower bound labeled explicitly as a naive
    independence reference only.
  - **Empirical chance control**: Phase 8F background coverage (> 500 m from
    forecast) giving expected chance hits and tail probability per bin and
    overall, noting that pass clustering can widen true tail probabilities.
- **Descriptive diagnostics** (non-confirmatory, no multiplicity claims):
  breakdowns by transceiver class (`Class A` vs `Class B`),
  `permit_corroborated` flag, season (`Apr–Sep` vs `Oct–Mar`), subregion
  (`Gulf of Maine`, `South of New England`, other inside box), and aggregate
  quantiles (min, 25th, 50th, 75th, max) of HH 3 × 3 contrast and HV peak
  contrast for retained vs dropped priority matches by length bin.

## 5. Decision framework and follow-up path

Phase 9D is a **measurement and diagnosis study**, not a promotion gate.
Under every outcome, `automatic_promotion` stays `false`, `labels_admitted`
stays `0`, Phase 7.5 remains the reference, no model training or operational
claim follows, and the ~69 unopened reserve passes remain untouched.

- **Bin adequacy.** A length bin is `adequately_powered` only if it yields
  at least **20 scored Phase 7.5 priority matches across at least 5 distinct
  orbits**. Smaller bins are reported as `underpowered` (descriptive only).
- **Interpreting adequately powered bins** (especially `5–24 m`, its
  `5–14 m` / `15–24 m` sub-bins, and `25–49 m`):
  - **Material small-vessel loss** — retention below **85%**, or
    pass-clustered one-sided 95% lower bound below **75%**, or
    leave-one-pass-out minimum below **75%** — confirms that the Phase 9A
    strict rule drops too many small vessels. Use the Phase 9D loss
    decomposition (`dual_trigger` vs `contrast` and contrast quantiles) to
    propose an intermediate rule between Phase 7.5 and Phase 9A, and test
    that rule once on a freshly preregistered sample from the **unopened New
    England reserve** alongside unseen NL false-alarm windows.
  - **High retention across all powered bins** — retention ≥ **85%**,
    pass-clustered one-sided 95% lower bound ≥ **75%**, leave-one-pass-out
    minimum ≥ **75%**, and chance `p ≤ 0.05` — supports keeping the strict
    list as a review-prioritization aid and advancing to NL ice/coastal
    diagnostics (**Phase 9E**) and independent human-reader accuracy testing
    (**Phase 9F**).

## 6. Privacy, verification and provenance

- Publish aggregate evidence only (`docs/evidence/phase9d_preregistration.json`,
  `docs/evidence/phase9d_results.json` and `docs/PHASE9D_RESULTS.md`), with
  a detector-free offline replay check (`--local`) and public commitment
  verification (`--verify`) matching Phases 9B and 9C.
- Keep raw and filtered AIS CSVs, the NOAA GARFO permit CSV (which
  contains owner names and addresses), MMSIs, vessel names, product IDs and
  names, orbit IDs, coordinates, individual pass times, radar pixels and
  peak locations strictly private and out of Git.
- Mark every opened Phase 9D orbit and storage footprint as permanently
  exposed so it can never re-enter future unseen samples, including any
  follow-up rule evaluation on the unopened New England reserve.

Planned data sources: Copernicus Sentinel-1 data (2025–2026);
[NOAA AccessAIS](https://coast.noaa.gov/accessais/);
[NOAA GARFO vessel permits](https://apps-garfo.fisheries.noaa.gov/permits/);
shoreline © OpenStreetMap contributors under ODbL; EGM96 geoid.
