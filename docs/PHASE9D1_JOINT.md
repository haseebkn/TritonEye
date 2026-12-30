# Phase 9D.1 · Can HV margin and support recover the HH-only losses?

30 December 2026 · Development comparison on already opened data

**Keep the full Phase 7.5 review list.** Of 49 rows, 17 stayed within
the review limits, including the unchanged companion. None of those 17
recovered any of the three eligible extension matches. A more flexible
boundary using the same measurements also failed. Keep Phase 9D.2 on hold.

## What changed when support was added?

The [plan](PHASE9D1_JOINT_PLAN.md) was committed before the comparison,
after the [HH-only diagnosis](PHASE9D1_HH.md) informed the design.
Joint row 0 is the existing **margin row 2** companion. Rows 1–48
preserve it and add only priority peaks triggered by HH alone where the
only failed check was HH contrast. No setting changes the reference.

We replayed 88 earlier and 78 extension New England forecasts separately.
There were 36 and 31 windows for reported lengths of 5–24 m. In those
windows Phase 7.5 had at least one priority peak within 100 m of the
fractional forecast in 32 and 28 cases respectively. The 85% retention
targets therefore require 28 and 24 retained forecasts. Each counts
once. Every additional peak anywhere in those windows adds work, even
if another peak already retained the match.

| Joint row | Earlier retained | Extension retained | Earlier extra reviews (>250 m) | Extension extra reviews (>250 m) | Within NL limits |
| --- | ---: | ---: | ---: | ---: | --- |
| 0 · Unchanged | 27/32 | 21/28 | 0 (0) | 0 (0) | Yes |
| 33 · HH alone | 29/32 | 21/28 | 23 (16) | 8 (6) | No |
| 35 · HH and support | 29/32 | 21/28 | 10 (7) | 4 (3) | No |
| 41 · HH and margin | 29/32 | 21/28 | 8 (6) | 4 (3) | Yes |
| **43 · All three** | **29/32** | **21/28** | **8 (6)** | **4 (3)** | **Yes** |
| 28 · Looser HH, higher support | 29/32 | 22/28 | 7 (5) | 6 (3) | No |
| 6 · All three extension gains | 31/32 | 24/28 | 35 (24) | 29 (20) | No |

Rows 33, 35, 41 and 43 isolate the effect of the two HV checks at
the same 8 dB HH minimum. Row 43 requires an HV peak at least −3 dB
relative to its local threshold and at least 3 of the 9 central pixels
more than 3 dB above their HV background. Adding support to row 41
removed **one Labrador winter peak**. It changed neither sample's
retention nor its extra review count. With the baseline available,
neither the support-only nor the no-HV-check family improved on it
within budget. The margin-only and combined families gained equally
on the earlier sample.

Both earlier gains came from **one pass** in the 5–14 m band, moving
that band from 12/16 to 14/16. The 15–24 m band stayed at 15/16.
When carried unchanged to the extension, row 43 retained 4/8 and 17/20
respectively. It raised the distant count from 44 to 47 there and from
65 to 71 earlier. Distant peaks are unlabelled. Neither these counts nor
the NL review counts measure false alarms.

## Workload in the 24 opened NL windows

We verified the saved score and surface commitments, replaying cached
geolocation annotations with the frozen shoreline. Each column counts
all water peaks, including those near shore. The maximum is the last
integer count with a one-sided Poisson upper limit at most 0.1 peaks/km²
using tail 0.05/3 per stratum. There is no pooling across waters.

| Setting | Labrador winter | Coastal | Offshore |
| --- | ---: | ---: | ---: |
| Water area (km²) | 123.125 | 140.715 | 207.185 |
| **Maximum count** | **4** | **6** | **11** |
| Row 0 | 2 | 6 | 0 |
| Row 41 | 4 | 6 | 0 |
| Row 43 | 3 | 6 | 0 |
| Row 43 upper limit per km² | 0.0759 | 0.0976 | 0.0198 |
| Row 28 | 17 | 7 | 0 |
| Row 6 | 107 | 9 | 18 |

Even the grid row with the fewest total NL peaks among those recovering
one or more extension matches (28) exceeded two limits. Among rows reaching
24/28, the lowest total came from row 6. Its minimum margin was −6 dB
with at least one supporting pixel and no additional HH floor. It added
two matches in the 5–14 m band and one in the 15–24 m band. It exceeded
all three limits.

## Could different cutoffs change the answer?

We tested a broader class of rules using the eight eligible in-gate peaks
on missed forecasts. Five represented four earlier forecasts. Three
represented three extension forecasts. For each of the 256 subsets,
we counted every eligible peak at least as strong as **one complete**
selected peak on every specified measurement. Any rule under which
increasing those measurements cannot reverse acceptance must include
this union. The union itself is such a rule. Counting each forecast once
and each water peak once therefore gives exact attainable gains for this
class on the saved samples, including stepped boundaries.

| Measurements allowed after eligibility | Feasible gains (earlier, extension) | Minimum NL totals for all three extension gains, winter / coastal / offshore |
| --- | --- | --- |
| HV margin and support | (0, 0) | 54 / 8 / 9 |
| Also HH contrast | (0, 0), (1, 0), (2, 0), (3, 0) | 53 / 8 / 8 |

Even the three-measurement minimum requires **51 extra winter peaks and
two extra coastal peaks** with room for two and zero. Its upper limits
are 0.5750, 0.1173 and 0.0797 per km². Both minima also force at least
12 additional distant peaks earlier and 10 in the extension. This bound
holds only within the fixed eligibility group while preserving every
baseline decision. It does not cover new measurements, other eligibility
groups or rules that drop existing peaks.

## Stability and decision

| Selection on each sample | Earlier | Extension |
| --- | ---: | ---: |
| Best joint row across all families | 43 | 0 |
| Full retention | 29/32 (90.6%) | 21/28 (75.0%) |
| Reselect after holding out each pass | 27/32 (84.4%) | 21/28 (75.0%) |
| Contributing passes | 7 | 8 |
| Whole-pass bootstrap lower 95% bound | 68.4% | 64.9% |
| Fixed-row range after deleting one pass | 78.6–96.4% | 72.7–81.8% |
| Passes supplying gains | 1 | 0 |

Selection excluded the entire omitted pass from matches and distant
review counts, holding the NL screen fixed. The bootstrap used 10,000
whole-pass draws for the full choice. Both samples missed the held-out
85% requirement, the 75% bootstrap minimum and the three-pass repetition
requirement. These are development checks on reused samples. They provide
no adjustment for searching many rules, no independent confirmation and
no estimate of vessel recall or precision.

**Stop tuning these three minima for this group.** A useful next
development question is whether spatial structure outside the central
3 × 3 patch provides information beyond these measurements. Test any new
feature first on opened data against the same workload limits. No new
radar measurements were opened, no labels were added and no threshold
was deployed. The 53 reserve passes and both sealed NL tests remain closed.

## Reproduction

The [grouped evidence](evidence/phase9d1_joint.json) records every row,
all four length bands, workload limits, choices and bounds. The [comparison
code](../agents/phase9d1_joint.py) and [offline runner](../agents/phase9d1_joint_run.py)
are bound to it. Validate the public evidence with
`python -m agents.phase9d1_joint_run --verify`. With the original private
development cache, `python -m agents.phase9d1_joint_run --local` repeats
the comparison offline and checks the result against the recorded digest.
