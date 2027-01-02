# Phase 9D.1 · What drove the Labrador winter review workload?

31 December 2026 · [Plan](PHASE9D1_WINTER_PLAN.md) · [Grouped results](evidence/phase9d1_winter.json)

**Two windows on one pass accounted for 76 of 115 existing peaks.**
Within that pass, 72 of 76 had a neighbour within 60 pixels. Elsewhere
only 10 of 39 did. The peaks often had bright cores in variable,
spatially structured radar backgrounds. Other priority peaks shared
much of that background pattern. These observations support investigating
clusters, but cannot identify what produced the returns.

**Keep Phase 7.5 as the reference and rule 50 frozen.** The
[previous workload result](PHASE9D1_EXTRA.md) stands. Phase 9D.2 remains
closed. No new scenes, reserve passes, previously examined centres or
sealed NL tests were used.

## Where the peaks occurred

All seven passes contributed. Fourteen of 26 windows contained existing
peaks, so the analysis retains 12 zero-count windows. The busiest window
had 41. Rows within each split partition the same sample. Do not add
counts across splits.

| Split | Windows | Water km² | Existing peaks | Peaks/km² |
| --- | ---: | ---: | ---: | ---: |
| All windows | 26 | 529.39 | 115 | 0.217 |
| Busiest pass | 2 | 41.25 | 76 | 1.842 |
| Other six passes | 24 | 488.13 | 39 | 0.080 |
| Three busiest windows | 3 | 61.93 | 86 | 1.389 |
| Other 23 windows | 23 | 467.46 | 29 | 0.062 |
| Offshore centres | 20 | 413.70 | 103 | 0.249 |
| Coastal centres | 6 | 115.69 | 12 | 0.104 |

The busiest pass contributed 66.1% of peaks from 7.8% of the water.
Omitting a single pass gives an existing-list rate of 0.080–0.294
peaks/km². The low end comes from dropping that pass after seeing its
count. It gives no basis to exclude the pass or declare the workload
limit met. Five peak locations were within 500 m of mapped land.

## How they entered the list

Of 2,056 Phase 7.5 water priority peaks, the existing margin row 2
companion kept 115. The separate rule 50 addition is excluded throughout.
The remaining 1,940 priority peaks form a comparison group. All 115
existing peaks were outside the smooth-water subset. The frozen cutoff
only applies to additions.

| Original path | Busiest pass | Other passes | Total | Below local HV threshold |
| --- | ---: | ---: | ---: | ---: |
| Both HH and HV | 54 | 28 | 82 | 60 |
| HH only | 21 | 5 | 26 | 26 |
| Supported HV | 1 | 6 | 7 | 0 |
| **Total** | **76** | **39** | **115** | **86** |

The last column and pass breakdown are a follow-up tabulation of the
same fixed measurements. The [initial trigger](../agents/hh_hv_candidates.py)
and the [local HV margin](../agents/phase75.py) use different thresholds.
A dual trigger can therefore have a negative HV margin. On the
[existing paths](../agents/phase9d1_misses.py), a dual peak needs a
3 × 3 HH contrast strictly above 8.293354823142675 dB. HH-only peaks
need at least 10 dB HH contrast, at least 0 dB HV contrast and at most
2 dB HV sector spread. Neither path requires a positive HV margin.
The supported HV path does. A negative margin is not a false-alarm label.

## What the surrounding radar looked like

The 115 peaks all had both kinds of same-window comparison. The water
grid contained 13,534 mapped water points. The table gives medians of
**peak minus same-window median**. Columns two through five use the
water grid. The last column compares with other priority peaks. Positive
values mean a higher measurement at the existing peaks. Units are dB
except for correlation.

| Measurement | All 115 | Over 500 m from land (110) | Without busiest pass (39) | Equal pass weight | Other priority comparison |
| --- | ---: | ---: | ---: | ---: | ---: |
| HH background | +2.01 | +2.03 | +0.70 | +0.76 | +0.30 |
| HV background | +0.66 | +0.63 | +0.28 | +0.35 | +0.10 |
| HH fine texture | +0.91 | +0.89 | +0.29 | +0.30 | +0.09 |
| HV fine texture | +0.23 | +0.21 | +0.11 | +0.11 | +0.05 |
| HH coarse texture | +1.13 | +1.10 | +0.33 | +0.33 | +0.13 |
| HV coarse texture | +0.38 | +0.36 | +0.25 | +0.17 | +0.04 |
| HH sector spread | +1.48 | +1.42 | +0.58 | +0.84 | +0.17 |
| HV sector spread | +0.62 | +0.54 | +0.40 | +0.55 | 0.00 |
| HH–HV correlation | +0.195 | +0.188 | +0.065 | +0.205 | +0.020 |

Removing nearshore peaks makes little difference. Removing the busiest
pass substantially reduces the HH differences, although they stay
positive. Across the 115 peaks, median HH fine texture was 3.82 dB
and median HH–HV correlation was 0.82. The small differences against
other priority peaks suggest that a variable background is common to
many detections in these windows.

