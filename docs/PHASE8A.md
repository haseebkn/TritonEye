# Phase 8A validation dataset expansion

Status, 14 December 2026: **collected, sealed and unreviewed.** The [collection receipt](evidence/phase8a_collection.json) records 20 accepted Sentinel-1 HH/HV passes from 7 vessels and 13 voyages, with 160 calibrated windows: 20 track windows, 80 offshore backgrounds and 60 challenge windows. Four anonymous V7 packs of 40 windows were built. No blind review has been carried out. No labels were admitted, and no window has been verified empty. The earlier [preflight receipt](evidence/phase8a_preflight.json) (3 leads from 2 vessels) is kept as historical evidence.

## Limitations

These limitations are recorded with the sealed roster. They were not corrected by relaxing any geographic, navigation or exposure safeguard.

- **Vessel concentration.** The sampling contract aims for no vessel above 25% of passes (5 of 20). CCGS Amundsen has 8 passes (40%) and Neil Armstrong 6 (30%). Maria S. Merian has 2, and Atlantis, Endeavor, Marcus G. Langseth and Meteor one each. No other public 1 Hz track produced an eligible pass inside the study area. Results pooled across the roster are dominated by two hulls and should also be reported per vessel.
- **Challenge imbalance.** 54 of the 60 challenge windows fell back to the incidence-angle stratum. Only 2 coast windows and 4 modelled rough-water windows were found. The external ice layer shows no ice in any of the 160 windows, so the ice stratum is empty. The challenge set mainly tests incidence-angle variation. It does not test sea ice, and it barely tests the coast or heavy seas.
- **Missing wave coverage.** The WaveWatch III archive starts in 2017. The 2016-09-06 Neil Armstrong pass (AR7-02) therefore has no wave context for any of its 8 windows. The other 152 windows have a modelled significant wave height between 0.59 and 2.78 m. Ten of them reach the 2.5 m rough-water threshold: 5 challenge, 4 background and 1 track window.
- **Modelled context.** Wave heights are WaveWatch III model output (GFS-forced), not observations. Ice comes from the 4 km MASIE-NH extent rather than Canadian Ice Service charts. Neither layer can establish the absence of vessels, ice or waves.
- **Amundsen years.** Amundsen ERDDAP records for 2021–2025 have no GPS source flag, so they could not satisfy the POS MV requirement. Only 2016–2020 contributed.
- **Backgrounds and labels.** The 80 offshore backgrounds are unverified, no window is marked empty, and no labels were admitted.

## Running the collector

The [Windows entry point](../scripts/phase8a.ps1) runs from the existing D: checkout. All new data goes to `G:\My Drive\TritonEye Dataset\phase8a`. Legacy caches stay in place, and there is no local download fallback. If the Drive mount drops, discovery waits up to 15 minutes and resumes from its write-once cache. Collection stops with a recorded shortfall if C: (the Drive cache) or G: falls below 8 GB free.

```powershell
.\scripts\phase8a.ps1 inventory
.\scripts\phase8a.ps1 local
.\scripts\phase8a.ps1 discover -AmundsenYears 2016,2017,2018,2019,2020
.\scripts\phase8a.ps1 collect -Target 20 -AmundsenYears 2016,2017,2018,2019,2020
.\scripts\phase8a.ps1 verify
```

The launcher accepts the year list from an interactive prompt or from `powershell -File`, and sets `PYTHONNOUSERSITE`.

**Navigation sources.** Every source must supply whole-second primary fixes covering each slice plus 10 s either side. Gaps are preserved and nothing is upsampled. Vessels are counted by hull, not by voyage.

