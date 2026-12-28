# Phase 1–4 integration · Remediation report

23 December 2026 · Reviewed again on 28 December 2026

## 1. Executive summary

Three independent reviews have examined this branch. The first reported six
findings. The second found five gaps in the corrections. The third confirmed
that three of those were closed and found four more problems and two smaller
issues. Earlier versions of this report called the work complete too soon.

Every point was reproduced before it was corrected. No correction changed a
frozen file. Section 16 records the subsequent review and seven additional tests.

| # | Finding | Severity | Correction |
| --- | --- | --- | --- |
| 1 | Reports joined ship identities by target ID alone | High | A record must match the exact detections and AIS data or it is refused as a whole |
| 2 | Relocated replays accepted contradictory acquisition times | High | Every recorded time must be the same UTC instant, and no stage may change it |
| 3 | Relocated replays ignored calibration evidence | Medium | Each table is checked per band before and after inference |
| 4 | Windows checkouts broke byte-exact evidence | Medium | LF rules for eight files |
| 5 | The large Phase 4 record could not be published twice | Medium | Bounded comparison with a 32 MiB limit for that record |
| 6 | Redacted ledgers named a digest that Git does not show | Low | Both digests and the convention are documented and checkable |

| Second review | Severity | Belongs to | Correction |
| --- | --- | --- | --- |
| A. An incomplete correlation file could assign the wrong ship | High | 1 | A record that names a ship must have assessed or excluded every detection |
| B. Contradictory archived times and calibration hashes could be `verified` | High | 2, 3 | Every JSON and GeoJSON file in the mission folder is compared |
| C. A changed AIS file could keep an obsolete association | Medium | 1 | The report checks the AIS digest and recomputes the association |
| D. Contradictory coastal eligibility flags were accepted | Medium | 1 | States and flags must follow from the detection's measurements |
| E. A stage could change the acquisition time after verification | Medium | 2 | The run stops at the stage that changes any mission fact |

| Third review | Severity | Belongs to | Correction |
| --- | --- | --- | --- |
| F. A ship outside the study area could be selected and reported as confirmed | High | 1 | Recomputing uses only ships inside the current study area |
| G. Calibration hashes from another run could make a mission `verified` | High | 3 | Only the mission's own processing records can verify its tables |
| H. Private and public reports could disagree without AIS evidence | Medium | 1 | One validated result feeds both reports |
| I. Numbers were accepted as coastal flags | Medium | 1 | A copied value must also keep its type |
| J. Distances that are not finite were accepted | Smaller | 1 | Such a value refuses the record |
| K. The report cleared the coastal review flag near infrastructure | Smaller | 1 | The report uses the same rule as correlation |

The third round recorded **3,239 passed, 16 skipped, 2 deselected, 0 failed**.
The baseline was 2,387 passed. This work adds 852 tests and removes none.

These changes do not alter any detector, ranking, threshold, matching radius,
label, review or scientific result. Nothing here measures accuracy.

## 2. Branch and commit information

| Item | Value |
| --- | --- |
| Branch | `feat/phase-1-4-integration` |
| Starting commit | `2b9cd67` |
| Earlier commits on the branch | `9bc3d08`, `1e7b6a4`, `2b9cd67` |
| Base for the review | `501b917` |

## 3 to 9. Findings

Each section covers the finding, root cause, changed code, counterexample,
correction and tests. "Before" is the final test file run against the original
code at `2b9cd67`. "After" is the same file with the correction. Tests of new
outputs also fail before the change, so the counts include them.

### Finding 1 · Incorrect ship associations (High)

**Root cause.** `prepare_report_data` stored association records in a dictionary
keyed by target ID and copied their identity fields onto the detections.
Target IDs restart at `TRITON-000` in every mission. The last duplicate won and
nothing compared location, surface or mission. Correlation wrote no provenance,
so a report could not have checked it. A replayed mission also kept the paths
of its previous association, candidate and coastal files.

**Counterexample.** A detection at longitude -52.2, latitude 48.0 and a record
with the same ID at 0, 0 marked as land. With partial AIS coverage, the original
code returned `{"ais_associated": 1}` and attached the unrelated ship number.

**What the first round missed.** It compared each row with its detection but not
the set as a whole or the AIS data behind it.

* **A.** Detection B was added closer to a ship that the old file gave to
  detection A. The report kept the ship on A. Recomputing gives it to B and
  marks both as ambiguous. A first-round test had accepted such a file as
  correct. That test now requires a refusal.
