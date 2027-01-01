# TritonEye reviewer guide

Independent Newfoundland and Labrador maritime AI research project.
**Research prototype, not a certified surveillance system or operational
dark-vessel detector.** No organizational endorsement or operational compliance
is claimed. The NL study polygon is not an authoritative jurisdiction boundary.

## Phase 9D.1 individual and grouped review

Read the [protocol](PHASE9D1_REVIEW_PLAN.md) and
[viewer guide and results](PHASE9D1_REVIEW.md). Verify the
[workload evidence](evidence/phase9d1_review.json) with
`python -m agents.phase9d1_review --verify`. Distinguish 46 distinct
contexts from 87 visits in rank order. Both modes require a response
at each of 115 markers. The viewer contains private radar imagery and
must stay local. Browser simulations do not measure human performance.

## Phase 9D.1 spatial groups and isolated returns

Read the [plan](PHASE9D1_CLUSTERS_PLAN.md) and
[results](PHASE9D1_CLUSTERS.md). Verify the [grouped evidence](evidence/phase9d1_clusters.json)
with `python -m agents.phase9d1_clusters_run --verify`. Distinguish
the 69 links needed to connect 13 groups from the 114 direct links.
Check the endpoint counts before interpreting the paths. All 33 peaks
isolated within the existing list had a nearby water priority detection
in the wider reference list. Every detection and rank was retained.

## Phase 9D.1 winter peak investigation

Read the [diagnostic plan](PHASE9D1_WINTER_PLAN.md) and
[results](PHASE9D1_WINTER.md). Check the [grouped evidence](evidence/phase9d1_winter.json)
with `python -m agents.phase9d1_winter_run --verify`. Compare the same
115 existing peaks against both water grid points and other priority
peaks. Check how the differences change without the busiest pass.
All 26 windows remain in the workload result. The single rule 50
addition is separate.

## Phase 9D.1 additional workload check

Read the [protocol](PHASE9D1_EXTRA_PLAN.md) and [results](PHASE9D1_EXTRA.md).
Check the [roster commitment](evidence/phase9d1_extra_freeze.json) with
`python -m agents.phase9d1_extra_run --plan` and the
[grouped evidence](evidence/phase9d1_extra.json) with
`python -m agents.phase9d1_extra_run --verify`. The 90 new windows came
from exposed passes. Keep the four earlier winter centres separate.
Compare both all-water and smooth-water limits. Offshore cleared both.
In winter, 115 of 116 peaks were already present before rule 50 added
one. Do not infer false alarms from unlabelled peaks.

## Phase 9D.1 frozen rule 50

Start with the [freeze](PHASE9D1_RULE50_FREEZE.md) and
[Phase 7 counts](PHASE9D1_RULE50.md). The comparison uses nine offshore
sites on four passes. It provides no Labrador winter evidence. Check the
[threshold receipt](evidence/phase9d1_rule50_freeze.json) with
`python -m agents.phase9d1_rule50 --verify` and the
[grouped results](evidence/phase9d1_rule50.json) with
`python -m agents.phase9d1_rule50_run --verify`. The receipt binds the
exact cutoff. A rounded value may change decisions.

## Phase 9D.1 spatial structure

Read the [plan](PHASE9D1_STRUCTURE_PLAN.md) and [results](PHASE9D1_STRUCTURE.md).
Rule 50 is the candidate. Its cutoff comes from the NL windows alone, and
its chance rates include selection among all 432 rules. The follow-up
check was written after rule 50 was selected and committed before it ran.
It shows where the workload claim is untested. Check both records with
`python -m agents.phase9d1_structure_run --verify` and
`python -m agents.phase9d1_structure_check --verify`. With the private
cache, `--pixels` on the first also rebuilds every measurement.

## Phase 9D.1 joint HV margin and support

Read the [plan](PHASE9D1_JOINT_PLAN.md) and [results](PHASE9D1_JOINT.md).
Joint row 0 preserves margin row 2. Row 43 gained two earlier matches on
one pass and none in the extension. Compare rows 41 and 43 to isolate
the effect of support. The bound covers monotone additions within the
specified HH-only group. Check the [49 rows](evidence/phase9d1_joint.json)
with `python -m agents.phase9d1_joint_run --verify`. Use `--local` to
repeat from development rankings, cached NL annotations and shoreline.

## Phase 9D.1 HH-only comparison

Read the [comparison](PHASE9D1_HH.md) alongside its [plan](PHASE9D1_HH_PLAN.md).
The extension has three missed matches and 38 unlabelled distant peaks.
The earlier development data are reported separately. Repeated pairs
share peaks and passes. Use `python -m agents.phase9d1_hh_run --verify`
to check the [public evidence](evidence/phase9d1_hh.json), or `--local`
to replay both sets of saved rankings without opening radar pixels.

## Phase 9D.1 lost priority matches

