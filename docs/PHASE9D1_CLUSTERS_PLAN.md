# Phase 9D.1 · Spatial groups and isolated winter returns

31 December 2026 · Development diagnostic · [Prior investigation](PHASE9D1_WINTER.md)

## Scope and timing

Use only the same 26 exposed Labrador winter windows. Keep the 115
existing margin row 2 water peaks as the primary set. The earlier work
established that 82 have a neighbour and 33 do not. An initial graph
count and comparison of saved peak features preceded this plan. They
showed 13 groups and all groups larger than two on the busiest pass.
Fix the following radar path measurements before looking between peaks.

Use the original calibrated tiles offline. Check the rule 50 freeze,
roster, saved measurements and window order against the previous
receipts. Repeat the complete Phase 7.5 ranking and check the image
and ranking hashes in every window. Keep an ordered private annotation
for every original detection, including deferred returns, land peaks,
the separate rule 50 addition and all other priority peaks. No removal,
deduplication, replacement, relabelling of targets or reranking.
No threshold changes, new imagery, labels, test or reserve passes.

## Graph and comparisons

Within each window link existing water peaks at Euclidean distance at
most 60 native pixels. Retain connected components including singletons.
A chain can span more than 60 pixels. Different windows on a common
pass have at least 61 pixels between supported centres. Never join
across passes. Report the size distribution and whether isolated
existing peaks have neighbours in the wider water priority list or
in the full ranking, using the same distance. This is a count of
review contexts only. It does not measure review time.

Compare existing radar features by membership. Report pooled medians
and the median of within-window differences in medians (linked minus
isolated) where both occur. Repeat after omitting the busiest pass.
Count positive differences and contributing windows and passes.
Report both core prominence and surrounding texture. Treat multiple
peaks and windows from one pass as dependent. No feature selection.

## Measurements between peaks

Use a minimum spanning tree within each group to avoid letting redundant
links dominate. Sort by squared distance, breaking ties in original
priority order. Also report all direct links. Do not change graph
membership when comparing HH and HV or measuring a path.

1. Work in each channel separately. Average calibrated linear power over
   3 × 3 pixels before converting to dB. For each linked pair, take the
   smallest axis-aligned rectangle spanning the two centres plus ten
   pixels on every side. This fits inside the available context.
2. Find the brightest continuous route between the centres. More
   precisely, maximize the weakest value along a path of horizontal,
   vertical or diagonal steps inside that rectangle. The result is the
   level at which the two regions first join as brightness decreases.
   Report the drop from the dimmer endpoint to that level in dB.
   A curved route can go through other returns. This deliberately
   favours finding continuity and cannot prove a common source.
3. Compare the joining level with the higher of the two capped local
   backgrounds and separately with the higher of the two local 99th
   percentiles of 3 × 3 means. Use strict comparisons. Also count
   pairs for which both endpoints clear the higher percentile so that
   a weak endpoint cannot be mistaken for an intervening gap.
   The backgrounds, guards and percentiles follow the previous study.
   Report how many pairs meet each comparison in both bands. Routes
   in the two bands need not be identical.
4. Summarize tree links overall, by busiest pass versus the rest, and
   after omitting links touching a nearshore peak (within 500 m) or
   with overlapping endpoint cores. Keep the full graph in each case.
   Include medians with equal weight per group and check all links
   separately. Compare with an independent connectivity calculation.

The window boundary, radar resolution, local texture, overlap and
selection of bright peaks all limit interpretation. A gap between bright
cores can occur along a single larger feature. Aggregated results cannot
establish how many physical objects are present, identify ice or ships,
measure false alarms or justify automatic suppression. Phase 7.5 remains
the reference, rule 50 stays frozen and Phase 9D.2 stays closed.
