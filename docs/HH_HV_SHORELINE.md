# HH/HV shoreline and coastal clutter screen

12 December 2026

The [shoreline replay](evidence/hh_hv_shoreline_20261212.json) reduced the
open-water review queue from 2,845 to **142** radar components. It preserved
the other 2,703 in the local record with reasons. The reduction in review
workload was 95.0% overall and 99.7% within the coastal windows. True vessel
counts and false alarm rates remain unknown.

| Development windows | Original peaks | Mapped land | Coastal buffer | Open-water review |
| --- | ---: | ---: | ---: | ---: |
| Coastal (8) | 2,711 | 2,391 | 312 | 8 |
| Offshore (8) | 134 | 0 | 0 | 134 |
| Total | 2,845 | 2,391 | 312 | 142 |

Of the 142 retained peaks, 51 came from training areas and 91 from
development validation areas. All 134 peaks in the eight offshore windows
passed. Those figures describe the [original native development study](POLARIZATION.md).
No held-out test areas were read. No vessel labels, classifier scores or
operational alerts were produced.

## What the screen measures

1. The [replay](../agents/hh_hv_shoreline.py) verifies the pinned detector
   report, the complete private candidate record and the native release.
   Each component's peak is offset to the full Sentinel-1 grid and
   interpolated bilinearly from the registered HH annotation. The
   [input checks](../agents/hh_hv_native.py) already established shared HH
   and HV geometry. The replay rejects extrapolation, folded grid cells and
   peaks outside the approved footprint. It collapses adjacent duplicate
   corner vertices in the footprint before containment testing.
2. The batch includes 33 registered regional control points. The reader
   verifies the WGS84 projection, polygon bytes, control registry, study
   area and infrastructure inventory against their saved digests. It scans
   all 871,125 polygon envelopes once. Nearby records undergo point-in-polygon
   tests using all rings, including holes. A point on a boundary counts as
   land. Any land polygon covering the point takes precedence.
3. On mapped water the screen uses the [existing coastal policy](COASTAL_POLICY.md).
   Only peaks with a conservative clearance strictly greater than 300 m and
   clear of the provisional 500 m fixed-installation buffer enter open-water
   review. No peak triggered the fixed-installation rule in this sample.
   Physical water remains water even when excluded. Single-pixel responses
   and peaks triggered by just one band remain eligible.

The reported clearance is a lower bound capped at 500 m. The screen uses
the minimum local latitude cosine, a 6,300 km radius and a 0.999999
small-angle factor to bound the two haversine terms within 0.02 degrees of
the peak. At Newfoundland and Labrador latitudes, every boundary point
within 500 m lies inside that box. The decision uses the unrounded bound.
The private record rounds down to integer metres. Distances describe the
mapped land polygons relative to a nominal pixel location. They do not
account for geolocation uncertainty, tides, ice, mobile installations or
the extent of the full radar component.

All 33 sparse control points agreed with the published land and water
categories. These are regional development checks. They cannot certify
shoreline positions throughout the 16 windows or identify vessels.
The screen may withhold actual nearshore vessels. Independent validation
needs to account for any resulting misses in the specified evaluation area.

## Reproduction

Run the [native detector replay](POLARIZATION.md#offline-replay) first if
its saved candidate record is missing. Use the exact native release and
the pinned OSM snapshot. No network access is needed for this replay.

```sh
python -m agents.hh_hv_shoreline
python -m agents.hh_hv_shoreline --verify docs/evidence/hh_hv_shoreline_20261212.json
python -m pytest -q tests/unit/test_hh_hv_shoreline.py
```

The first command writes content-addressed records in
`data/public_navigation/hh_shoreline/`. The second recomputes both records
and checks the aggregate against the publication. The tests use synthetic
polygons and public metadata and run without the private imagery.

For another approved scene, call `locate(annotation, row, col)` with the
original annotation bytes and zero-based native indices after verifying
the scene and grid. Pass a list of longitude and latitude pairs to
`screen_points(points)` in a single batch. In input order each result
records `keep`, `reason`, physical surface, clearance and infrastructure
proximity. A missing or changed reference, failed control or out-of-region
point stops the batch.

Contains modified Copernicus Sentinel data. Land polygons from
[OpenStreetMap Data](https://osmdata.openstreetmap.de/data/land-polygons.html),
24 August 2026 snapshot, © OpenStreetMap contributors,
[ODbL](https://www.openstreetmap.org/copyright). Regional control
attribution and coverage are recorded in the
[shoreline policy](COASTAL_POLICY.md#coverage-sparse-controls-not-certification).
