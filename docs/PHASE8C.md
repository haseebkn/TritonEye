# Phase 8C · V7 ambiguity investigation

**Keep Phase 7.5 as the reference.** This is a development replay of already examined cases. The new queue recovered the three unique associations lost by 7.6. It gave exactly the same unique track peaks and probable and possible vessel matches as 7.5. There is no evidence here of improved vessel detection.

## What changed

[Experimental ranking](../agents/phase8c.py) starts with the Phase 7.5 selection. Dual, HH-only and strong HV peaks keep their places. A deferred peak must have a frozen joint score of at least 2 at two of the three scales (1, 3 and 5 pixels). Consider qualifying peaks in descending Phase 7.6 score, breaking ties by coordinates. Skip peaks within 20 pixels inclusive of a fixed peak or a newly promoted peak. Swap only for a strictly lower scoring supported HV peak, weakest first. The two ranked queues have identical budgets per window. Predictions, reviewer classes and track forecasts do not supply tuning targets at inference time. Only the radar features and original candidate decisions enter the ranking.

The 20-pixel distance is twice the 10-pixel matching radius. Two peaks farther apart cannot share a 10-pixel gate. The multiscale threshold is a heuristic. Both choices were made after examining V7. The guard does not cover every possible pair, and it can defer a real nearby vessel. The [synthetic tests](../tests/unit/test_phase8c.py) include such a counterexample. The generator preserves both peaks.

| V7 outcome | 7.5 | 7.6 | 8C |
|---|---:|---:|---:|
| Queue from 1,959 candidates | 1,319 | 1,319 | 1,319 |
| Promotions relative to 7.5 | 0 | 272 | 29 |
| Changed windows | 0 | 142 | 27 |
| Probable / possible matches | 20 / 1 | 20 / 1 | 20 / 1 |
| Uncertain matches of 11 | 6 | 7 | 8 |
| Artifact matches of 12 | 11 | 12 | 11 |
| Natural matches of 7 | 7 | 7 | 7 |
| Unique / ambiguous tracks | 16 / 4 | 13 / 7 | 16 / 4 |

The 29 swaps span 17 passes, with 6 promotions in track windows, 15 in backgrounds and 8 in challenges. There are zero discordant primary matches. The [Phase 8B comparison](PHASE8B_RESULTS.md) remains inconclusive. Its V7-01 isolation exception applies here as well.

## Why unique associations were lost

All three involved a deferred HV candidate near a stronger dual peak. Its local margin was negative, but 7.6 ranked its multiscale signal highly. The 8C guard left the extra peak deferred in all three windows. The original 100 m track check and shoreline policy are unchanged.

| Pack and window | Anchor to secondary (px) | Secondary to forecast (m) | HV margin (dB) | Anchor HH/HV contrast (dB) | Secondary HH/HV contrast (dB) |
|---|---:|---:|---:|---:|---:|
| V7-02 A27 | 10.0 | 84.7 | −7.62 | 39.82 / 31.11 | 18.38 / 12.05 |
| V7-03 A16 | 5.0 | 95.4 | −4.37 | 21.97 / 26.24 | 1.90 / 6.02 |
| V7-04 A05 | 9.5 | 86.6 | −2.37 | 25.47 / 22.57 | 5.07 / 9.76 |

Separate array checks used the 3×3 linear-power mean in dB minus the median band dB in a square ring 31–50 pixels from the anchor (Chebyshev distance). The margin is the original 7.5 single-pixel threshold margin. The A27 peaks share a column and A16 peaks share a row. These patterns are consistent with extended radar responses or sidelobes. They cannot establish whether the peaks are separate objects.

- **V7-04 A05-02.** The extra artifact match was a different secondary peak from the one causing track ambiguity. It sits about 15 pixels from the dual peak, with 3.42 / 10.70 dB HH/HV contrast. The reviewer described a faint vertical tail. Both secondary peaks remain deferred under 8C.
- **V7-01 A26-O2.** The 7.6 and 8C queues both retain this low-confidence return about 24 pixels from the main peak. Its contrast was 7.14 / 8.87 dB. A tail, sidelobe or separate object remains plausible.
- **V7-04 A07-02.** The additional 8C uncertain match lies about 23 pixels along the larger return's axis according to the reviewer. Both uncertain gains lie just beyond the guard and could be extensions of the main returns. Neither counts as a vessel gain.
- **V7-03 A11-O2.** This possible background vessel matches the same fixed HH-only peak in all queues. Its measured 3×3 contrast was 7.86 / −1.76 dB at the detector peak. The weaker HV support and clutter alternative justify retaining the provisional classification. This window cannot serve as a verified negative.

## Reproduction and next evaluation

Run `python -B -m agents.phase8c` with the Phase 8B dependencies and mounted dataset. The module verifies the protocol, original scores, retrospective acceptance and frozen inputs. It recomputes matches and track checks, verifies the reference and writes only a separate private development result. In that file the priority field denotes 8C. The 7.6 results remain in the original agreement.

- Code digest and private subdirectory under `G:\My Drive\TritonEye Dataset\phase8c` — `5800c37002413c12caa90537742837ac76ddf1132dad680ec4c4eabb44e5d4d3`
- Private `development.json` SHA-256 — `0770571b29895d3fdfec277f9b3a9595bbb77b0f71027791c9d6b3d6e7912568`

For V8, preregister a separate comparison before opening unseen imagery. Include geographically independent voyages, documented close pairs, weak isolated vessels and elongated returns. Measure missed second vessels alongside unique track retention. Keep the original detector and 7.5 reference unchanged. No V8 imagery or reviews are included in this replay.
