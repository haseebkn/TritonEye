# Phase 9D.1 · Does a stronger HV return separate matches from winter peaks?

30 December 2026 · Third development comparison

**Keep Phase 7.5 as the reference. Independent testing remains on hold.**
The selected companion list retained **29 of 32 (90.6%)** small-vessel
priority matches, up from 24 in the [spatial comparison](PHASE9D1_SUPPORT.md).
It added one Labrador winter water peak and no coastal or offshore peaks.
Two checks failed. Retention fell to **27/32 (84.4%)** when each pass was
excluded from rule selection. The fixed rule's one-sided 95% bootstrap
lower bound was **68.4%**, below the required 75%.

## What the margin measures

HV margin is the power in dB at the radar component's peak pixel minus
the [Phase 7.5 threshold](../agents/phase75.py) at that location. A
positive margin means the return exceeds the threshold. The threshold
uses the window floor, local background, bright tail and variation between
surrounding sectors. It varies by peak. Two returns with the same power
can have different margins.

The [recorded plan](PHASE9D1_MARGIN_PLAN.md) preserved every peak from
the previous companion, support row 35. The selected **margin row 20**
then admitted additional peaks from **support row 85** in Phase 7.5 order.
These additions require at least three bright HV pixels in a 3 × 3 patch
and at most 1 dB spread across surrounding sectors.

| Additional trigger | Minimum HH contrast | Minimum HV contrast | Minimum HV margin |
| --- | ---: | ---: | ---: |
| HH only | 8 dB | 2 dB | −3 dB |
| Strong or supported HV only | 3 dB | 5 dB | +2 dB |

The contrast columns use 3 × 3 mean power relative to local background.
The margin column uses the peak pixel relative to a stricter threshold.
For an HH-triggered peak, the HV value can fall up to 3 dB below that
threshold and still supply supporting evidence. These conditions never
remove an existing row 35 peak or admit deferred or weak dual peaks.

## What changed on the same two samples

| Companion | 5–24 m retained | All sizes retained | Labrador winter | Coastal | Offshore |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior companion, margin row 0 | 24/32 | 71/81 | 2 | 6 | 0 |
| Add all of support row 85, margin row 7 | 29/32 | 76/81 | 34 | 8 | 0 |
| HH-only additions at −3 dB, row 18 | 26/32 | 73/81 | 3 | 6 | 0 |
| HV-only additions at +2 dB, row 2 | 27/32 | 74/81 | 2 | 6 | 0 |
| Both margin tests, row 20 | **29/32** | **76/81** | **3** | **6** | **0** |

The geographic columns count water peaks on the original 471.025 km²
of [Phase 9B](PHASE9B_RESULTS.md). Support row 85 by itself previously
retained 28 small-vessel matches. Its union with row 35 retained 29.
The margins reduced the combined water workload from 42 to nine while
preserving those 29 matches. Relative to row 35 alone, the gain was five
small-vessel matches at the cost of one additional candidate.

**HV-only additions.** Three previously missed forecasts had eligible
HV-only peaks. Their median best margin was **2.73 dB**. The 26 extra
winter HV-only peaks had median margin **0.69 dB** and occurred on five
of the six winter passes. A +2 dB minimum retained all three forecast
matches and excluded all 26 winter peaks and one extra coastal peak.
At +4 dB only one of the three matches survived.

**HH-only additions.** The −3 dB minimum kept both additional matches
and one of six extra winter peaks. It excluded the extra coastal peak.
At −6 dB both matches survived but all seven extra water peaks remained.
At 0 dB both matches disappeared. Small groups have no published median.

These observations concern two distinct samples. The forecasts come
from warm-season New England AIS tracks. The winter water peaks in
Labrador have no independent vessel labels. A removed peak could be a
real vessel. The study measures retention and workload. It cannot establish
NL vessel accuracy, actual false alarms or an ice classification.

## Why the promising result did not clear the development criteria

| Check | Required | Observed | Result |
| --- | ---: | ---: | --- |
| Retention using all development passes | ≥85% | 29/32 · 90.6% | Met |
| Pooled retention with selection repeated on the other passes | ≥85% | 27/32 · 84.4% | Missed |
| Fixed rule, one-sided 95% lower bound | ≥75% | 68.4% | Missed |
| Fixed rule, minimum retention after deleting one pass | ≥75% | 78.6% | Met |
| Adjusted upper density in each NL group | ≤0.1/km² | 0.0759 winter, 0.0976 coastal, 0.0198 offshore | Met |

