# Phase 5 offshore VV/VH intake

The [coverage survey](POLARIZATION.md#additional-vvvh-coverage) identified 48
acquisitions over three fixed offshore anchors. The first central crop already
appears in the [earlier intake](NAVIGATION_INTAKE.md). The [batch
command](../agents/phase5_vv.py) schedules the remaining 47 original SAFE
products, with one 512 by 512 native window per acquisition.

| Offshore site | Catalogue groups | Earlier crop | Scheduled |
| --- | ---: | ---: | ---: |
| West | 19 | 0 | 19 |
| Central | 20 | 1 | 19 |
| East | 9 | 0 | 9 |
| Total | 48 | 1 | 47 |

All 47 scheduled windows passed [offline verification](evidence/phase5_complete.json).
The first five used whole-object intake and the remaining 42 used
conditional ranges. The schedule selects products from the frozen
catalogue independently of vessel positions, image brightness and detections.
Dates at the same anchor share geography. The anchors were chosen for
repeated coverage, so a random split by acquisition would risk leakage.
No part of this command assigns splits, admits labels or issues alerts.

## Select the acquisition mode

Use the repository environment with NumPy, the local navigation and
[discovery inputs](POLARIZATION.md#offline-replay), the reservation metadata
and pinned coastal references. Run from the repository root. The default is
offline. The plan writes the local acquisition list with dates and source
URLs to `data/public_navigation/phase5/vv_plan.json`.

```sh
python -m agents.phase5_vv --plan
python -m agents.phase5_vv --group S1A_044569_0551C7 --range-download
python -m agents.phase5_vv --group S1A_044569_0551C7 --verify
```

Only `--range-download` and `--download` enable network access. Both use
the [public Sentinel-1 archive](https://registry.opendata.aws/sentinel-1/)
and automatically check missing listings. Use `--all` in place of
`--group GROUP` to run the schedule sequentially. Completed windows are
replayed offline on a resumed download. The verification mode checks only
local artifacts. It reports missing groups and returns exit code 2 for an
incomplete schedule, 1 for a refused check or 0 when all requested checks pass.

| Mode | Bytes checked on intake | Local retention |
| --- | --- | --- |
| `--range-download` | Four entire XML objects and conditional TIFF byte ranges | XMLs, TIFF directory bytes and approved compressed tiles |
| `--download --ephemeral` | Six entire objects, one group at a time | Same compact record. Temporary full TIFF downloads are discarded. |
| `--download` | Six entire objects | Compact record and both complete TIFFs |

Budget roughly 1 GB per group for whole-object transfer, plus local storage
for retained files. A conditional request requires the listed ETag, HTTP 206,
exact range boundaries, matching total length and the declared byte count.
The reader hashes every retained span. It records four verified whole
objects for this mode. Bytes outside the requested ranges remain unchecked.
The whole-object modes require the listed size and single-part MD5 for
all six files and retain their SHA-256 digests. Unsupported multipart ETags
are refused. Treat the initial archive listing as a publisher observation.

## Import browser downloads

The earliest west and east listings are already recorded in the earlier
inventory. For the other groups, save the public bucket response from
`listing_url` and use `--listing PATH` on the first import. Accepted formats
are the complete S3 ListObjectsV2 XML or an object mapping each of the six
relative keys in `urls` to an array of integer size and unquoted ETag.
Normalized manual observations rely on the supplied transcription. Inspect
the prefix and compare with the public source before importing. A cached
listing is immutable.

```sh
python -m agents.phase5_vv --group S1A_044569_0551C7 --import-dir downloads --ephemeral
python -m agents.phase5_vv --group S1A_044627_0553C9 --import-files iw-vv.tiff iw-vh.tiff
```

Directory import checks direct children by size and digest, ignoring unrelated
files. Explicit imports reject unknown and duplicate files. Browser downloads
are left untouched. Ordinary imports can accumulate partial files across runs.
When using `--ephemeral` for browser imports, keep both full TIFFs available to
the same invocation. Only their verified ranges enter the cache. The four
annotation and calibration XML files persist in every mode.

## Reproduce a window

`data/public_navigation/phase5/vv/<group>/` holds the private record, local
summary, normalized listing, verified XMLs, TIFF byte ranges and
`sigma0.npy` in little-endian float32 VV then VH order. Only the aggregate
results should be published. The command binds each selected SAFE to the
survey and uses the [native intake checks](NAVIGATION_INTAKE.md#scope-and-safeguards)
for co-registration, acquisition identity, timing and calibration.

Before decoding tiles, the regional check tests the actual storage footprint,
prior exposure, unassigned proposals, held-out scenes and the 15 km offshore
disk. A batch can reuse a polygon scan at exactly the same coordinates and
radius. Each reuse rechecks the full land polygon digest, projection, study
area, shoreline controls and infrastructure. Each scene still receives its
own storage and exposure checks. The mapped-water decision cannot establish
historical ice or sea conditions.

Replay hashes the retained ranges before decoding, recalibrates the window
and checks the local array and both records. It also verifies any retained
whole TIFFs from the whole-object mode. Ephemeral replay cannot rehash
discarded full files. Keep the original whole-object digests for a future
source comparison.

As a local control, reading the earlier central product through both the
whole-object and simulated conditional-range paths reproduced the
[original calibrated digest and guards](evidence/navigation_intake_central_20261212.json).
The second path read 9,177,864 distinct source bytes, including 3,875,247
TIFF bytes, from the 964,591,725-byte product subset. This test used locally
cached files and adds zero acquisitions to the schedule. The synthetic
[unit tests](../tests/unit/test_phase5_vv.py) exercise HTTP response checks,
interrupted imports, replay, integrity failures and the exposure gate.

Contains modified Copernicus Sentinel data. Land polygons © OpenStreetMap
contributors, ODbL. See [source credits](POLARIZATION.md#attribution).