* **C.** The AIS file was replaced by one that held a different ship. The old
  ship number stayed.
* **D.** A row could state `shore_distance_unbounded`, `association_eligible:
  false` or `coastal_review_required: true` against its own detection and state.
  A detection could also contradict its own measurements.

**What the second round missed.** It repeated the matching, but not every
condition that decides it.

* **F.** A target lay near the boundary, with one ship inside the study area
  and a closer one outside. A record made without the boundary selected the
  outside ship and counted no excluded ship. The report called it confirmed.
  Recomputing selects the inside ship and counts one exclusion. The boundary was
  applied to targets but not to ships.
* **H.** The report command gave the AIS rows to the private page only. With an
  older record and no AIS file, the page showed `unassessable` while the public
  summary showed `ais_associated`.
* **I.** Python treats `1` and `True` as equal, so a row could state
  `alert_eligible: 1`. A coastal buffer of `true` counted as one metre.
* **J.** No comparison with NaN is ever true, so the check for a distance that
  differs too much let it pass. It then stopped the private page.
* **K.** Correlation flags every coastal return that the policy excludes, also
  near a platform. The report flagged only `surface: coastal`.

Four related defects were found and corrected at the same time:

* A record made under a narrower study area hid a ship that now lies inside it.
* A record could list a ship for one target and omit it from its neighbour.
* A value that is not finite in any other association field stopped the page.
* `association_ais` read `confirmed` even when no target had been assessed.

**Correction.**

| File | Change |
| --- | --- |
| `agents/association_overlay.py` (new) | `associations` accepts or refuses a record. `provenance` binds a new one to its detections, AIS file and study area. `policy_consistent` checks coastal flags. `coastal_review` holds the review rule that the report shares |
| `agents/association_recheck.py` (new) | `confirm` compares the AIS and study area digests and recomputes the matching |
| `agents/report/report_agent.py` | `prepare_report_data` uses only an accepted and confirmed record. `main` derives the private page and the public summary from one result. `build_html_report` shows a refusal and withholds the matching summary |
| `agents/correlation/correlation_agent.py` | `main` and `write_targets` record the mission, product, time and three digests |
| `agents/coastal_replay.py` | `replay` writes the same provenance |
| `agents/pipeline.py` | `STAGE_OUTPUTS` lists every later-stage output. `run_pipeline` clears them all on replay |

A record is accepted only when all of these hold:

* Every target ID is a non-empty string and is unique in both files.
* Each record repeats every property of its detection with the same value and
  type. Only the fields that correlation writes may differ.
* Distances, allowances and counts of excluded ships are finite and not
  negative.
* Mission, product, acquisition group, time and AIS coverage agree wherever
  they are recorded, and the detection digest matches when there is one.
* Each state, flag and exclusion follows from the detection's surface, position
  and coastal measurements.
* If it names a ship, it assessed or excluded every detection. No ship belongs
  to two targets.
* The current AIS file and study area have the recorded digests and reproduce
  the matching.

One failure refuses the whole record. Matching is one-to-one across all
targets, so the remaining rows cannot be trusted either. Refused targets become
`unassessable`, lose every association field and show a fixed reason that never
repeats an identity. The public summary keeps its existing fields.

A genuine candidate-only file holds review states and may omit targets. It stays
usable, but it supplies no selected ship. A detection file that carries its own
association state without any record keeps the state and loses the ship number.
No archived detection file does this.

**Recomputing without radar pixels.** A record lists the ships that lay on valid
pixels near each target and counts the nearby ones that were excluded. Together
they must account for every ship that the current AIS file places near the
target. A listed ship must lie inside the study area and may not be missing from
another target nearby. If a ship inside the area is not listed, the record must
count it and name its study area. Otherwise an older boundary may have excluded
it. The unchanged matching code then runs again on the listed ships. State,
ship, distance, allowance and method must all agree.

**Tolerances.** Neither is a matching distance.

* Coordinates may differ by a relative 10⁻¹⁵. An older file writer changed
  archived coordinates by at most 2.1 × 10⁻¹⁴ degrees, about three
  floating-point steps. A difference of 10⁻⁹ degrees is refused.
* A recomputed distance may differ by one micrometre. Archived distances
  differed by a relative 4 × 10⁻¹² at most, which is a few nanometres. AIS
  states positions in steps of about 0.2 metres.

