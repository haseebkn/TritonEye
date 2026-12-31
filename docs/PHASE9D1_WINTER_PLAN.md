# Phase 9D.1 · Winter companion peak investigation plan

31 December 2026 · Development only · [Source workload](PHASE9D1_EXTRA.md)

## Fixed question and scope

The additional Labrador winter sample already showed 115 existing
margin row 2 water peaks, all outside smooth water. Five were within
500 m of mapped land. Rule 50 added one other peak. Identify where the
115 occur in the sample, which existing paths admitted them and what
the radar background looks like. This exploratory plan follows those
known totals. No candidate search, review rule change, external labels,
new imagery or evaluation on reserved data is part of this work.

Use only the 26 new February winter crops, including zero-count windows.
Verify the [frozen rule](PHASE9D1_RULE50_FREEZE.md), workload roster and
measurement commitments from `6427e59`. Recreate calibrated images and
Phase 7.5 rankings offline. Require the saved pixel and ranking hashes and
the original peak memberships. Separate land, the one rule 50 addition,
the four old centres and all other groups from the 115. Keep all Phase
7.5 water priority peaks in the accounting. Never pool previous counts.

## Workload and radar context

* Count windows and pass groups with peaks, largest contributions, and
  concentration in the three busiest windows. Count admission triggers
  separately. Compare counts and water areas for coastal versus offshore
  window centres. Keep distance at the peak distinct from centre zone.
  Give the rate range after dropping one pass. Count peaks with another
  existing water peak within 60 native pixels in the same window, twice
  the background radius. Non-overlapping inputs leave at least 61 pixels
  between supported centres across neighbouring windows on a pass.
* Use the Phase 7.5 ring of 61 × 61 pixels excluding the central 11 × 11.
  In HH and HV measure background (mean power capped at the local 99th
  percentile), fine and coarse texture, and spread of sector medians.
  Texture is half the 84th minus 16th percentile range in dB. Use the
  [existing structure measurements](PHASE9D1_STRUCTURE_PLAN.md) for
  5 × 5 block means outside the central guard, core concentration and
  prominence. Compare the 3 × 3 core with its immediate shell and with
  the local 99th percentile of 3 × 3 means. Describe joint variation with
  the correlation of paired HH and HV block means in dB within the ring.
  Report the existing HV margin, support and contrasts. No new filters.
* Use the original 200 m water grid, including sites near returns, as
  context for each window. Confirm its water and smooth counts. Sample
  with the same guard and full rings everywhere. Water describes the
  centre only. Summarize the grid in each window by medians. Compare
  windows with and without existing peaks. Check rank correlations
  between window density and background over all 26 windows, including
  the range when a pass is omitted. Do not infer significance.
* Within each window compare peak surroundings against its water grid
  and against other Phase 7.5 water priority peaks outside the companion
  (exclude the rule 50 addition). Subtract the respective window medians
  then summarize these differences across the 115 peaks. Report missing
  comparators. Give each contributing pass equal weight in a sensitivity
  check using the median of pass medians. Repeat the contrasts after
  excluding nearshore peaks and after omitting the busiest pass by count
  (break ties by original order). These are descriptive comparisons.
  Neither comparator is a known negative. Detection already selects for
  bright cores, and neighbourhoods can overlap.

## Interpretation and audit

Publish grouped counts, rates, distribution summaries and commitments
only. Keep individual locations, pass identities and radar data local.
Repeat the offline analysis and compare the resulting commitments.
Nearby mapped ice is common to these windows. Radar texture alone
cannot identify ice, sea state, vessels, infrastructure or false alarms.
Results cannot advance Phase 9D.2. Keep the full Phase 7.5 reference,
the exact rule 50 receipt and every earlier result unchanged.