The [diagnosis](PHASE9D1_MISSES.md) separates the seven excluded
priority matches from three forecasts with no raw peak. Start with
the [plan](PHASE9D1_MISSES_PLAN.md) and check the [grouped evidence](evidence/phase9d1_misses.json)
using `python -m agents.phase9d1_misses_run --verify`. The private
`--local` replay checks the original roster and saved rankings without
reading radar pixels. Peaks beyond 250 m describe possible review
workload. They have no ground-truth labels.

## Phase 9D.1 development extension

The [extension report](PHASE9D1_EXTENSION.md) covers only the 16 passes
assigned to development under the [recorded plan](PHASE9D1_EXTENSION_PLAN.md).
For future sampling use the [updated allocation](evidence/phase9d1_extension_allocation.json).
The historical freeze predates the split. All 16 are excluded from future
independent tests, even if a pass supplied no forecast.

Run `python -m agents.phase9d1_extension_run --verify` to check the public
commitments, counts and decision flags. The private `--local` check
replays calibration and counts from saved rankings without downloading
measurements or rerunning the detector.

## Phase 9D.1 pass consistency

The [analysis](PHASE9D1_PASSES.md) follows a [plan](PHASE9D1_PASSES_PLAN.md)
recorded first and tests no new thresholds. HV-only additions recovered
matches on three passes. HH-only additions did so on one, the largest of
seven. The development candidate is now margin row 2 at 27/32. The report
also estimates how many passes a later test would need. Phase 7.5 remains
the reference. All 69 reserve passes were sealed at that stage.

Run `python -m agents.phase9d1_passes_run --verify` to reconcile the
[aggregate results](evidence/phase9d1_passes.json) with the margin study
and published 9B ranges. The private `--local` replay repeats every
calculation from saved rankings.

## Phase 9D.1 HV margin

The [margin comparison](PHASE9D1_MARGIN.md) retained 29/32 small-vessel
matches on reused data and 27/32 when rule selection excluded each pass
in turn. Both the held-out retention and bootstrap lower bound missed the
[development criteria](PHASE9D1_MARGIN_PLAN.md). Phase 7.5 remains the
reference. The NL counts measure review workload. False alarms remain
unmeasured.

Run `python -m agents.phase9d1_margin_run --verify` to check the
[aggregate results](evidence/phase9d1_margin.json). The private
`--local` replay also checks the five starting lists against the original
rankings and recomputes the comparison without reading radar measurements.

## Phase 9D.1 spatial support and background variation

The [second development comparison](PHASE9D1_SUPPORT.md) retained 24 of
32 small-vessel priority matches at the original strict workload. Phase
7.5 remains the reference. The 85% retention target and both uncertainty
requirements were missed. No independent testing followed.

Review the [plan](PHASE9D1_SUPPORT_PLAN.md) alongside the
[129 aggregate rows](evidence/phase9d1_support.json). Run
`python -m agents.phase9d1_support_run --verify` for the public checks.
Use `--local` with the original private rankings and shoreline inputs
to reproduce the full comparison without loading radar measurements.

## Phase 9D.1 initial development comparison

Read the [grid and selection criteria](PHASE9D1_PLAN.md) and
[results](PHASE9D1.md). The comparison reuses 9B and 9D rankings.
Only the strict baseline met the three density limits. It missed the
small-vessel retention target. Run `python -m agents.phase9d1_run --verify`
to check the [aggregate record](evidence/phase9d1_development.json).
The private `--local` replay uses saved rankings and shoreline metadata.
This comparison used no reserve passes.

## Phase 9D vessel-size retention

