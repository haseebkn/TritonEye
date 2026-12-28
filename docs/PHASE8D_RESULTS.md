# Phase 8D results · V8-01 Arctic pilot · 16 December 2026

## 1. Executive summary

**Phase 7.5 remains the reference and Phase 8C remains experimental.** On two Arctic acquisitions, the original detector, Phase 7.5 and Phase 8C each matched all 17 in-support objects the blind reviewer reported. There were no gains, losses or changes of any class between queues.

This does not show that the queues are equivalent. Phase 8C swapped 98 peaks, but none of the swapped peaks lay within 10 pixels of a reviewed object. The cohort therefore never tested the swaps. Both rankings cut the queue from 4,046 to 1,726 candidates (57.3%).

One vessel on one voyage cannot support promotion, whatever the result. Reviewer classes are provisional and are not ground truth, so no precision, recall, F1, accuracy or false-positive rate is reported.

## 2. Dataset and acquisitions

The cohort has two Sentinel-1 IW GRDH HH/HV acquisitions from 2017, one vessel and one voyage. Each acquisition supplies one track window and 19 unverified controls. [Phase 8D](PHASE8D.md) describes selection, provenance and licences.

| Acquisition | Windows | Ice nearby | Shoreline bound under 4 km | Wave context |
|---|---:|---:|---:|---|
| S1A 017803 | 20 | 18 | 12 | Available, below 2.5 m |
| S1B 006702 | 20 | 0 | 1 | Missing |

Ice, shoreline and wave context are almost entirely confounded with acquisition. Differences between these strata cannot be attributed to any one condition.

## 3. Review methodology

One fresh Claude session reviewed all 40 anonymous windows. It opened each PNG once, then measured both bands of every array. It chose its own method: per-band statistics, a constant false alarm rate (CFAR) step, contrast screening, and profiles of retained candidates. It reported 21 objects, of which 17 lie in the scored support area and four lie near the window edges.

## 4. Isolation and acceptance

| Event | Evidence |
|---|---|
| Review | One session, exit code 0, review `ceb638cb…`, transcript `7ecb35d7…` |
| Acceptance recorded | 16 December 2026, 02:14:17 NST |
| Score written | 16 December 2026, 02:15:23 NST |

Full hashes are in the [sanitized evidence](evidence/phase8d_agreement.json). The acceptance record was checked against the review and transcript hashes before scoring. Times come from file modification times.

The project owner accepted the audit with these limitations:

1. The session context automatically included the account email and the anonymous directory path. The V7 reviewers disclosed the same email exposure.
2. The CFAR step ran only on A01–A20. The reviewer's method text does not say so.
3. The second inspection pass was numerical only. No PNG was reopened.
4. One Python command was denied by a permission rule. It was rewritten and disclosed.
5. The coordinator saw candidate coordinates in reviewer commands during the audit, before scoring. The scoring rules were already frozen.
6. The transcript does not record automatic session context, so its full contents could not be reconstructed.

The acceptance record opens by accepting “all five documented exceptions” but lists all six limitations above. The record is preserved as written.

No project name, phase, prediction, location or private metadata was found in the recorded transcript. Reviewer restrictions were Claude Code flags, permission rules and a later audit. They were not an operating-system sandbox.

A preflight check found that NumPy errors would have shown the reviewer a library path containing the project name. The launcher now uses a neutral library folder, and a regression test covers it. This was fixed before the review began. No frozen file changed.

## 5. Frozen protocol verification

The Phase 8D protocol, Phase 8C algorithm, Phase 8B protocol, roster and manifest hashes all matched before the review and after scoring. All 81 manifest entries verified in the original pack and in the reviewer copy. The original pack still holds 82 files and no review.

## 6. Comparative results

Preregistered comparison. Matching is one-to-one within 10 pixels across all classes.

| Measure | Detector | Phase 7.5 | Phase 8C |
|---|---:|---:|---:|
| Candidates in queue | 4,046 | 1,726 | 1,726 |
| Deferred | 0 | 2,320 | 2,320 |
| Probable vessel, of 4 | 4 | 4 | 4 |
| Possible vessel, of 3 | 3 | 3 | 3 |
| Uncertain, of 4 | 4 | 4 | 4 |
| Speckle or imaging artifact, of 2 | 2 | 2 | 2 |
| Ice or natural return, of 4 | 4 | 4 | 4 |
| Coastal clutter, of 0 | 0 | 0 | 0 |
| Fixed infrastructure, of 0 | 0 | 0 | 0 |
| Unique track peak, of 2 | 2 | 2 | 2 |
| Primary gains / losses against 7.5 | — | — | 0 / 0 |
| Additional artifacts against 7.5 | — | — | 0 |

