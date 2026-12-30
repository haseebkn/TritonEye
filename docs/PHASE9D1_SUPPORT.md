# Phase 9D.1 · Local radar structure and small-vessel retention

30 December 2026 · Second development comparison

**Keep Phase 7.5 as the reference and hold independent testing.** Limiting
HV background variation recovered seven additional 5–24 m matches on the
opened New England passes. The companion list retained **24 of 32 (75%)**,
four short of the 28 needed. It kept the same eight water candidates as
the Phase 9A strict list on the previously examined NL windows.

## What changed

The [first comparison](PHASE9D1.md) found a useful starting point in row
70. Adding HH-only peaks with HH contrast of at least 10 dB and HV contrast
of at least 0 dB recovered seven small-vessel matches. It also added two
coastal water peaks, enough to exceed the coastal limit.

The new comparison measured how much median HV power varied across four
sectors around each peak. **Row 35** kept the original strict list and
allowed those HH-only additions where the difference between the brightest
and dimmest sectors was at most **2 dB**. This excluded both extra coastal
peaks while preserving all seven gains. The spread condition applies
only to additions. The original Phase 7.5 ranking remains intact.

| Comparison on the same windows | 5–24 m matches | All sizes | Labrador winter peaks | Coastal peaks | Offshore peaks | Meets all NL limits |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Strict baseline | 17/32 | 63/81 | 2 | 6 | 0 | Yes |
| Row 33 · earlier row 70 unchanged | 24/32 | 71/81 | 2 | 8 | 0 | No |
| Row 34 · add a concentration requirement | 18/32 | 64/81 | 2 | 6 | 0 | Yes |
| Row 35 · limit background spread | 24/32 | 71/81 | 2 | 6 | 0 | Yes |
| Row 85 · fewest water peaks at ≥85% retention | 28/32 | 75/81 | 34 | 8 | 0 | No |

Of the 129 rows, 57 met all three density limits. The 18 rows reaching
85% small-vessel retention each exceeded **both** the coastal and Labrador
winter limits. Even the shortest of those lists contained 42 water peaks.
Rows 35, 37, 43 and 45 tied on retention and water counts.
The recorded preference for fewer conditions and then earlier row order
selected 35. A 1 dB cap also retained 24 matches. Tightening to 0.5 dB
retained just 19. The data cannot establish that 2 dB is optimal.

## Why counting bright pixels fell short

The [plan](PHASE9D1_SUPPORT_PLAN.md) separated three HV measurements.
Support counts bright pixels in a 3 × 3 patch. Concentration compares
mean power in that patch with the wider 5 × 5 patch. Spread describes
the surrounding background. The measurements are spatial, all from a
single observation.

- **Support.** No support-only addition met all the NL limits. Even if we
  could choose any minimum separately for HH-only and HV-only triggers,
  support alone could retain at most 17/32 at each of the four starting
  rules while excluding every extra coastal peak. For each potentially
  recovered peak, at least one extra coastal peak in its trigger family
  had equal or greater support.
- **Concentration.** Requiring 1 dB more contrast in the smaller core
  removed both extra coastal peaks from the earlier row 70 but kept one
  of the seven gains. Combining support and concentration without spread
  did no better on the tested grid.
- **Spread.** Background variation separated the earlier row 70 gains
  from its two extra coastal peaks. The same pattern was less useful
  for controlling winter workload under the more permissive rules.

For example, the earlier row 55 added 12 small-vessel matches, six
coastal water peaks and 48 winter water peaks. Its HH-only additions
show how the surroundings differed.

| HH-only additions to earlier row 55 | Peaks | Median bright pixels of 9 | Median concentration | Median spread |
| --- | ---: | ---: | ---: | ---: |
| In range of previously lost 5–24 m forecasts | 9 | 5 | 0.80 dB | 0.53 dB |
| Coastal water | 4 | 4.5 | 0.69 dB | 5.34 dB |
| Labrador winter water | 11 | 4 | 0.61 dB | 0.92 dB |

The other 37 winter additions were HV-only. Their median support was nine
pixels and median spread was 0.79 dB. The three HV-only peaks near lost
forecasts also had median support of nine, with median spread of 0.34 dB.
These small groups offer little evidence that support distinguishes these
returns. The feature summaries count peaks. Retention counts each forecast
once, even with several peaks inside the gate.

### How far could these features go?

The following ceilings allow any filter that favors greater support,
greater concentration and lower spread, separately by trigger family.
If a coastal peak matches or beats a forecast peak on every allowed
measurement, accepting the latter also accepts the former. Six existing
coastal peaks exhaust the budget, so a lost forecast needs at least one
peak free of that conflict. The calculation ignores winter and offshore
limits and allows thresholds outside the grid. It gives an optimistic
bound for each fixed starting rule, never a proposed filter.

