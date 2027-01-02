# TritonEye

TritonEye looks for ship-like spots in satellite radar images off Newfoundland
and Labrador (NL). It compares them with positions that ships broadcast through
the Automatic Identification System (AIS). A reviewer can then investigate
spots without a nearby broadcast. Ice, coastal clutter and gaps in AIS coverage
can all leave a spot unmatched.

**Research prototype.** We haven't measured vessel detection accuracy or the
false-alarm rate in NL waters. An unmatched spot alone cannot establish that
a ship is hiding.

[Open a saved NL case](examples/nl-real-case.html) ·
[Run the offline demo](#offline-synthetic-demonstration) ·
[Read the reviewer guide](docs/REVIEWER_GUIDE.md)

**A Second Look** · 1 min 36 sec · Concept film

https://github.com/user-attachments/assets/b608de0a-a3e7-47ba-8a28-2735193f7f1e

The film uses simulated radar and AIS data to show a proposed analyst interface.

## Results so far

**A shorter review list missed many small boats.** We kept the standard list
as the reference. The open question is how to reduce review time while keeping
the returns that matter.

| Study | What we found | What the result covers |
| --- | --- | --- |
| [Vessels broadcasting off New England](docs/PHASE9D_RESULTS.md) | A radar spot fell within 100 m of **81 of 88** predicted positions (92%). | Moving, isolated vessels on 11 passes from April to September 2026. |
| [Small vessels in the same study](docs/PHASE9D_RESULTS.md) | The stricter list dropped **15 of 32** standard matches. | Tracks reporting lengths of 5 to 24 m. |
| [Arctic research ships](docs/PHASE8F_RESULTS.md) | A spot fell within 100 m of all **29 known positions**. | Five ships observed repeatedly. |
| [Review workload off NL](docs/PHASE9B_RESULTS.md) | The standard list produced **541 spots** and the strict list kept **8**. | 24 windows covering 471 km² of mapped water. The number of actual vessels is unknown. |
| [Ship or iceberg classification](docs/STATOIL_BASELINE.md) | A neural network ensemble classified **88%** correctly versus **59%** for a simple baseline. | A separate test on 241 held-out image chips. It does not measure how well we find vessels in full scenes. |

## How the two radar workflows fit together

Sentinel-1 radar scenes come in different polarization pairs. The letters
describe how the radar transmits and receives signals.

- **VV/VH** — The end-to-end Python pipeline runs a pretrained
  [xView3 detector](https://github.com/BloodAxe/xView3-The-First-Place-Solution),
  compares returns with AIS and generates a report. In two saved NL scenes,
  [three vessel observations](docs/AIS_SUBSET_RESULT.md) each had a return
  within 500 m. That sample is too small to estimate regional performance.
- **HH/HV** — Separate research scripts produced the position and workload
  results above. [All 75 scenes checked over the offshore oil fields in 2026](docs/DATA_SOURCES.md#polarization-availability-constrains-what-can-be-processed)
  used this pair. The end-to-end pipeline cannot yet process these scenes.

The next steps are to test the frozen research rule on independent passes,
integrate HH/HV processing and obtain independently reviewed NL vessel labels.
The pipeline sends no operational alerts.

Haseeb directed the project with substantial AI assistance on implementation,
tests, experiments and documentation. The project reuses pretrained xView3
and CROMA models. See the [technical explanation](docs/TECHNICAL_EXPLANATION.md),
[evaluation limits](EVALUATION.md) and [demo walkthrough](docs/PORTFOLIO_DEMO.md).

## Study record

The studies below are ordered from newest to oldest. Phase 7.5 is the standard
review list and Phase 9A is the stricter list.

## Phase 9D.1 single-band development · December 2026

**Keep Phase 7.5 as the reference.** The [initial comparison](docs/PHASE9D1.md)
found that every contrast-only addition exceeded the coastal limit.
The [spatial support and background study](docs/PHASE9D1_SUPPORT.md)
recovered seven additional 5–24 m matches by limiting local HV background
variation. The [HV margin study](docs/PHASE9D1_MARGIN.md) improved that
companion list from 24/32 to 29/32 matches with one additional winter
water candidate. Repeating selection with each pass withheld gave
27/32 (84.4%), one match short of the target. The bootstrap lower bound
also fell short. The [pass consistency analysis](docs/PHASE9D1_PASSES.md)
then showed that the HV-only addition repeats on three passes. The HH-only
gains came from one. The simpler HV-only rule retained 27/32 in that study.

The [development extension](docs/PHASE9D1_EXTENSION.md) allocated 16
more passes to compare the three fixed lists. The HV-only rule recovered
one match on each of three passes, retaining **21/28 (75%)** of the new
5–24 m priority matches. The extra HH rule recovered none. The 85% target
remains unmet. The remaining 40 warm-season and 13 cool-season passes
are sealed. Independent testing remains on hold.

The [lost-match investigation](docs/PHASE9D1_MISSES.md) found all seven
excluded matches within 50 m. Five failed only the HH contrast check.
All four losses in the 5–14 m band fell short on HH contrast, with one
also failing two HV checks. Widening the radius to 250 m recovered none.

The [HH-only comparison](docs/PHASE9D1_HH.md) found that relaxing HH
contrast enough to recover the three HH-only matches would also admit
37 of 38 similar distant peaks. HV margin showed more separation, with
substantial overlap. Keep the current thresholds and Phase 7.5 reference.

The [joint HV margin and support test](docs/PHASE9D1_JOINT.md) found
17 of 49 rows within all three NL workload limits, including the unchanged
companion. None recovered an extension match. The two earlier gains came
from one pass and disappeared under whole-pass reselection. Phase 9D.2
remains on hold.

The [spatial structure study](docs/PHASE9D1_STRUCTURE.md) looked beyond
the central 3 × 3 pixels. Signal concentration did not help. Smooth HH
background did. A rule chosen on the earlier sample raised extension
retention from 21/28 to **24/28 (85.7%)** within the NL limits. It is not
ready to test. The cutoff rests on one coastal peak, and the NL windows
hold too little smooth winter and offshore water to check its workload.

[Rule 50 is now frozen](docs/PHASE9D1_RULE50_FREEZE.md). The
[Phase 7 replay](docs/PHASE9D1_RULE50.md) added four review peaks
across three of nine offshore sites in 117 previously opened windows.
All four additions were in summer. The winter sample covered Avalon
only. Phase 7.5 remains the reference and Phase 9D.2 stays closed.

The [additional workload check](docs/PHASE9D1_EXTRA.md) used 90 new
windows on previously examined passes. Both offshore limits cleared.
Labrador winter exceeded the all-water limit with 116 review peaks,
115 already on the existing list. Winter also had too little smooth
water to clear the separate limit. Rule 50 added one peak in each
setting and stayed frozen.

The [winter investigation](docs/PHASE9D1_WINTER.md) found 76 of those
115 existing peaks in two windows on one pass. Their surroundings
were more variable than typical water in the same window. Other
priority peaks often shared that pattern. The radar evidence alone
cannot identify vessels, ice or false alarms.

The [cluster analysis](docs/PHASE9D1_CLUSTERS.md) found 82 peaks in
13 spatial groups and 33 isolated within the existing winter list.
All groups larger than two came from one pass. Bright cores generally
separated even when they shared a brighter background. All 4,513
original radar detections retained their ranks.

The [offline review comparison](docs/PHASE9D1_REVIEW.md) keeps all
ranks and responses individual. Showing neighbours reduces context
switches from 114 to 86 during the 115-peak walk. One pass accounts
for 26 of the 28 avoided switches. Human review time and missed markers
remain unmeasured.

## Phase 9D vessel-size retention · December 2026

**Keep Phase 7.5 as the reference.** The [Phase 9D test](docs/PHASE9D_RESULTS.md)
scored 88 forecasts from distinct AIS transmitters on 11 New England passes.
Within 100 m of the predicted position, the strict list retained 63 of
81 priority matches overall and **17 of 32 (53.1%)** for tracks reporting
lengths of 5–24 m. The two-band requirement accounted for 14 of the 15
losses in that group. The strict list should not replace the full review list.

The [protocol](docs/PHASE9D.md) and [freeze](docs/PHASE9D_FREEZE.md)
preceded radar acquisition. The [aggregate results](docs/evidence/phase9d_results.json)
measure proximity to AIS forecasts in April–September 2026. They cannot
establish NL accuracy or detection of vessels without AIS. The original
freeze set aside 69 passes before the development extension.

## Phase 9C known-vessel retention · December 2026

**Keep Phase 7.5 as the reference.** In the [Phase 9C pilot](docs/PHASE9C_RESULTS.md)
the strict list retained all four primary matches within 100 m. All four
involved one ship on one voyage. The [preregistered decision](docs/PHASE9C.md)
is **inconclusive** because it required 25 priority matches across five ships.

The strict list also retained 12 of 12 matches near earlier research sites.
In a separate New England AIS check, it retained 23 of 25 priority matches
among 26 forecasts. Both lost matches involved reported lengths under 50 m.
These checks cannot establish small-vessel or regional recall.

## Phase 9B candidate-density results · December 2026

[Phase 9A](docs/PHASE9A.md) adds a stricter HH/HV list alongside the
unchanged Phase 7.5 ranking. In 120 previously examined NL development
windows, 5 of 590 priority peaks on mapped water met the stricter rule.
Both possible HH-only vessel leads from Phase 7 would be omitted.
The [replay](docs/evidence/phase9a_development.json) measures list size.
It provides no independent vessel labels.

The [Phase 9B test](docs/PHASE9B_RESULTS.md) processed all 24
[frozen visits](docs/PHASE9B_FREEZE.md) over 471.025 km² of mapped water.
Phase 7.5 listed 541 water candidates and the strict rule retained eight.
All three groups met the [conditional candidate-density screen](docs/PHASE9B.md).
The coastal upper limit was close to the 0.1 target at 0.0976 per km².
The study leaves true false-alarm density and vessel recall unmeasured.
Phase 7.5 remains the reference.

## Phase 8G closed without a regional result · December 2026

**Detection accuracy in Newfoundland and Labrador waters remains
unmeasured.** Phase 8G was [closed](docs/PHASE8G_CLOSURE.md) on 28 December
2026 after a feasibility check found that no remaining record could meet
the regional targets. No independent reading took place, no label was
admitted and both test sets stay sealed. The closure note lists what a new
study would need. The steps below are kept as a record.

### Can regional scoring be unblocked? · Phase 8G-J

**Not by further record searches.** The [feasibility check](docs/PHASE8G_J.md)
gave every outstanding source its best outcome. None met the regional
targets. Within the current pool, only independent readings of all 18
validation areas could supply enough separate blocks, and the vessel count
could still fall short.
Independent coverage remains **0 km²**.
Run `python -m agents.phase8gj --verify` to check the
[frozen evidence](docs/evidence/phase8gj_feasibility.json).

### Canadian registration check · Phase 8G-I

The [December registration lead](docs/PHASE8G_I.md) matched one register
row by number and name. No dated assignment or independent measurement
was verified. All six intervals remain excluded, independent coverage
remains **0 km²**.
Run `python -m agents.phase8gi --verify` to check the
[frozen evidence](docs/evidence/phase8gi_registration.json).

### Flight tracks and dated vessel evidence · Phase 8G-H

The [record search](docs/PHASE8G_H.md) found two motion-qualified
identifiers in ITU station amendments. Both remain unverified at the
observation times. Three October intervals were never checked
because the AIS files were unpublished. Independent coverage remains **0 km²**.
Run `python -m agents.phase8gh --verify` to check the
[public evidence](docs/evidence/phase8gh_records.json).

### Canadian survey records and vessel histories · Phase 8G-G

Two of 78 public RADARSAT records covered the right Labrador windows.
The closest missed the observation time by about ten minutes. The
[search](docs/PHASE8G_G.md) found no verified flight coverage or vessel
lengths at acquisition time. Three October AIS intervals remain untested.
Independent coverage remains **0 km²**.
Run `python -m agents.phase8gg --verify` to check the
[public evidence](docs/evidence/phase8gg_collection.json).

### Independent survey and hull evidence · Phase 8G-F

The [collection screen](docs/PHASE8G_F.md) found no sea-ice swath at the
four Labrador radar times and no verified vessel length for the tracked
observations. Independent coverage remains **0 km²**. An offline
intake can check future survey and hull records.
Run `python -m agents.phase8gf --verify` to check the
[public evidence](docs/evidence/phase8gf_collection.json).

### Regional review protocol · Phase 8G-E

The [border protocol](docs/PHASE8G_E.md) defines 72 area checks across
the eight original windows. The search of optical catalogues, Ice Patrol
sightings and AIS archives found no independent area reference or verified
vessel length at radar line time. The reader packet
was never sent. Run `python -m agents.phase8ge --verify` to check the
[public evidence](docs/evidence/phase8ge_references.json) offline.

### Regional radar coverage · Phase 8G-D

Adding 30 pixels of radar context on each side brought processing support
from **77.02% to 100%** of the same 157.6466 km² of mapped water across
eight HH/HV windows. All eight centres matched byte for byte. Four separate
Labrador winter passes covered 105.5070 km² and remain development-only.
**Independently measured water remains 0 km².**
See the [coverage report](docs/PHASE8G_D.md) and
[aggregate evidence](docs/evidence/phase8gd_coverage.json). Run
`python -m agents.phase8gd --verify` to check the public records offline.

### Regional validation preparation · Phase 8G-C

**No independent reading took place.** The [preparation report](docs/PHASE8G_C.md)
documents the isolated review package and the planned radar reads for eight
existing windows and four new Labrador passes. The larger reads fit the
native grids. Phase 8G-C stopped before pixel acquisition and left labels,
splits and thresholds unchanged. Run `python -m agents.phase8gc --verify` to check the public
portion of the [preparation record](docs/evidence/phase8gc_preparation.json).

### Regional collection screen · Phase 8G-B

The [28 December screen](docs/PHASE8G_B.md) found two geographically
separate HH/HV development groups. Their original central processing region covered
an estimated **77.0% of mapped water**, below the 90% research target.
An anonymous eight-window packet was prepared but never sent.
The screen selected four February Labrador passes near mapped sea ice.
No vessel lead cleared the timing and prior-use checks.
Regional scoring, test access and threshold selection did not go ahead.
Run `python -m agents.phase8gb --verify` to check the public portion of
the [evidence](docs/evidence/phase8gb_screen.json) offline.

### Regional validation readiness · Phase 8G-A

The [28 December audit](docs/PHASE8G_A.md) found that the ten NL benchmark
validation areas form three groups when shared acquisitions and locations
are counted together. None has independent, complete-area labels. Eight
existing HH/HV validation windows cover two more locations, including
winter Labrador. [Aggregate evidence and input hashes](docs/evidence/phase8ga_readiness.json)
can be checked offline with `python -m agents.phase8ga --verify` for the
public section. The [local check](docs/PHASE8G_A.md#reproduction) also needs
six private metadata files.

## Phase 8F known-ship study and Phase 8E closure · December 2026

**Phase 7.5 remains the reference ranking.** The [Phase 8F known-ship
study](docs/PHASE8F_RESULTS.md) tested the frozen HH/HV detector and Phase 7.5
ranking once on 29 unseen Arctic Sentinel-1 passes across five research ships
and 13 voyages, under a [preregistered protocol](docs/PHASE8F.md) frozen before
any imagery was opened ([seal](docs/evidence/phase8f_preregistration.json),
[public summary](docs/evidence/phase8f_summary.json)). Phase 7.5 listed
**29 of 29 (100.0%)** known ship positions within 100 m (one-sided 95% exact
binomial lower bound **90.18%** against the 75% bar; exact Poisson-binomial
chance test **p = 3.19 × 10⁻⁵¹** against 1.63 expected; 100% leave-one-ship-out
across all five ships; 0 technical failures; 0 ships dropped by ranking).
Surrounding unverified candidates (> 500 m from the ship, 569.7 km²) fell from
959.1 to 204.7 per 100 km² (78.7% reduction); those candidates are unverified,
not confirmed false alarms. This applies to large research ships in Arctic
waters only—it does not establish small-boat detection, precision/false-alarm
rates, dark-vessel identity, or Newfoundland and Labrador accuracy, and promotes
no model.

Earlier, the [Phase 8D Arctic pilot](docs/PHASE8D_RESULTS.md) found no reviewed
vessel where Phase 8C changed the match, and the [Phase 8E
protocol](docs/PHASE8E.md) was [closed](docs/PHASE8E_CLOSURE.md) without a real
comparison after [public searches](docs/evidence/phase8e_discovery.json) found
no qualifying real windows. On [72 synthetic
windows](docs/evidence/phase8e_synthetic.json), both rankings matched 94 of 108
injected targets and found both vessels in 34 of 48 pairs because Phase 8C
changed no candidate in any window; that tie does not show equivalence or
accuracy at sea. With zero ranking drops across Phase 8F, V7 and V8, ranking
changes remain paused.

## Collection update · 13 December 2026

The [Phase 1 implementation guide](docs/PHASE1.md) covers archive checks,
recovery, private mission outputs and replay. The [open data guide](docs/OPEN_DATA.md)
lists self-service alternatives to access requests. The three
[October collection windows](docs/evidence/collection_receipt_20261211.json)
yielded 3, 74 and 0 reports in their chosen cells. None met the 1-knot
movement rule. The third datatake remains on hold. These are collection
diagnostics and provide no additional accuracy measurements.

[Phase 2](docs/PHASE2.md) adds public navigation collection and offline
replay. The [first screen](docs/evidence/public_navigation_20261211.json)
compared 14,078 navigation fixes from three voyages with 792 unique
Sentinel-1 slices. Nine distinct acquisitions cover estimated ship positions
in the study area. Only one uses the detector's VV/VH polarization.
Run `python -m agents.public_navigation` for a fresh checkout or follow
the Phase 2 guide to verify the saved inputs offline.

[Phase 3](docs/PHASE3.md) checks those nine acquisitions against one-second
navigation. A bounded [radar review](docs/evidence/navigation_review_20261212.json)
found one bright return in both VV and VH about 330 m from the estimated
position. The vessel identity remains unconfirmed. The eight HH/HV cases
remain separate. No training or evaluation labels were added.

[Motion compensation and open-data expansion](docs/NAVIGATION_MOTION.md)
reduced the separation in that one case from 330.4 m to 41.2 m. A second
algorithm could not confirm a compact return in both bands. Four more
voyages added six HH/HV acquisition groups with one-second navigation
support. The combined inventory covers 15 groups across seven voyages
on two ships. Only the original VV/VH window from this set has been inspected.

[HH/HV detection and VV/VH discovery](docs/POLARIZATION.md) adds an offline
research detector for the separate 16-window development collection.
All 32 calibrated bands matched the reference rasters. The detector found
2,711 coastal and 134 offshore radar candidates. Vessel accuracy remains
unmeasured. The catalogue search found 48 additional VV/VH acquisitions
across three survey sites, with no new verified vessel matches.

[New imagery and independent checks](docs/M184_VALIDATION.md) cover two
calibrated Sentinel-1 windows. One of eight HH/HV peaks was 52.6 m from
the predicted position of RV METEOR during cruise M184. On the separate
16-window development collection, [shoreline filtering](docs/HH_HV_SHORELINE.md)
retained 142 of 2,845 peaks for review. [Precision and recall](docs/HH_HV_METRICS.md)
remain unmeasured pending complete independent vessel labels.

The [HH/HV harbour and offshore trial](docs/HH_HV_TRIAL.md) keeps a separate
waterfront queue, tests seasonal change and adaptive background estimates,
and flags sea clutter and charted aids. The [second blind AI review](docs/HH_HV_TRIAL.md#second-blind-review)
located two vessel-like returns within three pixels of peaks in both the
earlier and updated queues. A [multi-temporal harbour filter](docs/HH_HV_TRIAL.md#multi-temporal-harbour-suppression)
set aside 3 of 71 harbour peaks with earlier coverage for separate review.
These research outputs do not trigger alerts.

[Phase 4](docs/PHASE4.md) compared 11 coastal windows at five sites.
The possible vessel at Argentia had a nearby radar peak on two later dates.
All three were 31–41 m from the charted position of buoy A10. The wider
aid check flagged them for review without assigning an identity. The
seasonal filter set aside three harbour peaks at Port aux Basques and
three in the separate Burin training control.

[Phase 5](docs/PHASE5.md) completed the 47-window VV/VH survey and added
20 HH/HV windows from four earlier acquisitions. Five VV/VH acquisitions
had whole-object checks. The other 42 used verified TIFF ranges. The
[final collection receipt](docs/evidence/phase5_complete.json) records
nine training, three validation and three test reservations. The other
32 VV/VH windows and all 20 HH/HV contexts remain outside the splits.
Two voyages supplied 542 positions. Their only radar overlap failed the
geographic separation check. Five Amundsen intervals added 1,517 fixes
without a radar match. A sixth interval had no navigation records.
No vessel labels were added.

## Historical baseline - 15 October 2026

Engineering baseline: `259d592` ([PR #44](https://github.com/haseebkn/TritonEye/pull/44)).
[Main CI passed](https://github.com/haseebkn/TritonEye/actions/runs/38810857035):
unit tests, lint/types and Docker. Local validation passed 1,113 tests with two
slow tests excluded; a subsequent focused regression/guard run passed 260.
These are software checks, not independent scientific validation. Historical
experiments retain their original dates, code versions and hashes.

| Built and exercised | Measured evidence | Not established |
| --- | --- | --- |
| Exact-product ingestion, calibrated VV/VH inference, georeferencing, NL filtering, SAR–AIS association and coastal exclusions | [3/3 AIS-supported vessel-scene proximity observations across two scenes](docs/AIS_SUBSET_RESULT.md), at 500 m; conditional exact 95% interval **29.2%–100%** | Overall detection accuracy, correct identities, low false alarms or province-wide performance. The interval assumes independent trials and does not correct scene clustering or selection bias. |
| Versioned 21-area provisional benchmark and six exploratory fits: three limited xView3 bias fits and three frozen-CROMA token-head fits | [Development runs](docs/DEVELOPMENT_EXPERIMENTS.md) used one provisional VV/VH training vessel; the [baseline](docs/NL_BASELINE_V020.md) records processing and resources | Useful native-NL detector improvement or an approved operating threshold |
| Separate ship-versus-iceberg classifier, experimental HH/HV contrast candidate generator and native preprocessing checks | [Kaggle/Statoil chip holdout](docs/STATOIL_BASELINE.md): 87.97% CNN accuracy versus 58.92% logistic regression on 241 chips | Transfer to real NL SAR, fewer vessel-detection false positives, or safe iceberg filtering without vessel losses |
| Local model registration, paired shadow evaluation, guarded promotion and transactional rollback | [Lifecycle rehearsals and failure tests](docs/MODEL_LIFECYCLE.md); real promotion correctly blocked | Approved model deployment, automated retraining or an operational MLOps service |

The calibration lookup now rejects a wrong measurement/polarization rather than
substituting another LUT. The overlap audit rejects heartbeat spans interrupted
by disconnect, reconnect or session-stop events.
[Fixes and historical replay limits](docs/ACQUISITION_RELIABILITY.md):
two historical reservation releases retain old source hashes and deliberately
refuse verification with changed code; exact replay requires the documented
original commit. Their frozen evidence was not rewritten.

## What data access does — and does not — prevent

Public SAR imagery and several reference datasets have already been obtained.
**The blocker is not that no public NL data exists.** The project has not secured
sufficient eligible, co-temporal AIS and trustworthy object labels for its chosen
training regions and acquisitions. The following are different problems:

| Constraint | Consequence today | What would help |
| --- | --- | --- |
| Sparse received AIS, historical gaps and no live-feed backfill | Cannot build enough split-safe SAR–AIS training pairs or establish competing vessel identities from the archive | Authorized historical tracks or denser prospective reception at exact SAR passes; receiving a feed is not proof of area-wide coverage |
| AllenAI NL annotation permission and completeness unresolved | Audited labels remain quarantined, not usable training truth | Dataset-specific clarification, alignment/class decisions, completeness policy and compatible native contexts; permission alone is insufficient |
| IIP sightings and optical leads lack adequate same-object corroboration | Plausible iceberg interpretations remain provisional, not confirmed iceberg labels | Better time/position evidence and corroboration accounting for drift, source uncertainty and cloud/coverage limits |
| No independent reviewer; incomplete/uncertain labels | Cannot claim accepted native precision/recall, false-alarm rates, selected thresholds or promotion | Complete-area labels, independent review and held-out evaluation; another AI or self-review does not satisfy the guard |
| Polarization/domain shift and limited training supervision | HH/HV experiments cannot be advertised as validated xView3 or Kaggle transfer | Native input qualification and controlled learning/filter comparisons on suitable labels; matching 75×75 dimensions alone is insufficient |

These are recorded project findings, **not proof that suitable public data is
unavailable everywhere**, nor that buying data alone would finish validation.
The [reviewer guide](docs/REVIEWER_GUIDE.md#3-blocked-or-not-implemented--why-and-what-would-resolve-it)
separates access, review, compatibility and unimplemented engineering in detail.

The [deployed recorder and frozen collection plan](docs/TARGETED_AIS_COLLECTION.md)
reserve October 17, 18 and 20 HH/HV opportunities, after the October 16 application
deadline. These are future collection windows, not delivered imagery or labels.
No real labels have been admitted by the new native HH/HV admission/export workflow;
this is distinct from the earlier one-positive VV/VH exploratory fits.
Review guards, AllenAI quarantine and the locked test set remain in force.

## What the project demonstrates

- Calibrated Sentinel-1 VV/VH processing, fixed-size model tiling, GCP/affine
  georeferencing, and GeoJSON outputs restricted to an explicit NL study polygon.
- A pinned xView3 SAR ensemble; experimental SAR-only YOLO is optional.
  No generic detector fallback and no invented vessel-type labels.
- UTC AIS validation, bounded motion alignment and geodesic one-to-one target
  assignment, retaining ambiguous matches and missing-coverage states.
- Separate physical land/water classification and coastal eligibility policy,
  preserving coastal research returns independently of open-water candidates.
- Auditable policy exclusions and provisional fixed-infrastructure
  proximity flags. Nominal mobile FPSO positions are not permanent masks.
- Per-mission input/model hashes, processing parameters, stage logs, MLflow
  experiment/model provenance, unit tests, and Docker/CI configuration.
- An analyst report with offline-readable evidence tables and an optional map.

The pipeline is **ingest → inference → correlate → evaluate → report**. A failed
stage stops the mission; failed model tiles never silently become a complete scan.
A target without an AIS match is **not proof of a dark vessel or intent**.
Automatic operational alerts are disabled pending regional validation.

Saved real-scene AIS comparisons provide supporting proximity evidence;
see [the observed result, interval, hashed evidence and limitations](docs/AIS_SUBSET_RESULT.md).

Regional shoreline controls, coastal/open-water replay counts and remaining
label/coverage gaps: [COASTAL_POLICY.md](docs/COASTAL_POLICY.md).

SAR annotation now has a [versioned NL benchmark draft](datasets/nl_benchmark/v0.2.0/DATASET_CARD.md),
with 21 complete selected areas, acquisition/geographic split locks and hashed
provenance. The [Step 3 expansion report](docs/NL_BENCHMARK_V020.md) documents nine
new image-first passes and five provisional vessel interpretations with AIS
support. Independent review is unavailable; accuracy remains unmeasured.

The [NL baseline and operating-point protocol](docs/NL_BASELINE.md) separates
processing coverage, resource use and descriptive returns from unavailable
accuracy. Validation-only threshold selection requires useful recall and coverage
as well as a low false-alarm bound; it cannot succeed by withholding everything.
The [v0.2.0 replay](docs/NL_BASELINE_V020.md) extends this accounting to the
expanded development set; independent accuracy remains unavailable.

The [model development status](docs/MODEL_DEVELOPMENT.md) includes frozen CROMA
radar features and an [exploratory positive-only training protocol](docs/DEVELOPMENT_EXPERIMENTS.md)
for a limited xView3 head fine-tune and a CROMA token head. Reviewed accuracy and
controlled improvement remain blocked by label and coverage gaps. HH/HV remains
unsupported by this VV/VH detector/feature study; the separate experimental
[HH/HV contrast candidate generator](docs/HH_HV_CANDIDATES.md) does not establish
validated vessel detection. Locked test imagery is excluded from development.

The [target correlation study](docs/TARGET_CORRELATION.md) adds detector-blind
identity review bundles and an experimental uncertainty-aware comparison. No
independently reviewed SAR–AIS identities or measured improvement are available;
the production geometric method is unchanged and no learned ranker is trained.

## Offline synthetic demonstration

For a no-install preview, download and open
[the synthetic example report](examples/nl-synthetic-report.html).
It contains simulated targets and must not be used as real surveillance evidence.

Use Python 3.12 or 3.13 in a virtual environment, from this repository root:

```sh
python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m agents.pipeline --mock
```

Open the `report_html` path printed in the final JSON. No credentials, network
data downloads or trained model are required for this **synthetic** demonstration.
It proves workflow behavior, not vessel detection accuracy. The demo uses
deterministic NL imagery/AIS; missing coastline data stays explicitly unverified.
The default run shows **40 of 50 simulated targets** matched to simulated AIS
tracks and 10 unmatched. The report displays this geometry exercise separately.
Real AIS associations stay empty and accuracy remains unscored.

Paths to each stage's JSON and log are under `missions/execution_*/`.

## Finding acquisitions eligible for evaluation

```bash
python -m agents.scene_watch --days 12 --aoi eastern_newfoundland
```

Discovery checks metadata and recorded observations before downloading a product
(often about 1.7 GB). Eligibility requires:

1. **VV/VH** — the detector cannot use HH/HV, and over parts of this region
   HH/HV is all that is acquired ([DATA_SOURCES.md](docs/DATA_SOURCES.md))
2. **Recorded AIS in the ±5 min window and actual product footprint**, inside
   the NL study region. The integrated live feed cannot backfill gaps.
3. **Open-water reference observations** under the current coastal policy.
   Harbour AIS can support a separate coastal/raw-detection experiment.

This is a preliminary selection check. Measurement still requires aligned AIS
on valid SAR pixels. The legacy JSON field `scorable` is an eligibility alias;
it does not mean an evaluation has been produced.

Harbour observations require particular care: physical water inside the 300 m
coastal band is not eligible under the current policy. The earlier claim that
the OSM polygon closed St. John's harbour was incorrect. A 2026-10-05 comparison
with municipal aerial imagery confirms an open basin and entrance. Eight
imagery controls now guard against harbour closure and obvious land leakage;
CanVec was evaluated but not adopted because it misses a quay control.
See [shoreline evidence and reproduction](docs/ST_JOHNS_SHORELINE.md).

Exit status is 0 when something is scorable and 3 when nothing is, so a
scheduled job can branch on it without parsing text.

### Catching one unattended

`scripts/watch_and_score.sh` supervises the recorder and runs the Python watcher.
It checks heartbeat and observation freshness, discovers eligible products and
processes at most one pending product per invocation. Both default to the whole
`newfoundland_labrador` study polygon. Override the Python watcher's area with
`--aoi`, or the launcher's default with `TRITONEYE_WATCH_AOI`:

```bash
scripts/watch_and_score.sh              # discover and process an eligible product
scripts/watch_and_score.sh --check-only # update discovery without processing
python -m agents.watch --check-only     # discovery without Docker supervision
```

Product UUIDs select downloads and survive every pipeline stage. JSON records
under `data/watch/records/<aoi>/<product-id>.json` distinguish discovered,
eligible, processed, measured and failed outcomes. Content hashes cover code,
model, configuration, shoreline and the acquisition's AIS window. Identical
completed versions are skipped; changed versions can be evaluated again.
Legacy date stamps remain on disk but no longer control scheduling. Attempts
use frozen AIS snapshots and separate execution artifacts. OS locks prevent
overlapping watchers. See the [per-version retry policy](docs/ACQUISITION_RELIABILITY.md#product-records)
for retry delays, exhaustion and retained attempt history.

The recorder publishes a heartbeat every 60 seconds. A heartbeat older than
180 seconds, observations/receipts older than 600 seconds, and recorded gaps are
reported independently of Docker running state. Freshness does not establish
complete AIS coverage. An old recorder image must be rebuilt and restarted to
publish this evidence. See [reliability and replay](docs/ACQUISITION_RELIABILITY.md).

Register it on Windows so it runs without supervision:

```bash
schtasks /create /tn TritonEyeSceneWatch /sc hourly /f /tr "\"C:\Program Files\Git\bin\bash.exe\" E:\TritonEye\scripts\watch_and_score.sh"
```

## Real Newfoundland/Labrador data

1. Copy `.env.example` to `.env`. Supply a free Copernicus Data Space account
   for scene downloads; never commit credentials.
2. Install a matching CUDA-enabled PyTorch build if using an NVIDIA GPU.
   The Docker image is deliberately CPU-only. The ensemble is computationally
   expensive; see [evaluation and limitations](EVALUATION.md).
3. Download/verify the pinned public model and the optional public coastline:

```sh
python -m agents.assets
python -m agents.landmask --fetch --source osm
python -m agents.pipeline --date 2026-08-17 --aoi eastern_newfoundland
```

Imaging AOIs: `grand_banks` (pipeline default), `eastern_newfoundland`,
`st_johns_offshore`, `labrador_shelf`, `newfoundland_labrador`. Dates are UTC;
if no compatible VV/VH scene is found for the requested date, ingestion fails
rather than changing it.

The `newfoundland_labrador.geojson` polygon is a hand-defined **study area**,
not an EEZ, provincial jurisdiction boundary, or navigation chart.
`nl_shelf` is the larger AIS subscription envelope, not an imaging request.
Out-of-region SAR returns are saved separately and excluded from results.

For future co-temporal AIS observations, put a free AISStream key in `.env`:

```sh
python -m agents.ais_recorder --duration 3600
```

The recorder cannot backfill historical acquisitions. Successful subscription or
one received message does not establish complete spatial/temporal coverage.
Provider timestamps are not independently verified onboard position-fix times.
See [data sources and access](docs/DATA_SOURCES.md).

Existing ingest JSON can be replayed with
`python -m agents.pipeline --input path/to/ingest.json`.
Do not compare changed thresholds/preprocessing as if they were the same experiment.

## Verification and container demo

```sh
python -m pytest tests/ -q -m "not slow"
python -m ruff check agents tests
python -m black --check agents tests
python -m mypy agents tests
docker compose config --quiet
docker compose run --rm pipeline python -m agents.pipeline --mock
```

Direct dependency versions are pinned in `requirements.txt` and
`pyproject.toml`; transitive dependencies and the base image are not fully locked.
Large SAR rasters, model weights, coastline databases, and credentials are excluded
from Git and the Docker build context. Persistent SQLite state uses a directory
mount, not a nonexistent database-file mount.

## Research scope and honest gaps

This project emphasizes ML and data fusion:
SAR preprocessing, target association, operationally meaningful uncertainty,
reproducible experiments and analyst handoff. The xView3 detector is a supervised
SAR model, **not a geospatial foundation model**. MLflow records provenance. A
separate local research lifecycle implements guarded manual promotion, paired
shadow evaluation and rollback; no real candidate is approved. Automatic
production promotion and monitored cloud deployment are not implemented.

Not implemented/validated: RF or optical fusion, regional iceberg/vessel
classification, learned target correlation, a geospatial foundation-model
benchmark, labelled NL precision/recall, automated retraining, cloud commissioning,
or an operational service-level agreement. These are concrete next experiments,
not features hidden behind an attractive dashboard.

Read [methods and public standards](docs/MDA_METHODS.md),
[evidence and validation plan](EVALUATION.md), and
[portfolio audit](docs/AUDIT.md) before presenting results.
Public references guide the design but do not confer operational compliance or
organizational endorsement.