- Pinned PANGAEA releases, as before (MSM129_2, M212, M213).
- [Additional PANGAEA 1 s master tracks](../agents/phase8a_pangaea.py): 13 Merian and Meteor voyages near Newfoundland and Labrador. Flag 1 is primary. PANGAEA publishes no checksum, so the SHA-256 at retrieval is recorded and rechecked on every read.
- [R2R/NCEI best-resolution navigation](../agents/phase8a_r2r.py) (CC0): 39 cruises frozen from the R2R cruise API, including Neil Armstrong (accession 0300836 among them), Atlantis, Endeavor, Healy, Langseth, Revelle and Atlantic Explorer. Primary fixes have NMEA quality 1 or 2. The one-minute product drives catalogue searches only. Both the R2R and the NCEI bag MD5 manifests must agree. Three cruises hosted only on Globus were skipped.
- [Amundsen Science ERDDAP](../agents/phase8a_amundsen.py): only POS MV fixes (GPS = 1) qualify. The public table has **no GPS source flag for 2021–2025**, so those years cannot qualify. 2016–2020 are used. A ten-minute coarse track skips distant slices before 1 Hz subsets are requested. Negative answers are cached. Each year counts as one voyage.
- The CSV and JSON sidecar importer under `phase8a\sources` is unchanged.

**Exposure screen.** Besides the earlier prior lists, any pass with annotation or measurement files anywhere under `D:\TritonEye\data` or `D:\workspace` is excluded (66 passes, read-only scan).

**External context** ([module](../agents/phase8a_context.py)):

- Ice comes from NOAA/NSIDC MASIE-NH daily 4 km sea ice extent (G02186, ice_only GeoTIFF), read without GDAL.
- Waves come from the PacIOOS WaveWatch III global 0.5° hourly significant wave height. This is a GFS-forced model, not an observation, and is available from 2017. Rough water means Hs ≥ 2.5 m.
- The Canadian Ice Service charts have no open machine endpoint suited to this workflow, so MASIE is used instead.

Challenge slots now search the shuffled grid in the fixed stratum order: coast, then ice, rough water, incidence contrast and open water. Coast means a non-offshore window whose centre has at least 1 km of water and is clear of fixed installations. The backgrounds are four seeded offshore cells from the remainder. Context files are hashed into each row and recomputed offline by `verify`. Only external layers and acquisition metadata are used; no radar amplitudes are read before the roster is frozen.

**Shoreline performance.** Planning uses a cached, vectorized equivalent of the pinned land-polygon envelope screen. It repeats every check the original makes, once per process: path, CRS and polygon hashes, header, record layout and count. It then recomputes every envelope within 1 m of the vectorized minimum with the original formula. Unit tests compare it against the original formula on synthetic edge, antimeridian, pole, tie and random cases, and against the original screen on real coastal, offshore, boundary and random points. A one-off sweep compared 664 further points, including all 160 sealed window centres, and found no differences ([evidence](evidence/phase8a_shoreline_equivalence.json)).

**Pack audit.** `python -m agents.phase8a_audit` is a read-only check of every V7 pack named in the receipt. It checks the file set, manifest schema, every manifest SHA-256 entry, the PNG chunks and NPY headers. It also searches all reviewer-visible text for roster metadata: acquisition, product, orbit, vessel, voyage, source, date and year strings. A value is exempt from that search only when it is a `sha256` map value that exactly equals the SHA-256 of a file present in the pack. Regression tests show that leaks in other fields are still detected, including leaks disguised as hex digests and mismatched digests.

## Decision and scope

Build a sealed, track-linked Sentinel-1 HH/HV validation collection for a future blind comparison of the original generator, Phase 7.5 and Phase 7.6. Keep all three configurations frozen. Preserve existing test reservations and keep Phase 8A out of training, threshold selection and operational reporting.

The [V6 comparison](evidence/phase76_agreement.json) covered two passes of one vessel on one voyage. Of 205 peaks, only 31 could change priority. Only two of those were within 10 pixels of a reviewed object, both uncertain. Both probable returns had nearby dual-band peaks that the rankings automatically protect. A future study needs more opportunities to distinguish the rankings. Never select imagery based on disagreement, target brightness or a successful detection.

## Sampling contract

