# Phase 8G-G · Canadian survey records and vessel histories

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026, Newfoundland time · [Implementation plan](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[Previous search](PHASE8G_F.md) · [Frozen results](evidence/phase8gg_collection.json)

**Two RADARSAT-2 products covered the right places. Both missed the radar
times.** The closest interval was 603.847668 seconds away. No dated flight
record established independent visibility. The four Labrador visits retain
105.5070 km² of mapped water for development and **0 km² of independently
measured water**. This search cannot establish that a vessel, iceberg or
flight was absent.

The eight-window packet remains unsent, with zero of two readings received.
No labels or split assignments changed. Both test reservations and all earlier
exclusions remain in force. No image assets were read, no detector was run
and no regional scores were calculated.

## Canadian radar catalogue

The older request in [8G-F](PHASE8G_F.md#survey-coverage) returned HTTP 401.
The [EODMS public catalogue](https://www.eodms-sgdot.nrcan-rncan.gc.ca/search/collections)
exposed product metadata through its STAC interface. No account was created
and no imagery was ordered. [RCM image access](https://www.asc-csa.gc.ca/eng/satellites/radarsat/access-to-data/about.asp)
and any restricted catalogue entries remain outside the search.

| Collection | Product records | Distinct time intervals | Same-day footprint intersections | Also overlapped in time |
| --- | ---: | ---: | ---: | ---: |
| [RCM image products](https://www.eodms-sgdot.nrcan-rncan.gc.ca/search/collections/RCMImageProducts) | 64 | 34 | 0 | 0 |
| [RCM CEOS-ARD](https://www.eodms-sgdot.nrcan-rncan.gc.ca/search/collections/rcm-ard) | 4 | 4 | 0 | 0 |
| [RADARSAT-2 raw products](https://www.eodms-sgdot.nrcan-rncan.gc.ca/search/collections/Radarsat2RawProducts) | 10 | 10 | 2 | 0 |
| **Combined** | **78** | **48** | **2** | **0** |

The [offline comparison](../agents/phase8gg_radar.py) used 12 full-day
queries for 5, 6, 7 and 22 February 2026 UTC in the existing broad box
62°W–50°W, 51°N–60°N. It verified 21 pages, including all nine continuations
and an empty final response for each search. Product IDs were unique within
each collection. Different products can describe the same interval. Even
distinct intervals do not guarantee independent observations.

The private footprint test requires positive intersection area. A shared
edge contributes nothing. Each intersecting product enclosed a different
window. The time check compared its acquisition start and end with the full
[first-to-last radar row interval](PHASE8G_E.md#radar-time-and-search-scope).
Neither interval touched the corresponding observation. A product footprint
alone cannot verify visibility or support an absence label.

The [Canadian Space Agency acquisition plans](https://open.canada.ca/data/en/dataset/d2a5bf2b-064c-4baf-b69e-0986ae6922cf)
were checked separately. The rolling past-plan CSV contained 26,424 records
starting in September 2026. The last interval ended on 1 October. This file
provides no February history.

## Flight logs

The [flight search](../agents/phase8gg_flights.py) checked nine English
and French Open Government queries, 25 distinct datasets and 110 resource
records. The nine airborne [CV-580 index](https://open.canada.ca/data/en/dataset/838aa171-efa0-4951-9fad-37f9d99346ec)
footprints missed the broad search box. Keyword checks on published names
and links are limited to the returned metadata.

The [Canadian Ice Service East Coast listing](https://iceweb1.cis.ec.gc.ca/Prod/page2.xhtml?CanID=11091&lang=en)
contained 44 latest products. Its four rows on the requested dates were
Cabot Strait chart variants sharing one timestamp. The listing is a snapshot,
not a complete flight history. [Daily ice charts](https://www.canada.ca/en/environment-climate-change/services/ice-forecasts-observations/latest-conditions/products-guides/chart-descriptions.html)
can combine several observation methods. In the frozen 2026 Ice Patrol
archive, eight distinct sightings fell on two of the four dates. All eight
were satellite-coded, seven SAT-LOW and one SAT-HIGH. These counts are
season-file checks across the selected dates, with no spatial claim.
**Flight occurrence remains unknown.**

## Vessel identity and length

The [NOAA availability check](../agents/phase8gg_october.py) verified all
273 consecutive dates in the [daily index](https://noaaocm.blob.core.windows.net/ais/csv2/csv2026/index.html)
through 30 September and a separate [October object listing](https://noaaocm.blob.core.windows.net/ais/?restype=container&comp=list&prefix=csv2/csv2026/ais-2026-10-)
with no entries or continuation. Three of the six motion-qualified intervals
had available files in 8G-F. The remaining three occur on distinct October
dates. Their match count is **unknown** and stored as `null`.

The [historical comparison](../agents/phase8gg_hulls.py) used Global Fishing
Watch (2025), [Global AIS-based Apparent Fishing Effort Dataset v3.0.0](https://doi.org/10.5281/zenodo.14982712),
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). This local
noncommercial research analysis filtered the annual fishing-vessel table by
the 55 earlier radio identifiers and counted positive `length_m_registry`
values. No modelled or combined lengths were used. Only aggregates are shared.

- Of 773,165 annual rows for 2012–2024, 87 matched 12 identifiers. Five
  identifiers had lengths and a named registry. None of the 12 matched
  a motion-qualified identity.
- The table predates all six 2026 motion intervals. It provides no verified
  assignment or independently measured length at the radar time. The five
  registry lengths and the five 8G-F AIS lengths must not be added together
  as distinct vessels.
- The [Transport Canada large-vessel workbook](https://open.canada.ca/data/en/dataset/bf00b7f4-e370-46b7-94e4-0bdedc98531b)
  returned HTTP 403. The [ISED maritime service](https://ised-isde.canada.ca/site/spectrum-management-system/en/maritime-information)
  identifies a Coast Guard download. These access checks are separate from
  the replayable counts. No private identifier was sent to a lookup service.

## Coordinator follow-up

1. Seek an authorized copy of corrected flight tracks for the four February
   dates. Use [MANICE §4.1.2, Table 4.2](https://www.canada.ca/en/environment-climate-change/services/weather-manuals-documentation/manice-manual-of-ice/chapter-4.html)
   to request timed positions, leg changes, visibility and left/right radar
   limits. Also obtain observation method, clock uncertainty, weather,
   coverage gaps and independently documented visible areas. Do not turn
   a track buffer into an assumed visibility mask.
2. Recheck the three remaining dates once NOAA publishes October files.
   Preserve the current snapshot. Seek authorized dated MMSI assignments
   and independently measured overall lengths with source, units, validity
   periods and conflicting histories.
3. Use the [private intake](PHASE8G_F.md#future-reference-submissions)
   with separately confirmed checksums. Keep this evidence away from
   readers. No contact or access application was made. Resume review only
   when directed and retain the [border protocol](PHASE8G_E.md#border-protocol-v1).

## Verification

```sh
python -m agents.phase8gg --verify
python -m agents.phase8gg --local --verify
python -m pytest -q tests/unit/test_phase8gg.py tests/unit/test_phase8gg_radar.py tests/unit/test_phase8gg_flights.py tests/unit/test_phase8gg_october.py tests/unit/test_phase8gg_hulls.py
```

The [public verifier](../agents/phase8gg.py) checks the earlier commitments,
current source selections and aggregate digest. Local replay repeats all
four comparisons offline, then checks the existing packet and reports
reader status separately. It needs the earlier radar annotations, private
plans, traffic inputs and 2026 Ice Patrol file. Under the ignored
`data/research/phase8gg/` directory, keep the following original inputs.

| Directory | Pinned replay inputs |
| --- | --- |
| `rcm/` | `past.csv` and `stac/<day>-<collection>-<zero-based page>.json` from the radar query builder |
| `flights/` | Sixteen `<key>.raw` files from the flight query list. The East Coast snapshot keeps only the numbered name and time cells, without form state or links. |
| `october/` | `index.html` and `listing.xml` |
| `hulls/` | `14982712.json`, `schema.json` and the publisher-verified `fishing-vessels-v3.csv` |

Public catalogues change. Recheck new evidence separately without replacing
these inputs. Retain the [Sentinel and shoreline credits](PHASE8G_D.md#attribution).