| Earlier row | Support | Concentration | Both spatial measures | Spread | All three |
| --- | ---: | ---: | ---: | ---: | ---: |
| 90 | 17 | 19 | 19 | 19 | 19 |
| 70 | 17 | 20 | 22 | 24 | 24 |
| 55 | 17 | 23 | 25 | 29 | 29 |
| 25 | 17 | 18 | 18 | 20 | 23 |

Only row 55 has a coastal ceiling reaching 28 of 32. Its winter burden
remains substantial. With a 0.5 dB spread cap, row 71 removed all six
extra coastal peaks but still listed 12 winter peaks and retained 23/32.

## Retention, uncertainty and limits

| Reported AIS length | Phase 7.5 priority matches | Strict | Row 35 | Gain |
| --- | ---: | ---: | ---: | ---: |
| 5–14 m | 16 | 7 | 12 | 5 |
| 15–24 m | 16 | 10 | 12 | 2 |
| 25–49 m | 25 | 22 | 23 | 1 |
| 50–400 m | 24 | 24 | 24 | 0 |

The [9D sample](PHASE9D_RESULTS.md) has 88 forecasts. Four of 36 below
25 m already lacked a priority hit. The selected companion matched 24/36
of all small-vessel forecasts and retained 24/32 of the priority matches
within the inclusive 100 m gate. The two smaller length bands individually
remain underpowered. Proximity cannot establish identity or detection
accuracy for vessels without AIS.

Selecting again with each contributing New England pass withheld chose
row 35 in all seven folds. Pooled held-out retention was 24/32. The same
NL data constrained every fold. For the fixed choice, the 10,000 whole-pass
bootstrap draws gave a 95% interval of 40.0–85.9% and a one-sided lower
bound of **44.4%**. Deleting one pass gave **57.1–78.6%**. Both the lower
bound and the minimum deletion rate missed 75%. Reusing prior samples
and choosing among rules limits interpretation of these intervals.

On the [9B water sample](PHASE9B_RESULTS.md), the adjusted upper limits
were 0.0630, 0.0976 and 0.0198 candidates/km² for winter, coastal and
offshore respectively. All nearshore water peaks counted. The limits
use the same Poisson model and tail probability of 0.05/3. They serve
as development screens. The 471.025 km² of selected water cannot establish
a province-wide rate. Some candidates may be real vessels. Actual false
alarms, precision and recall remain unmeasured.

### Additional check after selection

The seven gains occurred on three of the seven contributing passes, with
**five gains on one pass**. The largest pass supplied 18/32 priority
matches. This concentration helps explain why choosing the same rule in
every fold still leaves considerable uncertainty.

In contrast, the extra winter workload from row 85 occurred on all six
Labrador winter passes. Of its 32 additional water peaks, 26 were HV-only
and six HH-only. The largest contribution was ten. Even row 71, which
met the coastal limit and missed the retention target, added winter
peaks on four of six passes.

This descriptive check was added after seeing the comparison. It did
not affect selection. For each contributing pass, count newly matched
5–24 m forecasts with no strict match. For each winter window, subtract
the strict water peak set from the selected water peak set and count
the remaining peaks by trigger family. Each winter window represents a
different pass.

## Decision and reproducibility

Keep row 35 as a development comparison only. The next question is whether
the saved HV peak margin above the local Phase 7.5 threshold can help
distinguish the extra winter returns from gains near forecasts. Record a
separate comparison before testing that feature. Keep all 69 reserve
orbits and both existing NL test sets sealed. No acquisition, training,
new labels or independent test occurred.

The [plan](PHASE9D1_SUPPORT_PLAN.md) was recorded in `d28fd34` before
feature comparison. The [analysis](../agents/phase9d1_support.py) and
[offline runner](../agents/phase9d1_support_run.py) use the published
prior commitments and original ranked peaks. The [aggregate evidence](evidence/phase9d1_support.json)
contains every row, feature summaries and pass checks. The public commands
check digests, selection, limits and synthetic controls. The last command
requires the private scores, rosters, geolocation XML and shoreline.

```powershell
python -m agents.phase9d1_support_run --verify
python -m pytest -q tests/unit/test_phase9d1_support.py
python -m agents.phase9d1_support_run --local
```

A separate recount reproduced 516 size-band results, 387 water counts,
the feature medians, 20 diagnostic ceilings, all seven exclusions and
the bootstrap and deletion statistics. The canonical report SHA-256 is
`397f35c0ff1e96182cafe4647095ca4abcad414f72ddb9f8871b0fd5aaef7c8f`.

Derived from modified Copernicus Sentinel data, NOAA AccessAIS forecasts
and OpenStreetMap shoreline data © OpenStreetMap contributors under ODbL.
