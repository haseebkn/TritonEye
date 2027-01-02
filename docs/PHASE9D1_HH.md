# Phase 9D.1 · Three HH-only misses and 38 distant peaks

30 December 2026 · [Plan](PHASE9D1_HH_PLAN.md) · [Aggregate evidence](evidence/phase9d1_hh.json) · [Original losses](PHASE9D1_MISSES.md)

**Keep the 10 dB HH requirement unchanged.** Lowering it far enough
to recover all three matches would also admit at least 37 of the 38
comparison peaks. The existing companion list already retains 44 peaks
beyond 250 m in these windows. Its distant count would rise to at least
81, an increase of 84%. This measures potential review workload. The
distant peaks have no confirmed labels.

**HV margin is the most useful lead in this sample.** A missed match had
a higher margin than a distant peak in 91 of 114 comparisons. The groups
still overlap. The three cases alone cannot establish a new rule.

## How the groups were formed

All three cases were Phase 7.5 priority matches within 100 m of a
5–24 m AIS forecast lost by margin row 2. They had an HH-only trigger,
HV contrast of at least 0 dB and background spread at most 2 dB.
Their only failed check was HH contrast below 10 dB. The 38 comparison
peaks had the identical trigger and failure pattern and were strictly
more than 250 m from their respective forecasts. The intervening
annulus was excluded. No vessel identity is inferred from proximity.

The [extension](PHASE9D1_EXTENSION.md) supplied 31 windows. The three
cases came from three windows on three passes. The 38 distant peaks
came from 13 windows on six passes, with 19 from one pass. All three
case passes supplied comparisons. None of the three case windows did.
There were 34 same-pass pairs and no same-window pairs.

## What distinguished the cases?

The table compares each case against every distant peak. A percentage
is the share of pairs in which the case had a higher value, with ties
counting half. For spread the comparison favors lower values.
For background a higher value simply means brighter surroundings.
The last column repeats the same-pass comparison after dropping one
pass at a time from both groups.

| Measurement | Case median | Distant median | All 114 pairs | 34 same-pass pairs | Same-pass range after deletion |
| --- | ---: | ---: | ---: | ---: | ---: |
| HH contrast, 3 × 3 | 6.26 dB | 6.72 dB | 34.2% | 50.0% | 20.0–63.6% |
| HV contrast, 3 × 3 | 2.10 dB | 1.52 dB | 71.1% | 76.5% | 53.3–90.9% |
| HV contrast, 5 × 5 | 1.71 dB | 1.08 dB | 71.1% | 70.6% | 33.3–95.5% |
| HV concentration | 0.77 dB | 0.55 dB | 63.2% | 73.5% | 63.6–80.0% |
| HV support, out of nine pixels | 2 | 1 | 70.6% | 77.9% | 53.3–90.9% |
| **HV margin** | **−2.55 dB** | **−4.59 dB** | **79.8%** | **85.3%** | **80.0–87.1%** |
| HV background | −26.14 dB | −28.41 dB | 59.6% | 82.4% | 72.7–90.3% |
| HV sector spread | 0.52 dB | 0.50 dB | 60.5% | 64.7% | 50.0–73.3% |

HV margin is peak power relative to the local [Phase 7.5 threshold](../agents/phase75.py).
A negative margin means the peak is below that threshold. HV concentration
is the 3 × 3 contrast minus the 5 × 5 contrast. Support counts bright
pixels in the central 3 × 3 patch.

The case margins ranged from −3.93 to −1.75 dB. Distant margins ranged
from −10.02 to +0.03 dB. Within the same pass the case margin was higher
in 29 of 34 comparisons. Across all passes the share stayed between
76.3% and 84.3% after each deletion. The 114 pairs reuse the same three
cases and 38 distant peaks. These percentages are descriptive ranks.
They cannot establish detection probabilities.

## How much overlap remains?

The [existing extra HH path](PHASE9D1_MARGIN.md) in row 20 requires
HH contrast ≥ 8 dB, HV contrast ≥ 2 dB, support ≥ 3, margin ≥ −3 dB
and spread ≤ 1 dB. Only one of the three cases passed its four non-HH
checks. None passed all five. Eight distant peaks passed the four
non-HH checks and three passed all five.

| Distant peaks equalling or exceeding at least one case | All comparisons | Same pass |
| --- | ---: | ---: |
| On HH contrast alone | 37/38 | 17/34 |
| On all five measurements together | 7/38 | 1/34 |

Each distant peak counts once. All five comparisons must hold against
the same case, with lower spread preferred. A rule based only on those
five measurements that always favors stronger evidence must admit at
least seven of these peaks to recover all three cases. This is a lower
bound for that family of rules. It does not apply to new measurements
or establish a false-alarm rate.

## Earlier development data

The [earlier New England study](PHASE9D_RESULTS.md) is reported separately.
Its 36 small-vessel windows had 32 priority matches. Rows 0, 2 and 20
retained 24, 27 and 29, matching the [published comparison](PHASE9D1_MARGIN.md).

The same pattern identified **five nearby peaks on four lost forecasts**
across three passes, and 57 distant peaks in 17 windows across five
passes. One pass supplied 39 distant peaks. Row 20 kept two of the five
nearby peaks and six of the 57 distant ones. Relaxing HH alone enough
to include all five would include all 57 distant peaks.

HV margin favored the nearby peak in 86.7% of the 285 pairs and support
in 88.8%. Only two passes supplied both kinds of peaks. The same-pass
margin share was 92.7% across 82 pairs, but ranged from 25.0% to 96.2%
when omitting a pass. The direction is promising in pooled comparisons.
The same-pass result is fragile, and the earlier sample informed
development of the rules.

## Decision and verification

Keep Phase 7.5 as the reference and Phase 9D.2 closed. Row 2 still
retains 21/28 small-vessel matches in the extension. All three additional
matches would be needed for the 85% point target. None of the results
changes the existing list.

The next development question is whether HV margin and spatial support
together can distinguish plausible recoveries without a large increase
in review workload. Before changing any threshold, specify the comparison
on opened development data, account for whole passes and check the
existing NL coastal, offshore and winter workload limits. Preserve the
53 reserve passes and both NL test sets.

The [plan](PHASE9D1_HH_PLAN.md) was committed as `d9b768f` after the three
case measurements were known and before examining the distant values.
The [runner](../agents/phase9d1_hh_run.py) verifies both saved cohorts
and the [comparison](../agents/phase9d1_hh.py) uses unrounded values.
The aggregate evidence includes all eight features, ranges,
comparison counts and pass-deletion sensitivities for both cohorts.
A separate calculation from the saved JSON reproduced these results.

Run `python -m agents.phase9d1_hh_run --verify` for public checks.
With the original private rankings, `--local` reproduces the analysis
and `--record` also writes an anonymous local worksheet. No new radar
or AIS data, detector runs, training or labels were used.

Derived from modified Copernicus Sentinel data and NOAA AccessAIS forecasts.
