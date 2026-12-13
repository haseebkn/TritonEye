# Phase 4. Harbour detection across dates

12 December 2026 · [Single-image trial](HH_HV_TRIAL.md) · [Source inventory](../configs/candidates/hh_hv_repeats_v1.json) · [Replay results](evidence/hh_hv_phase4_20261212.json)

**The possible vessel reported at Argentia in August 2022 had a nearby
radar peak on both later visits.** All three peaks were close to the
charted position of light buoy A10. The observations make the buoy a
plausible explanation. They do not establish what produced the radar
returns. All three stayed in the open-water review queue.

## Argentia follow-up

The [repeat intake](../agents/hh_hv_repeats.py) uses the same terminal
reference point as the original A01 crop. All three visits are descending
Sentinel-1A HH/HV acquisitions on relative orbit 156. The two new dates
were selected from the existing public catalogues before inspecting the
new pixels. These visits share geography and remain unassigned.

| Acquisition | Distance from charted A10 | Original route | Registration against 2022 |
| --- | ---: | --- | --- |
| 23 August 2022 | 31.0 m | Open-water review | Reference |
| 18 August 2023 | 40.1 m | Open-water review | Correlation 0.9381 |
| 4 December 2023 | 40.9 m | Open-water priority | Correlation 0.9200 |

The [follow-up comparison](../agents/hh_hv_harbour_followup.py) uses the
three provisional matches from the [second blind review](HH_HV_TRIAL.md#second-blind-review)
only after the detector has finished routing the peaks. It checks all
available peaks in both directions within three aligned pixels. Each
later peak corresponding to A01-01 was also the peak flagged near A10 by
the separate geographic check. Charted positions are nominal. Historical
buoy positions were unavailable.

Of the two provisional infrastructure cases, A01-07 had no repeat peak
within the search radius on either later date. A01-08 was too close to
the original evaluation boundary for the full search. Neither observation
establishes whether the structure was present or absent.

## Harbour review workload

The [replay](../agents/hh_hv_phase4.py) covers 11 windows at five coastal
sites. The two original validation pairs retain their frozen predictions.
The [Burin and Cartwright controls](../agents/hh_hv_harbour_controls.py)
retain their training assignments and reproduce all four sealed calibrated
grids. Test scenes are excluded. Counts below describe later visits only.
The first visit at each site stays unchanged because it has no history.

| Site | Split | Later visit | Earlier visits aligned | Harbour peaks before | Set aside | After |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Port aux Basques | Validation | 1 July 2026 | 1 of 1 | 51 | 3 | 48 |
| St. Lewis | Validation | 8 July 2026 | 1 of 1 | 20 | 0 | 20 |
| Burin | Training control | 3 July 2026 | 1 of 1 | 67 | 3 | 64 |
| Cartwright | Training control | 2 July 2026 | 0 of 1 | 13 | 0 | 13 |
| Argentia | Unassigned | 18 August 2023 | 1 of 1 | 23 | 0 | 23 |
| Argentia | Unassigned | 4 December 2023 | 2 of 2 | 27 | 0 | 27 |

The [persistence filter](../agents/hh_hv_persistence.py) compares strictly
earlier dates at the same site, geographic footprint, orbit, direction
and split. Training and unassigned comparisons require explicit opt-in.
Every comparable earlier date must pass the existing [alignment, matching
and stability checks](HH_HV_TRIAL.md#multi-temporal-harbour-suppression).
Cartwright failed the two-way registration check. Its 13 later harbour
peaks all stayed in review.

The six peaks set aside were all on mapped land. Three were already
identified in the original validation study. The three additional
peaks came from the Burin training control. The replay conserves all
shortlisted rows across the retained and suppressed queues, including
duplicates, and never suppresses an open-water candidate. A moored vessel
could also produce a persistent return. The counts measure review workload.
They cannot establish precision, recall or a reduction in false alarms.

## Navigation aids and uncertainty

The [advisory check](../agents/hh_hv_aid_uncertainty.py) recomputes the
[original 20 m rule](HH_HV_AIDS.md) from each peak's native geolocation.
It adds a 10 m location allowance for all aids and a further 20 m for
possible buoy movement. The resulting 30 m radius for fixed lights and
50 m radius for buoys are exploratory. They have no calibrated probability
or historical-position guarantee. The check records all qualifying markers
without changing the original decision.

Across 5,020 raw peaks, including withheld returns, five already fell
within 20 m. The wider check added seven advisories. With the 10 m
location allowance held fixed, buoy allowances of 0, 10, 20 and 30 m
produced 3, 4, 7 and 12 extra advisories respectively. The inventory
covers selected aids only. A negative lookup cannot rule out infrastructure.

## Source integrity and replay

The 12 new source files total 1,992,689,902 bytes. Each matched its
published size and single-part ETag. The intake checks the catalogue
records, both polarizations, acquisition identities, orbit, geolocation
and calibration tables. Before decoding, it checks the complete storage
tile footprint against protected areas. The smallest clearance was
26,441 m. Each of the four 512 by 512 bands had 262,144 valid samples.
The largest difference across 257 calibration spot checks per band was
0.0000009 dB. These checks test arithmetic against the same source tables.

The [development](POLARIZATION.md), [navigation catalogue](OPEN_DATA.md)
and [original trial](HH_HV_TRIAL.md#reproduce) caches must be present,
including the pinned shoreline polygons, the 2022 source files, frozen
predictions and archived V2 review. The new inventory covers the two
2023 visits. Run the following from the repository root.

```powershell
python -m agents.hh_hv_repeats --download
python -m agents.hh_hv_repeats --audit
python -m agents.hh_hv_phase4 --publish
python -m agents.hh_hv_phase4 --verify
```

Only the first command requests files from the public archive. It reuses
verified files. For separate downloads, use `--urls` and pass the resulting
local file paths to `--import-files`. The importer identifies files by
size and checksum. The audit requires all 12 objects.

Publication writes the aggregate receipt and the local record
`data/public_navigation/hh_trial/phase4_v1.json` without overwriting
an existing result. Verification reruns the calculations and checks both
outputs. The local record preserves the peaks, original routes, aid matches,
alignment details and follow-up comparisons. No training labels or
operational alerts were created. The active VV/VH pipeline is unchanged.

[Phase 5](PHASE5.md) reuses the open acquisitions for additional
geographic contexts. All new crops from these swaths remain linked to
their previously seen parent scenes.

Contains modified Copernicus Sentinel data (2022, 2023, 2025, 2026).
[Sentinel-1 on AWS](https://registry.opendata.aws/sentinel-1/) accessed
12 December 2026. Land polygons © OpenStreetMap contributors, ODbL.
The [aid inventory](HH_HV_AIDS.md) credits the public Canadian Coast Guard list.
