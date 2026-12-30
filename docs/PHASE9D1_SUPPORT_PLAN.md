# Phase 9D.1 · Spatial support and background variability plan

30 December 2026 · Second development comparison

## Question and boundary

Can local HV structure preserve the small-vessel gains of the
[first comparison](PHASE9D1.md) while removing the extra water peaks?
The earlier results informed this design. Record these choices before
examining the new feature distributions or comparing rules. Report every
combination and stop after this grid.

**Phase 7.5 remains the reference.** Use only the 88 opened Phase 9D
New England forecasts and the 24 opened Phase 9B Newfoundland and Labrador
(NL) windows. Use saved rankings, their rosters, cached geolocation XML
and the same shoreline. Verify the source digests and the original surface
classes. No radar reads, detector calls, training or labels. Keep Phase 9C,
all 69 reserve orbits and both sealed NL tests outside this work. This
experiment cannot authorize independent testing or a change to the pipeline.

## Fixed comparison

Keep all Phase 9A strict peaks in each companion list. Consider only the
single-band additions from the following previous grid rows, in this order.

| Row | Why include it | HH-only minima | HV-only minima |
| --- | --- | --- | --- |
| 90 | One extra coastal peak | 10, 4 | off |
| 70 | Seven small-vessel gains | 10, 0 | off |
| 55 | Fewest water peaks among rows reaching 85% | 8, 2 | 3, 5 |
| 25 | High retention with more winter peaks | 6, 2 | 3, 5 |

Each pair specifies minimum HH then HV 3 × 3 contrast in dB. HV-only
includes strong and supported HV. Apply the following shared conditions
to added peaks only. The original priority order, deferred exclusions and
weak dual exclusions stay fixed. No geography, proximity to land, pass,
AIS field or forecast information enters the rule.

| Condition | Values in enumeration order | Meaning in the saved Phase 7.5 ranking |
| --- | --- | --- |
| Minimum support | 0, 1, 3, 5 | Count of 3 × 3 pixels above the local HV background by more than 3 dB |
| Maximum spread | off, 2, 1, 0.5 dB | Difference between highest and lowest median HV power in four outer sectors, in dB |
| Minimum concentration | off, 1 dB | HV 3 × 3 contrast minus HV 5 × 5 contrast |

Boundaries are inclusive. Concentration measures how much the core stands
out relative to the wider patch. Support counts pixels, without testing
connectivity. Spread measures spatial heterogeneity in one observation.
These are HV measurements even for HH-only peaks. Combine conditions by
intersection, with concentration varying fastest. Include strict alone
first, then 32 combinations per row, for 129 rows. Reproduce all four
unfiltered anchors and the strict baseline before interpreting results.

## Analysis

- Describe the added peaks at each anchor using medians of the three
  features, split by HH-only and HV-only. Compare in-gate peaks for
  5–24 m forecasts missed by strict against added water peaks separately
  in each NL stratum. Count all eligible peaks for this description only.
  Suppress medians for groups with fewer than three peaks.
- Count at most one match per forecast in the inclusive 100 m gate. Use
  Phase 7.5 priority matches as denominators by size, under 25 m and
  overall. Count all retained water peaks including nearshore peaks.
  Reuse the original 9B areas and the one-sided Poisson upper limit at
  tail probability 0.05/3. Require at most 0.1 candidates/km² separately
  in Labrador winter, coastal and offshore. No adjustment for searching
  rules is implied. These comparisons are exploratory.
- Select among rows meeting all three limits. Maximize retained 5–24 m
  matches, then minimize total water peaks, then the number of active
  new conditions, then the row index. Describe best eligible rows for
  each condition alone, spatial measures together, and the full grid.
  Include the strict fallback in each comparison.
- Repeat selection leaving out each contributing small-vessel pass, with
  NL held fixed. Pool held-out hits and record selection frequencies.
  For the full choice use the 9D whole-pass bootstrap and deletion range.
  Require at least 85% full and pooled retention and both the one-sided
  lower bound and minimum deletion rate available and at least 75%.
  Failure means stay in development. Success warrants protocol review only.

## Diagnostic ceiling

The six strict coastal peaks leave no room for a seventh. For each anchor,
count a missed forecast as potentially recoverable only if it has an
eligible added peak that no added coastal peak of the same trigger family
equals or exceeds on every examined feature. Higher support, higher
concentration and lower spread are favorable. Check support alone, spread
alone, both spatial measures, and all three measures together. Add these
possible recoveries to the strict hits. This is an optimistic upper bound
for monotone filters using just those features after the fixed anchor,
even allowing separate HH-only and HV-only filters. It ignores winter,
offshore and the grid cutoffs. It is a diagnostic only and must never
define or select a rule.
