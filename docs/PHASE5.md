# Phase 5. Expanding the open radar collection

Next study — [Phase 6 validation pilot](PHASE6.md).

13 December 2026 · [Collection receipt](evidence/phase5_complete.json) ·
[Dataset indexer](../agents/phase5.py) · [Previous harbour study](PHASE4.md)

**Collection complete.** All 47 scheduled VV/VH acquisitions and 20 HH/HV
contexts replayed successfully. The 67 calibrated arrays are distinct.
The [observation checks](evidence/phase5_observations_complete.json) cover
all six navigation requests and 48 optical searches.

The collection separates a fixed offshore survey from geographic extensions
of earlier radar scenes and a targeted navigation study. Only the offshore
survey contributes to prospective split reservations. No vessel labels,
verified empty areas or model releases result from these steps.

## What the collection contains

| Source | Selection | Use |
| --- | --- | --- |
| [VV/VH survey](PHASE5_VV.md) | 47 calibrated acquisitions at three offshore anchors, chosen from coverage metadata | One native window per acquisition. Keep the earlier central crop separate. |
| [HH/HV contexts](PHASE5_HH.md) | 20 new windows at ten sites on four previously used acquisitions | Test geographic coverage, calibration and seasonal processing. No split assignment. |
| [Public observations](PHASE5_OBSERVATIONS.md) | 542 ten-minute positions from two voyages and 1,517 one-second Amundsen positions | Check overlap independently of survey selection. Keep positions private. |

Five VV/VH windows were calibrated in the first batch. The first eligible
western and eastern acquisitions from 2022 extend the original central
check to all three sites. The other three are the earliest acquisitions
inside each reserved block. The five used 4,892,947,979 bytes across
30 whole source objects. Each object matched its published size and
single-part ETag. A second read verified the SHA-256 hashes of all 30
files and matched the 76 cached TIFF ranges byte for byte against the
original measurements. The largest absolute difference from the separate
pointwise calibration check was 0.0000009 dB. This measures numerical
agreement using the same calibration tables. The remaining 42 survey
acquisitions were pending at the [second checkpoint](evidence/phase5_20261213.json).

The remaining 42 acquisitions used conditional byte ranges. For these
acquisitions the reader verified the XML files and the requested parts of
each TIFF. Unread bytes have no independent checksum here. Across both
batches the offline audit rechecked 188 XML files and 674 retained ranges
(191,626,933 bytes). Every VV/VH window had 262,144 valid pixels in each
band. The maximum pointwise calibration difference across the survey was
0.0000009 dB. These checks measure data integrity and numerical agreement.
Vessel detection accuracy remains unknown.

The HH/HV windows include 15 summer and five winter crops, three of them
at Trepassey harbour and 17 offshore. Returning to the same swaths adds
new spatial contexts without increasing the count of independent passes.
The five Labrador Sea crops inherit their parent scene's navigation-based
selection. All 20 stay out of training and evaluation.

The MSM112 voyage provided one geometric VV/VH overlap. The area conflicts
with prior training and quarantine regions, so no pixels were opened for
that comparison. A separate new western coverage lead stays outside the
fixed survey. All 48 Sentinel-2 searches returned zero catalogue items
within six hours of the original survey passes. Five Amundsen intervals supplied positions.
The sixth query returned no matching records. None of these observations
establish empty water. The [first checkpoint](evidence/phase5_20261212.json)
preserves the original survey and observation counts.

## Geographic and temporal reservations

The [reservation code](../agents/phase5.py) uses the original discovery
digest and the exact schedule of 47 acquisitions. It assigns each survey
site to one role and excludes all its dates outside that role's year
block. This leaves 32 useful contexts that cannot be substituted into
another split, even if a scheduled acquisition fails to download.

| Prospective role | Offshore site | UTC acquisition years | Planned | Final |
| --- | --- | --- | ---: | ---: |
| Training | Central | 2022–2023 | 9 | 9 |
| Validation | West | 2024 | 3 | 3 |
| Test | East | 2025 | 3 | 3 |
| Excluded | Other site and year combinations | 2022–2025 | 32 | 32 |

