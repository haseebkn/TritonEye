# Phase 5 public observations

13 December 2026 · [Aggregate evidence](evidence/phase5_observations_complete.json)
· [Screening code](../agents/phase5_observations.py)

**One additional VV/VH acquisition covered the estimated position of the
research vessel on MSM112.** Its proposed window conflicts with existing
training and quarantine areas. The window remains excluded. The separate
MSM129/1 catalogue added one offshore coverage lead at the western survey
site. It has no matched vessel and stays outside the [original 48 survey
groups](POLARIZATION.md). Neither result admits imagery, a label or a split.

## Navigation results

Both voyages were on RV Maria S. Merian. Treat them as dependent on each
other and on the earlier voyages on this hull. The vessel tracks informed
only a separate observation check. The fixed survey sites stayed unchanged.

| Observation | MSM112 | MSM129/1 |
| --- | ---: | ---: |
| Catalogue dates in UTC | 6–7 Oct 2022 | 3–5 Jun 2024 |
| Ten-minute positions in excerpt | 181 | 361 |
| Positions in the NL polygon | 126 | 261 |
| Catalogue records | 38 | 60 |
| Variants after removing exact aliases | 38 | 30 |
| Distinct radar acquisitions | 3 | 5 |
| Variants lacking a complete time bracket | 10 | 8 |
| Variants outside NL at the estimated midpoint | 0 | 8 |
| Variants outside the footprint | 26 | 14 |
| Interior variants | 2 | 0 |
| Distinct acquisitions with an interior match | 1 | 0 |
| Matching acquisitions on spatial hold | 1 | 0 |

