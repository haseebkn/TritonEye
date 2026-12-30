# Phase 9D.1 · Does the surrounding radar image help?

30 December 2026 · Development comparison on already opened data

**Yes, but it is not ready to test.** How rough the water looks around a
peak is the first measurement to recover HH-only losses in both New
England samples within the limits. A rule chosen on the earlier sample
recovered all three extension matches it needed, lifting retention from
21/28 to **24/28 (85.7%)** within the NL review limits. The cutoff is
fragile, though, and the NL windows contain too little calm winter and
offshore water to show that the review workload stays acceptable. Keep
Phase 7.5 as the reference and Phase 9D.2 closed.

## What was measured

The [plan](PHASE9D1_STRUCTURE_PLAN.md) was committed before any new
measurement. We rebuilt all 190 development windows from cached radar
tiles. Each matched its recorded pixel hash, and all 3,179 priority peaks
reproduced their saved values to within 10⁻¹⁴ dB. Nine new measurements
describe the 610 m square around each peak, in three kinds:

- **Concentration.** Is the signal compact, or spread over the central
  11 × 11 pixels?
- **Prominence.** Does the peak stand out from other bright spots nearby?
- **Texture.** How uneven is the background, pixel by pixel (fine), across
  50 m blocks (coarse) and between sides (HH spread)?

As before, the starting point is margin row 2, and only HH-only peaks
that failed solely on HH contrast can be added.

## Signal concentration did not help

No rule using HH or HV concentration recovered an extension match within
the NL limits. The exact bound shows that no cutoffs on the two together
could. Recovering all three would add at least 36 winter and two coastal
peaks, with room for two and none. Bright speckle is as compact as a
small vessel at this resolution, so this is not surprising.

HV prominence separated the cases best. A missed match beat a distant
peak on the same pass in 94% of comparisons earlier and 82% in the
extension. That is weaker evidence than it looks. With nine measurements
and so few cases, random labels did at least as well in 6% and 36% of
draws. It recovered at most one extension match within the limits.

## Background texture did

For each rule the cutoff came only from the NL windows, as the loosest
value that stayed within the review limits. No forecast influenced it.
Selecting on either sample then chose the same rule out of 432.

**Rule 50** adds an HH-only peak when its HV margin is at least −6 dB, at
least one central pixel is bright in HV, and the HH background is
almost as smooth as plain radar speckle.

| 5–24 m matches | Phase 7.5 | Row 2 | Row 2 + rule 50 | Held-out reselection | Random labels do as well |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier sample | 32 | 27 (84.4%) | **31 (96.9%)** | 30/32 (93.8%) | 2.2% |
| Extension | 28 | 21 (75.0%) | **24 (85.7%)** | 23/28 (82.1%) | 0.8% |

The last column repeats the whole selection and transfer with case labels
shuffled within each pass. Gains came from three passes in each sample.
Earlier, all four were in the 5–14 m band. In the extension, two were in
that band and one in the 15–24 m band. All seven rules reaching both
targets used HH texture, four fine and three coarse.

The smooth-water condition also removed work on the same passes. The
starting filter alone would add 24 distant peaks earlier and 20 in the
extension. Rule 50 added nine in each and kept every match.

The earlier sample passed all five screens. The extension passed four and
missed the 85% held-out screen by one match.

## Why it is not ready

**1. Two of three NL waters are not shown to be safe.** Rule 50 can only
act where the water is smooth. After seeing it selected, we [fixed a
follow-up check](../agents/phase9d1_structure_check.py) and committed it
before running. It mapped the texture every 200 m and applied the same
0.1 peaks/km² limit to smooth water alone. Even an empty list needs
40.9 km² to meet that limit.

| NL water | Smooth water | Area | Peaks there, row 2 + added | Upper limit per km² | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| Coastal | 56% | 78.1 km² | 0 + 0 | 0.052 | Passes |
| Offshore | 21% | 43.2 km² | 0 + 1 | 0.140 | Not shown |
| Labrador winter | 11% | 13.6 km² | 0 + 0 | 0.300 | Too little water to test |

Most of the apparent winter success comes from the rule being switched
off there. It would also recover few vessels in that water.

**2. The cutoff rests on one coastal peak.** Only three coastal peaks
passed the starting filter, and the smoothest of them set the cutoff.
Refitting without each NL window in turn admitted one coastal peak, where
the limit leaves room for none.

**3. Small shifts undo it.** Tightening the cutoff by 0.05 dB kept 3/4
earlier and 3/3 extension gains. Tightening it by 0.10 dB kept 1/4 and 0/3.

**4. New England work rose too.** Distant peaks went from 65 to 74 earlier
and from 44 to 53 in the extension. Dividing by the whole window core, the
upper limits rose from 0.115 to 0.129 and from 0.095 to 0.112 per km².
Core area includes any land, so these are lower bounds. Some of
these peaks may be real vessels. None is labelled.

## Other results

- **Stronger peaks show the same direction.** Peaks near retained matches
  stood out from their surroundings in HH more than distant row 2 peaks on
  the same pass, in 73.5% of comparisons in both samples. Random labels
  matched the best of nine measurements in 1.2% and 4.2% of draws.
- **Combining everything proves nothing.** With all nine measurements some
  rule recovers every match within the limits, but the same was true for
  every one of 10,000 random labelings. Texture alone did so in 89%. Do
  not search larger combinations on these samples.

## Decision

The plan's condition for carrying structure forward is met. The condition
for an independent test is not, because the extension failed one screen,
and the follow-up check does not support one either.

**Next, freeze rule 50 with its present cutoff and count its peaks on the
117 water-sampled windows from [Phase 7](PHASE7.md).** They are already
open, include winter water and played no part in setting this rule. They
come from ten anchors, so count by site. First measure how much smooth
water they hold. If winter or offshore still falls short, that sets how
much new NL water a workload test needs. Do not retune the cutoff, and
keep the 53 reserve passes and both sealed NL tests closed.

All samples here have been examined before. These results do not estimate
vessel recall, precision or false alarms.

## Reproduction

The [comparison](evidence/phase9d1_structure.json) and [follow-up
check](evidence/phase9d1_structure_check.json) hold grouped results only.
The [measurements and analysis](../agents/phase9d1_structure.py) and
[runner](../agents/phase9d1_structure_run.py) are bound to them by hash.
A separate script that does not import them rebuilt the texture values
from pixels and reproduced rule 50's counts in both samples.

```powershell
python -m agents.phase9d1_structure_run --verify
python -m agents.phase9d1_structure_check --verify
python -m agents.phase9d1_structure_run --pixels   # needs the private cache
```

Derived from modified Copernicus Sentinel data, NOAA AccessAIS forecasts
and OpenStreetMap shoreline data © OpenStreetMap contributors under ODbL.
