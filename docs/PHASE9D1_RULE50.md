# Phase 9D.1 · Frozen rule 50 on Phase 7 water windows

31 December 2026 · [Grouped results](evidence/phase9d1_rule50.json)

**Four additional review peaks across three sites.** The existing
margin row 2 companion retained none of the 564 Phase 7.5 priority
peaks. Of 19 peaks that satisfied the other requirements for an
addition, four also passed the HH texture check. All four were in
summer. Their identities are unknown.

**Keep Phase 7.5 as the reference and Phase 9D.2 closed.** The workload
was low on these reused offshore windows. No Labrador winter or coastal
window was available. The earlier [extension result](PHASE9D1_STRUCTURE.md)
of 23/28 under whole-pass reselection still falls short of the 85% target.
No threshold was adjusted. The 53 reserve passes and both sealed NL tests
remain unopened.

## How the count was made

The [protocol](PHASE9D1_RULE50_FREEZE.md), [rule](../agents/phase9d1_rule50.py)
and [freeze receipt](evidence/phase9d1_rule50_freeze.json) were committed
as `205ec2a` before measuring these windows. The receipt binds the rule,
source evidence, code and roster. Reconstructing the original cutoff from
the 24 Phase 9B workload windows reproduced the same one offshore addition
and zero winter or coastal additions. The fixed cutoff is
**2.1912355422973633 dB**, with equality excluded.

The companion retains every margin row 2 peak, including those on rough
water. It adds an HH-only priority peak only if it passes joint row 6
and the local HH texture is below the cutoff. The complete Phase 7.5
priority list remains available. The rule uses neither site nor season.

The [replay](../agents/phase9d1_rule50_run.py) checked file and annotation
hashes and measured exposure before counting. It reconstructed the archived
Phase 7.5 ranking and Phase 9A list for each eligible window, including
the mapped surface of each peak. It used a 200 m grid to estimate each
window's smooth fraction of mapped water, scaled by the geodesic water
area of the 452 × 452 supported core. Each peak used its own exact texture.
Areas sum visits and include repeated coverage of sites.

The original four passes form only two connected groups after linking
shared passes and sites. The 117 windows also contributed to Phase 9A's
HH calibration. The one-sided Poisson limits below use the historical
tail probability of 0.05/3 as a workload comparison. They cannot establish
an independent regional rate. Peaks remain unlabelled.

## Coverage and review workload

The [original collection](PHASE5_HH.md) had ten sites. The three mixed
harbour windows at one site were excluded before reading pixels. All 117
remaining window centres were more than 4 km offshore. They had no
same-acquisition crop overlaps. Of 61,893 water grid samples, 39,742
fell below the texture cutoff. The table uses water area to weight each
window. Smooth area is an estimate, rounded here to 0.1 km².

| Group | Windows | Water km² | Smooth km² | Smooth share | Priority | Eligible before texture | Added | Smooth upper limit/km² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Avalon summer | 56 | 1,163.1 | 731.4 | 62.9% | 283 | 15 | 2 | 0.0106 |
| Avalon winter | 28 | 581.5 | 271.2 | 46.6% | 92 | 0 | 0 | 0.0151 |
| Labrador summer | 33 | 682.6 | 555.1 | 81.3% | 189 | 4 | 2 | 0.0140 |
| **Total** | **117** | **2,427.2** | **1,557.8** | **64.2%** | **564** | **19** | **4** | **0.0070** |

All 964 original raw peaks were on mapped water. Among priority peaks,
325 had smooth backgrounds. No Avalon winter peak satisfied joint row 6,
so the winter zero tells us little about the texture cutoff itself.

| Water counted | Companion peaks | Observed peaks/km² | Conditional upper limit/km² | Upper range after omitting one site |
| --- | ---: | ---: | ---: | ---: |
| All | 4 | 0.00165 | 0.00447 | 0.00402–0.00513 |
| Smooth only | 4 | 0.00257 | 0.00697 | 0.00630–0.00834 |

Both upper limits and all nine site deletions stay below the historical
0.1 candidates/km² screen. The two linked groups and prior exposure
preclude treating this as independent validation. These are counts of
candidates for review, not estimates of vessel recall or false alarms.

### Site contributions

Each anonymous site combines all its visits. Site numbers follow the
digest order of the archived site keys. The largest site supplied all
15 eligible Avalon peaks and two additions. Two Labrador sites supplied
one addition each.

| Site | Region | Windows | Smooth km² | Priority | Eligible | Added |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 01 | Labrador | 5 | 90.8 | 23 | 0 | 0 |
| 02 | Avalon | 15 | 230.6 | 64 | 0 | 0 |
| 03 | Avalon | 15 | 188.6 | 50 | 0 | 0 |
| 04 | Labrador | 5 | 87.4 | 23 | 0 | 0 |
| 05 | Labrador | 5 | 74.3 | 41 | 0 | 0 |
| 06 | Avalon | 15 | 255.8 | 53 | 0 | 0 |
| 07 | Labrador | 5 | 75.9 | 33 | 3 | 1 |
| 08 | Avalon | 39 | 327.6 | 208 | 15 | 2 |
| 09 | Labrador | 13 | 226.8 | 69 | 1 | 1 |

## How much smooth water is still needed?

Keep the [earlier Phase 9B smooth-water check](evidence/phase9d1_structure_check.json)
separate. These are arithmetic shortfalls **if no further peaks occur**
and the old counts remain fixed. The Phase 7 coverage earns no credit
toward an independent test.

| Earlier group | Peaks | Smooth water km² | Required km² at that count | Shortfall km² |
| --- | ---: | ---: | ---: | ---: |
| Labrador winter | 0 | 13.64 | 40.94 | 27.31 |
| Coastal | 0 | 78.12 | 40.94 | 0 |
| Offshore | 1 | 43.20 | 60.47 | 17.27 |

For a fresh design, even with zero candidates each stratum would need
at least 40.944 km² of smooth water. Allow 60.470 km² for one candidate
or 77.530 km² for two, rounding requirements upwards. These figures
apply to smooth water only. They do not determine the amount of imagery
to acquire or replace the separate coverage and independence requirements.
Fix any future sample before counting peaks. Prioritize Labrador winter
coverage and retain the frozen rule as a development candidate.

## Reproduction

The first two commands use public evidence only. The last two require
the authorized local caches and run offline. The origin check reconstructs
the original threshold independently of the Phase 7 workload replay.

```powershell
python -m agents.phase9d1_rule50 --verify
python -m agents.phase9d1_rule50_run --verify
python -m agents.phase9d1_rule50 --origin
python -m agents.phase9d1_rule50_run --local
```

Derived from modified Copernicus Sentinel data and OpenStreetMap
shoreline data © OpenStreetMap contributors under ODbL.
