# Phase 9D.1 · HV margin comparison plan

30 December 2026 · Development only, after the
[spatial comparison](PHASE9D1_SUPPORT.md). Record this plan before
examining the new margin distributions. The earlier results informed
the design. Reuse the 88 opened New England forecasts and 24 opened NL
windows only. Verify the existing rosters, saved rankings, geolocation
XML, shoreline classes and public reports. Exclude Phase 9C, the 69 reserve
passes and both sealed NL tests. No measurements, detector runs, training,
labels, alerts or independent testing.

## Question

Can a higher HV peak relative to its local threshold distinguish missed
5–24 m matches from the extra winter water peaks? **Phase 7.5 remains
the reference.** Preserve the prior development companion (support row
35) including every Phase 9A strict peak. This retains 24/32 matches and
eight water peaks. At least four more matches are needed for 85%.

Use the saved Phase 7.5 HV margin in dB. The
[ranking code](../agents/phase75.py) subtracts the local threshold from
the HV value at the component peak. The threshold is the largest of the
window floor plus 6 dB, capped local background plus 6 dB and local
99th percentile plus 2 dB, plus half the sector spread capped at 2 dB.
Thus margin incorporates background variability. HH-only triggers can
have negative HV margins. Eligible HV-only triggers already require
nonnegative margin and, below 4 dB, spatial support.

## Fixed rules

Keep the existing companion unconditionally. In Phase 7.5 order consider
only additional HH-only or strong/supported HV-only peaks. Exclude weak
dual and deferred peaks. Use one of these starting lists for additions,
in order, all indexed from zero in the previous comparison.

| Starting list | Reason |
| --- | --- |
| 85 | Smallest prior water count at or above 85% retention |
| 67 | Same contrast minima, with spread up to 2 dB |
| 71 | Same contrast minima, with spread up to 0.5 dB |
| 65 | Same contrast minima without spatial conditions |
| All single-band priority peaks | Check whether earlier contrast minima excluded useful returns |

Apply separate minimum margins to the additions. For HH-only use off,
unrestricted, −6, −3 or 0 dB. For HV-only use off, unrestricted, 2, 4,
6 or 8 dB. Off disables that path. Unrestricted keeps every eligible
addition on it. Boundaries are inclusive. Enumerate the prior companion
once at index zero, then each list with HH outermost and HV fastest,
skipping both off. Report all 146 rows. No AIS, location, season, pass
or land information enters any rule.

## Evaluation

- Count each forecast at most once within the inclusive 100 m gate.
  Use Phase 7.5 priority matches as denominators by reported length,
  combined below 25 m and overall. Count every selected water peak
  including nearshore peaks in each Phase 9B stratum. Use the original
  areas and adjusted one-sided Poisson upper limits with tail 0.05/3.
  Require at most 0.1 candidates/km² separately in Labrador winter,
  coastal and offshore water. These are development screens on reused
  samples. No inference about true false alarms follows.
- Among rows within all three limits maximize small-vessel retention,
  then minimize total water peaks, then enabled addition paths, then
  row index. Compare unrestricted additions, HH-only filtering with
  HV disabled, HV-only filtering with HH disabled and the full search.
  Include row zero as fallback. Repeat full selection excluding each
  contributing small-vessel pass with NL held fixed. Pool held-out hits,
  record choices and describe concentration of gains by pass.
- Reuse the Phase 9D whole-pass bootstrap and deletion range. Require
  at least 85% full and held-out retention, with the one-sided 95% lower
  bound and minimum deletion rate available and both at least 75%.
  Even a favorable result leads only to protocol review.

## Diagnostics

For each starting list describe the extra peaks by trigger family.
Compare margins for the missed small-vessel forecasts with margins on
the NL water peaks by stratum. Use the highest eligible margin per
missed forecast and family, and every additional water peak. Report
counts surviving each minimum, medians for groups with at least three
observations and the number of winter passes with additions. Families
may overlap on a forecast. Check the previous starting lists before
adding row 35, as the union may change their totals.

As a diagnostic only, compute the greatest possible retention for each
starting list under the same budgets with any two inclusive minimum
margins. It suffices to check off and each distinct missed forecast's
highest eligible margin for that family. Any other cutoff can tighten
to the weakest accepted forecast maximum, or disable that family,
without losing a forecast or adding water peaks. Evaluate both families
jointly, counting their union. Publish only the ceiling, never choose
from these data-derived cutoffs. Stop after this comparison.
