# HH/HV detection and VV/VH discovery

12 December 2026 · [Previous navigation study](NAVIGATION_MOTION.md)

**The HH/HV research detector ran on 16 calibrated development windows.**
The public catalogue search found 48 additional VV/VH acquisitions over
three offshore sites. These results answer different questions. The first
tests whether native inputs work with the detector. The second identifies
places and times where suitable radar coverage exists. Neither study
added a verified vessel label.

The [subsequent intake and validation](M184_VALIDATION.md) calibrated
M184 and one central VV/VH window and screened the original development
candidates for shoreline clutter. The catalogue and listing counts below
describe the earlier discovery step.

## Native HH/HV replay

The [development command](../agents/hh_hv_development.py) connects the
[reserved transfer windows](RESERVED_HH_HV_TRANSFER.md) to the existing
[frozen local contrast generator](HH_HV_CANDIDATES.md). The original
eight-area workflow and the navigation proposals are separate populations.
No new satellite imagery was required for this run.

| Processing diagnostic | Coastal | Offshore | Total |
| --- | ---: | ---: | ---: |
| Native 512 × 512 windows | 8 | 8 | 16 |
| Pixels with full background support | 1,634,432 | 1,634,432 | 3,268,864 |
| Candidate components | 2,711 | 134 | 2,845 |
| Single-pixel components | 857 | 101 | 958 |
| Complete 75 × 75 context | 2,588 | 119 | 2,707 |
| Peaks exceeding both band thresholds | 222 | 0 | 222 |

Each of eight acquisitions contributed both a coastal and an offshore
window. Four acquisitions belong to development training and four to
development validation. All 32 calibrated bands matched the saved rasters.
All 4,194,304 input pixels were valid. The complete background ring
excludes 30 pixels on each side, leaving 452 × 452 evaluated centres
per window. Of 138 incomplete contexts, 135 hit a boundary and three
would clip the component. All candidates remain in the private record.

Coastal windows generated **20.2 times** as many components as offshore
windows over equal pixel support. These coastal samples include land.
There is no shoreline filter here, so this ratio is useful for estimating
review workload. It cannot establish a false-alarm rate. Of the 134
offshore components, 101 were single pixels. Requiring both bands at the
peak would discard every offshore candidate. Retain the frozen thresholds
until independent evidence can quantify the effect of a change.

### What the adapter checks

- Bind the reservation, collection, source manifest, geographic groups,
  footprints, offsets, splits and paired inputs to their original checksums.
  Stop before reading pixel arrays if an area has changed. Only development
  train and validation are accepted.
- Match the SAFE identity, acquisition group, times, polarization, shared
  geolocation grid and clock across the XML files. Require native IW GRDH,
  HH followed by HV, 10 m spacing and the same thermal-noise processing
  state as the reserved collection.
- Use native uint16 digital numbers and the correct row and column offsets.
  Reject windows outside the calibration grid. Recompute sigma-nought dB
  with [Calibrator](../agents/calibration.py). Match the little-endian
  float32 band-first bytes against [checksums](../configs/candidates/hh_hv_calibrated_windows_v1.json)
  derived separately from the sealed two-band GeoTIFFs. To reproduce a
  digest with Rasterio, hash `np.ascontiguousarray(dataset.read(), dtype="<f4").tobytes()`
  with SHA-256 after verifying the original file and area.
- The [native adapter](../agents/hh_hv_native.py) applies the frozen 61 × 61
  background, 11 × 11 guard and 8/6 dB HH/HV thresholds. Either band can
  trigger. The output is an eight-connected group with a peak pixel,
  bounding box and context status. The peak location is relative to the
  native window. These are unclassified radar returns.

See the [aggregate detector report](evidence/hh_hv_development_20261212.json).
The active xView3 model, its VV/VH input contract, the watcher, locked
test areas, alert policy and the ship-versus-iceberg classifier are unchanged.
No HH/HV data were fed into the VV/VH model. Accuracy, recall, and the effect
of a classifier on candidate counts remain unmeasured.

## Public navigation inventory

