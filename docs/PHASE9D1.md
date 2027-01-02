# Phase 9D.1 · Can single-band returns recover small-vessel matches?

30 December 2026 · Development comparison on previously examined data

**Keep the full Phase 7.5 priority list available.** Of the 100 combinations
tested, only the original Phase 9A strict rule met all three NL candidate
density limits. It retained 17 of 32 priority matches for vessels reporting
lengths of 5–24 m. The target was at least 28. No new rule advances to
independent testing.

## What the extra matches cost

Twenty combinations retained at least 28 small-vessel matches. Even the
one with the fewest NL water candidates produced **62**, up from eight.
It retained 29 of 32 small-vessel matches but listed 50 winter and 12 coastal
water peaks. Both groups exceeded the limit. A more selective HH-only
addition recovered seven matches at the cost of two extra coastal peaks.
It missed both the retention target and the coastal limit.

| Grid index | 5–24 m retained | All retained | Labrador winter | Coastal | Offshore | Coastal upper limit/km² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 · strict | 17/32 | 63/81 | 2 | 6 | 0 | 0.0976 |
| 90 · smallest increase | 19/32 | 66/81 | 2 | 7 | 0 | 0.1075 |
| 70 · seven recovered | 24/32 | 71/81 | 2 | 8 | 0 | 0.1173 |
| 55 · fewest peaks among rows reaching 85% | 29/32 | 76/81 | 50 | 12 | 0 | 0.1549 |
| 25 · highest retention with fewest peaks | 30/32 | 77/81 | 120 | 24 | 5 | 0.2614 |

These examples illustrate the trade-off. The [full results](evidence/phase9d1_development.json)
include all 100 rows and the corresponding HH and HV minima in dB.
Indices start at zero. The three geographic columns count water peaks on
the same 471.025 km² used in [Phase 9B](PHASE9B_RESULTS.md). Some peaks may
be vessels. An increase in candidates measures extra review work. The
number of false alarms is unknown.

All 99 additions failed the coastal comparison. Of those, 77 also exceeded
the winter limit and 20 exceeded the offshore limit. Each group uses its
original evaluated water area and a one-sided Poisson upper limit with
tail probability 0.05/3. Six coastal peaks were already close to the
0.1/km² limit. All nearshore water peaks count. These limits are screening
criteria on reused data and provide no coverage guarantee after selection.

Adding every HH-only peak to the strict list retained 28/32 small-vessel
matches and produced 336 water candidates. Adding all eligible HV-only
peaks instead gave 21/32 and 204. Adding both gave 32/32 and 532. These
three unfiltered comparisons were excluded from selection. They still
omit dual peaks that missed the strict HH cutoff.

## How the comparison worked

The [development plan](PHASE9D1_PLAN.md) was recorded in `0ef3064` before
comparing grid members. The [rule](../agents/phase9d1.py) uses only two
saved radar contrasts and the original trigger category. It preserves
the strict peaks and priority order. Each enabled path requires enough
power in the triggering band and supporting contrast in the other band.
For instance, row 70 adds only HH-only peaks with HH contrast ≥10 dB and
HV contrast ≥0 dB. Row 55 uses minima of (8, 2) for HH-only and (3, 5)
for eligible HV-only peaks, in HH then HV order.

The [offline comparison](../agents/phase9d1_run.py) checked the published
9B and [9D](PHASE9D_RESULTS.md) commitments, both private rosters and all
112 saved rankings. It reconstructed and checked the saved surface classes
using local XML annotations and shoreline geometry. No detector ran.
Each of the 88 New England forecasts could contribute at most one match
within 100 m. Of the 36 small-vessel forecasts, four lacked a priority hit.
The 32 matched forecasts on seven passes form the retention denominator.

Holding out each contributing pass in turn and selecting again gave row
zero seven times and 17/32 pooled held-out matches. The same NL windows
constrained every fold. The choice was forced by the coastal screen, so
agreement across folds gives no new evidence of generalization. For the
fixed choice, the whole-pass bootstrap lower bound was 31.25% and the
deletion range was 42.9–57.1%. The [9D analysis](PHASE9D_RESULTS.md)
describes the resampling method and limitations.

## Decision and reproduction

Continue development. The next useful diagnostic is to compare the
existing small-vessel gains with the extra coastal peaks using saved
spatial support and background variability. Record a separate experiment
before testing a new feature. Keep the acquisition footprint exclusions
and leave the 69 reserve orbits and both existing NL test sets sealed.
No 9D.2 rule was frozen. No labels, training or operational changes followed.

The public commands check the source commitments, counts, adjusted limits,
selection and decision. The last command also requires the private files
and recomputes all grid rows and folds offline.

```powershell
python -m agents.phase9d1_run --verify
python -m pytest -q tests/unit/test_phase9d1.py
python -m agents.phase9d1_run --local
```

The local replay reproduced report SHA-256
`dccca3117a82cf880287a01ad073a84f219744d55358d7ad4364478da3cde7cc`.
A separate recount using squared distances and a spatial join agreed on
all four length bands, 309 group counts and seven pass exclusions. Evaluating
the Poisson cumulative distribution at each reported upper limit reproduced
the specified tail probability.

Derived from modified Copernicus Sentinel data, NOAA AccessAIS forecasts
and OpenStreetMap shoreline data © OpenStreetMap contributors under ODbL.
See [Phase 9B](PHASE9B_RESULTS.md) and [Phase 9D](PHASE9D_RESULTS.md)
for acquisition records and scope.