By acquisition:

| Acquisition | Detector | Each ranking | Reduction | Objects matched by every queue |
|---|---:|---:|---:|---:|
| S1A 017803 | 3,760 | 1,572 | 58.2% | 11 of 11 |
| S1B 006702 | 286 | 154 | 46.2% | 6 of 6 |

**Exploratory check on chance matches.** In S1A the detector's 10-pixel gates cover on average 18.6% of the support area, against 9.1% for each ranking. In S1B the figures are 2.1% and 1.1%. If reviewed objects fell at random within their own windows, about 2.4 of the 17 detector matches and 1.2 of the 17 ranking matches would be expected by chance. Most matches are therefore unlikely to be coincidental, but individual matches in the dense S1A windows are weaker evidence.

## 7. Workload

Both rankings have the same budget in every window. Phase 8C swapped 98 peaks across 26 windows, 91 of them in S1A. The S1A acquisition holds 93% of all detector candidates, so the pooled 57.3% reduction mostly describes that one scene.

These strata overlap, and their breakdown is exploratory:

| Stratum | Windows | Detector | Each ranking | Reduction | Reviewed objects |
|---|---:|---:|---:|---:|---:|
| Track | 2 | 176 | 117 | 33.5% | 3 |
| Unverified control | 38 | 3,870 | 1,609 | 58.4% | 14 |
| Ice nearby | 18 | 3,352 | 1,510 | 55.0% | 11 |
| Shoreline bound under 4 km | 13 | 2,456 | 569 | 76.8% | 11 |
| Missing wave information | 20 | 286 | 154 | 46.2% | 6 |

Every queue matched every reviewed object in each stratum.

## 8. Close pairs and secondary returns

No two reviewed vessel returns were within 20 pixels of each other. The closest in-support objects of any class were 77 pixels apart. Close-pair retention and missed secondary vessels are therefore **untested on real imagery here**, not passed. No independently documented pair was available.

## 9. Ice and coastal interference

The 18 ice-context windows averaged 186 detector candidates. The 20 windows in the ice-free acquisition averaged 14. The rankings deferred more than half of the ice-context candidates and kept all four returns the reviewer called ice or natural.

Windows with limited shoreline clearance had the largest workload reduction, 76.8%. The reviewer reported no coastal clutter or fixed infrastructure inside the support area, so these results cannot show how either ranking handles those classes. Most land or ice peaks in the queues have no reviewer annotation and remain unlabelled. They are not confirmed false alarms.

## 10. Track association

Both track windows have exactly one peak within 100 m of the motion-compensated forecast, and it is the same peak in every queue. The distances are about 14 m (S1B) and 62 m (S1A). The reviewer independently marked a probable vessel near each of those peaks. There were no ambiguous, missing or lost associations.

Proximity is contextual evidence and does not confirm vessel identity. These counts use no shoreline mask and cannot be pooled with the V7 association results.

## 11. Synthetic and real-image findings

These are separate sources of evidence and are never pooled.

| Question | Synthetic checks | V8-01 imagery |
|---|---|---|
| Isolated weak target | 11 of 12 in every queue | No documented weak vessel |
| Elongated target | 12 of 12 in every queue | Not assessed |
| Both targets of a close pair (6–20 px) | 35 of 48 detector, 33 of 48 for each ranking | No pairs found |
| Phase 8C against 7.5 | No difference in these counts | No difference |

The synthetic pairs show that every queue can miss one member of a pair, and that ranking can lose slightly more. The real imagery neither supports nor contradicts this.

## Exploratory: A01–A20 against A21–A40

This analysis was requested after the review because the CFAR step covered only A01–A20. It is descriptive and does not change the primary comparison. The sealed order was a random shuffle, so the halves differ in composition only by chance, but with 20 windows each the imbalance is large.