The [HH/HV intake](evidence/navigation_hh_inventory_20261212.json) groups
the original eight and the six additional navigation-supported acquisitions
by native datatake. **Nine of 14** pass the metadata separation checks.
One lies too close to an existing area, and two pairs account for four more
holds. A separate edge case remains excluded. Both members of each close
pair stay together. Voyages on the same hull remain dependent.

These nine are candidates for metadata inspection only. Actual storage-block
coverage, local water and ice conditions, radiometry, geolocation, navigation
timing and alternate reflectors still need verification before interpreting
new imagery. None of these 14 acquisitions contributed to the detector
counts above.

## Additional VV/VH coverage

The [discovery command](../agents/navigation_vv_discovery.py) revisited seven
public Copernicus catalogue searches spanning parts of 2022–2025. Of 2,524
records, 772 were IW GRDH VV/VH. After removing 301 confirmed aliases,
471 variants represented 386 slice stems in 50 native acquisition groups.
One previously exposed group and one original navigation match were
excluded. The [48 additional groups](evidence/navigation_vv_discovery_20261212.json)
each have a qualifying slice.

| Survey site | Acquisition groups |
| --- | ---: |
| West | 19 |
| Central | 20 |
| East | 9 |

The three 15 km radius sites were selected using historical footprint
coverage. The western location was refined after viewing catalogue metadata.
This favours repeated observations and limits geographic diversity. Keep
repeats grouped by site. Every retained variant must contain the full disk
and have online catalogue status. The screen checks the study boundary,
10 km separation, existing navigation proposals, prior areas, held-out
swaths, mapped land and provisional fixed installations. It does not
establish water or ice conditions at the acquisition time. The 48 are
coverage leads. Do not add them to the 15 navigation-supported groups.

### Independent track check

The [Amundsen check](evidence/navigation_amundsen_20261212.json) downloaded
five public one-second intervals for 17, 19, 21, 24 and 26 June 2024,
covering the archived VV/VH passes during Leg 1. It included a two-second
margin on each side. All 918 expected positions were present. The source
indicator was missing on all rows, so the records were retained for
geometry checks only. Of 35 distinct slices, 27 had the ship outside the
study region at the midpoint. In eight the ship was inside the region
but outside the matching footprint. **No geometric match was found.**
This says nothing about other vessels or AIS transmission.

### External metadata

The [Embed2Scale audit](evidence/navigation_vv_external_20261212.json)
checked 2,010 US samples. All reported geographic centres agree with their
rectangle centres within 1 cm, and each pixel index fits the declared
264 × 264 dimensions. No GeoTIFF was read to verify orientation, affine
transforms or band order. No centre was inside the study area.

The filename date was one day after the Unix UTC date for 1,258 entries.
The original values are preserved. There were 901 timestamps and 1,557
distinct MMSI tokens. Connecting rows by either repeated token or timestamp
produced 471 components, the largest containing 719 rows. A random row split
could therefore leak information. Keep this US source separate from NL.
No training or evaluation split was assigned.

## Offline replay

Use the repository environment with NumPy and SciPy. The development run
needs the original ignored native release. The regional searches require
the [historical catalogue bundles](PHASE2.md), the
[expansion inputs](NAVIGATION_MOTION.md), pinned land data and local evidence.
The public summaries omit positions, product IDs, ship identifiers and pixels.
These commands check both the public aggregates and saved local records.

```sh
python -m agents.hh_hv_development --verify docs/evidence/hh_hv_development_20261212.json
python -m agents.navigation_hh_inventory --verify docs/evidence/navigation_hh_inventory_20261212.json
python -m agents.navigation_vv_discovery --verify docs/evidence/navigation_vv_discovery_20261212.json
python -m agents.navigation_amundsen --verify docs/evidence/navigation_amundsen_20261212.json
python -m agents.navigation_vv_external --verify docs/evidence/navigation_vv_external_20261212.json
python -m agents.navigation_archive --hh-only --verify docs/evidence/navigation_archive_hh_20261212.json
python -m agents.navigation_archive --verify docs/evidence/navigation_archive_20261212.json
```