The fixed rule gained five matches across four passes. At most two came
from one pass. When selection used six of the seven contributing passes,
six folds chose row 20. One chose row 2, the HV-only addition. In that
fold the two rules tied on training matches, so the lower water count
favored row 2. Both incremental HH-only matches occurred on the withheld
pass. That choice cost two held-out matches. The pooled count fell one
short of the 28 needed. NL windows stayed fixed in all folds.

For the fixed rule, the whole-pass bootstrap interval was 64.7–100%
with 10,000 draws and seed 20261230. Deleting a single pass without
reselecting gave 78.6–96.4%. The interval describes a rule chosen on
reused data. Neither it nor the seven folds provide independent validation.

| Reported length | Phase 7.5 priority matches | Previous companion | Margin row 20 |
| --- | ---: | ---: | ---: |
| 5–14 m | 16 | 12 | 14 |
| 15–24 m | 16 | 12 | 15 |
| 25–49 m | 25 | 23 | 23 |
| 50–400 m | 24 | 24 | 24 |

Each [9D forecast](PHASE9D_RESULTS.md) contributes at most one hit
within 100 m, including the boundary. Four of 36 small-vessel forecasts
and seven of 88 overall lacked priority hits. Row 20 matched 29/36
small-vessel forecasts and 76/88 overall. The two small length bands
remain individually underpowered. Proximity does not verify identity.

## Would finer cutoffs help?

Of 146 fixed rules, 76 met all three workload limits. Six of these also
retained at least 28 small-vessel matches. Three reached 29. Row 20
required nine water candidates, compared with ten for each of the other
two. Among additions without margin restrictions, the best eligible
choice retained 26 at ten water candidates.

The [ceiling diagnostic](PHASE9D1_MARGIN_PLAN.md#diagnostics) considered
any pair of inclusive minimum margins per starting list. Under the same
NL budgets, the most additional small-vessel matches possible were five
for support rows 85, 67 and 65, and four for row 71 and for the full
single-band pool. The unrestricted pool includes more competing water
peaks. It can therefore have a lower ceiling than a filtered pool.

**No finer pair of cutoffs can exceed 29/32 on these samples within
the five tested starting lists.** This bound concerns full-sample matches
only. The calculation permitted up to two extra winter peaks, zero coastal
and eleven offshore, using the original one-sided Poisson limits with
tail probability 0.05/3. It did not supply a rule for selection.

The remaining question is whether the two HH-only gains repeat across
passes. Keep row 20 as a development candidate. Avoid more threshold
searches on these windows. Any follow-up should specify how to check
pass-to-pass stability before collecting more evidence. Keep the 69
reserve orbits and both sealed NL test sets closed.

## Verification

The plan was recorded in `43b6d46` before examining margins. The
[analysis](../agents/phase9d1_margin.py) and [runner](../agents/phase9d1_margin_run.py)
verified the five starting lists and used the 112 saved rankings,
cached annotation XML and shoreline classes. The [aggregate report](evidence/phase9d1_margin.json)
contains every row, margin summaries, diagnostic ceilings and pass checks.
No radar measurements were read, no detector ran and no labels or
operational changes followed.

The first two commands use public files. The last requires the private
scores, rosters and cached geolocation inputs.

```powershell
python -m agents.phase9d1_margin_run --verify
python -m pytest -q tests/unit/test_phase9d1_margin.py
python -m agents.phase9d1_margin_run --local
```

A separate recount reproduced 584 size-band counts, 438 water counts,
all five margin profiles, selection by pass and uncertainty estimates.
Checking cutoffs at the water peak margins independently confirmed the
five retention ceilings calculated from forecast margins.

Canonical report SHA-256
`9b575ba9b192937f500f42f1870e2593a4f84a6456b05aed19a5a4431ea39f72`.

Derived from modified Copernicus Sentinel data, NOAA AccessAIS forecasts
and OpenStreetMap shoreline data © OpenStreetMap contributors under ODbL.