**Tests.** `test_association_overlay.py`, 292 tests, of which 130 are new in the
third round. Against the original code, the 74 tests of the first round gave 67
failures. Against the code that the second review saw, the 162 tests of the
second round gave 84. Against the code that the third review saw, the current
file gives 112 failed and 180 passed. Now all 292 pass.

One second-round test had accepted an excluded ship from a record that names no
study area. It now expects a refusal there, and acceptance when the record names
the area.

### Finding 2 · Acquisition timestamps (High)

**Root cause.** `rebase_inputs` compared mission, product, paths and hashes but
never read a time. A changed time does not change any raster hash.

**Counterexample.** Inference and processing at 12:00 UTC with ingest changed to
12:04 UTC. The original code accepted it and would have matched ships four
minutes away from the image.

**What the first round missed.**

* **B.** It read a fixed list of records. A contradiction in `mission.json`,
  `inference_payload.json` or another stage record went unnoticed.
* **E.** It compared only the time in the processing record. An inference stage
  that returned a mission time of 12:04 let correlation, evaluation and
  reporting finish at 12:04, while the verified time stayed 12:00.

**Correction.** In `agents/replay_paths.py`:

* `_statements` visits every object in every JSON and GeoJSON file of the
  mission folder, and in the watcher record. Other runs of the same product
  must agree too.
* `_times` collects acquisition times from them. `_instant` refuses times
  without an offset and digits finer than a microsecond.
* Those files must also agree on mission, product, band paths, radar hashes and
  AIS hashes. A repeated JSON key is refused, because parsers would hide the
  first value.
* `check_times` refuses any other acquisition time in a stage's output.

In `agents/pipeline.py`, `_facts` fixes what ingest or the replayed mission
established. A later stage may add results. It may not change the time, mission,
product, inputs, AIS coverage or an earlier stage's output, and it may not
fill in a missing time. This covers new missions and every kind of replay. A
replay also stops when its AIS snapshot changes.

Start, finish and download times are never read as acquisition times. An
adjacent record can expose a contradiction but cannot raise a mission from
`historically_unverifiable` to a verified time.

**Tests.** `test_replay_evidence.py` covers Findings 2 and 3 with 448 tests, of
which 106 are new in the third round. Against the original code, the 110 tests
of the first round gave 109 failures. Against the code that the second review
saw, the 342 tests of the second round gave 231. Against the code that the third
review saw, the current file gives 80 failed and 368 passed. Now all 448 pass.

### Finding 3 · Calibration integrity (Medium)

**Root cause.** Inference recorded calibration digests, but `rebase_inputs`
ignored them and `run_pipeline` rechecked only the radar hashes.

**Counterexample.** Inference and processing records that named different
calibration digests were accepted. After the first round, the same
contradiction in `inference_payload.json` still was (**B**).

**What the second round missed (G).** It merged the digests of all records and
then chose the status. A mission that had recorded no hashes became `verified`
through another run of the same product, through an unrelated summary in its
folder, or through a nested record that named another product. Such records can
reveal a contradiction. They do not show which tables this mission used.

**Correction.** Also in `agents/replay_paths.py`:

* `_tables` reconciles digests for VV and VH separately, from every record that
  Finding 2 describes. All of them must match the tables on disk.
* Only the mission's own processing records decide `calibration_status` and
  `calibration_verified_bands`. They are `inference.json`, `processing.json` and
  this mission's own attempt in the watcher record.
* Every nested record must agree on mission, product and inputs. A nested null
  states nothing. Another run of the product may have its own mission and paths.
* `calibration_digests` finds tables with the existing discovery function and
  refuses links and junctions.
* `check_calibration` rejects tables that changed after verification, just
  before and just after inference.
* `check_inference` compares the digests that inference reports.

A modified, swapped or missing table is refused wherever an original digest
exists. Cache keys and the pinned model-weight check are unchanged. Existing
cache tests already cover reuse and invalidation for each table.

**Tests.** Shared with Finding 2. All fixtures are synthetic.

### Finding 4 · Windows line endings (Medium)

**Root cause.** Four new evidence files had no line-ending rule, so Windows
checkouts converted them to CRLF. Their readers compare exact bytes.

| File | Git blob | Windows before | Windows after |
| --- | ---: | ---: | ---: |
| `m184_station_20261212.json` | 908 | 932 | 908 |
| `hh_hv_phase4_20261212.json` | 22,869 | 23,668 | 22,869 |
| `hh_hv_persistence_20261212.json` | 3,994 | 4,155 | 3,994 |
| `hh_hv_berth_20261212.json` | 1,307 | 1,362 | 1,307 |

