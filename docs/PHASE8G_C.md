# Phase 8G-C · Regional validation preparation

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026 · [Backlog](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[8G-B selection](PHASE8G_B.md) · [Aggregate evidence](evidence/phase8gc_preparation.json)
· [Offline replay](../agents/phase8gc.py)

**Preparation complete. Human review remains pending at the owner's
request.** The anonymous archive is local and unsent. Neither reading
has been received. No new radar pixels were acquired or scored, no labels
were admitted, and neither test reservation was opened. The four Labrador
passes remain unassigned. Phase 7.5 and all regional thresholds are unchanged.

## Existing validation areas

All eight proposed 572 × 572 reads fit the registered scenes, calibration
grids and geographic envelopes. Each adds 30 native samples on every side
of the original 512 × 512 evaluation area. Keep that area fixed. The
[context check](../agents/phase8gc_halo.py) tests availability in both
bands at the centre and in the complete 61 × 61 background ring outside
the 11 × 11 guard. It generates no candidate scores.

| Quantity across eight windows | Result |
| --- | ---: |
| Original mapped water | 157.6466 km² |
| Water within current processing support | 121.4238 km² (77.02%) |
| Additional supported water needed to reach 90% overall | 20.4581 km² |
| Supported locations today | 1,634,432 |
| Upper bound with fully valid extra context | 2,097,152 |
| Missing dual-band locations in the border | 520,320 |
| Independently measured water | 0 km² |

The original native arrays retained only the 512 × 512 centres. The
extra unsigned 16-bit samples amount to 2,081,280 bytes across both bands.
The historical archive used full rows. If its layout is unchanged, reading
all 16 band windows separately would transfer 473,620,576 bytes. Sharing
overlapping rows within each product and band reduces that estimate to
372,556,004 bytes. Those are conditional budgets. The original reader
remains limited to 512 and its transient strip payloads are unavailable.

Before an expanded read, recheck source identity, row layout and the
geography exposed by full rows. Bind the permitted ranges to the plan.
Verify every retained centre against the original array digest, check
actual dual-band validity and recompute mapped water on the fixed area.
The 90% target applies separately to each required stratum and to
independent measurement. Neither reaching the pixel upper bound nor
a successful review of the old central support would prove that target.

## Four Labrador passes

The [archive planner](../agents/phase8gc_archive.py) matched all four
frozen products to exact online catalogue records. The two coastal and
two offshore passes are all descending. The closest pair of sites is
56.218 km apart. Daily mapped sea ice supplies sampling context only.

- The planner checked 16 annotation and calibration XML files against
  archive listings and verified timing, orbit, datatake, calibration
  bounds and HH/HV registration. The centre line differs from the slice
  midpoint by up to 10.7349 seconds. Use radar line time for future matches.
- Forty conditional byte ranges supplied only the headers and directories
  of eight TIFFs. No image tile was requested. The private plan specifies
  12 compressed tiles totalling **11,356,428 bytes**. The eight complete
  objects total 4,538,490,916 bytes. Revalidate the ETag, size and byte
  ranges before any future read.
- The maximum projected radius is 4,051 m for a context window and
  14,441 m for the enclosing storage tiles. The existing navigation
  guard reports at least 29,962 m from a storage envelope to protected
  geography. The earlier 20 km planning radius and 10 km separation
  still hold. The private plan binds the precise windows and tile ranges.
- The four proposed centres cover approximately 105.5070 km² of mapped
  water, including 82.5127 km² inside their original 452 × 452 cores.
  Actual valid radar water is unknown.

**Prior use remains partly unresolved.** The registered inventory, held
scenes, catalogue aliases, earlier reservations and exposure checks passed.
An additional directory-name scan under the project data and local workspace
found no conflicting staged orbit in accessible paths. Windows denied
access to 82 directories. Sixteen showed other orbits in their names and
66 did not identify an orbit. This scan cannot establish complete local
history or third-party pretraining history. Keep the leads out of any
fresh test claim. Reconcile exposure and obtain a decision on the exact
reads before acquiring pixels.

## Vessel size at observation time

The [size search](../agents/phase8gc_size.py) replayed all 85 timed brackets
for 55 identities, including six motion-qualified brackets for five
identities. It kept the identifiers offline.

- The ten [historical AIS files](HH_HV_OFFSHORE.md) for 1–10 January 2025
  contain 66,652,353 rows. The search found 5,028 reports for three
  matching identifiers with older positive lengths. Original publisher
  retrieval receipts are unavailable.
- The 2,010 [Embed2Scale metadata rows](PHASE6_EXTERNAL.md) for 2020–2024
  yielded one more matching identifier. This was the only match among
  the six motion-qualified brackets. No external image was opened.
- None of the dates overlap the 2026 observations. A repeated MMSI
  alone cannot establish the same hull or its size at the time of a
  pass. No size threshold was chosen. **Zero lengths were independently
  verified and zero previously rejected passes were reinstated.**

The attempted Transport Canada bulk downloads returned HTTP 403.
A future size reference needs licensed, dated identity history, a verified
length with units and an effective interval spanning the observation.
Preserve competing tracks and the original timing and exposure exclusions.

## Independent readings

**Coordinator only.** Leave the packet unsent while review is pending.
The local `data/research/phase8gc/reader.zip` contains the 19 original
anonymous reader files under `review/` and a separate source notice.
The archive omits paths to source data, original timestamps, product
identities, the mapping key, previous interpretations and predictions.
The notice credits the acquisition years without mapping them to windows.

When review resumes, verify the coordinator's private `handoff.json`
against the preparation receipt. Confirm the two humans' identities,
qualifications, independence, rights to receive the material and absence
of prior exposure. Provide separate clean copies and communicate the
archive and manifest checksums separately. Keep this report and all
coordinator material away from the readers.

The [intake tool](../agents/phase8gc_review.py) requires a separately
confirmed SHA-256 for each return. It checks the packet, reader roles and
declarations, distinct normalized reader codes, all eight window hashes,
coordinates, support flags, alternatives and evidence for absence. Codes
and declarations cannot authenticate people. The original review form
continues to mark coordinates 30 through 481 inclusive as inside support.
Readers examine both complete bands, including the border.

For a future session, the following PowerShell commands assume independently
confirmed return paths and checksums in the named variables.

```powershell
$handoff = Get-Content -Raw data/research/phase8gc/handoff.json | ConvertFrom-Json
$packet = $handoff.manifest_sha256
python -m agents.phase8gc_review verify --packet-sha256 $packet
python -m agents.phase8gc_review receive annotator $annotatorPath $annotatorSha --packet-sha256 $packet
python -m agents.phase8gc_review receive reviewer $reviewerPath $reviewerSha --packet-sha256 $packet
python -m agents.phase8gc_review prepare --packet-sha256 $packet
```

Returns and their checksums are stored separately from the packet.
Comparison requires both commitments. The private adjudication queue
pairs objects one to one within ten native pixels, maximizing pair count
and then minimizing distance. This radius organizes disagreements only.
Check unmatched, contested, uncertain and incomplete cases and inspect
all eight windows even if readers agree. Require independent source
evidence for adjudication. Keep unresolved areas withheld. The queue
starts with no adjudications and cannot admit labels or change a split.

## Reproduction

```sh
python -m agents.phase8gc --verify
python -m agents.phase8gc --local --verify
python -m agents.phase8gc_size --rebuild
python -m pytest -q tests/unit/test_phase8gc.py tests/unit/test_phase8gc_halo.py tests/unit/test_phase8gc_review.py tests/unit/test_phase8gc_size.py
```

The public command verifies the 8G-B commitments and preparation rules.
The unit tests pin the aggregate from the private run and exercise
synthetic boundary cases. Local verification also needs the original
[8G-B inputs](PHASE8G_B.md#reproduction), navigation archives, historical
AIS and external metadata, exact catalogue and directory caches and
private outputs. It verifies prepared files and reports current reading
status separately. The size check rehashes every daily file. Use
`--rebuild` to repeat the full row scan.

`--prepare` creates missing private outputs without replacing existing
ones. With `--prepare --online` the planner can also stage missing public
catalogue, archive and directory metadata for the four frozen identities.
Neither command requests pixel tiles. All private outputs remain under
`data/research/phase8gc/` outside Git.

## Attribution

Contains modified Copernicus Sentinel data 2025 and 2026. The reader archive
includes the source notice specified by the
[Copernicus Sentinel data licence](https://cds.climate.copernicus.eu/licences/ec-sentinel).
The [Sentinel-1 open archive](https://registry.opendata.aws/sentinel-1/)
provided directory and calibration metadata. Land polygons ©
[OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
ODbL. Retain the [8G-B ice dataset credit](PHASE8G_B.md#sources-and-use).
Credit [Embed2Scale](https://doi.org/10.57967/hf/10683) for its CC BY 4.0
contributions, Copernicus Sentinel-1 and Marine Cadastre AIS, subject to
the underlying [data terms](PHASE6_EXTERNAL.md#cohort-and-limits).
