# Phase 8G-A · Newfoundland and Labrador validation readiness

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026 · [Audit receipt](evidence/phase8ga_readiness.json) ·
[Replay code](../agents/phase8ga.py) · [Regional backlog](IMPLEMENTATION_PLAN_land_mask_and_heads.md)

**Inventory complete. Regional accuracy measurement remains on hold.** No
audited collection supplies an independently adjudicated, complete area for
scoring. The current benchmark would still fall short of the study design
even if all ten validation areas were reviewed successfully.

The [Phase 8G-B follow-up](PHASE8G_B.md) checked the eight existing HH/HV
validation windows for independent review. They cover two additional locations,
including winter Labrador. A new study would need a consistent scoring protocol,
qualified reviewers and enough verified vessels. Keep the current benchmark,
admission decisions, test reservations and Phase 7.5 ranking unchanged.

## What limits the benchmark

The [v0.2.0 benchmark](NL_BENCHMARK_V020.md) contains 21 areas, including the
12 inherited from v0.1.0. It has 17 Newfoundland and four Labrador areas,
13 VV/VH and eight HH/HV. Its first pass recorded five provisional vessel
interpretations, 40 unresolved entries and seven clutter areas. No ice or
fixed structure has independent confirmation. All five vessel interpretations
have nearby AIS support, with no independently reviewed identity.

The ten validation areas cover four acquisitions. The existing
[grouping rule](../agents/baseline_statistics.py) keeps areas together when
they share a native acquisition or geographic group, including indirect links.

| Potential validation block | Areas | Why they stay together |
| --- | ---: | --- |
| Bonavista | 2 | One summer VV/VH acquisition |
| Makkovik | 2 | One summer HH/HV acquisition, the only Labrador validation group |
| Bay of Exploits and northern Newfoundland | 6 | Two VV/VH slices share a datatake. The northern site also links to an autumn HH/HV acquisition. |

These are **three potential blocks and zero measured blocks**. Using only
VV/VH leaves two. More crops from those passes or locations cannot close
the gap. The two winter Labrador benchmark areas at Hopedale remain locked
for final testing.

