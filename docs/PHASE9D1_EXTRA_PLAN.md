# Phase 9D.1 · Additional Labrador winter and offshore workload protocol

31 December 2026 · Offline development validation of [frozen rule 50](PHASE9D1_RULE50_FREEZE.md)

## Boundaries

Use previously acquired compressed HH/HV tiles only. No network calls,
new scenes or byte ranges, test or reserve passes, outside labels,
training, reader packets or threshold selection. Keep the entire Phase 7.5
ranking as the reference. Require the rule 50 receipt from commit
`205ec2a`. Apply its exact strict comparison and retain all margin row 2
peaks everywhere. Stop on any commitment mismatch.

This is a separate development protocol. It does not modify or rerun the
Phase 9B test, reopen the Phase 8G review, or provide independent evidence.
The passes are exposed and the original 9B centres informed the cutoff.
Never count an old 9B window again or pool the historical area into these
checks. Do not use the Phase 7 visits to fill a gap.

## Freeze without radar measurements

Use the six February Labrador and ten late-season offshore parent passes
from Phase 9B and the four unassigned February Labrador passes from
8G-D. Exclude the eight regional transfer windows entirely. Verify the
original plans, metadata, registration, identity, shoreline and storage
footprints. Enumerate complete 512 × 512 squares from the upper left of
each common HH/HV tile rectangle in steps of 512. Reject any overlap
with the entire original 512 input or the 572 context on 8G-D. No shifts,
padding, replacements or exceptions. All new reads must fit the two
existing tile lists. These are additional windows on known passes.

Use centres at pixel (256, 256), the original date, native geolocation
and EPSG:3347 distance to the pinned shoreline. Retain the parent Labrador
winter sampling neighbourhoods, including those at the edge of the
original search grid. Require the study polygon and centre clearance
over 500 m in winter and over 4 km offshore. Require positive mapped
core area. Use three separate reporting groups.

1. **Labrador winter.** Additional February windows with nearby mapped
   ice at their own centres. Recheck the daily MASIE map using the
   3.7 km search plus one cell diagonal. A map cell cannot label a peak.
2. **Offshore.** Additional late-season Phase 9B windows with offshore
   centres. The calendar is an open-water proxy.
3. **Previously examined winter centres.** Report the four 8G-D
   unassigned central 512 inputs separately as a diagnostic. Use the
   original crop, verify the prior calibrated pixel hash on the 572
   context, and count only the central 452 support. These centres were
   previously used for development and cannot rescue the primary groups.

Hash the private roster, including every planned core area, before
decoding. Commit the protocol, public sample totals, code and input
bindings, excluding identifiers, coordinates, imagery and per-pass
counts. Confirm the same roster at replay. The owner authorized this
additional validation on the frozen rule. No new acquisition is involved.

## Counting and interpretation

Compute geodesic water area after subtracting mapped land from each
452 × 452 core. Measure smooth exposure before interpreting counts.
Use the [previous method](PHASE9D1_RULE50.md) with the same 200 m grid,
local water mask and area weighting. At every peak use its actual HH
texture. Check the full Phase 7.5 ranking, the prior companion and all
rule 50 additions. Classify mapped land separately. Include every water
peak including shoreline ties, nearshore, ice, infrastructure and possible
vessels. Keep the two lists on identical support. No score or threshold
may influence selection. Retain failed windows in the planned coverage
denominator without imputing zero counts.

For each group separately report total and smooth water, baseline and
added peaks, observed density and the one-sided Poisson upper limit using
tail 0.05/3. The 0.1 candidates/km² screen applies on **both** domains.
Smooth counts include baseline peaks only where smooth and all additions.
Use sums of areas across visits. Require at least 90% processing coverage
and five contributing blocks for each domain. Report insufficient exposure
when even zero peaks cannot clear the limit. A positive count needs more
area. Give the extra area conditional on no more peaks, without treating
that as a stopping rule.

Link windows transitively by common orbit or proximity of centres within
50 km. Keep blocks fixed through failures. Repeat the observed rates and
upper limits omitting whole blocks and use the historical 10,000 paired
block draws (seed 20261230, two-sided alpha 2 × 0.05/3). Flag a deletion
rate or available bootstrap upper endpoint above 0.1. Also show whether
every deletion still clears the conditional upper limit. Do not treat a
degenerate bootstrap as zero uncertainty. Conditional limits assume a
common independent Poisson process, which clustering may violate.
Report the effect of removing any one parent and how concentrated the
additions are. No outcome estimates precision, recall, false alarms or
vessel identity, promotes a rule or opens Phase 9D.2.
