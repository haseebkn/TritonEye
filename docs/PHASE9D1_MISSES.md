# Phase 9D.1 · Why seven small-vessel matches dropped out

30 December 2026 · [Investigation plan](PHASE9D1_MISSES_PLAN.md) ·
[Development sample](PHASE9D1_EXTENSION.md) · [Aggregate evidence](evidence/phase9d1_misses.json)

**Keep Phase 7.5 as the reference.** Each of the seven lost forecasts
had exactly one priority peak within 100 m, and each peak was already
within 50 m. The companion list (margin row 2) excluded all seven on
signal criteria. Even looking out to 250 m found no retained peak for
any of them. Widening the match radius would recover zero of the seven.

## First, the four losses at 5–14 m

Of 11 forecasts, eight had a Phase 7.5 priority match. Row 2 retained
four. The four losses came from four different satellite passes.

| Trigger at the priority peak | Lost forecasts | Why row 2 dropped them |
| --- | ---: | --- |
| HH only | 2 | Both fell below the 10 dB HH contrast minimum. Both met the HV contrast and background spread requirements. |
| Dual | 1 | HH contrast did not exceed the strict 8.293… dB cutoff. The single-band paths do not apply to a dual peak. |
| Supported HV | 1 | HH contrast, HV contrast and HV margin were all below their minima. The peak had adequate spatial support and background consistency. |

**All four fell short on HH contrast.** For three, that was the only
failed condition. The fourth would still fail two HV conditions if HH
contrast were ignored. The diagnostic extra HH path in row 20 also
excluded both HH-only peaks. One missed its 8 dB HH minimum alone.
The other also missed the HV support and margin requirements.

Three other 5–14 m forecasts had **no raw peak within 100 m**. They
never entered the priority-match denominator. No deferred peak was
present to recover there. A change to the companion list cannot supply
a peak that the detector never proposed.

## Then, the three losses at 15–24 m

All 20 forecasts had a priority match. Row 2 retained 17. The other
three came from two passes, both already represented among the
shorter-band losses. Each failed just one row 2 condition.

| Trigger | Lost forecasts | Why row 2 dropped them |
| --- | ---: | --- |
| HH only | 1 | HH contrast fell below 10 dB. |
| HH only | 1 | HV contrast fell below 0 dB despite enough HH contrast. |
| Supported HV | 1 | HH contrast fell below 3 dB. The other four checks passed. |

Both HH-only peaks failed three conditions on the additional row 20
path. Neither qualified there. Across both length bands the seven
losses occurred on four of eight contributing passes, with at most
three losses on one pass.

## What the filters measured

HH and HV are the two radar polarization channels. Contrast compares
mean power in the central 3 × 3 pixels with local background. HV margin
compares the peak pixel with the [Phase 7.5 threshold](../agents/phase75.py).
Support counts bright HV pixels in the patch. Spread measures the
variation between background sectors. The [fixed comparison](PHASE9D1_MARGIN.md)
uses different conditions for each trigger.

| Row 2 path | Required 3 × 3 contrast | Other requirements |
| --- | --- | --- |
| Dual | HH strictly above the [Phase 9A cutoff](../agents/phase9a.py) | Dual trigger |
| HH only | HH ≥ 10 dB and HV ≥ 0 dB | HV sector spread ≤ 2 dB |
| Strong or supported HV | HH ≥ 3 dB and HV ≥ 5 dB | At least 3 bright pixels, spread ≤ 1 dB and margin ≥ 2 dB |

HH contrast was the only failed condition for **five** of the seven
peaks. One failed HV contrast alone and one failed three conditions.
Neither support nor sector spread directly excluded a row 2 match.
These checks only apply on the paths shown above.

### Background and location checks

| Reported length | Median HV background, lost | Median HV background, retained | Row 2 matches within 50 m | Within 100 m |
| --- | ---: | ---: | ---: | ---: |
| 5–14 m | −29.13 dB | −29.49 dB | 3 | 4 |
| 15–24 m | −26.15 dB | −29.49 dB | 15 | 17 |

The shorter band had similar median backgrounds. The longer band had a
3.34 dB brighter median background among losses, based on only three
losses across two passes. This cannot establish a background effect.
Medians use the first in-gate priority peak in reference order. Five
retained forecasts had multiple nearby peaks. Every peak was checked
separately, so a later qualifying peak could retain a forecast.

## Why a broad relaxation is risky

The same 31 small-vessel windows contained 305 other priority peaks more
than 250 m from their respective forecasts. Row 2 retained 44 and
excluded 261. Of those excluded peaks, 192 shared the exact trigger
and set of failed row 2 conditions of a lost match.

| Trigger and failed conditions | Lost matches | Other excluded peaks beyond 250 m |
| --- | ---: | ---: |
| HH only · HH contrast | 3 | 38 |
| Dual · HH contrast | 1 | 13 |
| Supported HV · HH contrast | 1 | 0 |
| HH only · HV contrast | 1 | 1 |
| Supported HV · HH contrast, HV contrast and margin | 1 | 140 |

The last combination alone accounted for 140 of the 192 other peaks.
The counts describe review workload if entire failure patterns were
accepted. They do not predict the effect of a particular threshold
change. Distant peaks can include other vessels or clutter. No labels
establish their identity or the identity of the in-gate peaks.

## Decision

The [extension](PHASE9D1_EXTENSION.md) retained 21/28 (75%). Reaching
the 85% point target needs at least 24/28. Even recovering **both**
HV-triggered losses would reach only 23/28 (82.1%). A study confined
to that trigger cannot close the gap on this sample.

**Next, investigate the three HH-only losses that failed HH contrast
alone.** Compare their existing signal and spatial measurements with
the 38 other peaks sharing that pattern and with the earlier development
data. Establish whether there is a useful distinction before proposing
a change. The strict dual cutoff and the HH-only minimum serve different
paths. Changing one does not address the other. Any new rule needs its
own development plan and workload checks, including NL coastal windows.

Keep independent testing closed. No thresholds, reference rankings,
labels or models changed. All 53 reserve passes and both NL test sets
remain sealed. The analysis cannot measure regional accuracy, recall,
precision or false alarms.

## Reproduction

Commit `6033bc5` recorded the plan after the extension totals were known
and before inspection of the seven cases. The [runner](../agents/phase9d1_misses_run.py)
verifies the roster and all 78 saved scores, reproduces the earlier counts
and passes the 31 small-vessel windows to the [diagnostics](../agents/phase9d1_misses.py).
Every peak decision is checked against rows 0, 2 and 20. Distances use
the original fractional forecast, 10 m pixels and inclusive gates.
No measurement files or detector runs are required.

Run `python -m agents.phase9d1_misses_run --verify` for public checks.
With the original private roster and rankings, `--local` replays the
analysis. The `--record` mode writes the aggregate report and the
anonymous case worksheet locally. Only aggregates enter version control.

Derived from modified Copernicus Sentinel data and NOAA AccessAIS forecasts.
