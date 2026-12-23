# Phase 8D · Arctic pilot

V8-01 has been reviewed once and scored after explicit acceptance. See the [results](PHASE8D_RESULTS.md). Phase 7.5 remains the reference. This pilot checks the [8C guard](PHASE8C.md) outside the V7 geography. A single ship on a single voyage cannot support a promotion decision.

## Selection and provenance

I searched the 2016–2020 summer and autumn Amundsen Science tracks between 63–79° N and 50–100° W. The Copernicus catalogue queries returned 5,226 records across date ranges. Counts include overlapping queries. Of 36 near-track encounters, six lacked primary fixes, 15 fell outside the footprint and two fell outside the region. Thirteen were interior. Eleven passed the Arctic geographic checks, representing nine distinct acquisition groups. Six groups belonged to annual voyages already in V7. One of the three remaining groups failed the interior geolocation check. No replacement was drawn.

The Arctic check requires a full scene north of the protected inventory with over one degree of latitude clearance, validates product identities and checks the ship's distance to the scene boundary. The original NL projection cannot cover these sites. The closest new and V7 window centres are 1,845.7 km apart. The minimum distance across the two new passes is 654.9 km. The vessel also appeared in V7.

| Public Sentinel-1 IW GRDH HH/HV acquisition | Primary 1 Hz GPS | Windows |
| --- | --- | ---: |
| S1A 017803 01DD65 | [Amundsen Science, 6 August 2017](https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.csv?time,latitude,longitude,Speed,GPS&time%3E=2017-08-06T12:59:55Z&time%3C=2017-08-06T13:00:41Z) | 20 |
| S1B 006702 00BC9F | [Amundsen Science, 29 July 2017](https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.csv?time,latitude,longitude,Speed,GPS&time%3E=2017-07-29T11:36:00Z&time%3C=2017-07-29T11:36:46Z) | 20 |

Amundsen Science navigation is CC BY 4.0. Contains modified Copernicus Sentinel data (2017). Raw products, GPS subsets, context, checksums, shuffle seed and roster stay under `G:\My Drive\TritonEye Dataset\phase8d`. Context and imagery were staged after the [comparison protocol](evidence/phase8d_preregistration.json) was pinned. Metadata and annotations were inspected before that pin. The private grid and order were saved before reading amplitudes. Collection and launcher wrappers are outside the protocol fingerprint.

Each pass contributes one offset track window and 19 unverified controls. In NOAA/NSIDC MASIE-NH G02186, 18 windows have an ice cell nearby. A land envelope clearance bound exceeds 4 km for 27 windows. The other 13 may include coast or land. WaveWatch III model heights were below 2.5 m for 20 windows. The other pass returned HTTP 404 and has unknown wave context. No independently documented close pair or weak vessel was established. Control windows are never treated as empty.

## Reproduction and review

Use the Phase 8B Python environment. All commands below run from the repository root.

- `python -m agents.phase8d` verifies the existing seal, including 8C and the Phase 8B dependency lock.
- `python -m agents.phase8d_collect` replays the cached search and checks the selected archives offline. It requires the existing 8A track cache and the staged annotations.
- `python -m agents.phase8d_pack` checks source hashes, reconstructs the roster and all calibrated arrays and previews, and checks for identifying text. A second build reproduced all 81 input hashes and the same manifest.
- `python -m agents.phase8d_review verify` checks the pinned protocol, roster and pack without reading findings.
- After authorization, `python -m agents.phase8d_review launch` uses one fresh Claude session on a neutral copy. A started attempt blocks a second launch. The original stays sealed. The launcher checks tool outputs and commands. Its CLI restrictions cannot guarantee OS-level Python isolation.
- `python -m agents.phase8d_review handoff` verifies the return and transcript. Inspect isolation before deciding. Only after approval, use the same module with `accept --review HASH --transcript HASH --decision "operator decision and exceptions"`. The decision is create-only. The separate `score` action rechecks both hashes and writes a private agreement file.

Protocol SHA-256 `fd484c3964fc2cdd8b603fd64887c4a0b9c870f1bc91c5b5d4aec62587144e04`

Manifest SHA-256 `f4cee9f3395e581ff84d84504f7b6d6436d0e10656e38f643742ab835f117bcf`

## Interpretation

The detector, 7.5 and 8C use the V7 all-class assignment with a 10 px radius. Reviewer vessel pairs within 20 px need distinct matches. The 100 m track check counts raw queue peaks without an NL shoreline mask, so its counts cannot be pooled with the V7 open-water association results. All reviewer classes remain provisional.

[Separate synthetic checks](evidence/phase8d_synthetic.json) use 12 shared noise seeds per case, four-look gamma power and additive Gaussian responses. The isolated weak and elongated cases produced 11 and 12 matches respectively for each queue. Of 48 close pairs at 6, 10, 15 and 20 px, both targets matched in 35 detector windows and 33 windows per ranking. The 25 px case sits outside the pair definition. Reproduce with `python -m agents.phase8d_stress`. These artificial responses cannot establish real vessel accuracy. A broader validation still needs distinct hulls, independently documented pairs, isolated weak targets and rough-water coverage.

