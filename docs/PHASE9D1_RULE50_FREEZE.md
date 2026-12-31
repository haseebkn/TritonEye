# Phase 9D.1 · Freeze rule 50 for a Phase 7 workload check

31 December 2026 · Development only

## Decision fixed before the count

Keep the complete Phase 7.5 ranking. Preserve all margin row 2 decisions.
Add a priority peak only if it passes joint row 6 and its HH fine texture
is **strictly below** the original [structure study](PHASE9D1_STRUCTURE.md)
cutoff for rule 50. Preserve priority order. No reranking or suppression.

- Joint row 6 is HH-only with HH 3 × 3 contrast below 10 dB, HV 3 × 3
  contrast at least 0 dB, HV sector spread at most 2 dB, HV margin at
  least −6 dB and at least one supporting HV pixel. There is no extra HH
  floor. All tests apply at the same peak.
- Use half the difference between the 84th and 16th percentiles of HH
  in dB in a 61 × 61 square excluding the central 11 × 11. Reuse the
  original float64 power conversion and linear percentile interpolation.
  The [freeze receipt](evidence/phase9d1_rule50_freeze.json) records the
  exact binary64 cutoff and relevant code commitments. Equality fails.
- Reproduce the cutoff from the original 24 Phase 9B workload records
  only. Never derive a threshold from Phase 7. No adjustments after
  counting, training, operational changes, new imagery or label claims.

## Roster and geography

Use the pre-existing Phase 7 water-sampled membership, exactly 117
windows. Check the pinned private indexes and analysis, sorted roster
digest, individual image hashes and annotation hashes. Exclude all three
mixed shoreline windows before reading pixels. Reject duplicates, same-pass
overlap, missing data or disagreement with the original Phase 9A peak
lists and surfaces. Expect 964 raw and 564 priority water peaks. Leave
all 53 reserve passes, both sealed NL tests and Phase 9D.2 closed.

The ten original anchors include a harbour site whose three windows
were mixed. The selected nine anchors span four acquisitions. Report
anonymous site totals, summer and winter on Avalon, and Labrador summer.
There is no Labrador winter coverage. Determine shore distance at each
window centre in EPSG:3347 using the Phase 9B shoreline. Report zones
separately using ≤500 m, >500 m to 4 km and >4 km. These reused areas and
dates do not qualify as new Phase 9B visits.

## Counts and interpretation

1. First measure exposure on each 452 × 452 supported core. Use the
   geodesic water area of the densified core polygon after removing land.
   Estimate smooth area by multiplying each window's water area by its
   smooth fraction among mapped water samples on the original 200 m
   grid (native indices 30, 50, …, 470). Use the exact cutoff. Sum areas
   over visits, including repeat coverage. Do not claim unique area.
2. At each priority peak use the actual pixel, never the nearest grid
   point. Count mapped water peaks, original companion peaks, joint row
   6 candidates before the texture check, and additions. Show full
   companion totals and counts on smooth water alone. Include nearshore
   water. Group by anchor and check dependence through shared passes
   or anchors. Preserve zero-count groups.
3. Report the observed candidate density and the historical one-sided
   Poisson upper limit at tail 0.05/3 for context, separately for full
   and smooth water. With no exposure report no rate. Use the same 0.1
   peaks/km² comparison. Show the effect of removing each site and the
   number of sites contributing additions. Correlated visits and prior
   use for Phase 9A make these descriptive checks only.
4. Keep the earlier 24-window results separate. Quantify their winter,
   coastal and offshore smooth-area shortfalls at fixed counts assuming
   no additional peaks. Give fresh-study area requirements conditional
   on the number of peaks. Neither calculation grants credit for reused
   data in an independent test. No outcome promotes the rule or opens
   another sample.