Read the [results](PHASE9D_RESULTS.md) alongside the [protocol](PHASE9D.md)
and [Gate 1 freeze](PHASE9D_FREEZE.md). Both planning documents preserve
the status at registration. The owner approved
the [frozen digest](evidence/phase9d_preregistration.json) for Gate 2.
All 372 registered ranges were retrieved after [PR #57](https://github.com/haseebkn/TritonEye/pull/57)
merged. Keep all 11 contributing passes and their storage footprints out
of future unseen samples. The original 69 reserve orbits were unopened at Gate 2.

The [aggregate report](evidence/phase9d_results.json) separates the share
of all forecasts with a match from the share of Phase 7.5 matches retained.
Each pass can contribute several forecasts. Read the pass-level intervals
and the small-sample flags before comparing reported lengths.

Run `python -m agents.phase9d verify` and `python -m agents.phase9d_run --verify`
to check public records. With the original private files, use
`python -m agents.phase9d_run --local` to verify the acquisition, recalibrate
the windows and recount saved peaks. The original Gate 1 local check expects
an unopened study directory and applies only before acquisition.

## Phase 9C known-vessel retention

The [protocol](PHASE9C.md) and [registration](evidence/phase9c_preregistration.json)
fixed the targets, read ranges and 100 m gate before acquisition. The
[results](PHASE9C_RESULTS.md) are **inconclusive**. Four primary matches
were retained on one ship. The 12 repeat-area matches and 26 AIS forecasts
are separate diagnostics. Two AIS matches disappeared from the strict
list. Continue to use Phase 7.5 as the reference.

Run `python -m agents.phase9c verify` and
`python -m agents.phase9c_run --verify` to check the public records.
Compare the digests with the results note. With private caches,
`python -m agents.phase9c_run --local` checks the calibrated windows and
recounts saved peaks. Exclude all 18 orbits and their storage footprints
from future unseen samples.

## Phase 9A companion list and Phase 9B results

The [new list](PHASE9A.md) preserves the full Phase 7.5 ranking. Its
[development counts](evidence/phase9a_development.json) describe a shorter
review queue and cannot show how many real vessels it would drop. The
[Phase 9B plan](PHASE9B.md) explains how counting all listed water peaks
can bound false alarms on a selected sample. The [freeze record](PHASE9B_FREEZE.md)
documents clearance and the 24 selected windows. The owner approved
that exact digest. All 24 visits have since been processed and marked
exposed, with no substitutions. The [results](PHASE9B_RESULTS.md)
include the three group decisions, near-shore counts and limitations.

Run `python -m agents.phase9b verify` and
`python -m agents.phase9b_test --verify` to check the public records.
Compare both digests against the results note. The post-acquisition
offline check is `python -m agents.phase9b_test --local`. It requires
the original caches and verifies saved rankings without rerunning the
detector. Never reuse these passes as unseen data.

## Phase 8G closed without a regional result

Phase 8G was [closed](PHASE8G_CLOSURE.md) on 28 December 2026. Regional
precision, recall and false-alarm rate remain unmeasured, and independently
measured water is 0 km². The reader packet was never sent and no inquiry was
made. The coordinator steps below apply only if a new, versioned protocol
reopens this work. Until then, keep the packet unsent and the test sets sealed.

### Phase 8G-J feasibility of regional scoring

The [best-case test](PHASE8G_J.md) shows that no outstanding record can
unblock regional scoring. The eight-window packet covers two of the five
required blocks. A full review needs all 18 validation areas, and ten of
them have no clean blind packet. Do not use the existing benchmark reader
files for a blind reading, since they include first-pass decisions.
The [frozen evidence](evidence/phase8gj_feasibility.json) admits no labels.

### Phase 8G-I Canadian registration check

The [register comparison](PHASE8G_I.md) found one match by official
number and vessel name. The workbook lacks independent authentication,
and no dated radio assignment or measured length was established.
The [frozen evidence](evidence/phase8gi_registration.json) retains all
six exclusions, three unevaluated October intervals and 0 km² independently
measured. No inquiry was sent.

### Phase 8G-H flight tracks and dated vessel evidence

The [record search](PHASE8G_H.md) found two motion-qualified identifiers
in ITU amendments. Neither provides a verified hull assignment or length.
The [frozen results](evidence/phase8gh_records.json) retain unknown flight
occurrence and three untested October intervals. Keep the
[request drafts](PHASE8G_H_REQUESTS.md) and any replies separate from
readers. The [private intake](PHASE8G_H.md#private-intake) can screen
records for review. It cannot reinstate a pass or admit a label.

### Phase 8G-G Canadian surveys and vessel histories

The [collection report](PHASE8G_G.md) explains the two RADARSAT-2
footprints that missed the radar times. No independently measured area or
new label was admitted. The [frozen results](evidence/phase8gg_collection.json)
distinguish missing October data from a search with zero matches. Keep
the reader packet unsent and the test sets sealed. Follow the
[coordinator checklist](PHASE8G_G.md#coordinator-follow-up) for new sources.

### Phase 8G-F independent survey and hull evidence

The [collection report](PHASE8G_F.md) distinguishes spatial overlap,
simultaneous observation and independently verified visibility.
The [frozen search](evidence/phase8gf_collection.json) admitted no labels.
Use the [separate private intake](PHASE8G_F.md#future-reference-submissions)
to screen future evidence. A candidate still needs human source and
association checks. Keep the packet unsent and all records and search
results away from any future reader.

### Phase 8G-E border protocol and independent references

The [coordinator protocol](PHASE8G_E.md#border-protocol-v1) preserves the
original reader form and separates the central area from four edge strips
and four corners. The [reference searches](evidence/phase8ge_references.json)
admit no labels. Keep the packet unsent, the search results away from
readers and the two test reservations closed. After review resumes, both
independent commitments and the 8G-C comparison queue must exist before
the coordinator can generate the separate worklist.

### Phase 8G-D processing coverage

The [coverage study](PHASE8G_D.md) verified all eight original centres and
found full radar support across their 157.6466 km² of mapped water.
The [evidence](evidence/phase8gd_coverage.json) reports four unassigned
Labrador windows separately. Prior use remains uncertain. Independent
measurement is still 0 km² and no detector ran. Keep all coverage results
outside the anonymous reader packet. Its original border flags remain
unchanged under the 8G-E protocol.

### Phase 8G-C preparation

No reading took place. The [coordinator instructions](PHASE8G_C.md#independent-readings)
cover packet verification, separate submissions, comparison and adjudication.
Use the local archive only when review resumes. Keep the report, keys and
previous interpretations away from both readers. The [aggregate receipt](evidence/phase8gc_preparation.json)
records planned storage and conditional support before the 8G-D reads.
No verified vessel sizes or regional scores are established.

### Phase 8G-B collection and independent review

The [screen](PHASE8G_B.md) and [aggregate evidence](evidence/phase8gb_screen.json)
are for coordinators. Keep them outside the anonymous review packet.
The two additional geographic groups have prior development exposure.
They supply zero independently measured areas so far. The four selected
ice-context passes still lack independent object labels.

For the two independent readings, follow the [handoff](PHASE8G_B.md#independent-review).
Do not distribute the old working folder, keys, vessel tracks or earlier
interpretations. No admission, operating point or test release has been made.

### Phase 8G-A regional readiness

The [regional audit](PHASE8G_A.md) separates 54 area records across five
collections from 29 distinct native acquisitions. One validation crop and
its provisional vessel box are nested inside another collection's crop
and box on the same product. Count that evidence once. The local metadata
check found no cross-split footprint overlap in these five collections.

The ten benchmark validation areas form three potential blocks, with zero
independently measured. The [review priorities](PHASE8G_A.md#proposed-handoff-to-phase-8g-b)
explain which existing windows could add two blocks and what still requires
external adjudication. The [audit receipt](evidence/phase8ga_readiness.json)
separates public replay from local metadata checks. Keep this report and
earlier decisions out of blind review packages.

## Phase 8E and 8F status

The [Phase 8F known-ship study](PHASE8F_RESULTS.md) completed on 28 December
2026 with outcome **`supported`** ([frozen protocol](PHASE8F.md),
[public summary](evidence/phase8f_summary.json)). On 29 unseen Arctic
Sentinel-1 HH/HV passes across five research ships and 13 voyages, Phase 7.5
listed **29 of 29 (100.0%)** ships within 100 m (one-sided 95% exact binomial
lower bound **90.18%**; chance test **p = 3.19 × 10⁻⁵¹** against 1.63 expected;
100% leave-one-ship-out; 0 technical failures; 0 dropped by ranking) while
reducing unverified surrounding candidates (> 500 m) from 959.1 to 204.7 per
100 km². Proximity is consistent with the ship and does not prove identity;
surrounding candidates are unverified, not false alarms. This tests large
research ships in Arctic waters only, does not measure small-boat detection,
false-alarm rate or Newfoundland and Labrador accuracy, and promotes no model.

Phase 8E was [closed without a real comparison](PHASE8E_CLOSURE.md) on
28 December 2026 because no eligible evidence was found. Phase 7.5 remains the
reference. The [frozen design and reproducible checks](PHASE8E.md) are kept.
The synthetic trial never made the two rankings differ, so its identical
matches are not evidence of equal performance. The
[previous Arctic pilot](PHASE8D_RESULTS.md) used provisional reviewer
observations.

## Polarization study on 12 December 2026

The [native HH/HV replay and VV/VH search](POLARIZATION.md) cover 16
development windows and three offshore survey sites. The detector generated
2,845 unclassified radar components. The public catalogue yielded 48
additional VV/VH acquisition groups. Neither figure counts verified ships.
The [navigation study](NAVIGATION_MOTION.md) reports a separate single-window
motion correction and the remaining uncertainty about identity.

The [next study](M184_VALIDATION.md) calibrated two new windows and
compared a navigation prediction with HH/HV radar peaks. The separate
[shoreline screen](HH_HV_SHORELINE.md) kept 142 of the original 2,845
peaks. The [accuracy evaluation](HH_HV_METRICS.md) requires independent
review of every validation window before it can report precision or recall.

## Engineering snapshot on 15 October 2026

Engineering baseline: `259d5923ba233e3ba79fb8942e006d6937669ca2`
([PR #44](https://github.com/haseebkn/TritonEye/pull/44)).
[That main commit passed CI](https://github.com/haseebkn/TritonEye/actions/runs/38810857035).
The project can process real supported SAR scenes, retain uncertainty and
provenance, run exploratory model experiments and demonstrate guarded local
model operations. **It has not demonstrated low-false-positive native-NL vessel
detection or controlled detector/correlation improvement.**

- **Built:** sequential SAR/AIS pipeline, coastal policy separation, provisional
  benchmark, six exploratory fits, HH/HV candidate and preprocessing experiments,
  local promotion/shadow/rollback tooling, tests and an analyst demonstration.
- **Measured:** a tiny 3/3 AIS proximity sample across two scenes (conditional
  exact 95% interval 29.2%–100%), processing/resource observations, and a separate
  Kaggle chip-classification comparison. These are not interchangeable metrics.
- **Blocked:** insufficient eligible co-temporal AIS, unresolved source-label
  permission/completeness, uncertain iceberg identities, no independent reviewer,
  and unvalidated model transfer. Public imagery exists; access alone is not the
  whole problem.
- **Preserved:** review/promotion guard, AllenAI quarantine, original hashes and
  locked test assignments. No approved native-NL model or operational alerts.

The current v0.2.0 benchmark has 21 selected areas and five provisional vessel
interpretations. Six VV/VH exploratory fits used only one provisional training
vessel. Separately, the [31-area native HH/HV register](LABEL_ADMISSION.md) records
58 provisional annotations/contexts and zero training/accuracy admissions; the
[later two-window preparation](TRAINING_NATIVE_ANNOTATION.md) adds one unconfirmed
iceberg hypothesis and one coverage abstention, not approved training labels.
Do not combine these different releases into a claimed independently labelled dataset.

The [recorder deployment and collection reservations](TARGETED_AIS_COLLECTION.md)
document a point-in-time working subscription and three planned passes on
October 17, 18 and 20, **after the October 16 application deadline**. Actual
products and usable labels remain pending; no future reception is guaranteed.

For a five-minute presentation, open the [saved real Newfoundland case](../examples/nl-real-case.html)
and follow [the demonstration walkthrough](PORTFOLIO_DEMO.md), including blocked
promotion and successful rollback. Keep the [synthetic example](../examples/nl-synthetic-report.html)
separate. [Technical explanation and contribution notes](TECHNICAL_EXPLANATION.md)
disclose AI assistance; the owner must personally demonstrate their understanding.
Historical evidence below keeps its acquisition dates, execution versions and
source hashes. This documentation refresh does not rerun inference or admit labels.

Current presentation describes an independent project. Source attribution and
frozen historical dataset cards, reservation policies/manifests and evidence
ledgers retain their original wording and hashes; they are historical provenance,
not statements of current affiliation. Earlier Git commits and PR discussions
are not rewritten. New generated reports use independent research wording.

## 1. Built and verified — engineering evidence

The working system is a sequential Python pipeline:
`ingest → inference → correlate → evaluate → report`. Software tests, processing
replays and provenance checks establish behavior, **not maritime accuracy**.

| Component | Implemented boundary and verification | Evidence to inspect |
| --- | --- | --- |
| SAR ingestion and inference | Real Sentinel-1 VV/VH calibration, native tiling, georeferencing, pinned pretrained xView3 model, NL-restricted GeoJSON and explicit incomplete-processing handling. Not a detector trained by this project. | [Pipeline](../agents/pipeline.py), [audit and replay ledger](AUDIT.md), [evaluation limitations](../EVALUATION.md) |
| Acquisition reliability | Product UUID propagation, versioned outcomes, recorder freshness/gaps and distinct processing/measurement states. Original SAFE/COG aliases do not create independent physical slices; malformed metadata is guarded. | [Reliability and reproduction](ACQUISITION_RELIABILITY.md), [watcher regressions](../tests/unit/test_scene_watch.py), [outcome regressions](../tests/unit/test_watch.py), [exact-ID replay evidence](evidence/acquisition_replay_20261005.json) |
| Shoreline and coastal policy | Physical reference-land/water classification is separate from candidate eligibility; coastal returns are retained for research. St. John's basin and The Narrows are open water. CanVec is comparison-only, not a province-wide replacement. | [Coastal policy and coverage](COASTAL_POLICY.md), [St. John's checks](ST_JOHNS_SHORELINE.md), [policy regressions](../tests/unit/test_coastal_policy.py) |
| SAR–AIS correlation | Bounded UTC/motion alignment, one-to-one geometric assignment and ambiguity handling. A separate uncertainty-aware research comparison and detector-blind identity review workflow exist; production matching is unchanged. | [Correlation study and review contract](TARGET_CORRELATION.md), [comparison regressions](../tests/unit/test_association_study.py) |
| Benchmark and experiments | Frozen v0.2.0 pilot with 21 selected areas, source licences/hashes and acquisition/geographic split locks; expanded detector baseline; three limited xView3 bias fits and three frozen-CROMA token-head fits. Training used one provisional VV/VH vessel. Independent accuracy and useful model improvement remain unmeasured. | [Current dataset card](../datasets/nl_benchmark/v0.2.0/DATASET_CARD.md), [executed baseline](NL_BASELINE_V020.md), [six exploratory fits](DEVELOPMENT_EXPERIMENTS.md) |
| Local model lifecycle | Paired validation shadow inference, reviewed promotion gates and transactional model/threshold rollback with operator history. Successful promotion is verified with synthetic fixtures; actual NL promotion remains blocked. | [Lifecycle commands and limits](MODEL_LIFECYCLE.md), [behavioral regressions](../tests/unit/test_model_lifecycle.py) |
| Reproducibility and analyst handoff | Mission provenance, optional MLflow tracking, retained failure evidence, HTML reports, unit tests, lint/type checks and Docker/CI. This is not a complete production MLOps service. | [Real case presentation](../examples/nl-real-case.html), [synthetic report](../examples/nl-synthetic-report.html), [CI configuration](../.github/workflows/ci.yml), [PR #44 main CI](https://github.com/haseebkn/TritonEye/actions/runs/38810857035) |

The main CI run linked in the current summary passed unit tests, lint/types and
Docker for `259d592`. Local validation passed 1,113 tests (two slow tests excluded);
a subsequent focused regression/guard run passed 260. This verifies software,
not an independently labelled model benchmark. Use the commands below to check
another checkout; an older green run does not certify newer code.

PR #44 requires an exact calibration measurement/polarization match and rejects
overlap heartbeat spans containing disconnect, reconnect or session-stop events,
including equal-time boundaries. All 20 permitted development measurements still
resolve to exact calibration files. The original numerical calibration is unchanged.
See [regressions and historical replay limits](ACQUISITION_RELIABILITY.md):
historical v0.3.0/v0.4.0 reservation manifests retain the pre-fix source hash and
therefore refuse verification with changed code. Exact historical replay needs
the documented original commit, not rewritten hashes. The three-pass targeted
collection replay still verifies with zero labels admitted.

## 2. Measured — small and explicitly scoped

| Saved experiment | Observation | What it does not establish |
| --- | --- | --- |
| Full-scene SAR–AIS proximity comparison | **3/3 AIS-supported vessel-scene observations across two physical VV/VH scenes**, at **500 m**: 2/2 on 27 September and 1/1 on 2 October 2026. Raw and open-water-eligible subset recall are 100%; conditional exact two-sided **95% Clopper–Pearson interval: 29.2%–100%**. | Not three independently confirmed vessels, correct identities, overall recall, precision, false-alarm rate, improvement, coastal performance or province-wide/Labrador validation. |
| Frozen CROMA radar-feature probe | Six VV/VH development areas from three Newfoundland acquisitions; 96 windows encoded completely, finite features and zero maximum repeated-window token difference on that run. | No vessel head, gradient update, fine-tuning or detection improvement. Cross-device bitwise repeatability is not promised. |
| Historical selected-area detector baseline | Six supported VV/VH areas completed; four HH/HV areas were unsupported and two locked-test areas excluded. Selected validation water processing coverage was 65.40%, with 0% independently measured coverage. | Processing coverage and descriptive returns are not vessel accuracy or proof that empty offshore predictions were correct. |
| Current v0.2.0 detector baseline | Eleven VV/VH development areas processed; eight HH/HV areas unsupported; two locked-test areas excluded. Validation water processing coverage was 62.23%, with 0% independently measured coverage. | The expanded selection changes the denominator; do not interpret its coverage difference as a detector regression or improvement. |
| Exploratory development on v0.2.0 | Six fits and 176 frozen CROMA windows across eleven VV/VH areas. Bias fitting changed scores but retained 14 validation returns at >0.15. CROMA heads produced 2,487–2,601 validation returns. | One provisional training positive and no accepted negatives cannot establish useful generalization, accuracy or false-alarm reduction. |
| Separate Statoil HH/HV classification | 1,604 publisher-labelled chips; angle/duplicate proxy groups kept within splits. On 241 holdout chips, the CNN ensemble had 87.97% accuracy versus 58.92% for band-statistics logistic regression; 17 ships called icebergs and 12 icebergs called ships. | Target-chip classification only. Acquisition metadata and native preprocessing transfer are unavailable; repeated protocol runs do not add independent examples. No full-scene false-alarm or detector-improvement claim. |

The SAR–AIS result comes from saved 6 October executions, inspected on 11 October.
Its AIS coverage is **partial and self-reported**; matches can be accidental.
`n=3` counts vessel-scene examples, not a verified cross-date distinct-identity
count. Repeat runs and original SAFE/COG aliases are counted once. The interval
assumes independent trials and does not correct clustering, selection bias or
AIS/geolocation error. No cluster-robust regional interval is claimed from two
scenes. All three references were source-relative open water; shoreline imagery
controls were outside those masks' scope. No independent reviewer is available.

Inspect [the complete AIS result and local verification instructions](AIS_SUBSET_RESULT.md)
and its [sanitized, hashed ledger](evidence/ais_subset_20261011.json). It uses a
different radius from the baseline's 100 m selected-area AIS metric; do not pool
them. Feature measurements and processing/resource observations have separate
owners in [model development](MODEL_DEVELOPMENT.md#real-feature-probe-results)
and [the historical baseline](NL_BASELINE.md#real-replay-results), with
[feature evidence](evidence/model_research_20261006.json) and
[baseline evidence](evidence/nl_baseline_20261005.json).

Sparse imagery controls and coastal-buffer replays are additional engineering
observations, not measured vessel performance or province-wide validation.
See the authoritative [current coverage inventory, source provenance and
remaining Step 2 blocker](COASTAL_POLICY.md#current-frozen-pilot-development-coverage-11-october).

## 3. Blocked or not implemented — why and what would resolve it

Roadmap step 7 now has a [local model lifecycle](MODEL_LIFECYCLE.md): versioned
registration, paired validation shadow inference, manual promotion gates and
transactional rollback with incident history. Synthetic rehearsals verify the
successful state transitions. Current NL labels cannot authorize promotion, and
production model configuration is unchanged.

| Missing outcome | Current reason | Required next evidence or implementation |
| --- | --- | --- |
| Vessel precision, overall recall and false alarms per water km² | No independently reviewed, complete-area vessel/non-vessel truth. Current v0.2.0 has five provisional vessel interpretations, not accepted accuracy truth. Historical v0.1.0 retains its zero-confirmed-label scope. | A new versioned, reviewed NL dataset including detector misses, clutter/ice uncertainty and acquisition/geographic holdouts. [Annotation boundary](NL_BENCHMARK.md) |
| Correct SAR–AIS identities and measured correlation improvement | No independently reviewed association cases; sparse local AIS lacks sufficient competition/track context. A proximity match is not a correct-identity label. | Area-wide co-temporal tracks, supported identity decisions and a paired geometric/uncertainty comparison on held-out cases, including wrong identities, ambiguity, misses and coverage. [Association protocol](TARGET_CORRELATION.md) |
| Supervised detector or foundation-model improvement | Exploratory bias/token-head fits now use one provisional VV/VH training vessel. They demonstrate gradient updates, but lack legitimate negative supervision, independently reviewed accuracy and a useful operating-point comparison. | Reviewed, diverse development data, meaningful detector fine-tuning and reproducible comparisons under the same splits and operating constraints. [Executed development study](DEVELOPMENT_EXPERIMENTS.md) |
| Low-false-positive threshold and coastal buffer selection | Missing reviewed labels and sufficient independent validation blocks; partial/unsupported sensor coverage. No operating point has been selected from detector counts. | Validation under documented false-alarm **and minimum recall/coverage** constraints, then a separately frozen final-test protocol. These are provisional research targets, not operational requirements. [Operating objective](NL_BASELINE.md#provisional-operating-objective) |
| General NL offshore/HH/HV capability and shoreline correctness | The xView3/CROMA VV/VH study does not support HH/HV. A separate frozen HH/HV contrast candidate generator and native input recipes exist, but native classification/filter improvement is unvalidated. Thirty-three shoreline controls across six locations leave large regions unchecked. | Labelled native HH/HV comparisons with shared candidates, vessel-loss accounting and broader imagery checks. [Candidate generator](HH_HV_CANDIDATES.md), [shoreline scope](COASTAL_POLICY.md) |
| Optical/RF fusion, retraining and operational MLOps | Local research promotion, shadow evaluation and rollback are implemented; no real candidate is approved. Optical/RF fusion, automated retraining/production promotion, continuous production monitoring, AWS training, DVC data versioning, the SQLite task bus and cloud commissioning remain unimplemented. | Reviewed validation evidence for local promotion; implemented and commissioned infrastructure for operational deployment. The [agent-engine document](../agents.md) is explicitly a future blueprint, not delivery evidence. |

### Data access is only one blocker

Public-source searches and downloaded imagery have enabled substantial work.
The repository does **not** establish that suitable public NL data is universally
unavailable. Its recorded searches have not yielded enough eligible evidence for
the selected acquisitions, regions and split constraints.

| Source or constraint | What is available in this project | What is still missing |
| --- | --- | --- |
| Sentinel-1 imagery | Real products, native calibration and A/B plus separate C/D research recipes; [C/D acceptance checks](CD_INPUT_ACCEPTANCE.md) | Numerical agreement is not absolute geolocation, all-condition qualification, label correctness or learned model transfer. HH/HV cannot simply replace VV/VH. |
| AIS access and reception | Live keyed recorder and retained local reports; [training-region coverage audit](TRAINING_AIS_AND_CD_EXPORT.md), [reception map](NL_RECEPTION_AND_ICEBERG_SEARCH.md) and [neighbour search](PASS_COLLECTION_AND_NEIGHBOURS.md) | Dense, co-temporal, split-safe tracks including competitors. Subscription bounds and total report counts are not area-wide reception. The live feed cannot backfill laptop-off or historical gaps. Authorized historical data or targeted collection may help, without guaranteeing usable labels. |
| AllenAI NL annotations | 31 curated review areas and 23 publisher-point checks: five provisional consistencies, four unresolved alignments and fourteen unresolved classes | Annotation-specific permission and completeness, defensible alignment/classes and full native contexts. Twelve unmarked windows are not confirmed negatives; clipped PNGs are not direct xView3 inputs. [Adoption audit](ALLENAI_ADOPTION.md). The [clarification request](ALLENAI_CLARIFICATION_REQUEST.md) remains unsent; quarantine remains intact. |
| Iceberg corroboration | Public IIP sightings, native candidate windows and bounded optical searches | Same-object evidence after source uncertainty/drift and cloud/coverage checks. Four plausible iceberg interpretations are not confirmed labels; AIS absence is not iceberg evidence. [Corroboration audit](SNAP_CORROBORATION.md), [optical/noise follow-up](CD_RETRY_NOISE_OPTICAL.md) |
| Kaggle-to-native compatibility | Separate publisher-labelled chip baseline, frozen shadow scores and native processing comparisons | Native preprocessing/domain equivalence and a labelled paired filtering experiment. Matching dimensions or passing calibration does not prove that an iceberg filter preserves vessels. [Transfer audit](STATOIL_TRANSFER.md), [input decisions](INPUT_COMPATIBILITY.md) |
| Scientific review and engineering | Provisional admission/export checks and local lifecycle are implemented | No independent reviewer is available. More downloaded data does not satisfy the review guard. Optical/RF fusion, automated retraining and commissioned cloud operations are unimplemented work, not merely inaccessible datasets. |

No new native HH/HV labels have passed the provisional training admission/export
workflow. That is distinct from the one provisional VV/VH positive already used
in the six exploratory fits. A future evidence-qualified training-only release
may support exploratory work without claiming independent accuracy or promotion;
the benchmark review requirement must not be bypassed.

Upstream detector-pretraining overlap must also be audited before claiming an
independent validation set; split locks alone do not prove absence of pretraining
leakage. The locked final test has not been scored or used to choose a threshold.

Independent review is currently unavailable. Prepare additional labels and review
bundles without pretending machine/self review satisfies that requirement.
Historical SAR work can continue while prospective AIS recording proceeds;
additional licensed historical AIS may be needed, and access/coverage must be
confirmed. [Sources and credentials](DATA_SOURCES.md). Existing locked test data
must not be used for tuning or quietly reassigned.

Automatic operational alerts remain disabled. Unmatched returns are
**unassociated candidates**, not confirmed dark vessels or evidence of intent.
Fewer displayed candidates, withheld coastal vessels, an empty output or a
running AIS container do not establish low false positives or complete coverage.

## Supporting evidence by topic

- Benchmark and coast: [v0.2.0 expansion](NL_BENCHMARK_V020.md),
  [AIS buffer sensitivity](AIS_COASTAL_ANALYSIS.md), [blind overlap bundle](OVERLAP_REVIEW.md).
- Native HH/HV collection: [development reservations](HH_HV_DEVELOPMENT.md),
  [16-window transfer collection](RESERVED_HH_HV_TRANSFER.md),
  [nine source-supported windows](NATIVE_SOURCE_ANNOTATION.md),
  [six follow-up windows](FOLLOWUP_SOURCE_ANNOTATION.md).
- Preprocessing: [source-error cross-check](SOURCE_ERROR_PREPROCESSING.md),
  [target noise audit](TARGET_NOISE_AUDIT.md), [A/B native recipe](NATIVE_NL_INPUT.md),
  [C/D pilot](CD_REFERENCE_AND_SOURCES.md). The noise audit's two small tolerance
  failures and the optical scope/exposure incident in the follow-up report remain
  disclosed; no independent identity or Kaggle equivalence follows from these checks.
- Admission and access: [provisional policy](PROVISIONAL_NATIVE_TRAINING.md),
  [label register](LABEL_ADMISSION.md), [AllenAI source audit](ALLENAI_NL_AUDIT.md),
  [curation workflow](ALLENAI_CURATION.md), [AI first pass and exposure](ALLENAI_FIRST_PASS.md),
  [historical vessel reservation attempt](RECEPTION_VESSEL_BATCH.md),
  [source-supported reservation](SOURCE_SUPPORTED_ANNOTATION.md).

## Reviewer walkthrough and access limits

1. Read the three sections above, then the linked AIS result for its exact claim.
2. Open the [offline real case](../examples/nl-real-case.html) and follow
   [the short walkthrough](PORTFOLIO_DEMO.md). It reuses saved September 22 imagery
   and October 11 inference; it is a selected training-area example, not a test.
   The separate [synthetic report](../examples/nl-synthetic-report.html) uses
   simulated targets to demonstrate the workflow.
3. Inspect the dataset card, saved evidence ledgers and source/test links. Dates,
   versions and hashes distinguish historical experiments from current code.
4. With Python 3.12/3.13 and the [README environment instructions](../readme.md#offline-synthetic-demonstration),
   run from the repository root:

```sh
python -m agents.pipeline --mock
python -m pytest tests/ -q -m "not slow"
python -m ruff check agents tests
python -m black --check agents tests
python -m mypy agents tests
```

The mock run creates a new synthetic mission under `missions/`; it requires no
credentials or trained model once dependencies are installed. Real replay and
image-byte verification additionally require local SAR products, model weights,
shoreline data and, where applicable, authorized AIS snapshots. Public metadata
and hash summaries are not full raw inputs. Keep credentials, private identities,
AIS positions and restricted imagery out of Git; do not redistribute data just
to make a reviewer bundle portable. See [verification and limits](../EVALUATION.md).

This demonstrates SAR/geospatial engineering, auditable target association and
reproducible ML experiments. It does **not yet demonstrate validated native-NL
detector improvement or a deployed production MLOps service**.
