# Phase 9D.1 · Rule 50 workload in Labrador winter and offshore

31 December 2026 · [Frozen plan](PHASE9D1_EXTRA_PLAN.md) · [Grouped results](evidence/phase9d1_extra.json)

**Offshore met both workload limits. Labrador winter met neither.**
The fixed rule added one review peak in each setting. The winter list
already contained 115 peaks before that addition. The existing list
alone averaged 0.2172 peaks/km², more than twice the 0.1 limit. Even
rejecting every new peak would leave that workload above the limit.

Keep Phase 7.5 as the reference and rule 50 frozen for development.
Phase 9D.2 remains closed. This check used new windows on previously
examined passes. It also leaves the earlier [whole-pass retention
result](PHASE9D1_STRUCTURE.md) unchanged at 23/28 (82.1%), one match
short of the 24 required for 85%.

## How much would a reviewer see?

All 90 new windows processed, covering 100% of planned water area.
The screen requires an upper limit of at most **0.1 review peaks/km²**
on both all water and the smooth subset. Each row counts the existing
companion peaks in that area plus the rule 50 additions. Smooth rows
are subsets of the corresponding all-water rows.

| Sample | Water km² | Blocks | Phase 7.5 priority | Existing + added | Peaks/km² | Upper limit/km² | Result |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Labrador winter, all | 529.39 | 7 | 2,056 | 115 + 1 | 0.21912 | 0.26669 | Above limit |
| Labrador winter, smooth | 39.48 | 7 | 10 | 0 + 1 | 0.02533 | 0.15315 | Insufficient area |
| Late-season offshore, all | 1,325.34 | 8 | 659 | 0 + 1 | 0.00075 | 0.00456 | Met |
| Late-season offshore, smooth | 536.11 | 7 | 167 | 0 + 1 | 0.00187 | 0.01128 | Met |

**Winter.** Smooth water accounted for only 7.5% of the area. All 115
existing peaks lay outside that subset. Five were within 500 m of land.
Of 635 water peaks eligible for addition before the texture check, just
one passed. Its distance to land exceeded 500 m. The smooth area was
below the 40.94 km² needed even for zero peaks. With one peak, the
requirement is 60.47 km², a gap of 20.99 km². With 116 peaks on all
water the corresponding gap is 882.42 km². Both gaps assume no further
peaks and should never be used to keep sampling until a limit clears.

**Offshore.** Smooth water accounted for 40.5% of the area and appeared
on seven of eight passes. One of 54 eligible peaks passed the texture
check. It was over 500 m from shore. Each setting's single addition
came from one pass. No old [Phase 9B area](PHASE9D1_RULE50.md) enters
these denominators.

## How much does one pass matter?

We linked windows by common orbit or centres within 50 km, including
transitive links. The seven winter and eight offshore passes each formed
their own block within their sample. Omitting one parent pass gave the
same rate ranges as omitting a contributing block. One offshore pass
had no smooth exposure. Its removal leaves the smooth rate unchanged.

| Sample | Rate after dropping one pass | Upper limit after dropping one block | Block bootstrap interval |
| --- | ---: | ---: | ---: |
| Winter, all | 0.07990–0.29670 | 0.11187–0.36141 | 0.02548–0.69783 |
| Winter, smooth | 0–0.04331 | 0.11595–0.26187 | 0–0.11881 |
| Offshore, all | 0–0.00093 | 0.00330–0.00562 | 0–0.00302 |
| Offshore, smooth | 0–0.00290 | 0.00766–0.01754 | 0–0.01823 |

All entries are peaks/km². Removing one winter pass can bring the
observed all-water rate below 0.1. **Every winter upper limit still
exceeds 0.1** after leaving out any one block. Both winter bootstrap
intervals also extend above 0.1. Offshore stays below 0.1 in all these
checks.

The one-sided Poisson upper limits use tail probability 0.05/3 and
assume independent counts at a common rate. The wide winter ranges
show why the average alone is unreliable. The paired block bootstrap
uses 10,000 draws with seed 20261230 and two-sided alpha 2 × 0.05/3.
With few blocks and rare additions it is a sensitivity check. Each
domain requires five contributing blocks and 90% processing coverage.

## Four earlier Labrador centres kept separate

All four previously examined centres processed. They had 740 water
priority peaks, 36 existing companion peaks and zero additions across
82.51 km² (0.43630 peaks/km², upper limit 0.61923). Three existing peaks
were near shore. None of the 235 eligible peaks passed the texture check.
Only one block contributed smooth water, 0.274 km² with zero peaks
(upper limit 14.95). Neither domain has five blocks. These centres
cannot change either primary result.

## Next development question

Investigate why the existing margin row 2 list is busy on rougher
Labrador winter water. Start with the distribution of those 115 peaks
across windows and local background conditions. Preserve all Phase 7.5
peaks, the frozen cutoff and these results. Treat any proposed change to
the existing list as a separate candidate requiring a new plan and its
own vessel-retention check.

## What was fixed before scoring

The [protocol](PHASE9D1_EXTRA_PLAN.md), [roster commitment](evidence/phase9d1_extra_freeze.json),
[selection code](../agents/phase9d1_extra.py) and
[replay code](../agents/phase9d1_extra_run.py) were committed as
`d91849e` before any crop was scored. The [rule 50 receipt](evidence/phase9d1_rule50_freeze.json)
is unchanged. The companion retains every margin row 2 peak. It also
accepts HH-only priority peaks that pass joint row 6
with HH texture **strictly below
2.1912355422973633 dB**. Equality fails. There was no threshold search.

The sample uses previously acquired tiles from [Phase 9B](PHASE9B_RESULTS.md)
and the four unassigned Labrador acquisitions from [Phase 8G-D](PHASE8G_D.md).
The new crops share no input pixels with the original windows on their
respective passes. The parent acquisitions were already exposed and the
original 9B windows informed the cutoff. This is a development check,
with no independent-test credit. No new acquisition was requested. The
eight transfer windows, 53 reserve passes and both sealed NL tests stayed
closed. The separate four-centre diagnostic does not enter either primary
sample.

The roster was determined from metadata alone. The 26 qualifying February
Labrador windows include six from 8G-D. Each had mapped ice nearby at its
own centre, with six centres coastal and 20 offshore. Proximity to mapped
ice identifies a sampling context only. All 64 late-season centres were
over 4 km from land. Six other crops failed the shore distance check and
two lacked nearby mapped ice. No replacement was made.

The denominator is the mapped water in the central 452 × 452 pixels of
each 512 × 512 input. A 200 m grid estimates the smooth fraction separately
for each window. Each candidate uses its own texture at the peak.
All water peaks count, including those within 500 m of mapped land.
Land peaks are reported separately in the [grouped evidence](evidence/phase9d1_extra.json).
No labels were inferred. These measurements cannot estimate vessel recall,
precision or false-alarm density.


## Reproduction

Verify the original rule, the new roster commitment and the grouped results
from public evidence. The final command additionally requires the original
private metadata, radar caches and measurement record.

```powershell
python -m agents.phase9d1_rule50 --verify
python -m agents.phase9d1_extra_run --plan
python -m agents.phase9d1_extra_run --verify
python -m agents.phase9d1_extra_run --local
```

Contains modified Copernicus Sentinel data 2026, NOAA/NSIDC MASIE-NH
G02186 v1 ice context and shoreline data © OpenStreetMap contributors
under ODbL. See [data credits](OPEN_DATA.md).