| Measure | A01–A20 | A21–A40 |
|---|---:|---:|
| S1A / S1B windows | 8 / 12 | 12 / 8 |
| Ice nearby | 7 | 11 |
| Shoreline bound under 4 km | 7 | 6 |
| Median detector candidates per window | 19.5 | 142 |
| Detector / each ranking queue | 1,596 / 549 | 2,450 / 1,177 |
| Windows with any reported object | 5 | 7 |
| Reported objects, including outside support | 12 | 9 |
| Reported objects in support | 9 | 8 |
| Probable / possible vessel | 2 / 1 | 2 / 2 |
| Uncertain, in support / all | 1 / 3 | 3 / 4 |
| Artifact | 2 | 0 |
| Ice or natural, in support / all | 3 / 4 | 1 / 1 |
| Objects matched by every queue | 9 of 9 | 8 of 8 |
| Missed provisional vessel returns, any queue | 0 | 0 |

Comparing within an acquisition removes part of the imbalance:

| Reported objects per window (all objects) | A01–A20 | A21–A40 |
|---|---:|---:|
| S1A | 6 in 8 windows | 8 in 12 windows |
| S1B | 6 in 12 windows | 1 in 8 windows |

**No material difference was found in queue agreement, missed returns or vessel counts.** The S1A rates are similar (0.75 and 0.67 per window). The S1B difference comes from two windows in the first half that hold all six objects, one of which is the track window. Both artifact calls are also in those two windows. Counts this small cannot separate a CFAR effect from scene content.

The transcript offers a more direct check. Of the 12 first-half objects, four were listed by both the CFAR step and the later screening, seven only by the later screening, one by neither, and **none only by the CFAR step**. A listing counts when its printed peak is within 10 pixels of the object. The later screening covered all 40 windows. The extra step therefore did not uniquely produce any reported object. It could still have influenced the reviewer's judgment, and printed listings were capped per window.

## 12. Statistical limitations

- One vessel, one voyage and two acquisitions. Windows within an acquisition are not independent.
- Zero discordant outcomes and no reviewed object near a swapped peak. There is no directional evidence for or against Phase 8C.
- One model reviewer, with the exceptions in section 4. There was no second reader to expose its blind spots.
- Control windows are unverified. An empty report does not show that a window is vessel-free.
- Full agreement may partly reflect the detector and the reviewer both favouring bright, compact returns. Objects missed by both are invisible to this comparison.
- Ice, shoreline and missing wave context are confounded with acquisition.
- Exploratory analyses were chosen after the review. No significance tests were run, as the protocol specifies.

## 13. Reproduction

Use the Phase 8B Python 3.14 environment and the mounted private dataset. Every command is offline.

```powershell
$env:PYTHONPATH = 'D:\workspace\triton-phase1-deps\common;D:\workspace\triton-phase1-deps\cp314'
python -B -m agents.phase8d
python -B -m agents.phase8d_review verify
python -B -m agents.phase8d_review handoff
python -B -m agents.phase8d_report
python -B -m agents.phase8d_stress
```

[`phase8d_report`](../agents/phase8d_report.py) checks the acceptance, rescores all 40 windows from the frozen inputs, requires an exact match with the private result, then requires the public file to match byte for byte. It never launches a reviewer. The [tests](../tests/unit/test_phase8d_report.py) need no private data.

- Private agreement SHA-256 `d716d80b508d9e221a8e25b472e1e4e24dcdf1f8fbb43eb6f437981831d907a8`
- Acceptance record SHA-256 `28b078e4307145535447e6103838cf8fb176c59016bd7fa028de86d4fdc5885a`

The return, transcript, acceptance record, roster and per-window agreement remain on Google Drive.

## 14. Remaining questions

- Does either ranking lose the weaker member of a real close pair?
- Do Phase 8C's swaps ever help or hurt? Neither V7 nor V8 produced a discordant vessel match against 7.5.
- How many real vessels do the detector and the reviewer both miss?
- How do the rankings behave near confirmed coast, infrastructure and rough water?
- How repeatable are the reviewer's uncertain and artifact calls?

## 15. Recommendations for Phase 8E

These recommendations predate the [Phase 8E implementation and evidence search](PHASE8E.md).

1. Select cases that can separate the queues: documented close pairs, weak isolated vessels and several distinct hulls and voyages. State in advance how many discordant outcomes are needed.
2. Seek independent evidence for pairs and for vessel-free controls before any accuracy claim.
3. Balance ice, shoreline and sea state within acquisitions so their effects can be separated.
4. Use at least two independent reviews per window and report their agreement.
5. Require the reviewer to apply each numerical step to every window, reopen images in the second pass and state any uneven coverage.
6. Run the reviewer in an OS-level sandbox or separate account, with no personal account details in context and the complete initial context recorded.
7. Preregister a chance-match estimate for dense ice scenes.