| [Provisional research objective](NL_BASELINE.md#provisional-operating-objective) | Evidence now | What would close the gap |
| --- | --- | --- |
| At least five connected blocks | Three possible in the benchmark | At least two additional disjoint blocks if all three qualify. Recheck new links after every proposed addition. |
| At least 30 independently labelled vessels | None admitted for regional accuracy | Complete-area review including detector misses, coastal vessels and competing returns. A known-ship pass alone cannot establish completeness. |
| At least 90% processed and independently measured water overall and in every required stratum | The [xView3 replay](NL_BASELINE_V020.md) processed 62.23% of 178.82 km² of validation water. Independent measurement covered 0%. | Address the four unsupported HH/HV areas, including both Labrador areas. Evaluate each polarization under a frozen input and coverage policy. |
| Recall lower bound ≥70% and false-alarm upper bound ≤0.1 per valid-water km² | Both unmeasured. All nine threshold trials blocked. | Measure reviewed valid water, count missed vessels and adjudicate extra candidates. Select on validation only. |

These targets belong to the existing regional baseline. The 75% known-ship
criterion in [8F](PHASE8F_RESULTS.md) answers a different question.

## What can be counted once

### Five collections with area assignments

| Collection | Train | Validation | Locked test | Acquisitions | Current evidence |
| --- | ---: | ---: | ---: | ---: | --- |
| [NL benchmark v0.2.0](../datasets/nl_benchmark/v0.2.0/DATASET_CARD.md) | 9 | 10 | 2 | 10 | Provisional first pass across 11 products |
| [Reserved HH/HV transfer](RESERVED_HH_HV_TRANSFER.md) | 8 | 8 | 0 | 8 | 25 unresolved returns and 16 structure or clutter contexts |
| [Source-supported v0.1.0](NATIVE_SOURCE_ANNOTATION.md) | 6 | 3 | 0 | 5 | Two provisional vessels, both in validation, seven unresolved returns and two clutter contexts |
| [Source-supported v0.2.0](FOLLOWUP_SOURCE_ANNOTATION.md) | 1 | 5 | 0 | 5 | Four plausible icebergs and two unresolved returns |
| [Later native training batch](TRAINING_NATIVE_ANNOTATION.md) | 2 | 0 | 0 | 2 | One plausible iceberg and one area with insufficient source coverage |
| **Area records and distinct acquisitions** | **26** | **26** | **2** | **29** | **54 records, 30 product IDs** |

The [31-area admission register](LABEL_ADMISSION.md) covers only the middle
three rows. All 58 entries remain on hold. No training labels, accuracy
objects or verified negatives were admitted by that register. An earlier
[exploratory fit](DEVELOPMENT_EXPERIMENTS.md) used a provisional VV/VH
training example outside it. A split assignment alone grants no approval.

**Shared evidence.** One validation product appears in the benchmark and
the first source-supported batch. The local metadata check places the
384 × 384 source crop entirely inside a 512 × 512 benchmark crop. Its
provisional vessel box also falls inside the benchmark vessel box on the
same native grid. Treat these as one review opportunity until adjudicated.
The geometry alone cannot establish identity. Separately, one of the two
[historical AIS proximity scenes](AIS_SUBSET_RESULT.md) shares a physical
slice with two benchmark areas. Do not add those observations to the
historical denominator.

**Spatial checks.** Across the 54 area records, 17 pairs had positive
footprint overlap. One shared an acquisition and 16 revisited locations
on different acquisitions. Three of the 17 pairs crossed collection
boundaries. All were within a single split. The 780 cross-split pairs were
at least 26.9 km apart in the benchmark projection, above its 1 km rule.
No native acquisition or declared geographic group crossed splits. This
check covers the five rows above. Repeated vessels, upstream model
pretraining and prior analyst exposure still require separate checks.

### Survey, development and comparison windows

| Evidence | Scope and reuse | Remaining gap |
| --- | --- | --- |
| [Phase 5 VV/VH](PHASE5.md) and [Phase 6](PHASE6.md) | 47 scheduled windows. Central has nine training reservations, west three validation, east three locked test. The other 32 stay excluded. Five used whole-object verification and 42 conditional ranges. | Site and year are confounded. Phase 6 reused the three west windows. All three have unknown empty-water status. The 48 observation checks include an earlier central crop outside the 47. |
| [Phase 7 HH/HV](PHASE7.md) | 120 development windows from four passes include the original 20 [Phase 5 contexts](PHASE5_HH.md) and 100 adjacent crops. V4 reviewed a subset of 17. | The 33 Labrador Sea windows share one summer pass. Avalon has 58 summer and 29 winter windows. All winter examples share one pass. Only three windows mix shoreline and water. |
| [Phase 8A](PHASE8A.md) and [8B](PHASE8B_RESULTS.md) | V7 is one collection of 160 HH/HV windows from 20 passes. It has 20 track windows, 80 unverified backgrounds and 60 challenges. Two ships account for 14 passes. | The later AI review was provisional, with a documented isolation exception. Only two challenges sampled coast and no window had mapped ice. No verified empty support. |
| [Arctic pilot](PHASE8D_RESULTS.md), [8E](PHASE8E_CLOSURE.md) and [8F](PHASE8F_RESULTS.md) | The Arctic pilot and 29 known-ship passes stay outside the regional comparison. Phase 8E admitted no real windows. | The nine ice-nearby 8F passes cannot establish Labrador performance, small-vessel recall or iceberg labels. |

The local acquisition check found no common native group **between** the
five-collection pool, Phase 5 VV/VH, Phase 7 including Phase 5 HH/HV, V7,
and the three prepared AllenAI products. This is a pass-level check only.
The 54-area footprint result does not extend to these other pools. Keep
earlier development work and repeated reviews attached to their parents.

## Source access and missing evidence

This is an audit of recorded provenance and terms at the dates of the
linked studies. It makes no new determination of rights or current service
availability.

| Source | What the project can use or check itself | What still needs evidence or permission |
| --- | --- | --- |
| [Sentinel-1 and public navigation](OPEN_DATA.md) | Screen catalogue metadata before pixels. Retain Copernicus attribution, exact product, acquisition group, source hash and verified byte coverage. V7 records nine R2R/NCEI passes under CC0 and eleven Amundsen or PANGAEA passes under CC BY 4.0. Preserve author and dataset citations. | Check each track at radar row time, including sensor quality, gaps and motion. A single ship's track cannot identify every other return. |
| [AIS reception](NL_RECEPTION_AND_ICEBERG_SEARCH.md) and [collection replay](PHASE1.md) | The targeted cells yielded 3, 74 and 0 reports, none meeting the 1-knot rule. The final planned group differed from the cached candidate. No [audited training region](TRAINING_AIS_AND_CD_EXPORT.md) had a new eligible C/D slice with tight support. | Seek authorized time-matched history or prospective reception with competing tracks and coverage logs. Preserve provider terms and keep identities private. The live feed cannot backfill archive gaps. |
| [Ice and optical evidence](DATA_SOURCES.md#public-ice-information) | The retained IIP archive ends in 2021. Cite G00807 v1, DOI 10.7265/N56Q1V5R, subset and access date. ECCC's archived chart catalogue records the Open Government Licence – Canada. Use date-matched ice layers for sampling. | Winter is a seasonal proxy. Verify individual reflectors against independent time, position, drift and competing ship evidence. [Four source leads](SNAP_CORROBORATION.md) had no independent confirmation. |
| [Coast and fixed infrastructure](COASTAL_POLICY.md) | Of 33 registered controls, 32 fall inside six selected coastal areas. Preserve OpenStreetMap attribution and ODbL terms. CanVec is comparison-only under the Open Government Licence – Canada. | Extend coverage to new locations and check structures against dated references. Municipal and basemap image redistribution is unestablished. Shoreline checks cannot label a berth return. |
| [AllenAI](ALLENAI_NL_AUDIT.md) | Keep 31 prepared windows and 23 publisher points in quarantine. Twelve unmarked windows give no verified negatives. The separately licensed CC BY archive had no NL overlap. | The [unsent clarification request](ALLENAI_CLARIFICATION_REQUEST.md) concerns the older annotations. Permission, alignment, completeness, native contexts and split leakage remain unresolved. |

## Proposed handoff to Phase 8G-B

1. **Check two existing candidate blocks first.** The [eight-window review
   pack](HH_HV_METRICS.md#prediction-blind-review-pack) covers southwest
   Newfoundland and St Lewis shelf, four windows each across winter and
   summer. The recorded groups would bring the design to five blocks if
   compatible. The [acquisitions](HH_HV_DEVELOPMENT.md) are all descending,
   and season varies with platform and year. Estimate coverage before any
   admission. No release has been combined, and the VV/VH model cannot
   process HH/HV by relabelling bands.
2. **Screen new acquisitions against the remaining gaps.** Prioritize
   Labrador with independently documented ice, small vessels, harbour and
   offshore traffic, and additional disjoint sites. Record rejections,
   area-wide reference coverage, valid-water support, source permissions,
   repeated hulls, acquisition groups and pretraining exposure. Freeze
   selection before consulting predictions. Keep every existing holdout
   closed and exclude prior development material from a fresh final test.
3. **Arrange independent review.** A qualified annotator and a distinct
   reviewer need a clean, prediction-blind package, separate from this report,
   prior decisions and AIS overlays. Cover both bands and every supported
   area, including detector misses. Record vessel, ice, structure, clutter
   and unresolved cases. Require affirmative evidence for empty water.
   Preserve uncertainty and withhold incomplete areas. A new versioned
   release must document adjudication before regional scoring.

## Reproduction

Run from the repository root with the project dependencies.

```sh
python -m agents.phase8ga --verify
python -m agents.phase8ga --local --verify
python -m pytest -q tests/unit/test_phase8ga.py
```

The first command compares the public inventory and canonical JSON digests
of 34 tracked inputs. The second also checks six hash-bound private JSON
indexes for the three source preparations and the Phase 5 and 7 windows.
It compares polygons in EPSG:3347 and boxes only within an identical
product. A checkout without those indexes can verify only the public section.
The tests pin the local aggregate and exercise the geometry on synthetic data.
Omitting `--verify` prints the selected inventory without writing files.

Neither mode opens imagery, raw tracks or predictions, changes a split,
exports labels, trains a model or scores a holdout. No private coordinates,
product names or identities are included in the aggregate.