**Correction.** `.gitattributes` gives these files `text eol=lf`. An audit of
every byte-exact reader found four older files with the same defect. They are
`hh_hv_trial`, `hh_hv_trial_fresh`, `hh_hv_trial_return` and
`hh_hv_return_context`. They received the same rule. No document or module
records a digest of any of the eight files.

Other evidence needs no rule. The offshore summary and the collection receipt,
for example, are compared as parsed JSON.

**Tests.** `test_line_endings.py`, 66 tests in throwaway repositories. Before:
25 failed, 41 passed. After: 66 passed.

### Finding 5 · Large Phase 4 publication (Medium)

**Root cause.** `publish_once` confirms an existing file through a reader limited
to 8 MiB. The private record holds 11,751,316 bytes, so the first publication
worked and every repeat failed.

**Correction.** `agents/public_cache.py` is frozen by the Phase 8B protocol and
was not changed. The new `agents/bounded_publication.py` keeps its atomic
creation and adds a comparison in 1 MiB blocks. `agents/hh_hv_phase4.py` uses it
with 32 MiB for the private record and 8 MiB for the summary. No other limit
changed.

Links and junctions are refused at every folder level. Racing writers cannot
replace a file, and different content always conflicts. A Windows run exposed a
false redirect error between racing writers in the first version of this fix.
The final version checks each folder directly and passed 100 of 100 racing
publications.

**Tests.** `test_bounded_publication.py`, 26 tests of the new module. One test in
`test_hh_hv_phase4.py` runs the real command twice. It fails before the change
and passes after it. The real record was read once and not written. It matches
its published digest, and a repeat would be accepted.

### Finding 6 · Redacted evidence provenance (Low)

**Root cause.** `private_source_sha256` is the digest of the Windows CRLF
checkout of each original. Git stores LF, so hashing the blob gave another value
and the reference looked wrong.

**Correction.** Both ledgers stay byte for byte unchanged.
[Target correlation](TARGET_CORRELATION.md) explains the convention and gives
the procedure. A
[provenance note](evidence/association_redaction_provenance.json) records both
digests, sizes, commits and blob IDs. `python -m scripts.redaction_provenance`
reproduces them and prints digests only. Against the real originals it confirmed
that redaction removed three identity fields and changed no count or aggregate.

**Tests.** `test_redaction_provenance.py`, 18 tests with synthetic originals.
They need neither private data nor Git history.

### Are the tests meaningful?

For Findings 1 to 3, 110 guards were removed one at a time in a scratch copy of
the final code. Each removal made at least one test fail. The remaining guards,
for Findings 4 and 5, were checked the same way in the first round.

## 10. Historical compatibility decisions

The local archive was read without changes.

* **Associations.** All 38 association files are accepted. Thirty of them
  assessed a target, and their own AIS files confirm the result. Together they
  hold 32 provisional associations and 420 unassociated candidates. All 38
  review-candidate files are accepted too.
* **Unchanged results.** Report states and ships are the same as before the
  third round for all 89 archived files. The report command's own reading of the
  AIS file gives the same states, and private and public states always agree.
* **Label.** The other eight association files assessed no target. The report
  now says so instead of `confirmed`.
* **Types.** Archived coastal flags are real Booleans, and archived distances
  stored as text are still read. No archived record counts an excluded ship, so
  the new rule for such counts refuses none of them.
* **Older candidate files.** Twelve of 13 are accepted. The other was made
  before coastline masking existed, so its surfaces cannot be confirmed. None
  of them ever supplied an association.
* **Relocation.** The real function ran on every mission record. Only the
  radar bytes were replaced by their recorded hashes, because most rasters
  cannot be read here. Of 47 missions, 32 are accepted. The others were already
  refused before this work for missing products, processing records or AIS
  hashes. The second and third rounds changed no outcome.
* **Times.** No archived mission contradicts itself. Of the 32 accepted, 31 have
  a `verified` time and one is `historically_unverifiable`.
* **Calibration.** No archived mission recorded table digests. Their replays
  stay usable but are `historically_unverifiable`, never `verified`.

[Phase 1](PHASE1.md) documents the status values. The private report repeats
them for a replay.

## 11. Frozen integrity results

