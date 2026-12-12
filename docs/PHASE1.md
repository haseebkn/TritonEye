# Phase 1 · Collection reliability and replay

11 December 2026 · Local implementation on top of `8a9e1cd`

The first priority is to find out whether an acquisition has usable evidence
before spending disk space or GPU time. The pipeline remains sequential.
No new accuracy estimate, detector promotion or admission of labels follows
from these changes.

## What the archive actually yielded

The [aggregate receipt](evidence/collection_receipt_20261211.json) compares
the three original reservations with archived AIS, recorder journals and
cached satellite metadata. Each count covers the entire collection window.
Multiple reports can come from the same vessel.

| UTC date | Reports in window | In cell | At least 1 knot in cell | Connected heartbeats | Catalogue check |
| --- | ---: | ---: | ---: | ---: | --- |
| 17 Oct 2026 | 448 | 3 | 0 | 71 | Same group |
| 18 Oct 2026 | 488 | 74 | 0 | 67 | Same group |
| 20 Oct 2026 | 511 | 0 | 0 | 68 | Hold |

The 20 October reservation specified `S1D_005097_009A65`. The cached candidate
was `S1D_005097_009A62`. Keep them separate. Same-group matches on the other
two dates do not establish valid pixels or a timed ship match. These counts
do not establish reception completeness or the absence of moving vessels.
The last saved recorder heartbeat was stale at review.

Recompute without rewriting the receipt, reservations or recorder archive.

```sh
python -m scripts.collection_receipt --verify
```

## How to find more data

Use [public records, repositories and forum findings](OPEN_DATA.md) only.
Start with the small, openly downloadable ship navigation tables. Screen
their time ranges and footprints against Sentinel-1 metadata before pulling
high-rate tracks or imagery. Keep navigation fixes separate from AIS.
Require valid pixels, timing and independent review before creating any
labels. External ports can support development checks only. Existing
quarantine, split locks and study-area rules remain in force.

The watcher now distinguishes archive access, swath overlap, water eligibility
and detector support. Both HH/HV and VV/VH receive the archive assessment.
HH/HV cannot enter the VV/VH detector. A missing, partial or unreadable
archive blocks scheduling even when some rows were visible. A readable file
with no reports is a separate result. Public catalogue searches need no
credentials. The existing full-product download still requires authorized
access. No access request or download is part of this change.

## Recover exactly one old failure

Three attempts on 20 October for the **19 October** VV/VH scene failed
during ingestion with insufficient storage. Its cached catalogue digest and
the digest of all **80** archived rows within five minutes of the acquisition
matched the prior attempt. That is an input check only. It does not establish
open water, valid pixels or a successful rerun.

With the project dependencies installed, the following reads the failed
record, rechecks catalogue identity and the archive, and reruns eligibility
without starting an execution or changing the product record.

```sh
python -m agents.watch --retry-product 3e783f10-9873-428b-9257-a42c851c0a89 --check-only
```

Only after source access and the intended research split are confirmed,
remove `--check-only` to request one new attempt. The command does not
search for a nearby product, reclassify old failures or clear history.
It bypasses the retry limit and wait for this explicit attempt only.
A changed catalogue or AIS window stops the retry. New observations require
normal versioned discovery. Completed attempts cannot be manually retried
through this route.

The downloader checks the intended volume before transfer, during streaming
and before extraction. It budgets the archive plus estimated extraction
space and a 512 MiB reserve, then checks the ZIP directory's declared
uncompressed size. A valid existing cache avoids download. Incomplete
transfers restart with clean staging. Ingest exit code 75 signals
`resource_blocked` to the pipeline and watcher. A space shortage observes
the one-hour backoff without spending one of three ordinary failures per
version. Permission, checksum and malformed-input errors remain failures.

## Reproduce a saved mission in a relocated checkout

Use `python -m agents.pipeline --input missions/<mission>/ingest.json`
when the recorded paths still work. For a relocated checkout, add
`--rebase-from "E:\TritonEye"` with the exact former root. No drive is
guessed. Relocation checks paths, identity, original raster hashes and
the filtered AIS digest from the original evidence. Missing or conflicting
evidence stops relocation. The original files remain untouched.

Each replay creates a new execution, retains source IDs and provenance,
and fingerprints the input manifest and the copied AIS snapshot. For
xView3, the watcher enables the private pixel cache under
`data/cache/xview3/`. Direct runs require `TRITONEYE_INFERENCE_CACHE=1`
to opt in. Set it to `0` to force fresh compute on an eligible execution.
Inspect `processing.cache_hit` before interpreting timings. Keys bind the
bands, grid, calibration tables, weights, detector code, compute environment,
tile settings and threshold. An invalid cache entry triggers recomputation.
Deduplication, geography, coastal policy, association and reporting run
again. The cache contains no AIS. Keep it private.

## Release boundaries

* Share only the aggregate `public_summary.json` from the mission. Keep the
  HTML map, mission payloads, processing paths, GeoJSON, CSV, console logs,
  snapshots and private comparison files local. Opening the new HTML report
  makes no map requests. Clicking **Load online map** requests external
  resources and tiles for the viewed area.
* The report stage sends the aggregate artifact to MLflow. Detection maps,
  correlation files and full processing records no longer go to tracking.
  Model registration, tags and metrics are separate. Use
  `TRITONEYE_TRACKING=off` for a fully untracked run.
* [Association comparisons](TARGET_CORRELATION.md) default to aggregate
  exports. Original local ledgers remain under ignored storage. Replacing
  two tracked ledgers in this checkout does not remove vessel identifiers
  from earlier Git history, releases or previously logged artifacts.
* GeoJSON review flags are JSON booleans. Missing distances are null.
  Use the native detector point for eligibility and both VV and VH for
  pixel support. The private `edge_competitor_count` records nearby aligned
  fixes excluded by the region or pixel mask. They cannot compete for a
  match or increase the evaluation denominator. Historical geometry without
  native points is marked separately. Missing completion evidence cannot
  establish a score.
* Use the original code revision to reproduce frozen source hashes. This
  change does not regenerate historical reservations, labels or model locks.

## Verification on 11 December

The focused Windows run used Python 3.14 with locally available dependencies.
It covered storage, retry, archive reads, cache validation, public ledger
checks, relocation, pipeline orchestration, recorder receipts and selected
catalogue and tracking tests. **74 tests passed**, one symlink test skipped
because Windows denied link creation, and four MLflow integration tests
were deselected. The cache tests used simulated raster metadata and a
simulated detector. A short test directory was needed for Windows path limits.
Ruff lint passed on the changed Python files, and the map script passed a
JavaScript syntax check. A whole-repository lint run with local Ruff 0.11.13
also flagged 13 existing fixture-name findings in `test_allenai_adoption.py`.

Full validation still requires the project's pinned environment. Local
geospatial and MLflow dependencies were unavailable. Windows denied read
access to archived radar pixels during the relocation check. No real-model
inference, historical download, training or deployment took place. The
catalogue and AIS hash check above is independent of radar access.

Run these checks from the checkout in the full project environment.

```sh
python -m pytest tests -m "not slow" -q
python -m scripts.collection_receipt --verify
python -m agents.watch --retry-product 3e783f10-9873-428b-9257-a42c851c0a89 --check-only
```

Before relying on cache reuse, compare a fresh and cached development
execution on the same permitted imagery. Check pixel coordinates, counts,
coastal masks and association outputs. Timings and run IDs should differ.
