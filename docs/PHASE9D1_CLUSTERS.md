# Phase 9D.1 · Do neighbouring winter returns form one bright feature?

31 December 2026 · [Analysis plan](PHASE9D1_CLUSTERS_PLAN.md) · [Grouped evidence](evidence/phase9d1_clusters.json)

**Keep the peaks separate and show their surroundings together.** The
115 existing winter peaks formed 13 groups containing 82 peaks, plus
33 isolated peaks. Within the groups, many neighbours shared a brighter
background. The brightest cores usually separated, even when the
connecting path could curve around dark pixels. These measurements
cannot distinguish several objects from bright spots on one larger
feature.

**No detection was discarded, merged or reranked.** The frozen rule 50,
the complete Phase 7.5 reference and the [workload result](PHASE9D1_EXTRA.md)
are unchanged. Phase 9D.2 stays closed.

## Where the groups occurred

Link two existing water peaks in the same window when their centres
are at most 60 native pixels apart, including equality. Connected
chains form a group. The end points of a chain can be farther apart.
The supported cores of separate windows on one pass are at least 61
pixels apart. Separate passes are never joined.

| Sample | Existing peaks | Linked | Isolated | Groups | Direct links |
| --- | ---: | ---: | ---: | ---: | ---: |
| Busiest pass | 76 | 72 (94.7%) | 4 | 8 | 109 |
| Other six passes | 39 | 10 (25.6%) | 29 | 5 | 5 |
| **All seven passes** | **115** | **82 (71.3%)** | **33** | **13** | **114** |

Every group larger than a pair came from the busiest pass. That pass
had groups of 20, 18, 10, 9, 6, 4, 3 and 2. The other five groups were
pairs on just two passes. Isolated means no **other existing companion
peak** in range. All 33 still had a water priority neighbour within 60
pixels in the full Phase 7.5 priority list.

The grouping could organize the existing list into 46 review contexts
while keeping every individual peak visible. This arithmetic gives
neither a count of objects nor a measured reduction in reviewer effort.

## How much signal connects the peaks?

There are 114 direct links. To avoid counting redundant links in dense
groups, we first used the shortest set of links that connected every
member of each group. These 13 minimum spanning trees contain 69 links.
The median link length was 30.15 pixels. One pass supplied 64 links.

For each channel, start at the dimmer of the two 3 × 3 cores and lower
the brightness level until a continuous path connects them. This is
equivalent to finding the route with the brightest weakest point. The
drop to that point measures how deeply the peaks separate. A larger
drop means a deeper dip. Routes may curve and may pass through other
returns. HH and HV can follow different routes.

| Measurement across 69 links | HH | HV |
| --- | ---: | ---: |
| Median drop from the dimmer endpoint | 8.43 dB | 5.17 dB |
| Median of the 13 group median drops | 8.23 dB | 4.84 dB |
| Route remained above both local backgrounds | 40/69 | 38/69 |
| Both cores exceeded the higher local 99th percentile | 48/69 | 25/69 |
| Route also exceeded that percentile, among eligible links | **1/48** | **0/25** |

In both channels, 35 of 69 links stayed above the local background.
For 19 links both endpoints cleared the higher 99th percentile in both
channels. **None of those 19 stayed that bright throughout the path
in both channels.** Conditioning on the endpoints avoids interpreting
a dim endpoint as a gap between bright cores. The 99th percentiles
describe local brightness and carry no confidence-level interpretation.

The [measurement code](../agents/phase9d1_clusters.py) averages 3 × 3
linear power before conversion to dB. It permits eight directions
within the rectangle enclosing each pair plus ten pixels on every
side. At each endpoint the capped background uses the 61 × 61 ring
excluding the central 11 × 11. The high benchmark uses the 99th
percentile of 3 × 3 means lying entirely inside that ring. Each
comparison is strict and uses the higher of the endpoint benchmarks.

### Sensitivity to sampling

