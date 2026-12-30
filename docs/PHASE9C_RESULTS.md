# Phase 9C · Known-vessel retention

30 December 2026 · **Inconclusive. Keep Phase 7.5 as the reference.**

The strict list retained a peak within 100 m on all four primary passes.
All four followed **one ship on one voyage**. The [protocol](PHASE9C.md)
requires at least 25 Phase 7.5 matches across five ships to make a decision.
The pilot therefore cannot establish that the strict list preserves vessel
detections across ships. The supplementary AIS check shows a practical cost
of replacing the reference list. Two of its 25 priority matches disappeared,
both on tracks reporting lengths below 50 m.

## What the counts mean

Each window has an independent position forecast made before reading radar.
A match means at least one peak within 100 m, including the boundary.
Each column counts windows once, even when several peaks qualify. Retention
uses only the windows matched by Phase 7.5 as its denominator. The raw
detector column includes deferred peaks.

| Group | Scored | Raw | Phase 7.5 | Strict | Retained | Multiple priority / strict peaks¹ |
|---|---:|---:|---:|---:|---:|---:|
| Primary research ship | 4 | 4 | 4 | 4 | 4/4 | 0 / 0 |
| Research ships near earlier sites | 12 | 12 | 12 | 12 | 12/12 | 0 / 0 |
| AIS, all reported sizes | 26 | 25 | 25 | 23 | 23/25 (92%) | 9 / 1 |
| ↳ 5–24 m | 8 | 8 | 8 | 7 | 7/8 | 4 / 0 |
| ↳ 25–49 m | 8 | 8 | 8 | 7 | 7/8 | 4 / 0 |
| ↳ 50–400 m | 10 | 9 | 9 | 9 | 9/9 | 1 / 1 |

¹ Number of windows with more than one peak in the gate on each list.
The last three rows divide the AIS group. The three study groups are
reported separately throughout.

- **Primary.** The four passes were over 50 km from earlier research sites.
  Even assuming independent visits, the one-sided 95% exact lower bound is
  47.28%, below the 75% requirement. Leaving out the sole ship leaves no
  estimate. The registered chance test gives a tail probability of zero
  under its empirical background model. One window had zero background
  positions covered by a strict gate. This makes four hits impossible in
  that model and says little about identity or real-world chance.
- **Repeat areas.** Twelve other passes covered three ships and six voyages
  10–50 km from Phase 8F sites. These observations share hulls and geography
  with development. All research voyages, including the primary voyage,
  had other passes in Phase 8F. The new radar passes were previously unused.
- **AIS.** All 26 tracks came from two New England passes. All eight tracks
  reporting lengths under 25 m shared one pass. One of those eight lost its
  match because no priority peak in the gate triggered both bands. A
  25–49 m track lost its match at the HH contrast cutoff. The remaining
  unmatched forecast was already outside the raw detector's 100 m matches.
  Reported lengths are unverified, and interpolated AIS tracks have timing,
  motion and position uncertainty. These data cannot support a size trend.

### Sensitivity to the match radius

Cells give strict matches divided by priority matches. The 100 m gate was
fixed in advance. The other radii are descriptive.

| Group | 50 m | 100 m | 150 m | 250 m |
|---|---:|---:|---:|---:|
| Primary | 4/4 | 4/4 | 4/4 | 4/4 |
| Repeat areas | 12/12 | 12/12 | 12/12 | 12/12 |
| AIS | 21/24 | 23/25 | 24/26 | 24/26 |

At 150 m the remaining AIS forecast had a match on both lists. The two
strict-list losses persisted through 250 m. Wider gates can also admit
unrelated returns. See the [aggregate evidence](evidence/phase9c_results.json)
for all radius, ambiguity and size counts.

## Selection and acquisition

The search excluded the 29 Phase 8F passes used for development and all 24
Phase 9B passes and their storage footprints. The earlier survey supplied 25
unopened eligible leads. A Canadian Arctic search found 53 close encounters
but none with the required continuous primary GPS flags. NOAA screening
found 46 stable tracks, of which 12 had nearby competing transmitters.
From 25 reserve and 34 isolated AIS leads, the remaining screens removed
three near past sites, five at slice edges, six near land and three for
spacing. The [selection code](../agents/phase9c_cohort.py) fixes the order.

The original one-second primary-sensor navigation and both daily AIS
extracts replayed offline. The prior-use check covered seven roots, 1,034
watch records and the earlier read-only inventory of 91 restricted folders.
The historical supplement is a snapshot. These checks cannot establish
third-party pretraining exposure.

The [registration](evidence/phase9c_preregistration.json) bound the roster,
forecasts, code and planned reads before any Phase 9C measurements were
requested. All 20 products across 18 orbits were marked exposed before the
first read. Shared ranges were fetched once. All 170 conditional reads
succeeded, totaling 164,674,187 bytes. The maximum storage radius was
18,248 m. All 42 calibrated HH/HV windows were scored once. There were
no technical failures, substitutions, exclusions after registration or
changes to thresholds. The detector-free offline replay reproduced the
report. A separate recount of saved peak distances agreed at each radius.

## Decision and next study

Use the strict list only as an optional aid for prioritizing review. Preserve
the full Phase 7.5 list. The [Phase 9B density result](PHASE9B_RESULTS.md)
does not establish how many vessels the shorter list preserves. No labels,
alerts, model training or operational changes follow. Both reserved test
sets remain sealed. This study gives no estimate of Newfoundland and
Labrador recall, precision or false alarms.

For the next study, recruit independent navigation tracks from additional
ships and voyages, with verified small-vessel lengths across multiple passes.
Preregister a fresh sample large enough for at least 25 reference hits on
five or more ships. Account for shared ships and passes in the design.
Exclude every Phase 9C orbit and storage footprint from future unseen
cohorts, including these supplementary cases.

## Verification

Run the first two commands to verify public commitments. The third needs
the original private roster, metadata, tiles and scores. It checks calibration
and recalculates the matches from saved peaks without running the detector.

```powershell
python -m agents.phase9c verify
python -m agents.phase9c_run --verify
python -m agents.phase9c_run --local
```

| Record | Canonical SHA-256 |
|---|---|
| Plan | `c0419bead8abe4b0ce4fac855395390e56aa802b08c16351dc4836e1350f5a91` |
| Acquisition | `6f59ea577eb90889b9b4b4e876a09ad52344b9478a1fae2c7ecb6a63c505a9bd` |
| Report | `d920cb268052233261fb44fc57e0e6ca1d7e875b80ddea36eee0aeda851aa377` |

The local records retain coordinates, identities and forecast times privately.
Public checks verify the registered code and evidence bindings. They cannot
independently reproduce the radar scores without the local records.

Contains modified Copernicus Sentinel data 2020, 2024, 2025 and 2026.
Research tracks from PANGAEA under CC BY 4.0, EGM96 and shoreline credits
in [Phase 8F](PHASE8F.md#data-credits). Shoreline © OpenStreetMap
contributors, ODbL. Supplemental tracks from
[NOAA AccessAIS](https://coast.noaa.gov/accessais/). Canadian screening
used Amundsen Science navigation under CC BY 4.0.
