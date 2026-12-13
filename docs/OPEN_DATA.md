# Public data for TritonEye

Use self-service public sources only. Skip requests for access, paid archives,
third-party mirrors with unclear rights and sources that require contacting a
provider. The checks below cover publisher records, file listings and access
terms as of 11 December 2026. [Phase 2](PHASE2.md) acquired the three
10-minute navigation tables and public Sentinel-1 catalogue metadata.
The [screening result](evidence/public_navigation_20261211.json) contains
nine candidate acquisition groups in Newfoundland and Labrador (NL).
Phase 2 stopped at catalogue screening. [Phase 3](PHASE3.md) retrieved
one-second navigation and inspected a single VV/VH window. The
[follow-up](NAVIGATION_MOTION.md) added four more one-second tracks and
six HH/HV acquisition groups. This route has produced no AIS or labels.
The [polarization study](POLARIZATION.md) checks additional VV/VH
coverage and reports the results from Amundsen and Embed2Scale metadata.
The [native intake and M184 check](M184_VALIDATION.md) then used two
public Sentinel-1 products, a one-second voyage track and a station log.
The station and track describe a single observation opportunity.
The [Phase 5 collection](PHASE5.md) adds geographic and seasonal windows,
a resumable survey intake and [two further voyages](PHASE5_OBSERVATIONS.md).
Survey sites and time blocks are fixed independently of vessel positions.

## Start with independent ship positions

These PANGAEA records offer tab-delimited 10-minute tracks and one-second
navigation archives under CC BY 4.0. Cite the dataset authors and DOIs for
each resolution used. The dates describe the voyage, including time outside NL.

| Voyage | Dates and direction | Screen first | Refine only if needed |
| --- | --- | --- | --- |
| Maria S. Merian MSM123 | 24 Nov to 27 Dec 2023, Halifax to St. John's | [10 min](https://doi.pangaea.de/10.1594/PANGAEA.967497) | [1 s, 122 MB](https://doi.pangaea.de/10.1594/PANGAEA.967498) |
| Meteor M212 | 30 July to 2 Sept 2025, Ponta Delgada to St. John's | [10 min](https://doi.pangaea.de/10.1594/PANGAEA.987138) | [1 s, 126 MB](https://doi.pangaea.de/10.1594/PANGAEA.987139) |
| Meteor M213 | 6 Sept to 7 Oct 2025, St. John's to Las Palmas | [10 min](https://doi.pangaea.de/10.1594/PANGAEA.993376) | [1 s, 115 MB](https://doi.pangaea.de/10.1594/PANGAEA.993377) |

The [Amundsen Science ERDDAP navigation table](https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.html)
also supports time and position subsets under CC BY 4.0. Its metadata extends
through 21 October 2025. Check actual sampling gaps on each voyage.

1. Search the [Copernicus catalogue](https://documentation.dataspace.copernicus.eu/APIs/OData.html)
   using the track segment, time interval and [NL study polygon](../configs/aois/newfoundland_labrador.geojson).
   Keep a motion margin for coarse tracks. Catalogue discovery is public.
   [Product download](https://documentation.dataspace.copernicus.eu/APIs/Token.html)
   requires authentication. Use existing permitted local imagery first.
2. Record exact UUIDs, time intervals, footprints, orbit and datatake.
   [Collapse confirmed aliases](ACQUISITION_RELIABILITY.md) and separate
   IW GRDH `1SDH` (HH/HV) from `1SDV` (VV/VH). Preserve all existing split,
   geography, exposure and quarantine checks before opening any pixels.
3. Check precise fixes around native image-row time, clock uncertainty,
   motion and competing reflectors. Keep ship navigation separate from AIS.
   These are potential known-object localization checks. They cannot supply
   a complete competing track pool, empty-water labels or regional recall.
   Keep both Meteor voyages grouped by ship when checking leakage.

For ice, reuse the [International Ice Patrol sighting archive](https://nsidc.org/data/g00807/versions/1)
and [existing limits](SOURCE_SUPPORTED_ANNOTATION.md). The catalogue ends in
September 2021. Retain sighting method, time, drift uncertainty and repeat
identity. A sighting alone does not establish which radar return is ice.

## Public community leads for external testing

Keep these experiments outside the NL benchmark and report their results
separately. The current NL pipeline does not ingest these formats directly.

| Source | Smallest useful input | Appropriate use |
| --- | --- | --- |
| [GitHub dataset index](https://github.com/satellite-image-deep-learning/datasets) → [Embed2Scale on Hugging Face](https://huggingface.co/datasets/embed2scale/S1-single-ship-downstream) | Start with [ship_labels_metadata.csv](https://huggingface.co/datasets/embed2scale/S1-single-ship-downstream/tree/main) (787 kB) before choosing any GeoTIFFs. Authors' contributions are CC BY 4.0, with underlying NOAA terms in the card. | Test pixel-to-coordinate conversion against published centres and boxes. The 2,010 VV/VH cubes each contain one selected ship around US ports. Keep vessel metadata private. |
| [MMDEC on Zenodo](https://zenodo.org/records/17491518) and [data paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC12969038/) | `Dataset_AIS_POS.parquet` (450.9 MB) and `Dataset_S1_SatShipAI_outputs.zip` (746.4 kB), CC BY-NC-SA 4.0. | Test time alignment and assignment on European data. The outputs are predictions. Identity matches require separate review. |
| [UEIKAP on Zenodo](https://zenodo.org/records/18391027) | `UEIKAP_SAR.zip` (1.6 GB), CC BY 4.0. | Test wake orientation using chips and interpolated AIS. The selected chips lack full-area coverage. |
| [Iceland Sentinel-1 on Zenodo](https://zenodo.org/records/12653878) | `S1A_IW_GRDH_1SDH_2021.zip` (41.2 GB), CC BY 4.0. Defer until archive, extraction and workspace capacity are verified. | Stress-test HH/HV ingestion after verifying native measurements and metadata. The listing establishes no independent object labels. |

For every acquisition, keep the exact source version, retrieval UTC,
licence, publisher checksum, local SHA-256 and permitted uses alongside the
private inputs. Publish aggregate counts only. Track distinct acquisition
groups, usable brackets and review outcomes per source, including zero yield.

## Exclusions from the public route

- The [Copernicus community forum](https://forum.dataspace.copernicus.eu/t/availability-of-sentinel-1-ais-data/4798)
  confirms restricted access to Sentinel-1C/D onboard AIS.
- [Statsat global AIS](https://zenodo.org/records/7415948) has a public
  description with restricted files. The [Iceberg Beacon Track Database catalogue](https://catalogue.amundsenscience.com/en/dataset/ca-cioos_ccin-13340)
  requires a request. Skip both.
- The [Kaggle Statoil experiment](STATOIL_BASELINE.md) stays isolated.
  Preserve [AllenAI quarantine](ALLENAI_ADOPTION.md). A code licence or
  downloadable competition copy cannot establish native NL label quality.
