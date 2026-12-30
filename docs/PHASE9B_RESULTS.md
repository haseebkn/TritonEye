# Phase 9B · False-alarm bounds on selected NL radar windows

**30 December 2026 · Complete. All 24 visits processed.**

The [strict Phase 9A list](PHASE9A.md) retained **eight of 541 Phase 7.5
water candidates** across 471.025 km². Each of the three groups met the
[registered screen](PHASE9B.md) separately. The coastal result was closest
to the target. Its adjusted upper limit was 0.0976 candidates per km²
against a target of 0.1.

**The actual false-alarm density, precision and recall remain unmeasured.**
Every listed candidate could be a false alarm or a real vessel. Counting
all of them puts a ceiling on false alarms within the evaluated water.
An empty offshore list could also mean the rule missed every vessel there.
Phase 7.5 remains the reference.

## Decisions by group

| Group | Processed blocks | Water km² | Priority | Strict | Priority/km² | Strict/km² | Adjusted upper limit/km² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Labrador winter | 6/6 | 123.125 | 327 | 2 | 2.6558 | 0.0162 | 0.0630 |
| Coastal | 8/8 | 140.715 | 69 | 6 | 0.4904 | 0.0426 | 0.0976 |
| Offshore | 10/10 | 207.185 | 145 | 0 | 0.6999 | 0.0000 | 0.0198 |

Each visit contributed one distinct pass and one block. Processing
coverage was 100% in every group. No visit failed, shifted or was replaced.
The [aggregate evidence](evidence/phase9b_results.json) gives each block's
counts, planned and processed areas, rates and failure status. Totals use
unrounded areas. The combined counts describe review workload only.

For each group, the strict rate is the number of listed water peaks
divided by the sum of processed core water areas. It bounds the observed
false-alarm density on that water even if events cluster. The last column
is a one-sided **candidate-density** limit under an independent Poisson
model with a common rate within each group. Each comparison uses
`0.05 / 3` tail probability. The limits rely on those assumptions.
The selected visits cannot establish a province-wide rate.

## Where the peaks occurred

| Group | Raw water peaks | Water within 500 m of land, raw / priority / strict | Land, raw / priority / strict | Full water km² | Core share |
| --- | ---: | ---: | ---: | ---: | ---: |
| Labrador winter | 831 | 69 / 13 / 1 | 103 / 25 / 2 | 157.693 | 78.08% |
| Coastal | 152 | 112 / 45 / 6 | 863 / 248 / 36 | 177.214 | 79.40% |
| Offshore | 197 | 0 / 0 / 0 | 0 / 0 / 0 | 265.841 | 77.94% |

Seven of the eight strict water candidates were within 500 m of mapped
land, including all six in the coastal group. All seven counted toward
the primary result. Proximity alone cannot determine whether a peak is
a vessel, structure or clutter. The land counts are separate.

Within the winter sample, three coastal visits covered 61.177 km² with
363 raw water peaks, 118 priority and one strict. Three offshore visits
covered 61.948 km² with 468 raw water peaks, 209 priority and one strict.
These are descriptive breakdowns. Daily maps showed nearby ice for all
six visits. The maps cannot classify an individual radar peak.

## Dependence and sensitivity

| Group | Individual block rates/km² | Leave-one-block-out range/km² | Paired block bootstrap interval/km² |
| --- | ---: | ---: | ---: |
| Labrador winter | 0–0.0503 | 0.0097–0.0195 | 0–0.0406 |
| Coastal | 0–0.1371 | 0.0317–0.0500 | 0.0076–0.0810 |
| Offshore | 0–0 | 0–0 | Unavailable, all counts zero |

Two coastal blocks individually exceeded 0.1, at 0.1049 and 0.1371
strict candidates per km². None of the three groups triggered the
registered sensitivity flag. Every leave-one-out rate and every available
bootstrap upper endpoint stayed below 0.1. The paired bootstrap resampled
whole blocks 10,000 times with seed 20261230 and two-sided alpha
`2 × 0.05 / 3`. The offshore resamples were identical, so the bootstrap
provides no uncertainty estimate there.

## Acquisition and verification

The owner approved the [frozen plan](PHASE9B_FREEZE.md) with digest
`5fd31b2f9e8bd54d9717f5234c76107d48e8436886728fedc65c98a055cd9c1b`.
Its original [metadata record](evidence/phase9b_freeze.json) and protocol
remain unchanged. Their access status describes the time of the freeze.

The [reader](../agents/phase9b_acquire.py) recorded each exposure before
the first request, checked object identity and range headers, and stored
118 approved compressed tiles totaling 114,735,351 bytes. The approved
roster, directory metadata, tile hashes, calibration files and HH/HV
registration matched. Across 12,336 pointwise calibration checks, the
largest recorded difference was 0.000001 dB.

The [window reader](../agents/phase9b_windows.py) supplied unpadded
512 × 512 inputs in HH/HV order. The central 452 × 452 pixels formed the
evaluation core. The full windows contained 600.747 km² of mapped water.
The [scoring run](../agents/phase9b_test.py) ranked each window once,
preserved both lists and geolocated each raw peak on the native grid.
Exact shore ties counted as water. A second check found matching surface
classifications for all 2,146 raw peaks using the frozen water polygons.
The three upper limits also reproduced the registered tail probability
when checked against the Poisson cumulative distribution.

The canonical SHA-256 digest of the published `report` object is
`c274058a70806758b7ac68bb0771540995d30c62441c84e04d70b33ffff336f2`.
To verify the public checksums and run the synthetic and public tests,
use the following commands from the repository root.

```sh
python -m agents.phase9b verify
python -m agents.phase9b_test --verify
python -m pytest -q tests/unit/test_phase9b.py tests/unit/test_phase9b_results.py
```

On the acquisition machine, `python -m agents.phase9b_test --local`
also checks private receipts, decodes the stored ranges, remaps saved
rankings and reproduces the report offline without a second detector run.
The numerical environment is recorded in the freeze. The original
selection replay checks the current exposure inventory and can no longer
select these passes as unseen.

Keep the roster, imagery, exposure markers and per-peak records private.
Exclude every marked pass and storage footprint from future unseen
cohorts. Both previous test sets remained sealed. No labels, operational
alerts or split assignments were created. Third-party pretraining overlap
remains unknown.

The next proposed study is Phase 9C. Use a separate, preregistered
known-vessel cohort to measure which vessels the stricter rule retains,
including smaller vessels where possible. No threshold was adjusted.

Contains modified Copernicus Sentinel data 2026. Shoreline data
© OpenStreetMap contributors under ODbL. See the [freeze](PHASE9B_FREEZE.md)
for catalogue and daily ice context.
