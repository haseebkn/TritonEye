# Phase 8G-F · Independent survey and hull evidence

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026 · [Implementation plan](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[Previous search](PHASE8G_E.md) · [Frozen aggregate](evidence/phase8gf_collection.json)

**No new observation qualified for independent measurement.** All four
Labrador windows had same-day sea-ice swaths over them. The closest swath
was about 46 minutes from the radar observation. Five of 55 AIS identities
had a reported length and a possible IMO number in the new archive.
None belonged to the motion-qualified subset.

The four Labrador visits retain 105.5070 km² of mapped water for
development. Independent coverage remains **0 km²**. The anonymous
eight-window reader packet remains unsent and human review is pending.
No reference labels, split changes, reinstated passes, scoring, detector
runs, test access or new image reads resulted from this search.

## Survey coverage

The [catalogue check](../agents/phase8gf_swaths.py) used the four frozen
windows and original [radar row times](PHASE8G_E.md#radar-time-and-search-scope).
The 20 public [NASA CMR](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html)
requests used the same 62°W–50°W and 51°N–60°N box on 5, 6, 7 and 22
February 2026 UTC. All intersections with the private footprints ran locally.

| NSIDC sea-ice product | Records | Intersecting footprints | Closest interval gap |
| --- | ---: | ---: | ---: |
| [Terra MOD29 v7](https://doi.org/10.5067/IYJ6WFB5RRO4) | 28 | 13 | 131 min |
| [Aqua MYD29 v7](https://doi.org/10.5067/19LD5DIII322) | 29 | 15 | 46 min |
| [Suomi NPP VNP29 v2](https://doi.org/10.5067/GKJ486GAV3HH) | 17 | 10 | 245 min |
| [NOAA-20 VJ129 v2](https://doi.org/10.5067/LZB54MLNK98U) | 16 | 10 | 263 min |
| [NOAA-21 VJ229 v2](https://doi.org/10.5067/6GM1HN7KJSFX) | 17 | 9 | 241 min |
| **Total** | **107** | **57** | **46 min** |

Catalogue time intervals were compared with the full first-to-last
radar row interval. The nearest gap was 2,768.69934 seconds. Each window
was fully enclosed by at least one footprint. No intersecting interval
overlapped the radar interval. These 1 km MODIS and 375 m VIIRS products
describe sea ice. Even a time overlap would still need independent
visibility evidence at the relevant scale. The search used metadata only.
Credit NASA and the National Snow and Ice Data Center for the five
collections linked above, accessed 28 December 2026.

**Other sources remain incomplete.** The [2026 International Ice Patrol
report](https://navcen.uscg.gov/sites/default/files/pdf/iip/Report%20of%20the%20International%20Ice%20Patrol%20in%20the%20North%20Atlantic%202026.pdf)
lists 17 US Coast Guard reconnaissance patrols from March to July
(section 4.1.2). Its separate account of six Canadian Ice Service contract
flights does not establish the February footprints or visibility needed
here. An anonymous EODMS request for the RADARSAT Constellation Mission
collection returned HTTP 401. The [Canadian Space Agency](https://www.asc-csa.gc.ca/eng/satellites/radarsat/access-to-data/about.asp)
describes account and product-specific access. That catalogue search
remains unresolved. No account was created or imagery ordered.

## Vessel identity and measured length

The [offline comparison](../agents/phase8gf_ais.py) used eight complete
compressed files from the [2026 U.S. Nationwide AIS archive](https://www.fisheries.noaa.gov/inport/item/80362).
The [daily listing](https://noaaocm.blob.core.windows.net/ais/csv2/csv2026/index.html)
extended through 30 September. It covered the four February and two
July radar dates plus 18 and 22 September, the available dates of three
of six motion-qualified brackets. The other three brackets occurred in
October. The January 2025 windows remain covered by the separate
[8G-E archive check](PHASE8G_E.md#vessel-identity-and-length).

- The eight files contained 69,980,522 records in 2,040,576,026 compressed
  bytes. The downloader checked the publisher's ETags, sizes and content
  checksums. SHA-256 commitments bind the exact compressed files.
- The time search retained 228,034 fixes during the February intervals
  and 138,255 during July. For each date the interval spans all selected
  radar lines, extended five minutes at each end. All transmitters were
  retained for the existing centre-based test, with a 6 km margin plus
  30 m per second of time difference up to five minutes. No nearby
  reports or bracketing tracks passed. These U.S. reception data cannot
  establish empty Canadian waters.
- A separate identity comparison across the full eight days found
  2,849 reports for five of the 55 original identifiers. All five had a
  positive length and a seven-digit IMO-format value on the same row.
  None matched any motion-qualified identity, even on another day.
  NOAA describes updates to static attributes using its vessel identity
  database. The report time cannot authenticate a length measurement or
  an MMSI assignment interval.
- The [NAFO vessel register](https://www.nafo.int/Fisheries/Monitoring-Control-and-Surveillance/Vessel-Register)
  snapshot held 99 notified vessels, including 81 with an IMO field.
  None of the five values matched. Current fishing authorizations do
  not establish historical radio assignments. The available small-vessel
  registry still lacks the required MMSI history. No vessel identifiers
  were sent to an external lookup.

## Future reference submissions

The [intake](../agents/phase8gf_intake.py) is a separate offline check.
It cannot amend the frozen search, authorize a split or create an
adjudication. Keep the manifest and its source files in private storage.
Confirm usage rights, the complete competing histories and the digest
through a separate channel before use. A checksum establishes integrity.
Human verification is still required for the declarations and contents.

Use schema `tritoneye.phase8gf.references.v1` with these five keys in
addition to `schema`. Supply empty lists when a table has no rows.

| Key | Required contents |
| --- | --- |
| `sources` | Object keyed by lowercase SHA-256. Each entry supplies `source`, `licence`, `lineage_verified` and `research_use_verified`. Both flags must be true. Put each original file beside the manifest under `files/<sha256>`. |
| `surveys` | Source, licence and digest, permission and independence declarations, upstream lineage, independence basis, UTC interval, combined uncertainty in seconds, footprint, visible area and visibility limits. See the [field list](../agents/phase8gf_survey.py). |
| `observations` | Private `cohort` and `window` ID, native `row` from 0 through 511, `mmsi` string and nonnegative integer `uncertainty_us`. Verify association and competing tracks separately. |
| `assignments` | `mmsi`, `hull_id`, `valid_from_utc` and `valid_to_utc`. |
| `lengths` | Same hull and interval fields, positive numeric `length`, `unit` in m, cm, mm or ft, `definition` equal to `length_overall`, and `independently_measured` true. |

Every table row must name its `source_sha256`. The [survey check](../agents/phase8gf_survey.py)
uses WGS84 longitude/latitude polygons or multipolygons. Use a separate
mask for each interval of continuous visibility. The entire radar
interval plus clock uncertainty must fit inside that interval. The mask
must lie within the survey footprint. Visible areas are unioned per visit
before intersection with mapped water, so duplicate sources add no area.
The fixed denominator includes every unobserved area.

The [identity check](../agents/phase8gf_identity.py) derives observation
time from the frozen radar line clock. Use explicit UTC timestamps with
`Z` or `+00:00`. Effective intervals include the start and exclude the end.
One assignment and one measurement must each span the entire closed
uncertainty interval. Conflicting overlapping records, unsupported units,
missing measurements and ambiguous hulls withhold the candidate.
Equivalent lengths are compared after exact unit conversion. Output is
aggregate only. Candidate counts and areas earn zero automatic credit.

## Replay

```sh
python -m agents.phase8gf --verify
python -m agents.phase8gf --local --verify
python -m agents.phase8gf --rebuild --verify
python -m pytest -q tests/unit/test_phase8gf.py tests/unit/test_phase8gf_sources.py tests/unit/test_phase8gf_survey.py tests/unit/test_phase8gf_identity.py
```

The [public verifier](../agents/phase8gf.py) checks earlier commitments,
the protocol and the aggregate digest. Local replay needs the frozen
[8G-E inputs](PHASE8G_E.md#verification-and-next-work) and ignored
`data/research/phase8gf/` files. It repeats the catalogue geometry, checks
the raw file hashes and uses the cached AIS diagnostic. Full rebuild
replaces that cache read with a streaming scan of all eight files using
Python 3.14's Zstandard codec or `backports.zstd` on older Python.
Both commands verify the existing handoff and show reader status
separately. Neither fetches data or writes to the review package.

The private cache contains the 20 CMR responses in `swaths/`, the NAFO
table response in `notified.txt`, and the original daily listing, object
metadata, date-named compressed files and `diagnostic.json` in `noaa/`.
The [CMR query builder](../agents/phase8gf_swaths.py) records collection
versions and bounds. Live catalogues may change. The flight report and
access checks were reviewed separately from the reproducible counts.

For a future authorized bundle, use the separately confirmed digest.

```powershell
python -m agents.phase8gf --references $manifestPath --sha256 $confirmedDigest
```

The next collection priority is a survey log with independently documented
visibility during a frozen radar pass and dated assignment and measurement
records for the outstanding hulls. Preserve both reservations, all earlier
exclusions and the [border protocol](PHASE8G_E.md#border-protocol-v1).
Retain the [Sentinel and shoreline credits](PHASE8G_D.md#attribution).
