# Phase 9D.1 · Single-band development plan

30 December 2026 · Exploratory work after [Gate 2](PHASE9D_RESULTS.md).
The previous results informed this search. It cannot serve as independent
validation. Record the grid before comparing its members and report every row.

## Question

Can we recover enough of the 15 lost 5–24 m matches without increasing
review volume beyond the earlier [NL screen](PHASE9B_RESULTS.md)?
Eleven losses have an HH-only peak in the gate, including one with a weak
dual peak. Four have only HV triggers. Recovering all eleven would just
reach the 28/32 needed for 85%. A seventh coastal water peak would take
the conditional upper limit above 0.1/km².

## Inputs and rule

Use only the existing 88 Phase 9D and 24 Phase 9B saved rankings, their
rosters, cached 9B geolocation metadata and the frozen shoreline. Bind the
inputs to their published reports. Keep 9C, all 69 reserve passes, both
sealed NL test sets and all new measurements out of development.

Keep every Phase 9A strict peak. Add only Phase 7.5 priority peaks with
a single-band trigger. Preserve the original order. A peak may show
elevated mean power in the other band even when it did not trigger there.
Use the saved 3 × 3 core contrasts in dB. Both minima must be met, including
equality. Keep weak dual and deferred peaks off the companion list.

| Eligible reason | HH minimum options | HV minimum options |
| --- | --- | --- |
| HH only | 6, 8, 10 | 0, 2, 4 |
| Strong or supported HV | 0, 3, 6 | 3, 5, 7 |

Nine choices plus off per path give 100 pairs including strict alone.
Try the listed HH thresholds in ascending order, then HV within HH,
with off first and the HH-only path as the outer loop. Separately show
adding all HH-only, all eligible HV-only and both. Exclude these three
unfiltered comparisons from selection. No position, label, length,
season, pass identity, shoreline distance or AIS information enters a rule.

## Selection and checks

1. Count every selected 9B water peak, including nearshore peaks. Require
   the same adjusted Poisson upper limit of at most 0.1/km² in each of
   Labrador winter, coastal and offshore using the original water areas.
   Repeated comparisons invalidate a confirmatory interpretation.
2. Among eligible grid rows maximize 5–24 m retained priority matches,
   then minimize total water peaks, then active paths, then take the first
   grid row. Each forecast counts at most once inside the inclusive 100 m
   gate. Also report overall retention and all four size bands.
3. Repeat the selection leaving out each contributing small-vessel pass
   in turn. Pool held-out matches once per forecast. Keep the 9B sample
   fixed throughout. Report selection stability and the full-data choice's
   whole-pass bootstrap lower bound and deletion range using the 9D method.
4. Continue development if either full or held-out retention is below 85%,
   or the full choice's 95% lower bound or minimum deletion rate is missing
   or below 75%. Even a favorable result would require a new protocol,
   chance controls and independent evaluation before any promotion.

Do not tune further within this comparison. Keep Phase 7.5 available in
full. No acquisition, model training, operational changes or new labels.
