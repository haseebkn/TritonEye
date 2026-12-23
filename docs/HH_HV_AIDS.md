# Charted aids near HH/HV returns

The [offline screen](../agents/hh_hv_aids.py) identifies returns that merit
a separate check for nearby buoys and fixed lights. A vessel could be
alongside a buoy. A negative lookup says only that the selected inventory
contains no aid within the chosen distance. Keep every component, its
original shoreline result and any harbour review flag.

## Sources and scope

The [research inventory](../configs/candidates/hh_hv_aids_v1.json)
records nominal positions of 38 buoys and 21 fixed lights in five
research areas. Coordinates and operating schedules were transcribed
from the Canadian Coast Guard's *List of Lights, Buoys and Fog Signals,
Newfoundland and Labrador Coast*, accessed 12 December 2026. The links
below are live publications. The snapshot records the page modification
dates and exact list numbers for replay.

| Site | Official entries | Buoys | Fixed lights |
| --- | --- | ---: | ---: |
| Burin | [Placentia Bay, 66.5 through 69.4](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl144-en) | 9 | 5 |
| Cartwright | [Labrador Coast, 284.5 through 284.72](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl26999-en) | 3 | 2 |
| Fox Harbour, St. Lewis | [Labrador Coast, 276.3 through 276.5](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl26999-en) | 3 | 0 |
| Port aux Basques | [Southwest Coast, 160 through 172](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl121-en) | 12 | 7 |
| Argentia and nearby approaches | [Placentia Bay, selected entries 16 through 36.3](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl144-en) | 11 | 7 |

For Argentia, the selection covered 47.235° to 47.345° N and 53.910° to
54.075° W. This extends about 6 km in each cardinal direction from the
terminal reference point at 47.2902778° N, 53.9925° W. The CCG Placentia Bay
table yielded 18 entries in this box. Seven are within 4 km of the reference
point, namely A8, A10, A11, A13, the Fleet Dock Wharf light (LL28.2) and
two harbour range lights (LL29 and LL30). The public list designates
LL28.2 as privately operated. Selection used published positions only.
The box describes the catalogue search extent. The proximity rule remains
20 m for every site.

The published LL number identifies each entry. Fixed lights have an
`LL` prefix in the local ID. Buoys use their markings. Latitude north
and longitude west are recorded in degrees, minutes and seconds. The
loader converts west to negative decimal degrees and checks the canonical
JSON SHA-256 before use.

These selected listings do not cover every structure, unlit marker or
coastline. Schedules describe intended operation. Three seasonal lights
are listed on buoys left in place year-round. Even for these, the
snapshot cannot establish actual placement at an earlier overpass.
This extract is for retrospective image research only.

## Interpretation

Call `screen(lon, lat)` with a [native projected peak](HH_HV_SHORELINE.md).
The screen applies the same exploratory 20 m radius used in the
[blind review follow-up](HH_HV_BLIND_REVIEW.md), about two native
samples. It uses a spherical distance with mean radius 6,371,008.8 m.
The comparison uses the unrounded distance and includes the boundary.
This choice has no calibrated guarantee of position accuracy. Vessel
motion, buoy swing, tide and grid error can change apparent proximity.

`nearby` signals a candidate for review. The closest qualifying aid
supplies `id`, `distance_m`, `kind` and `schedule`. All qualifying IDs
are returned in distance order in `nearby_ids`. Missing matches produce
null details and an empty list. No identity or training label is assigned.

The original eight coastal development windows had three raw peaks
within the radius. Two in Port aux Basques were already mapped to
land (LL166 and LL160), and one near NF1 in Fox Harbour was inside
the coastal buffer. This did not further reduce the original open-water
queue. Claude's earlier review used different object centres, so its
three Fox Harbour proximities should be counted separately.

## Regression checks

```sh
python -m pytest -q tests/unit/test_hh_hv_aids.py
```

The tests check all 59 positions, the Argentia extent, competing markers, independent
coordinate examples, distance rounding, invalid inputs and rejection
of changed inventory contents.