The seven earlier catalogues contained 2,524 records. None fell within the
two new excerpts. Two new Copernicus Data Space searches supplied the 98
records above. We used the [existing interpolation and motion buffer](PHASE2.md).
The two MSM112 products represent one native slice. Both place the estimate
about 56.6 km inside the footprint with a 2.1 km movement allowance. The
6 km proposal disk fails the 10 km guard against prior regions in both
variants. The ineligible acquisition also stays out of the search for new
offshore coverage. We skipped the [one-second follow-up](https://doi.org/10.1594/PANGAEA.957657)
and opened no pixels. A catalogue overlap alone cannot identify a radar return.

The [Amundsen Science navigation table](https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.html)
offers a second source. The plan pairs six bounded one-second requests
with seven archived HH/HV acquisitions across 2022–2025. Each request
extends two seconds beyond the relevant slice intervals. The [earlier checkpoint](evidence/phase5_observations_20261212.json)
had six pending requests. All six queries have now returned a response.

| Date (UTC) | Position fixes | In the study region | Missing seconds within a returned file |
| --- | ---: | ---: | ---: |
| 3 October 2022 | 308 | 0 | 0 |
| 16 August 2023 | 309 | 0 | 3 |
| 16 June 2024 | No rows | Unknown | No file |
| 18 June 2024 | 307 | 307 | 0 |
| 23 June 2024 | 312 | 0 | 0 |
| 9 August 2025 | 281 | 0 | 0 |

The five CSVs supplied 1,517 fixes. All lacked GPS source information,
so their use is limited to geometry checks. Of 71 retained radar variants,
56 were outside the region, 12 missed the footprint and three lacked
continuous navigation. None supplied a vessel match. No pixels were
opened for this comparison.

For 16 June the browser displayed ERDDAP's 404 response specifying zero
matching rows. The cache records the exact query and a whitespace-normalized
copy of the message. This is an observation gap. The two acquisitions that
day have no navigation screen. The downloader recognizes only this explicit
response for the requested table. Generic HTTP errors leave inputs pending.
A subsequent CSV can supersede this marker for a new run. The original
snapshot still checks its marker when replayed.

## AIS and optical context

None of the 48 survey dates had a local daily AIS file using the
[existing archive convention](HH_HV_OFFSHORE.md). No AIS tracks were
reviewed. [NOAA AccessAIS](https://coast.noaa.gov/accessais/) focuses on
US waters. [Canadian Northwest Atlantic vessel density](https://open.canada.ca/data/en/dataset/248e2e14-456c-414e-b093-14022d367fb0)
and [Transport Canada indicators](https://tdih-cdit.tc.canada.ca/en/marine-and-port-dashboard-supplementary-information)
aggregate vessel activity. They cannot supply a timestamped position
for an individual SAR acquisition.

We ran 48 [Earth Search Sentinel-2 L2A metadata queries](https://github.com/Element84/earth-search/blob/main/docs/collections/sentinel-2-l2a.md)
using a box extending 0.1° from the survey centre in both axes and six
hours on either side of the radar start. This includes the original
central window. All 48 public responses reported zero matching items.
The browser read the complete JSON for each distinct URL. We stored a
compact JSON serialization per URL and verified the counts, empty
features and absence of pagination. The normalized responses are identical.
Their hashes identify local copies, not publisher signatures.
No optical pixels were retrieved. These results apply only to this
catalogue, collection, spatial extent and time tolerance.

## Replay

Use the [historical inputs](POLARIZATION.md#offline-replay), including the
regional land and exposure references. Local observation inputs and
content-addressed results stay under `data/public_navigation/phase5/observations/`.
Keep that folder private. Only the aggregate belongs in version control.

```sh
python -m agents.phase5_observations --queries
python -m agents.phase5_observations --optical-queries
python -m agents.phase5_observations --verify docs/evidence/phase5_observations_complete.json
python -m pytest -q tests/unit/test_phase5_observations.py
```

To reproduce the subsets, request the two linked PANGAEA HTML tables.
Keep the inclusive UTC intervals 6 October 2022 18:14 through 8 October
00:14 and 2 June 2024 23:53 through 5 June 11:46. Retain the five trimmed
cells per observation with tabs and one LF per row, without a header.
The importer accepts publisher HTML or these normalized TSVs and checks
their pinned SHA-256 values. Use the exact catalogue URLs printed above.
The JSON importer checks a single complete result, count, product names,
dates, UUID uniqueness and acquisition intervals. The digests identify
local normalized copies. They are not publisher signatures.

```sh
python -m agents.phase5_observations --import-file MSM112.tsv MSM112.html
python -m agents.phase5_observations --import-file MSM112.json MSM112.json
python -m agents.phase5_observations --import-file MSM129_1.tsv MSM129_1.html
python -m agents.phase5_observations --import-file MSM129_1.json MSM129_1.json
python -m agents.phase5_observations
```

The default mode uses local files. Exit 2 signals a partial navigation
audit. Verification returns 0 for an exact reproduction, including a
documented partial run. Invalid inputs and failed comparisons return 1.
Run `--download` to acquire missing navigation and catalogue inputs or
`--download-optical` for optical metadata only. A new run includes newly
available data. Verification first checks the saved private record against
the public receipt, then replays only the inputs recorded at that time.
Later downloads can stay in place. A missing original input fails replay.
For daily AIS files this checks presence only, because the inventory did
not read their contents. The cache refuses writes through symbolic links
and Windows directory junctions.

## Sources

- Winter, Christian (2023). [Master tracks of Maria S. Merian cruise MSM112](https://doi.org/10.1594/PANGAEA.957646).
  Christian-Albrechts-Universität zu Kiel, PANGAEA.
- Karstensen, Johannes and Schlundt, Michael (2024). [Master tracks of
  Maria S. Merian cruise MSM129/1](https://doi.org/10.1594/PANGAEA.972524).
  GEOMAR Helmholtz Centre for Ocean Research Kiel, PANGAEA.
- The two [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) tables
  were subset, normalized and interpolated. Amundsen Science and ArcticNet,
  [CCGS Amundsen navigation](https://doi.org/10.5884/12447), CC BY 4.0,
  supplied the five navigation excerpts and the no-results response.
- Contains modified Copernicus Sentinel metadata from 2022 and 2024,
  accessed through the [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/).
  Land polygons © OpenStreetMap contributors, ODbL.