Plan for 20 distinct, geographically separated acquisition groups. Each contributes eight non-overlapping 512 by 512 native-pixel windows with calibrated HH and HV. Use one separate pass per group. Limit the published primary sample to 25 groups.

| Scenario | Passes | Track windows | Offshore backgrounds | Challenge windows | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Minimum | 15 | 15 | 60 | 45 | 120 |
| Preferred | 20 | 20 | 80 | 60 | 160 |
| Stretch | 25 | 25 | 100 | 75 | 200 |

Each pass contributes the following mutually exclusive sampling roles.

- **One track window.** Select a public navigation track that intersects the acquisition. Forecast the position at the radar line time before decoding pixels. Offset the crop privately as in V6, keeping the forecast and full 250 m sensitivity circle inside the valid support. A track intersection does not guarantee a visible vessel.
- **Four offshore backgrounds.** Draw geographically dispersed windows from water-eligible areas using a recorded random seed and a candidate grid. Exclude the uncertainty envelope of the selected track and known time-matched traffic where available. Record traffic coverage gaps. Include windows even when later inspection finds vessels. Count these four alone toward the background quota.
- **Three challenge windows.** Aim for one near a mapped coast or harbour, one with independently mapped ice or rough water, and one with a different radar incidence angle from the track window. Use only external context and acquisition metadata. If a stratum is unavailable, use the next eligible alternative from a fixed order of coast, ice, rough water, incidence-angle contrast, then spatially separated open water. Record substitutions and report actual coverage. Keep mixed land/water samples in a separate context stratum and out of open-water association checks.

All roles use the same image dimensions, calibration, preview rendering and interior support (zero-based x and y from 30 through 481 inclusive). Keep every verified-empty field unknown. Lack of a track, reviewer mark or detector output cannot establish an empty window.

## 8A.1 Discover and screen public sources

The [existing inventory](evidence/navigation_hh_inventory_20261212.json) lists 14 groups across seven voyages of Meteor and Maria S. Merian. Only nine cleared preliminary holds at that time. Several have since been exposed. Reconcile the inventory against actual reads through V6 before counting eligible groups.

1. Build a metadata shortlist of roughly 40–60 candidate pass and track intersections. First identify at least three additional vessel identities, with a preferred total of 6–8 vessels across 8–12 voyages. If either existing vessel has no fresh pass, replace its contribution with another vessel. Prefer voyages absent from development.
2. Start with the [open-source register](OPEN_DATA.md), PANGAEA research-vessel master tracks and Amundsen Science navigation records. Search additional public cruise archives for openly downloadable, time-stamped navigation with persistent identifiers. Check reuse terms and record source URLs, versions and attribution. Treat catalogue entries as leads until the files and time coverage verify. No outreach, paid services or restricted sources.
3. Intersect track timestamps with Sentinel-1 acquisition intervals and footprints. Prioritize original IW GRDH dual HH/HV products with both measurements, annotation and calibration files. Record optional noise vectors for later work. Keep VV/VH candidates in a separate inventory outside these quotas.
4. Start in Newfoundland and Labrador waters. Seek multiple regions and seasons. If coverage falls short, propose a versioned geographic extension with comparable shoreline, ice and exposure checks before reading any imagery outside the approved study area.

## 8A.2 Define independence and freeze the roster

