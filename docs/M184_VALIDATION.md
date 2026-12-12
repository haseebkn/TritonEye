# New Sentinel-1 windows and the M184 location check

12 December 2026 · [Earlier discovery](POLARIZATION.md) · [Intake](NAVIGATION_INTAKE.md) · [Evaluation protocol](HH_HV_METRICS.md)

**One of eight HH/HV peaks was 52.6 m from the navigation prediction for
RV METEOR.** This was a targeted check using the ship's public track to
select a scene and a window. The 16 development windows used to assess
the shoreline filter form a separate population. The new images are
unassigned, and no operational alerts or training labels were created.

## What was acquired

The first eligible M184 proposal had a high-rate track and usable twin
radar bands. The first eligible central VV/VH product supplied a check of
the second polarization pair at the previously selected offshore site.
Both choices preceded pixel inspection.

| Sentinel-1 IW GRDH product | Files | Source bytes | Calibrated window | Median sigma-nought, dB |
| --- | ---: | ---: | --- | --- |
| [M184, 18 Aug 2022](evidence/navigation_intake_m184_20261212.json) | 6 | 913,141,365 | HH, HV × 512 × 512 | −22.275, −25.803 |
| [Central, 12 Aug 2022](evidence/navigation_intake_central_20261212.json) | 6 | 964,591,725 | VV, VH × 512 × 512 | −17.659, −24.670 |

The intake verified four whole TIFFs and eight XML files against the
[previously recorded listings](evidence/navigation_archive_20261212.json).
The total was 1,877,733,090 bytes. It decoded just the storage tiles
needed for the two crops. All 262,144 samples per band were valid. For
each band the maximum absolute difference across 257 pointwise checks
was 0.0000007 dB. Both calculations used the supplied calibration table.
This tests arithmetic and offsets, with no independent radiometric standard.

The M184 storage tiles approached one other unassigned proposal within
the 10 km separation margin. Its ID is retained in the local dependency
list. Treat these two groups together in future splits. The reviewed crop
itself cleared the other proposals by at least 12,819 m. The central
window uses one of 48 VV/VH discovery groups. The other 47 groups remain
unread in this study. Repeat passes at the same site share geography.

## One public track, one opportunity

The [motion calculation](../agents/m184_motion.py) used 47 consecutive
one-second primary fixes, the paired geolocation grids, local radar
line times and descending Earth-fixed orbits. The observation time was
0.578 s before the catalogue midpoint. The motion model used a five-second
half-window, with two and ten seconds as sensitivity checks. Speed was
0.0222 m/s. The nominal predicted displacement was −0.08 m along azimuth,
well below the native 10 m spacing. It made no visible difference to the
separation rounded to 0.1 m.

Before decoding, a local record fixed the forecast, the matching rule
and all four radii. The [comparison](../agents/m184_validation.py)
checks that record by hash. The frozen contrast generator sees the
full crop without the forecast. The screen then uses native peak
coordinates, projected displacement and the shoreline decision. If
multiple open-water peaks meet the primary criterion, the comparison
abstains. All eight peaks passed the shoreline screen.

| Radius from forecast | Open-water peaks |
| ---: | ---: |
| 50 m | 0 |
| **100 m, primary** | **1** |
| 150 m | 1 |
| 250 m | 1 |

The [location result](evidence/m184_validation_20261212.json) is sensitive
to the assumed tolerance. The candidate spans 79 bright pixels and both
bands exceed their thresholds at its peak. The other seven are single
pixels. Their identities remain unknown. These observations have not
been used to tune the detector.

### Station log

A subsequent check of the [M184 short cruise report, page 6](https://www.ldf.uni-hamburg.de/meteor/wochenberichte/wochenberichte-meteor/m181-m190/scr-m184.pdf#page=6)
found a mooring release at station M184_27-1 in the same UTC minute.
The [station comparison](evidence/m184_station_20261212.json) places
the reported position 6.6 m from the ship track and 46.6 m from the
geolocated peak, using great-circle distances. The log may use the same
navigation sensors as the track. The station operation also calls for
caution about the source of the reflection. This is context for one
event. It is insufficient to identify the reflector or rule out other
vessels or equipment.

## Existing development data

The [shoreline filter](HH_HV_SHORELINE.md) separated 2,391 land peaks
and 312 peaks in the coastal buffer. It retained 142 of 2,845 peaks,
including all 134 offshore peaks. All 33 regional reference checks
passed. The reduction measures review workload.

The [offshore coverage check](HH_HV_OFFSHORE.md) screened 13,790,395
records in two cached daily AIS files. Of the 98,357 time-local records,
none covered the study area. The remaining six windows had no coincident
source. The seven public voyage tracks and five Amundsen subsets did
not overlap these acquisitions. All 134 remain unresolved.

**Precision and recall are undefined.** The [paired evaluation](evidence/hh_hv_metrics_20261212.json)
has 1,581 original peaks and 91 retained peaks across eight validation
windows. None of these windows has an exhaustive independent vessel
inventory. A single known track in a separate crop cannot establish
the denominator for either metric. Keep the classifier, operational
pipeline and held-out data unchanged. The [review pack and scoring
instructions](HH_HV_METRICS.md) cover all evaluated pixels so missed
ships and removed coastal vessels can be counted in a future review.

## Reproduction

Use the [intake instructions](NAVIGATION_INTAKE.md) for the local
cache. Run the forecast after staging the inputs and before calibration.
For subsequent verification with all local inputs and receipts present,
run the commands below. Only aggregate reports belong in version control.

```sh
python -m agents.navigation_intake --site M184 --verify docs/evidence/navigation_intake_m184_20261212.json
python -m agents.navigation_intake --site central --verify docs/evidence/navigation_intake_central_20261212.json
python -m agents.m184_validation --verify docs/evidence/m184_validation_20261212.json
python -m agents.m184_station --verify docs/evidence/m184_station_20261212.json
python -m agents.hh_hv_shoreline --verify docs/evidence/hh_hv_shoreline_20261212.json
python -m agents.hh_hv_offshore --verify docs/evidence/hh_hv_offshore_20261212.json
python -m agents.hh_hv_review_pack --verify
python -m agents.hh_hv_metrics --local --verify docs/evidence/hh_hv_metrics_20261212.json
```

To recreate the station transcription, use the published station row
above in `data/public_navigation/m184_check/station.json`. The fields
are `station`, `event` (Remarks), `utc_minute` (YYYY-MM-DDTHH:MMZ),
`latitude_n` and `longitude_w`. The latter two are arrays with integer
degrees and three-decimal minute strings, using decimal points. The
checker binds these fields to the recorded transcription hash. It
does not authenticate the entire PDF.

On Windows with Python 3.14, 736 regression tests passed. One symlink
test required unavailable privileges and four MLflow tests were
excluded. Ruff lint and formatting passed on 67 files. This run did
not include the full GIS, MLflow or trained-model suites.

## Credits

Contains modified Copernicus Sentinel data 2022 from the
[public Sentinel-1 archive](https://registry.opendata.aws/sentinel-1/).
Karstensen, Johannes (2023). [Master track of METEOR cruise M184 in 1 sec resolution](https://doi.org/10.1594/PANGAEA.954821).
GEOMAR Helmholtz Centre for Ocean Research Kiel, PANGAEA. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
We extracted positions, interpolated them and computed a navigation forecast.
The separate station log is from the University of Hamburg short cruise
report linked above. Land polygons © OpenStreetMap contributors, ODbL.
See [navigation provenance](NAVIGATION_MOTION.md) for the other voyage credits.
