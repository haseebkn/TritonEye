# Motion compensation and open navigation expansion

12 December 2026 · [Original Phase 3 review](PHASE3.md) ·
[Motion result](evidence/navigation_motion_20261212.json) ·
[Expansion result](evidence/navigation_expansion_20261212.json)

**Motion explains much of the offset in one previously inspected window.**
The distance from the navigation estimate to the brightest joint pixel fell
from 330.4 m to 41.2 m after compensation. The second radar algorithm abstained.
Identity remains unresolved. Neither this return nor the new catalogue
matches entered training, evaluation, or a benchmark split.

## Predicting displacement at the radar line time

The [motion model](../agents/azimuth_motion.py) uses the original MSM123
navigation epoch on 24 December 2023. It predicts a displacement before
reading the image. It receives no amplitudes, peak coordinates or measured
offsets. This is a retrospective analysis because the Phase 3 peak had
already been seen. The correction applies only to the comparison in native
image coordinates. The underlying data and Phase 3 evidence are unchanged.

1. Compare the two Sentinel-1 annotations. Bind the normalized Earth-fixed
   state vectors, pass direction and four central grid points to the
   [orbit digest](../agents/motion_annotation.py). Interpolate local
   slant range, incidence and ellipsoidal height. The orbit-derived
   range differs from the grid range of 932,906.8 m by −4.16 m.
2. Use consecutive one-second flag 1 fixes. Interpolate onto a symmetric
   one-second grid centred at the fractional acquisition time. Fit a
   constant east/north velocity by least squares in the local tangent
   plane. The primary ±5 s fit uses 12 bracketing fixes and 11 resampled
   points. It yields 5.2656 m/s horizontal speed and 2.4157 m/s away
   from the radar. The two other windows measure sensitivity.
3. Interpolate satellite position and velocity by cubic Hermite interpolation.
   For satellite position S and target position P, solve
   `(S − P) · (S′ − P′) = 0` within one second of the reference epoch,
   first with a fixed target and then with a moving target. Subtract the
   two solutions. The stationary solution differs from the grid estimate
   by −0.1392 ms. Reject missing brackets or inconsistent geometry.
4. Divide the time difference by the annotated line interval of approximately
   1.4991 ms. Apply the signed shift only along increasing image rows.
   Keep the original column difference when computing the two-dimensional
   distance at nominal 10 m spacing. The primary prediction is −44.0292 ms
   or −29.37035 rows. Phase 3 measured −49.44 ms at the peak.

| Velocity half-window | Predicted shift along image rows | Remaining distance |
| --- | ---: | ---: |
| 2 s | −286.97 m | 47.2 m |
| **5 s, primary** | **−293.70 m** | **41.2 m** |
| 10 s | −298.60 m | 36.9 m |

A first-order straight-path check gives −261.06 m in the same units.
It approximates the time shift by `−range × receding_speed / satellite_speed²`
and converts time to image rows. The full calculation includes the satellite's
curved trajectory. Synthetic straight-line cases test the sign, scale and
stationary limit. The primary window stays fixed regardless of the residual.

The model neglects vertical motion, rotation and changes of velocity during
the Doppler shift. The navigation reference and strongest reflector can
occupy different parts of a ship. The sensitivity range has no confidence
level. One window cannot measure general accuracy or an association rate.