| Links counted | Links | Median drop HH / HV (dB) | Above background in both bands | Above high benchmark HH / HV among eligible links |
| --- | ---: | ---: | ---: | ---: |
| Busiest pass | 64 | 8.32 / 5.20 | 33 | 1 of 43 / 0 of 23 |
| Other passes | 5 | 9.54 / 3.87 | 2 | 0 of 5 / 0 of 2 |
| Both endpoints over 500 m from land | 67 | 8.43 / 5.17 | 34 | 1 of 46 / 0 of 25 |
| All direct links, including redundant ones | 114 | 9.40 / 4.97 | 46 | 1 of 67 / 0 of 36 |

None of the 69 tree links had overlapping 3 × 3 cores. Omitting the
two links touching nearshore peaks changed neither median drop to
two decimal places. The five links outside the busiest pass are too
few to establish regional behaviour. All comparisons reuse the same
frozen groups. The 114 links are dependent observations.

## Linked versus isolated peaks in the same window

Only seven of 26 windows, on three passes, contained both kinds of
peak. For each such window we subtracted the median for isolated peaks
from the median for linked peaks. The last two columns show medians
of those differences. Removing the busiest pass leaves five mixed
windows on two passes. All table entries are in dB.

| Radar measurement | Linked, pooled | Isolated, pooled | Within seven windows | Within five remaining windows |
| --- | ---: | ---: | ---: | ---: |
| HH background | −19.33 | −16.12 | +0.94 | +0.94 |
| HH fine texture | 4.00 | 3.23 | +0.19 | +0.19 |
| HH coarse texture | 3.43 | 2.49 | +0.36 | +0.36 |
| HH sector spread | 3.70 | 2.10 | +2.12 | +1.13 |
| HV margin | −2.07 | −0.72 | −2.96 | −2.96 |
| HV prominence | 0.53 | 1.34 | −1.40 | −1.40 |

The pooled HH background comparison reverses direction within windows.
The concentration of linked peaks on one pass makes pooled differences
unreliable as a basis for filtering. Coarse HH texture, which measures
variability among surrounding 5 × 5 block means, was higher around
linked peaks in all seven mixed windows. HV prominence compares the
core with the local 99th percentile. Its median difference was negative,
but linked peaks had higher prominence in three of seven windows.
These results support showing local context. They do not justify a
new rejection rule.

## Preservation and reproduction

This is a development study of the same exposed Labrador winter windows.
The initial graph count and saved-feature comparison preceded the
[plan](PHASE9D1_CLUSTERS_PLAN.md). The path measurements were specified
in `6cdfca7` before measuring connectivity. All 53 reserve passes and
both sealed NL tests stayed closed. No new imagery or labels were used.

We verified calibrated pixels and complete ranking hashes for all 26
windows. The private annotations have one entry in original order for
each of 4,513 detections, including 2,396 deferred and 2,117 priority
detections. Of the 2,056 water priority peaks, 115 existing peaks define
the graph. Rule 50's one addition and the other 1,940 water priority
peaks remain in their original positions. All land detections remain
in the complete ranking.

A second replay reproduced the annotation and [summary](../agents/phase9d1_clusters_run.py)
digests. An independent check rebuilt the trees with Prim's algorithm
and searched labelled eight-connected pixel regions for the joining
level. It matched all 114 links in both bands, including all threshold
comparisons and all 228 drops.

The first two commands use public evidence. The third requires the
authorized tile cache and private development records.

```powershell
python -m agents.phase9d1_rule50 --verify
python -m agents.phase9d1_clusters_run --verify
python -m agents.phase9d1_clusters_run --local
```

For a first reconstruction without annotations, run
`python -m agents.phase9d1_clusters` to save them once. Check the
printed digest against the grouped evidence. The grouped record was
first produced with `python -m agents.phase9d1_clusters_run --record ANNOTATION_SHA256`.

**Next check.** Compare individual and grouped review views on the same
development windows. Keep each original marker and rank accessible.
Measure review time and missed markers before claiming a workload
benefit. Separate independent labels would be needed to measure actual
object identity, missed vessels or false alarms.

Contains modified Copernicus Sentinel data 2026, NOAA/NSIDC MASIE-NH
G02186 v1 ice context and shoreline data © OpenStreetMap contributors
under ODbL. See [data credits](OPEN_DATA.md).