The gaps between the eligible acquisition dates are 173 and 417 days.
Reserving a 20 km storage radius at each anchor leaves at least 159,765 m
between sites in the study projection. All survey reads passed the
pre-decode exposure checks. No window lost its reservation due to
incomplete pixel coverage. Duplicate calibrated arrays and unresolved storage
dependencies fail the collection audit.

These are **reservations**. The three test windows all come from the
same eastern site in 2025. They cannot establish regional performance.
The design confounds site and year effects. No supervised
training or scientific evaluation has been approved. The private test
arrays are retained for integrity checks. Do not tune on them or use
them as a source of training examples. The earlier benchmark locks,
operational pipeline and provisional review decisions are unchanged.

## Reproduce or extend

Run from the repository root with the local, ignored input caches described
in the three guides above. A clean checkout has the code, aggregate reports
and synthetic tests. It does not include the imagery or vessel tracks.

To resume the entire collection on a connected machine, run
`python -m agents.phase5 --resume-download`. It locks the schedule before
network access, resumes the VV/VH range downloads, checks for missing
optical and navigation inputs, then replays the survey and writes a local
snapshot with the new observation digest. Each completed radar window is
verified again on restart. Use one downloader at a time. The final JSON
line identifies the snapshot. Exit 0 means both collections finished,
2 means inputs remain pending and 1 indicates a failed check or request.
This command leaves the published receipts unchanged.

To check whether the entire collection is ready, run
`python -m agents.phase5 --finalize` offline. It uses the current
observation cache. It reports missing radar receipts, navigation inputs
and outstanding optical searches with exit 2. Once all inputs are present,
it replays the HH/HV source crops, the VV/VH survey and the observation
checks. A successful run writes two aggregate files in `docs/evidence/`,
`phase5_observations_complete.json` and `phase5_complete.json`. The
dated checkpoints remain reproducible. A changed existing file fails the
check. Leave the private index, raw positions and imagery outside Git.
Completion of this collection does not approve model training or evaluation.

For separate steps or offline replay, use the following commands.

1. Freeze the metadata schedule and split policy without opening imagery.

   ```sh
   python -m agents.phase5_vv --plan
   python -m agents.phase5 --plan
   ```

2. Retrieve outstanding radar windows on a connected machine. The first
   command reuses completed groups and fetches missing public S3 objects.
   The second rechecks all 47 groups offline. Neither runs a detector.

   ```sh
   python -m agents.phase5_vv --all --range-download
   python -m agents.phase5_vv --all --verify
   ```

   The range reader verifies four complete XMLs per group. For each TIFF
   it checks HTTP 206 responses, byte offsets, lengths and the ETag
   condition. It keeps hashes of the directory and compressed tile bytes
   it used. This leaves unread parts of the TIFF unverified. The
   [full-object option](PHASE5_VV.md) provides stronger file-level checks.

3. Reproduce the saved HH/HV and observation results, then the combined
   receipt. Each verification is offline. The HH/HV command decodes the
   original tiles. The indexer verifies the frozen HH/HV plan and calibrated
   arrays, the recorded observation summaries and the VV/VH window replays.

   ```sh
   python -m agents.phase5_hh --verify
   python -m agents.phase5_observations --verify docs/evidence/phase5_observations_complete.json
   python -m agents.phase5 --verify docs/evidence/phase5_complete.json
   ```

4. To include more radar downloads in a new index, run
   `python -m agents.phase5 --snapshot`. To include a subsequent
   [observation run](PHASE5_OBSERVATIONS.md), append
   `--observation-run DIGEST` using its printed run identifier.
   Earlier receipts replay their original subsets. Missing previously
   included files or changes to their evidence cause verification to fail.

Each snapshot lives under `data/public_navigation/phase5/runs/<digest>/`.
The private index records the relative array paths, bands, acquisition
groups, dates, selection basis, reservations, file hashes and pending
groups. Paths are relative to `data/public_navigation/phase5/`. Only
`public_summary.json` is suitable for distribution. Exit 2 from snapshot
creation means the radar schedule is partial. Verification can succeed
for a recorded partial state. Check the separate observation status too.

Contains modified Copernicus Sentinel data, 2022–2025. Public Sentinel-1
archive on AWS. Land polygons © OpenStreetMap contributors, ODbL. See
the [voyage and observation credits](PHASE5_OBSERVATIONS.md#sources)
and [original survey attribution](POLARIZATION.md#attribution).
