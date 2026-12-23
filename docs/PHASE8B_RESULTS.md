# V7 comparative scoring · 15 December 2026

**Decision — inconclusive.** Keep Phase 7.5 as the reference and Phase 7.6 experimental. The [preregistered comparison](PHASE8B.md) found no change in provisional vessel matches. All three queues already matched every in-support probable or possible vessel, leaving no opportunity to gain a primary match on this cohort. This does not establish equivalence.

## Isolation exception and order of events

**The project owner accepted V7-01 with a documented isolation exception after scoring.** The original acceptance covered the four reviews and the stopped-task recovery. It missed the project context shown to the reviewer. The separate decision retains the original return for provisional comparison and does not establish full isolation.

The retrospective decision is recorded in `G:\My Drive\TritonEye Dataset\phase8b\operator\retrospective_acceptance_V7-01.json` (SHA-256 `58e0f7d2959daa09a0ec567cd11fd42794e1f1d0c77a465a7e96505f4a7e7290`).

After all 40 PNG reads and before the review was written, a timeout notification at transcript event 299 displayed a temporary path containing “TritonEye Dataset”, “phase8b”, “operator” and “V7-01”. This breached the protocol's no-project-context condition. The message contained no predictions, vessel positions, evaluation rules or other reviews. None of the five later tool calls followed the path. The reviewer disclosed it in the method text. Its influence on interpretation cannot be ruled out. A check of tool outputs found no comparable identifiers in the other three sessions.

The automated check examined tool requests and missed the returned message. Codex relied on that incomplete check when executing the user's instruction to accept and score. On 15 December 2026, the recorded file modification times in Newfoundland Standard Time were 22:22:07 for acceptance, 22:24:16 for the separate isolation audit and 22:24:42 for the scored output. Scoring was underway when the audit was saved. The audit's pending status describes the coordinator's view at that time. No specific approval of the exposure preceded scoring.

The revised audit also detected the same path at event 387, after the review ended. Future sessions use a randomly named temporary directory beside the anonymous working copy. The audit still flags outside paths in returned messages. These changes preserve the first returns, original acceptance, protocol and scores. No review or scoring was repeated.

## Scored cohort

Four distinct Claude sessions returned 160 fully covered windows from 20 passes, 13 voyage groups and seven vessels. All 324 input entries and the four first-return hashes verified. V7-01 retained its original bytes after the documented stopped-task audit recovery. Its prompt predates the shorter-command instruction. No detector, gate or ranking changed. Eight out-of-support objects were excluded. No labels or verified negatives were admitted.

| Measure | Generator | Phase 7.5 | Phase 7.6 |
|---|---:|---:|---:|
| Candidates | 1,959 | 1,319 | 1,319 |
| Deferred | 0 | 640 | 640 |
| Probable vessel matches of 20 | 20 | 20 | 20 |
| Possible vessel matches of 1 | 1 | 1 | 1 |
| Uncertain matches of 11 | 8 | 6 | 7 |
| Speckle or imaging artifact matches of 12 | 12 | 11 | 12 |
| Ice or natural matches of 7 | 7 | 7 | 7 |
| Unique open-water peak within 100 m of forecast | 13 | 16 | 13 |
| Ambiguous within 100 m | 7 | 4 | 7 |
| No peak within 100 m | 0 | 0 | 0 |

The 51 in-support observations include 20 probable vessels in track windows and one possible vessel in a background window. All backgrounds remain unverified. Matches use one-to-one assignment within 10 pixels across all classes. Agreement does not establish identity, precision or recall.

## What changed

Both rankings cut the queue by 32.67% with identical budgets in every window. Of 1,266 pool members, 1,244 were eligible for exchange. Phase 7.6 promoted 272 and demoted 272 across 142 windows spanning all 20 passes. Nine observations were near eligible peaks, six near changed peaks and two assigned to changed peaks. The only gains were one uncertain return and one artifact. No class lost an observation relative to 7.5.

Three passes changed from one eligible peak in 7.5 to two in 7.6. Each was also ambiguous in the generator. These are losses of uniqueness. No track lost all nearby peaks. Both the track-preservation and artifact safeguards failed.

| Window role | Windows | Generator | Each ranked queue | Promotions in 7.6 |
|---|---:|---:|---:|---:|
| Track | 20 | 256 | 175 | 40 |
| Background | 80 | 985 | 657 | 132 |
| Challenge | 60 | 718 | 487 | 100 |

## Paired decision and provenance

Zero primary gains and zero losses yield 0 of 10 required discordant observations and 0 of 5 required vessels with a nonzero mean. No acquisition or voyage contributed a discordance. Every vessel mean and every leave-one-vessel-out mean was zero. All 128 sign assignments tied the observed statistic (one-sided p = 1). This provides no directional evidence. Use a separately preregistered unseen cohort for any new comparison. The two most represented vessels supplied 14 of 20 passes, and no ice challenge was sampled.

- Protocol SHA-256 `3f41971a6f3c91b7a3432bffa41bca24748bc74d252986ea6416b33d366900a6`
- Private agreement SHA-256 `c1b3d09a3c83cd4ba8bf311618befb80b6c90cafe3253868d09e6f881ca066dd`
- The separate acceptance receipt, approved returns and detailed results remain on Google Drive. The original pending handoff is preserved as historical evidence. Aggregate checks independently reproduced class totals, track transitions, vessel weighting and the exact sign-flip tail from the saved result.