- Deduplicate original and reprocessed products, overlapping slices and repeated catalogue records from one pass. Group by satellite, absolute orbit and data take, and count at most one acquisition per physical pass. Require separate acquisition events and disjoint storage footprints across groups.
- Resolve vessel aliases using a stable identifier or documented vessel metadata. Count voyages by vessel and cruise identifier. Require at least five distinct vessels and five distinct voyages in the accepted set. Aim for at most 25% of passes per vessel and representation across at least three geographic areas and two seasons. Report any concentration and the number of genuinely new vessels.
- Apply the existing [exposure controls](PHASE5_HH.md) to actual native storage extents in both polarizations. Preserve prior reservations, exclusion zones, protected scenes and the greater-than-10 km clearance between group envelopes and from protected areas after existing buffers. Within a pass, forbid pixel overlap and retain shared storage and pass membership in private records. Do not assume windows from one pass are independent.
- Prefer high-rate primary fixes covering the acquisition plus timing margin. For the existing motion model require continuous one-second coverage with valid flags, no discontinuities, consistent UTC and orbit geometry supported by the implementation. Keep lower-resolution or unsupported cases outside the primary cohort. Record any eligibility changes as a new protocol.
- Before decoding, freeze the roster, ordered reserves, crop coordinates, random seed, source hashes, forecasts, scoring code, support rule and reasons for exclusions. Choose eligible groups by vessel and voyage balance first, then regional and seasonal coverage, then a seeded tie-break. Use the next preselected reserve only for a recorded technical or eligibility failure. Never replace a sample because of its radar result.

Distinct acquisitions can still share a vessel, voyage or environmental conditions. Report all three grouping levels. For later comparisons pair methods within each pass, summarize by vessel and show leave-one-vessel-out sensitivity. Avoid window-level independence assumptions.

## 8A.3 Collect and verify

1. Pilot the ingestion and anonymization workflow on previously exposed controls or synthetic data. Keep the new cohort sealed. Estimate storage from archive listings. At the two V6 product sizes, 20 products would use about 21 GB before temporary files and derived outputs. Check actual free space and reuse already verified public files.
2. Collect in batches of five accepted passes. Validate product identity, archive sizes and checksums, then record SHA-256 for every source. Verify timestamps, co-registration, calibration coverage, valid support, offset and shoreline constraints. Reject corrupt or incomplete inputs, retain the failure log and resume from verified files.
3. Rebuild every crop offline and compare the calibrated array hash. Check exact duplicates and geospatial overlaps across all prior collections and the current cohort. Verify each anonymous array against its private source and regenerate both preview panels. Freeze private queue outputs before review and keep them separate from public summaries.
4. At each batch checkpoint report counts of accepted and rejected groups, unique vessels and voyages, background windows, challenge substitutions, source bytes and pending shortfalls. Release no interim ranking results for model adjustment.

## 8A.4 Blind handoff and completion gate

Shuffle all roles together under anonymous IDs. Split the preferred 160 windows into four packs of 40 to stay within the current two-digit ID format. Use local IDs per pack and a private composite key of pack digest and window ID. Vary pack membership without disclosing counts by role. Remove file metadata, coordinates, tracks, dates, parent groups and predictions from reviewer inputs. Give later reviewers only the arrays, matching previews, instructions, manifest and external digest. Preserve full-window review, ambiguous returns and unknown empty status.

Before any V7 review, freeze the Phase 8B evaluation rules. Keep the original 10-pixel centre match and 100 m track check. Report any new extent-based rule separately. At equal workloads, count candidates eligible to change priority, reviewed objects linked to those candidates, and paired gains and losses. If too few informative cases occur, report an inconclusive result and plan a separate cohort. No post hoc gate changes.

**Required outputs**

- A public acquisition and attribution summary, coverage table, exclusion ledger and data-quality receipt.
- A private, hash-bound source and window index, grouping keys, forecasts, crop offsets and frozen predictions.
- Anonymous review packs, per-pack hashes and an offline reproduction report. Keep raw imagery and private records out of Git.

**Accept Phase 8A** only when 15–25 eligible new passes cover at least five vessels and five voyages, 100–200 distinct windows include at least 50 offshore backgrounds, and all provenance, separation, replay and anonymity checks pass. The proposed eight-window design reaches 120 windows and 60 backgrounds at minimum. If public data cannot meet a hard minimum, publish the shortfall and keep collection open. Extra crops from a used pass cannot fill missing acquisition or vessel quotas.

Acceptance establishes dataset readiness for blind review. It does not establish detector accuracy, independently verified vessel identities or verified negatives.