**The cores also stand out locally.** Median 3 × 3 contrast was 10.08 dB
in HH and 5.92 dB in HV. Against the immediate 11 × 11 shell outside
the central 5 × 5, median core concentration was 6.49 and 4.33 dB,
respectively. Core mean power exceeded the local 99th percentile of
3 × 3 background means at 104 peaks in HH and 79 in HV, including
70 in both. Core contrast exceeded the other priority medians by
2.81 dB in HH and 2.90 dB in HV. These differences partly reflect the
admission rules. Bright, compact returns can occur together in clusters.

## Which whole windows were busy?

Across all 26 windows, the strongest descriptive rank association among
the nine background measurements was between existing peaks/km² and
median HV fine texture. Its Spearman correlation was +0.60, with a
range of +0.44 to +0.68 when omitting one pass. Median HV fine texture
was 2.24 dB in occupied windows and 2.11 dB in empty ones. HH–HV
correlation also rose with density (rank correlation +0.51). Average
brightness was less consistent. The associations of HH and HV background
level with density both changed sign across pass omissions. These
comparisons are exploratory and the windows are not independent.

## Recommendation

Review groups of neighbouring peaks alongside isolated examples before
changing detector behaviour. Check whether adjacent peaks correspond to
separate compact returns or several bright points along a larger feature.
Preserve every peak and its Phase 7.5 order. If a grouped review display
is tested later, measure reviewer effort and known-vessel retention
separately. These data do not justify suppressing clusters, discarding
winter passes or attributing detections to ice.

## How to read the measurements

The [diagnostic plan](PHASE9D1_WINTER_PLAN.md) was committed as
`a729dd4` after the original workload totals were known and before this
breakdown. We verified the [workload receipt](evidence/phase9d1_extra.json),
the private roster and saved measurements. The [offline replay](../agents/phase9d1_winter.py)
matched the calibrated pixel hash and complete ranking hash in every
one of the 26 windows. It checked the existing and added lists in the
original order. The full Phase 7.5 ranking remains the reference.

Each point uses a 61 × 61 pixel neighbourhood. The background excludes
the central 11 × 11 guard. Background level is the mean of linear radar
power after capping the top 1%, expressed in dB. Higher values mean
brighter returns. Fine texture measures pixel variability, and coarse
texture measures variability of 5 × 5 block means, both as half the
16th-to-84th percentile span in dB. Sector spread compares the brightest
and darkest of four sector medians. Cross-channel correlation measures
whether the same blocks are bright in HH and HV. It uses the 112 paired
block means in dB outside the central guard.

For each peak, subtract the median of the corresponding measurements
at mapped water grid points in its own window. The grid spacing is
200 m. It samples the whole supported window and can include locations
near detections. Repeat against the other water priority peaks in the
same window, excluding all companion peaks. Each comparison is paired
by window. A peak with no comparator contributes no difference.
The equal-pass check takes the median of within-pass median differences.
The far check excludes the five existing peaks within 500 m of land.
The busiest-pass check drops the entire highest-count pass. These are
separate checks.

The [summary code](../agents/phase9d1_winter_run.py) uses the original
geodesic core water areas. Within a pass, the disjoint 512 × 512 inputs
and 30-pixel margins keep centres from adjacent cores at least 61 pixels
apart. A neighbour here means another existing peak within 60 native
pixels in the same window. Proximity does not establish that two peaks
have a common source.

These are descriptive comparisons on exposed development passes.
Nearby backgrounds can overlap, neighbouring windows share a pass,
and detection selects bright cores. Water describes the centre of
each sample. Its background can extend over another surface. All
centres had nearby ice on the daily map. That map cannot identify
the surface at a peak. We have no independent labels for these returns.

## Reproduction

Run the first two checks on public evidence. The third command
additionally needs the authorized local archive, the private roster
and the recorded measurements. It decodes the 26 winter windows again.
The two development runs used different reader revisions. The second
reader explicitly loads the archived list of measurements. Their code
hashes differ, but all 26 window records matched exactly. The grouped
evidence binds the second revision.

```powershell
python -m agents.phase9d1_rule50 --verify
python -m agents.phase9d1_winter_run --verify
python -m agents.phase9d1_winter_run --local
```

For first-time reproduction from the archived workload in a separate
workspace, `python -m agents.phase9d1_winter` records the private
measurements once. Use the printed digest with
`python -m agents.phase9d1_winter_run --record MEASUREMENTS_SHA256`
only when the grouped evidence file does not yet exist.

To reproduce the follow-up admission table locally, tabulate the saved
measurements after checking the private digest.

```python
from collections import Counter
from agents import phase9d, phase9d1_winter as winter, phase9d1_winter_run as run
from agents.artifacts import digest

data = phase9d._load(winter.PRIVATE)
assert digest(data) == run.verify()["measurements_sha256"]
cases = [(w["block"], p) for w in data["windows"] for p in run.active(w)]
busy = Counter(b for b, p in cases).most_common(1)[0][0]
print(Counter((p["reason"], b == busy, p["margin"] < 0) for b, p in cases))
```

Contains modified Copernicus Sentinel data 2026, NOAA/NSIDC MASIE-NH
G02186 v1 ice context and shoreline data © OpenStreetMap contributors
under ODbL. See [data credits](OPEN_DATA.md).
