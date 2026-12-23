# Phase 8B preregistration for V7

Frozen before review on 14 December 2026 against local Phase 8A commit `1cf7566`. The question is whether the frozen Phase 7.6 ranking retains more provisional vessel observations than Phase 7.5 at equal review workload. Phase 7.5 remains the reference. There is no training, tuning, operational promotion or truth admission here.

## Cohort and handoff

Use exactly the [Phase 8A collection](evidence/phase8a_collection.json) and [pack audit](evidence/phase8a_pack_verification.json). They bind 20 acquisitions, 7 vessels, 13 voyage groups and 160 windows. Use all 20 track, 80 background and 60 challenge windows. V4 through V6 are development material and excluded. Do not resample, replace a pass, reveal interim results, or choose a different gate after review.

Amundsen and Neil Armstrong contribute 8 and 6 passes. Repeated voyages and weather can correlate observations. Some voyage groups use year as a proxy. The 54 incidence, 4 rough-water and 2 coastal challenges offer no ice evidence. Eight windows lack wave context. A background is never presumed empty. Conclusions apply only to these selected Newfoundland and Labrador HH/HV acquisitions.

1. Before handing off anything, run `python -B -m agents.phase8b verify` and preserve the printed SHA-256 separately. Compare it with the original freeze digest. The [lock](evidence/phase8b_preregistration.json) binds the protocol, scoring dependencies, public receipts, roster, private index, ranking and four manifests. Text hashes normalize CRLF to LF. The create-only `freeze` command must never be rerun to accept drift.
2. Use one fresh, isolated Claude session per pack with only a direct, verified copy of that pack on G. Keep the original packs immutable. Give the reviewer only its manifest digest, instructions and anonymous inputs. No project context, memory, other packs, network, predictions, navigation, dataset counts or evaluation rules. Do not send this document or the lock to a reviewer. Record isolation settings, transcripts and any exceptions privately. A reviewer is blind to predictions but remains a provisional model reviewer.
3. The neutral instruction is “Verify this pack against the supplied manifest digest. Follow REVIEW.md for every image. Work only inside this folder, offline, and create review.json once. Disclose any unexpected context or access in your method.” Preserve the first return and hash it externally. Stop on contamination, incomplete coverage, changed inputs or invalid returns. Record the incident before any separately documented recovery. No selective relabeling or best-of retries.
4. The operator audits isolation before scoring. Hash checks cannot prove isolation. Place only the four approved return copies at `G:\My Drive\TritonEye Dataset\phase8b\returns\V7-01\review.json` through `V7-04\review.json`. All four hashes must come from the handoffs, in pack order. Keep raw returns and crosswalks outside Git. The original Phase 8A packs must still contain only their initial 82 files each.
5. Only after all four handoffs, run the [offline scorer](../agents/phase8b.py) with the separately recorded hashes. Use the Phase 8A Python environment for scoring with NumPy 2.5.4 and SciPy 1.18.1. Protocol verification itself does not require the data mount.

```powershell
$env:PYTHONPATH = 'D:\workspace\triton-phase1-deps\common;D:\workspace\triton-phase1-deps\cp314'
python -B -m agents.phase8b verify --seal $seal
python -B -m agents.phase8b score --seal $seal --reviews $r1 $r2 $r3 $r4
```

The seal and four review hashes are lowercase SHA-256 strings. Scoring requires the original G mount. It validates all anonymous inputs, provisional flags, support, all 40 full windows per pack, and all 160 predicted peak lists against the sealed index. Failures stop publication. The private result is write-once at `G:\My Drive\TritonEye Dataset\phase8b\<seal>\agreement.json`. Only the result digest is printed. No new imagery is downloaded. No automatic review launch or Git operation occurs.

## Fixed comparisons

- **Queues.** Use the stored peaks without reranking. `baseline` is all generator peaks. `previous` is Phase 7.5 excluding defer. `priority` is frozen Phase 7.6. Both ranked queues must keep dual, HH-only and strong HV peaks and have identical size per window. Only supported HV and deferred candidates can exchange places. Report workload, deferred counts and reductions against baseline, with null reduction for zero baseline.
- **Opportunity.** Count the entire exchange pool, then eligible candidates only in windows with both retained and deferred pool members. Report promotions, demotions and changed windows. Count distinct supported observations within 10 pixels of any pool, eligible or changed peak, and those actually assigned to a changed peak. Proximity alone never counts as a gain. Count assignment conflicts separately.
- **Matching.** Key windows by manifest digest and local ID, then objects by their window and object ID. Keep centers with both integer coordinates in 30–481 inclusive. Report outside-support counts separately. Within each window and queue, use the existing one-to-one Euclidean assignment for all seven provisional classes together. Maximize cardinality within 10 pixels inclusive, then minimize total distance. Preserve frozen candidate and reviewer object order for ties. No extent, confidence weighting or class-priority override. A different peak assigned to the same object still counts as retained.
- **Outcomes.** Report both, gain, loss and neither for each class for baseline to 7.5, baseline to 7.6 and 7.5 to 7.6. Gains are matches only in the second queue. Losses are matches only in the first. Absent count keys mean zero. Stratify by acquisition, vessel, vessel plus voyage, role and realized stratum. Uncertain and natural returns stay separate from probable and possible vessels. No precision, recall, false-positive rate or vessel identity claim.
- **Navigation safeguard.** In each track window use the sealed motion prediction, native coordinates, hash-checked HH annotation and existing shoreline and infrastructure exclusions. Use the V6 primary gate of 100 m inclusive at 10 m per pixel, before rounding. Report none, unique or ambiguous, nearest eligible distance and counts at 50, 100, 150 and 250 m. Sensitivity radii never decide the result. A different unique peak, ambiguity or no peak in 7.6 when baseline or 7.5 had a unique peak counts as one track loss for that pass. Proximity is contextual evidence only.

## Primary decision

The [paired analysis](../agents/phase8b_score.py) has one directional comparison. For each acquisition, sum gains minus losses of **Probable vessel** and **Possible vessel** observations from Phase 7.5 to 7.6 across all eight windows. Average those pass differences within each vessel, including zero passes. The primary effect is the equally weighted mean of the seven vessel means. Report raw gains and losses, number of informative acquisitions and voyage groups, all vessel means and each leave-one-vessel-out mean.

The thresholds below are prospective design choices. They are not a power calculation.

- Fewer than 10 discordant primary observations (gains plus losses), or fewer than five vessels with a nonzero pass-averaged difference, gives **inconclusive**. Show every safeguard failure even when inconclusive. Retain the reference and seek a new independent cohort.
- Enumerate all 128 sign assignments of the seven vessel means. The one-sided tail is the fraction with signed sum at least the observed sum, including ties. Use exact rational arithmetic. This sensitivity check assumes independent, sign-symmetric vessel differences under the null. Shared environmental conditions, selected passes and one model reviewer limit interpretation. No window-level independence or additional significance tests.
- With adequate evidence, require a tail at most 0.05, positive pooled net gains, positive mean after every vessel omission, zero probable-vessel losses relative to 7.5, zero track losses and no increase in total matched speckle or imaging artifacts relative to 7.5. Uncertain, coastal, fixed and natural classes remain descriptive.
- Passing every condition yields **eligible for independent replication** only. Otherwise **retain reference**. No V7 outcome automatically promotes Phase 7.6. Further changes require a new protocol and unseen cohort.

The [synthetic tests](../tests/unit/test_phase8b.py) exercise complete and invalid handoffs, thresholds, equal budgets, boundary matches, repeated IDs and track ambiguity without access to the V7 dataset.