Omit `--verify` and its path to compute results from the local inputs.
Outputs are keyed by content hash under `data/public_navigation/`. A new
checkout without the local data can still run the synthetic and release
metadata tests.

On Windows with Python 3.14, the broader regression selection passed
619 tests. One symlink test lacked local privileges and four MLflow tests
were deselected. Ruff lint and formatting checks passed on 51 files.
The full GIS, MLflow and trained-model suites were outside this run.

```sh
python -m pytest -q tests/unit/test_hh_hv_development.py tests/unit/test_navigation_hh_inventory.py tests/unit/test_navigation_vv_discovery.py tests/unit/test_navigation_amundsen.py tests/unit/test_navigation_vv_external.py tests/unit/test_navigation_archive.py
```

### Additional public inputs

- `python -m agents.navigation_amundsen --queries` prints the five exact
  public CSV URLs and filenames for `data/public_navigation/amundsen/`.
- `python -m agents.navigation_vv_external --import-csv ship_labels_metadata.csv`
  imports only the [pinned file](https://huggingface.co/datasets/embed2scale/S1-single-ship-downstream/blob/f72be474b44c339ef9870f4a2641c99589d7c6b9/ship_labels_metadata.csv)
  after checking its byte size and SHA-256.
- `python -m agents.navigation_vv_discovery --download 2026-12-01 --days 7`
  is an example of adding a new catalogue search. It accepts one to seven
  UTC days. It requires the existing historical inputs for de-duplication.
  The example was tested with fixtures. Direct Python DNS resolution was
  unavailable during the study. The five CSVs and external table were
  retrieved from the public publishers through a browser.

### Public object listings

The [archive check](../agents/navigation_archive.py) selects the earliest
isolated M184 proposal and the earliest eligible original VV/VH product
for each survey site. It requires two measurement files, both annotations
and both calibration XMLs per product. It checks the selected object keys,
byte counts and ETags. These observations do not verify file contents,
valid pixels, a storage-block boundary or a vessel identity.

The public [M184 listing](evidence/navigation_archive_hh_20261212.json)
showed both HH/HV measurements totalling 907,601,258 bytes and four
metadata files totalling 5,540,107 bytes. The normalized listing was
recorded from the browser. No measurement was downloaded for this probe.

The [four-product listing audit](evidence/navigation_archive_20261212.json)
also confirmed both VV/VH measurement files, two annotations and two
calibration files for the earliest eligible product at each of the west,
central and east sites. The six VV/VH measurements total 2,931,867,507
listed bytes. These browser observations cover three of the 48 groups.
The remaining 45 have catalogue evidence only. No new imagery or labels
entered the dataset through this check.

Use `python -m agents.navigation_archive --queries` to print the four
listing URLs. The optional `--check-live` mode reads public XML listings
only and checks existing observations for drift. Add `--hh-only` to
restrict it to M184. The normalized object sizes and ETags are stored
locally in `hh_inventory/listings.json` and `vv_discovery/listings.json`
under `data/public_navigation/`. Offline replay checks these selected fields.
The direct Python client could not resolve the archive host in this environment.

## Attribution

- Contains modified Copernicus Sentinel data 2022–2026, accessed via the
  [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/) and
  [public Sentinel-1 archive](https://registry.opendata.aws/sentinel-1/).
  Original voyage and land credits are in the [navigation study](NAVIGATION_MOTION.md)
  and [Phase 3](PHASE3.md#public-sources-and-attribution).
- Amundsen Science and ArcticNet. [CCGS Amundsen navigation](https://doi.org/10.5884/12447),
  [ERDDAP](https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.html),
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Time subsets were
  extracted and compared with radar footprints.
- [Embed2Scale, S1 single-ship downstream](https://huggingface.co/datasets/embed2scale/S1-single-ship-downstream),
  [DOI](https://doi.org/10.57967/hf/10683). CC BY 4.0 covers the authors'
  contributions. The dataset card describes the underlying NOAA Office for
  Coastal Management, Marine Cadastre and US Coast Guard terms separately.
  The audit reports aggregate metadata checks only.
