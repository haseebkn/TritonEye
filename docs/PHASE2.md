# Phase 2 — Public navigation and historical satellite overlap

11 December 2026, St. John's. [Aggregate result](evidence/public_navigation_20261211.json)
· [Public sources and access limits](OPEN_DATA.md) · [Phase 1](PHASE1.md)

**Start with the single MSM123 VV/VH candidate.** Its estimated ship position
falls inside a Sentinel-1 footprint in the Newfoundland and Labrador study
area. The other eight candidates use HH/HV, which the current detector
cannot process. All nine need precise navigation and pixel checks before
any claim about detection or identity.

## Measured yield

| Voyage | 10-minute fixes | In region | Catalogue records | Distinct slices | Datatakes | VV/VH candidates | HH/HV candidates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [MSM123](https://doi.org/10.1594/PANGAEA.967497) | 4,717 | 4,532 | 622 | 311 | 44 | 1 | 5 |
| [M212](https://doi.org/10.1594/PANGAEA.987138) | 4,895 | 1,055 | 854 | 427 | 53 | 0 | 2 |
| [M213](https://doi.org/10.1594/PANGAEA.993376) | 4,466 | 212 | 108 | 54 | 7 | 0 | 1 |
| **Total** | **14,078** | **5,799** | **1,584** | **792** | **104** | **1** | **8** |

Each original slice had a second catalogue listing in cloud-optimized
GeoTIFF (COG) format. In this run all 792 pairs shared the native slice
identity, exact acquisition interval and footprint. A satellite datatake
can contain several slices. Counting the spacecraft, absolute orbit and
datatake together gave 104 distinct groups, of which 27 were VV/VH and 77
were HH/HV. Each of the nine candidates came from a different group.

Of the 792 slices, 38 lacked navigation fixes bracketing the full acquisition,
320 had an estimated position outside the study area, and 425 missed the
satellite footprint beyond the movement allowance. The other nine were
interior candidates. No edge cases remained. A second calculation using
a polygon winding test independently reproduced all nine.

These are selected research voyages by two ships. They cannot measure
regional recall or the prevalence of vessels without AIS. Navigation fixes
stay separate from AIS reception and from the competing vessel pool.
**Zero labels were admitted.** No radar files were downloaded, no imagery
was opened, and no benchmark, reservation, split or training data changed.

## Run the collection

Use Python 3.12 or newer from the repository root. This command uses only
the standard library. The default fetches missing full PANGAEA HTML
tables and [Copernicus catalogue](https://documentation.dataspace.copernicus.eu/APIs/OData.html)
pages over public HTTPS. It never requests an account, model or product
download. No organization needs to be contacted.

```sh
python -m agents.public_navigation
python -m agents.public_navigation --offline
```

The second command reuses the latest receipts in the local HTTP cache.
Use `--refresh` to fetch fresh copies. Earlier responses remain on disk.
The optional `--textfile` path reads PANGAEA tabular exports, checks
citation, licence, columns, dates, row count and bounds, and has separate
cache entries. The default HTML path also requires exact normalized
matrix hashes. Use the same source format when replaying.

### Reproduce the saved result in this checkout

Direct Python networking was unavailable during collection. The three
complete PANGAEA tables and three complete OData responses were acquired
through public web pages. The local inputs were saved on 12 December UTC
(11 December in St. John's). Their hashes describe the normalized tables
and browser-rendered JSON. HTTP response bytes and exact server retrieval
times were unavailable. These inputs live under ignored `data/` and are
separate from the downloader cache. A fresh clone can use the online
command but will have its own provenance and run ID.

```sh
python -m agents.public_navigation --offline --matrix-dir data/public_navigation/matrix --catalogue-bundle data/public_navigation/catalogue.json
python -m agents.public_navigation --matrix-dir data/public_navigation/matrix --catalogue-bundle data/public_navigation/catalogue.json --verify docs/evidence/public_navigation_20261211.json
```

Verification always runs offline and never rewrites evidence. It checks
the canonical public summary, including the digest of the recomputed
private evidence. The saved run ID is
`147d2c1d1599f9822963ace28408355ee54447edaf91c793ff70f56763b92969`.

- Each `<voyage>.tsv` has five trimmed cells per row, tab separators,
  UTF-8, LF line endings, a final newline and no header. The complete
  tables are pinned by SHA-256 in [public_tracks.py](../agents/public_tracks.py).
  The authors and licences are recorded in the aggregate result.
- The bundle is a JSON array with exactly one object per voyage. Each
  object contains `voyage`, the exact generated `url` and the entire OData
  `page` object. A bundled result must fit one page per voyage. The
  direct downloader follows validated pagination and checks total counts.
- On success, look under `data/public_navigation/runs/<run-id>/`.
  Share only `public_summary.json`. Keep `private.json` local. It holds
  request receipts, candidate intervals, estimated coordinates, distances,
  product IDs, aliases and catalogue records. Conflicting outputs will
  not be overwritten. Missing, malformed or incomplete inputs exit nonzero.
  A valid query returning no products is counted as zero.

## Screening assumptions

1. Select UTC dates with fixes within or up to 15 km from the
   [study polygon](../configs/aois/newfoundland_labrador.geojson). Query
   the full interval between those dates, including gaps, for intersecting
   Sentinel-1 IW GRDH metadata. Require a count, unique UUIDs, consistent
   acquisition times and valid regional footprints. Collapse confirmed
   aliases using the existing [acquisition rules](ACQUISITION_RELIABILITY.md).
2. Require navigation coverage across the entire acquisition. Reject
   adjacent fix gaps over 12 minutes or implied speed above 15 m/s.
   Maximum gaps on the full tracks were 266, 10 and 59 minutes respectively.
   Never extrapolate. Interpolate longitude and latitude at the slice
   midpoint and require that estimate inside the original study polygon.
3. Allow travel at the speed bound from the nearer fix to either end
   of the slice, with 60 seconds for timestamp precision. Add the distance
   from that fix to the midpoint estimate. Inside the footprint, a point
   beyond this buffer from the boundary is `interior`. A closer point
   is `uncertain_edge` inside or `possible_edge` outside. The edge
   distances use a local approximation. The movement allowance is a
   screening assumption, not a calibrated error bound.

## Before using imagery

[Phase 3](PHASE3.md) records the navigation refinement, split checks and
bounded review completed after this initial screen.

Check the [one-second MSM123 navigation archive](https://doi.org/10.1594/PANGAEA.967498)
for the VV/VH interval first. Verify clock alignment, the native image-row
time and motion. Check the scene against split and exposure records before
opening pixels. Require valid radar support in both bands, water eligibility
and independent review of competing reflectors. Keep the two Meteor voyages
together in any ship-level split. Leave the HH/HV candidates separate for
future work with a suitable detector. Preserve all existing quarantine rules.

## Verification

The offline Windows run used Python 3.14. The focused Phase 1 and Phase 2
suite passed 211 tests, skipped one Windows symlink check and deselected
four MLflow tests. The new tests cover transport, replay, tables, pagination,
geometry, uncertainty, duplicate listings, aggregate exports and failures.
The HTTP client and raw response parsers were exercised with fixtures.
Live Python downloads and multi-page responses remain unverified. The
full geospatial and MLflow suite needs the pinned project environment.

```sh
python -m pytest -q tests/unit/test_historical_catalogue.py tests/unit/test_public_cache.py tests/unit/test_public_tracks.py tests/unit/test_track_geometry.py tests/unit/test_voyage_overlap.py tests/unit/test_public_navigation.py
python -m scripts.collection_receipt --verify
```
