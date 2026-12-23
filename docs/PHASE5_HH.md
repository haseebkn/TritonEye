# Phase 5 HH/HV collection

12 December 2026 · [Aggregate receipt](evidence/phase5_hh_20261212.json) ·
[Offline collector](../agents/phase5_hh.py)

The collection adds **20 previously unread 512 × 512 windows at ten sites**
using four existing Sentinel-1A IW GRDH acquisitions. The new windows
expand geographic and seasonal coverage within those swaths. They add
zero new acquisitions, vessel labels or verified empty areas.

| Sampling area | Sites | Summer windows | Winter windows |
| --- | ---: | ---: | ---: |
| Trepassey harbour area, Avalon Peninsula | 1 | 2 | 1 |
| Offshore south and east of Avalon | 4 | 8 | 4 |
| Labrador Sea | 5 | 5 | 0 |
| Total | 10 | 15 | 5 |

The Avalon sites share the 23 August 2022, 18 August 2023 and 4 December
2023 acquisitions with [Argentia](PHASE4.md). December is meteorological
winter. The Labrador Sea sites share the 30 August 2022 acquisition with
the [earlier offshore window](HH_HV_TRIAL.md). That acquisition was chosen
using research-vessel navigation. The five new Labrador centres were
selected independently of that position, but the source selection still
matters. Keep those five with their parent when considering any future
split. The other fifteen also form a connected group through repeated
sites and common acquisitions. All twenty remain unassigned and excluded
from training and accuracy measurements. The design cannot isolate a
seasonal effect or represent regional vessel prevalence.

## Checks before any radar pixels are decoded

The collector uses only the existing public archive cache. It checks
24 files totalling 3,950,909,979 bytes against their pinned sizes and
single-part ETags and stores SHA-256 digests. No new downloads were
needed. Candidate centres were screened with catalogue geometry,
annotation grids, storage layout and mapped coastlines. No radar scores,
ship observations or reviewer marks determined the new coordinates.

The [native intake checks](NAVIGATION_INTAKE.md) apply to both bands and
each complete set of storage tiles. They protect earlier exposures,
planned areas, quarantined regions and held-out scenes. We also reserve
a 20 km radius around earlier public reads and each VV/VH survey anchor.
Across the new storage envelopes, the closest clearance to a different
site or protected region was 13,009 m, above the 10 km guard. Repeated
visits to the same site deliberately share geography.

At Trepassey, four of nine points on each native grid fall on mapped
land. The other five fall outside mapped land. For each offshore site,
the entire 6 km disk cleared the pinned shoreline and fixed-installation
checks. The lowest conservative land clearance beyond the disk was
33,722 m. These checks establish map context only. Ice, actual shoreline
conditions at acquisition time and vessel presence remain unknown.

## Replay

Use the original local catalogue bundles, benchmark and reservation
metadata, regional controls and pinned shoreline polygons from the
[native intake](NAVIGATION_INTAKE.md). The two source pairs are the
[fresh trial inputs](HH_HV_TRIAL.md#reproduce) and the
[Argentia repeats](PHASE4.md#source-integrity-and-replay).

```sh
python -m agents.hh_hv_fresh --audit
python -m agents.hh_hv_repeats --audit
python -m agents.phase5_hh --plan
python -m agents.phase5_hh --publish
python -m agents.phase5_hh --verify
```

Planning reads metadata and checks source bytes without decoding image
tiles. Publication writes the full acquisition plan before reading pixels,
then saves the arrays and private manifest in
`data/public_navigation/phase5/hh/`. Existing artifacts must match exactly.
Verification recomputes the plan, all arrays, the manifest and the public
receipt offline. Only the aggregate receipt belongs in version control.

The 40 calibrated bands contain 10,485,760 valid samples, stored as HH
then HV in little-endian float32 sigma-nought dB. Across 10,280 pointwise
checks the largest difference was 0.0000008 dB. Both calculations use the
same supplied calibration tables. This tests interpolation and offsets,
without independently validating radiometric accuracy.

Contains modified Copernicus Sentinel data (2022 and 2023), via the
[Sentinel-1 open archive](https://registry.opendata.aws/sentinel-1/).
Land polygons © OpenStreetMap contributors, ODbL, via
[OSM land polygons](https://osmdata.openstreetmap.de/data/land-polygons.html).
The original targeted source is described in the
[navigation expansion and credits](NAVIGATION_MOTION.md).
