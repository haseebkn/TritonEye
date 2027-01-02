# Phase 9D.1 · Diagnosing lost priority matches

30 December 2026 · Exploratory analysis of the [development extension](PHASE9D1_EXTENSION.md).
Record this plan before examining the individual losses. The aggregate
results are already known. Phase 7.5 remains the reference. No new
thresholds, fitting, training, rule selection, labels or independent test.

## Inputs and accounting

Use only the extension roster and its 78 saved score records for analysis.
Verify the public commitments, roster, ordered score hashes, token coverage
and original counts. Do not read radar pixels, run a detector or draw any
more passes. Keep all 53 reserve passes and both NL test sets closed.

Reproduce the inclusive 100 m gate at the fractional forecast and the
ordered lists for margin rows 0, 2 and 20. Examine every priority peak
in the gate. A lost match is a forecast with at least one Phase 7.5
priority peak and no row 2 peak in the gate. Count forecasts once.

1. Start with the four losses among eight 5–14 m priority matches.
2. Repeat for the three losses among twenty 15–24 m priority matches.
3. Separately account for the three 5–14 m forecasts without a priority
   match. Distinguish no raw peak from deferred peaks only.

## Diagnostics

- Reconstruct every applicable decision from the saved trigger, HH and HV
  contrasts, HV support, sector spread and HV margin. Compare the result
  for each peak with the unchanged grid. Treat the strict dual, prior
  HH-only, additional HV-only and diagnostic extra HH-only paths separately.
  Record all failing conditions and shortfalls on the same peak. Do not
  combine evidence across peaks. Identify cases with only one failed
  condition and distinguish them from cases with multiple failures.
- Report how many passes contribute losses and the largest contribution.
  Check whether retained row 2 peaks occur just outside the gate using
  the original 150 and 250 m sensitivity radii. Compare matches within
  50 m and compare the local background of lost and retained forecasts
  using the first in-gate priority peak in reference order. Describe
  associations only. An AIS forecast does not establish radar identity.
- Count other priority peaks beyond 250 m in the same 31 small-vessel
  windows with the same trigger and failed conditions as lost peaks.
  Exclude peaks already kept by row 2. Count the union once per peak.
  These counts give workload context only. They cannot measure false
  alarms, establish causality or justify a threshold change.
- Keep the case worksheets local, without dates, positions, vessel or
  product identifiers. Publish grouped counts, scope and commitments.
  No per-pass results. Use the findings to advise the next development
  step while keeping the full priority list available.