| Check | Result |
| --- | --- |
| Phase 8B protocol, Phase 8C algorithm and Phase 8D protocol digests | Unchanged |
| V8-01 manifest, review, transcript and private roster | Unchanged |
| Phase 8B and 8D agreements | Unchanged |
| 91 tracked files named in protocols or evidence | Unchanged |
| 245 tracked evidence, dataset, reservation and configuration files | Unchanged |
| 1,778 files in the private Phase 8 folders on Google Drive | Unchanged |
| Phase 8D seal and 62 frozen tests with pinned NumPy and SciPy | Passed |

Phase 7.5 remains the reference. Phases 7.6 and 8C remain experimental.

## 12. Windows and Linux line endings

The complete result was written out twice from Git, with
`core.autocrlf=true` and with `core.autocrlf=false`. The eight files and the two
existing Phase 7 receipts equal their Git blobs in both. Ordinary text still
converts, which shows that the comparison can fail. The Phase 8D seal also
passes from the Windows copy.

On Windows itself, 815 tests passed and 4 were skipped. They cover the reviewer
launcher, Phase 7, Phase 8, replay, cache, publication and line endings. Three
skips need permission to create file links, and one needs a private cache.

## 13. Test and Docker results

| Check | Result |
| --- | --- |
| Full suite, 3,255 tests selected | 3,239 passed, 16 skipped, 0 failed |
| Deselected as `slow` | 2 tests that load the 1.3 GB detector |
| Baseline tests no longer collected | 0 of 2,403 |
| `ruff`, `black --check`, `mypy` | Passed |
| Compose configuration | Valid. A bare start selects only `ais-recorder` |
| Image of the final code, all tests, no network | 3,173 passed, 82 skipped, 0 failed |

Fourteen skips need private or licensed data that is not in Git. One needs the
frozen NumPy and SciPy and ran in the frozen job. One needs the reviewer
libraries. They are the same 16 skips as in the baseline.

The image of this round is `tritoneye:remediation-20261223-r3`. It reused the
dependency layers that the second round had installed again and copied the final
code. The existing `tritoneye:ci` image was not replaced.

The image contains only files from this worktree. Its 66 extra skips are the
line-ending tests, because the image omits `.gitattributes`. They pass in a
source checkout. After the full run and the image build, only this report and one
sentence of `docs/PHASE1.md` changed. No test reads either file.

## 14. Public evidence and privacy checks

* None of the 26 ship identifiers from the original ledgers appears in any
  tracked or new file.
* Changed files contain no credentials, personal details, private coordinates or
  data files. The nine-digit numbers in tests are synthetic.
* No evidence was regenerated, no imagery was downloaded and no organisation was
  contacted.

## 15. Remaining risks

* The original ledgers, with their ship identifiers, remain in public Git
  history. This work does not rewrite history.
* No relocated replay ran end to end on real imagery. Of 92 archived rasters, 62
  are absent and 16 refuse access to this account.
* The report cannot repeat an exclusion for missing radar pixels, because it
  does not open the rasters. An edited archived file could hide a rival that
  way. Files written from now on carry digests, but nothing is signed.
* `--rebase-from` compares archived evidence. A plain `--input` replay in its
  original folder does not. It is still protected from changes during the run.
* A calibration table changed and restored while inference runs is visible only
  when the pixel cache is enabled.
* The two `slow` detector tests did not run. They need model weights.

## 16. Independent review on 28 December 2026

The review repeated the association, replay, publication and redaction tests
in an isolated checkout. The original 824 selected checks passed. Both
redacted ledgers matched their original Git objects after removing the
identity fields. The earlier test and archive counts above describe the
23 December run.

Seven new regression cases failed against the third-round implementation.
They identified three remaining ways a replay could change its meaning.

| Finding | Correction |
|---|---|
| The watcher attempt for the current execution could contradict its mission ID, AIS path, band paths or either AIS digest in nested metadata. | Check the matching attempt alongside the mission files. Other attempts retain their own paths and AIS snapshots. |
| A later stage could change the study area even when AIS coverage stayed constant. | Compare the normalized study geometry across stages, including when the default boundary is implicit. |
| An evaluation flag could change from `false` to `0` because Python considers them equal. | Compare canonical JSON digests for prior stage outputs and fixed mission facts. |

These tests use synthetic inputs. A relocated end-to-end replay on original
radar files remains outstanding. The software checks give no new estimate of
vessel detection accuracy.
