# Phase 9D.1 · Sixteen additional development passes

30 December 2026 · New England development data only. Phase 7.5 remains
the reference. Independent testing stays closed.

**Keep Phase 7.5 as the reference.** The HV-only rule recovered
one 5–24 m match on each of three passes, raising retention from 18/28
to **21/28 (75.0%)**. It met the repetition check and missed all three
retention targets. The extra HH path did not recover another forecast.
All 78 windows scored successfully.

## Allocation and exposure

The [plan](PHASE9D1_EXTENSION_PLAN.md) was committed as `1cec5e9`
before drawing any passes. The [allocation](evidence/phase9d1_extension_allocation.json)
takes the first 16 of 56 April–September reserve passes in the original
hash order. The 16 dates are distinct and disjoint from the original
study. All 16 are permanently assigned to development, including seven
that supplied no eligible radar windows. No replacements were drawn.

**53 passes remain sealed**, 40 from April–September and 13 from
October–March. Future sampling must start from the private partition
matching the updated reserve commitment. The
[original 69-pass freeze](PHASE9D_FREEZE.md) is historical. Neither NL
test set was opened.

All 16 passes cleared the prior-use inventory, original radar metadata
checks and NOAA AIS extraction. The inventory included the existing
read-only supplement for 91 protected directories. The 16 compressed
daily files totalled 4.28 GB. Only local time and area extracts were
retained. The screen found 125 stable tracks, 110 isolated candidates before
shoreline filtering and 98 qualified candidates. Excluding 13 candidates
linked to transmitters used in the original study left 85. The original
greedy selection removed five further duplicates and two spacing conflicts.

The [frozen roster commitment](evidence/phase9d1_extension_freeze.json)
covers **78 distinct transmitters on nine passes**. The 31 forecasts
reporting lengths of 5–24 m span eight passes. An offline replay
reproduced the roster and the exact 346 compressed HH/HV ranges
(291,956,208 bytes) across 20 products before any measurement access.
All 346 ranges passed receipt and content checks. The exposure records
cover the full storage footprints, including
pixels outside the 512 × 512 crops. Keep these footprints out of future
independent samples.

## How to read the comparison

Each forecast counts once per list if a peak falls within 100 m of the
fractional forecast, including the boundary. Retention divides the number
of forecasts matched by a companion list by those matched by the full
Phase 7.5 priority list. The lengths come from AIS. Proximity alone cannot
confirm a vessel's identity. This comparison cannot estimate NL
accuracy, recall, precision or false-alarm density.

The [fixed rules](PHASE9D1_MARGIN.md) keep the prior companion (row 0),
add qualifying HV-only peaks (row 2, the candidate), then add qualifying
HH-only peaks (row 20, diagnostic only). The original priority list remains
available. No thresholds were refitted and the earlier study is separate.

## New development cohort

| Reported length | Planned | Failed | Scored | Phase 7.5 matches | Row 0 | Row 2 | Row 20 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5–14 m | 11 | 0 | 11 | 8 | 4 | 4 | 4 |
| 15–24 m | 20 | 0 | 20 | 20 | 14 | 17 | 17 |
| 25–49 m | 22 | 0 | 22 | 22 | 21 | 22 | 22 |
| 50 m and over | 25 | 0 | 25 | 23 | 23 | 23 | 23 |
| **5–24 m** | 31 | 0 | 31 | 28 | 18 | 21 | 21 |
| **All lengths** | 78 | 0 | 78 | 73 | 62 | 66 | 66 |

## Retention for 5–24 m forecasts

The denominator is the 28 priority matches across 8 contributing passes.
The intervals resample whole passes 10,000 times with seed 20261230.
The final column shows the minimum and maximum after dropping one pass at a time.

| List | Retained | Rate | Bootstrap 95% interval | One-sided 95% lower bound | Leave one pass out |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior companion, row 0 | 18/28 | 64.3% | 56.7% to 77.8% | 57.6% | 61.5% to 68.2% |
| HV addition, row 2 | 21/28 | 75.0% | 63.2% to 90.0% | 64.9% | 72.7% to 81.8% |
| HV and HH additions, row 20 | 21/28 | 75.0% | 63.2% to 90.0% | 64.9% | 72.7% to 81.8% |

The descriptive targets are 85% retention, a 75% lower bound and a
75% minimum after deleting one pass. The repetition check requires gains
on at least three passes with no pass supplying more than half.

| Added path | Extra forecasts | Passes with gains | Largest contribution | Passes with opportunities | Repetition |
| --- | ---: | ---: | ---: | ---: | --- |
| HV over row 0 | 3 | 3 | 1 | 4 | repeats |
| HH over row 2 | 0 | 0 | 0 | 3 | did not repeat |

An opportunity means a forecast missed by the preceding list had a
nearby priority peak from the relevant trigger family before applying
the added filters. Fewer than three such passes cannot test repetition.

## Decision and next investigation

The cohort exceeds both minimums of 20 matches and five passes. At this
denominator, 24 retained matches would clear the 85% point target.
Row 2 fell three short. Its one-sided lower bound was 64.9%, and its
worst result after omitting a pass was 72.7%. Even the best deletion
result (81.8%) missed the point target. The shortfall persists when
any one contributing pass is removed.

The [earlier development study](PHASE9D1_PASSES.md) saw three HV gains
on three passes and two extra HH gains on a single pass. Here, all
three small-vessel HV gains came from the 15–24 m band. The 5–14 m band
retained only four of eight priority matches under every rule. This
small denominator limits conclusions about that band.

Keep row 2 for diagnosis and leave row 20 aside. Review the seven
unretained 5–24 m priority matches using the saved rankings, beginning
with the four in the shortest band. Separate them from the three
forecasts that had no Phase 7.5 match. Any further rule change needs
a new development plan. Keep the remaining reserve and both NL test
sets closed.

## Verification

The [allocation code](../agents/phase9d1_extension.py),
[roster checks](../agents/phase9d1_extension_freeze.py) and
[fixed comparison](../agents/phase9d1_extension_run.py) were committed
with the freeze in `992d430`. The [aggregate evidence](evidence/phase9d1_extension_results.json)
includes the acquisition and score commitments. A separate recount from
saved peak features reproduced the list counts, gain distribution and
pass-level uncertainty estimates.

Run `python -m agents.phase9d1_extension_run --verify` to check the public
evidence. With the original private cache, `python -m agents.phase9d1_extension_run --local`
verifies content hashes, calibration and list counts offline using the
saved rankings. Both commands leave the detector and reserve untouched.

Derived from modified Copernicus Sentinel data, NOAA AccessAIS forecasts
and OpenStreetMap shoreline data © OpenStreetMap contributors under ODbL.