See the [ESA geocoding guide](https://sentinels.copernicus.eu/documents/247904/1653442/Guide-to-Sentinel-1-Geocoding.pdf)
for the zero-Doppler geometry and [SUMO, section 3.7](https://www.mdpi.com/2072-4292/9/3/246)
for vessel motion in SAR. The local solver is a project implementation.

## Independent checks and limits

The [second algorithm](../agents/independent_radar.py) was developed on
synthetic panels and applied to the same 256 × 256 crop. It receives
neither the navigation location nor the Phase 3 result. Each band uses
its own local median and quartiles in a 25 × 25 neighbourhood with a
9 × 9 central exclusion. A strong core needs at least three supporting
pixels in a 2 × 2 block. It rejects clipped or extended structures and
pairs eligible cores within three pixels. Its thresholds were held fixed.

It found one compact VV component. The VH component failed the compactness
or clipping check. There were **zero eligible pairs**. This is an
abstention. A weaker or more extended return could still be present.
Both algorithms use the same
observation and neither can establish a vessel identity independently.

| Public cross-check | What it can establish |
| --- | --- |
| [MSM123 cruise report](https://www.ldf.uni-hamburg.de/merian/wochenberichte/wochenberichte-merian/msm118-msm123/scr-msm123.pdf) | The final station on 24 December was hours before the pass. It supplies voyage context only. |
| [Thermosalinograph processing report](https://download.pangaea.de/reference/127316/attachments/DAM_DataProcessingReport_MSM123.pdf) | The positions use the same master track. Counting them again would duplicate the navigation evidence. |
| [Navigation processing notes](https://download.pangaea.de/reference/125403/attachments/MSM123_nav.pdf) | These document the navigation sources and ship reference point. They do not identify a particular radar scatterer. |
| [Archived NAVAREA IV bulletin 1495/23](https://seahazards.com/w/NAVAREA4-1495%2F2023) | The regional iceberg limit leaves ice plausible. It does not locate an individual reflector. |

No separate observation at the required time and location was verified.
Independent human review and a contemporaneous, independently sourced
observation would be needed to support a stronger identification claim.
No organization was contacted.

## Four additional public voyages

[Track ingestion](../agents/expansion_tracks.py) checks the byte size,
SHA-256, archive member, timestamps and source-flag counts. Of 11,296,333
new rows, 484 are gaps and 69 are interpolated. Only 11,295,780 carry direct
fixes. Sampling every 60 seconds from each archive's first row yielded
188,258 direct fixes, with 56,505 in the study area.

| Voyage | Archive rows | Sampled fixes in area | Catalogue records | New interior acquisitions |
| --- | ---: | ---: | ---: | ---: |
| M184 | 2,929,665 | 24,187 | 340 | 2 |
| MSM111 | 2,776,259 | 3,293 | 60 | 0 |
| MSM120 | 3,092,155 | 7,190 | 152 | 0 |
| MSM129/2 | 2,498,254 | 21,835 | 388 | 4 |
| **Total** | **11,296,333** | **56,505** | **940** | **6** |

The [catalogue screen](../agents/navigation_expansion.py) uses the
[Phase 2 study area and overlap rules](PHASE2.md) with a 15 km query margin.
It removed 269 confirmed aliases. The remaining 671 catalogue variants
represent 71 satellite acquisition groups. The screen retained alternate
footprints and required every variant of a candidate slice to agree on
interior coverage. Three candidate slices had multiple variants. None
disagreed. The second pass checked each second bracketing the slice, the
original movement allowance, a 15 m/s limit and both spatial boundaries.

Ten candidate records resolve to seven native acquisition groups. Eight
records support six groups in the interior. Two records describe a single
M184 edge case, excluded from the six. All six are HH/HV. Each passed the
existing area and identity checks against reserved data. No new radar pixels
were read. These remain navigation and catalogue matches.

| Inventory | Voyages | Archive rows | VV/VH | HH/HV | Total groups with navigation support |
| --- | ---: | ---: | ---: | ---: | ---: |
| Phase 3 | 3 | 8,466,366 | 1 | 8 | 9 |
| Added | 4 | 11,296,333 | 0 | 6 | 6 |
| **Combined** | **7** | **19,762,699** | **1** | **14** | **15** |

The six groups have no acquisition overlap with Phase 2. The 10 km separation
check found zero conflicts in 54 new-to-original pairs and one conflict
in 15 pairs among the additions. Keep the two nearby MSM129/2 areas together.
The original exclusions in [Phase 3](PHASE3.md) still apply. These seven
voyages represent **only two ships**. Group MSM111, MSM120, MSM123 and
MSM129/2 together, and M184, M212 and M213 together for ship-level holdout.
The HH/HV data require a separate [compatibility review](HH_HV_DEVELOPMENT.md).
The active detector accepts VV/VH only.

## Reproduction

Use Python 3.12 or newer with the repository dependencies. Start from the
[original local Phase 2 and Phase 3 inputs](PHASE3.md#reproduce-the-evidence).
The exact historical receipts require those inputs, including the radar
measurements, land polygons, original archive bundle and local evidence.
The new orbit record binds selected fields checked against both public
XML annotations. It does not authenticate the entire XML files.

Run offline from the repository root with the saved inputs and outputs.

```sh
python -m agents.navigation_motion --verify docs/evidence/navigation_motion_20261212.json
python -m agents.navigation_expansion --verify docs/evidence/navigation_expansion_20261212.json
```

Omit `--verify` and its path to compute a run from locally cached sources.
The expansion bundle at `data/public_navigation/expansion/catalogue.json`
is a JSON array of four objects with keys `voyage`, `url`, and `page`.
The original PANGAEA ZIPs belong under `expansion/tracks/` in the same tree.
Public downloads are opt-in.

```sh
python -m agents.navigation_motion --download
python -m agents.navigation_expansion --download
```

The first command retrieves missing orbit annotations only. The second
uses public track archives and a separate catalogue cache. Live results
can differ in content or provenance from the historical browser export.
This run used public browser downloads because direct Python DNS was
unavailable. The Python download paths were tested with fixtures.

Only the aggregate receipts belong under `docs/evidence/`. Exact locations,
catalogue IDs, evidence of close pairs, tracks and imagery remain local in
the ignored data tree. The run directories are `motion/<hash>/` and
`expansion/runs/<hash>/` under `data/public_navigation/`.

## Tests

The following tests use synthetic inputs and the aggregate receipts.
They do not need the large local archives.

```sh
python -m pytest -q tests/unit/test_azimuth_motion.py tests/unit/test_motion_annotation.py tests/unit/test_independent_radar.py tests/unit/test_navigation_motion.py tests/unit/test_expansion_tracks.py tests/unit/test_navigation_expansion.py
```

On Windows with Python 3.14, the broader regression selection passed
498 tests. One symlink test lacked local privileges and four MLflow
tests were deselected. Ruff lint and format checks passed for 38 files.
This run did not exercise the full GIS, model and MLflow environment.

## Attribution

Navigation tracks are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The processing selects direct fixes, estimates motion, intersects footprints
and reports aggregates. See [Phase 3](PHASE3.md#public-sources-and-attribution)
for the original three archives, including Marandino (2024), MSM123,
[PANGAEA.967498](https://doi.org/10.1594/PANGAEA.967498), and land data.

- Karstensen, Johannes (2023). [METEOR M184, one-second master track](https://doi.org/10.1594/PANGAEA.954821). GEOMAR Helmholtz Centre for Ocean Research Kiel, PANGAEA.
- Kucera, Michal (2022). [MARIA S. MERIAN MSM111, one-second master track](https://doi.org/10.1594/PANGAEA.952940). MARUM, University of Bremen, PANGAEA.
- Schneider, Ralph R. (2023). [MARIA S. MERIAN MSM120, one-second master track](https://doi.org/10.1594/PANGAEA.964021). Institute of Geosciences, Kiel University, PANGAEA.
- Karstensen, Johannes and Dilmahamod, Ahmad Fehmi (2024). [MARIA S. MERIAN MSM129/2, one-second master track](https://doi.org/10.1594/PANGAEA.972534). GEOMAR Helmholtz Centre for Ocean Research Kiel, PANGAEA.
- Contains modified Copernicus Sentinel data 2022–2024. Catalogue via the [Copernicus Data Space Ecosystem](https://catalogue.dataspace.copernicus.eu/odata/v1/Products), annotations and measurements via the [Sentinel-1 open archive](https://registry.opendata.aws/sentinel-1/).
