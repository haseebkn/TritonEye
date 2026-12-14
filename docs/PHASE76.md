# Dual-polarization development replay

The frozen generator and operational pipeline are unchanged. The [V5 comparison](evidence/phase75_agreement.json) contains no possible or probable vessels. Claude's annotations are provisional. The reviewer disclosed automatic project instructions. No window is verified empty.

## V5 review verification

The [audit receipt](evidence/phase76_audit.json) and [audit code](../agents/phase76_audit.py) confirm the following:

- `review.json` hashes to e7aa3ffd…fe4e0d.
- The manifest hashes to 9459b8a5…ce8d, and all 17 inputs match.
- Strict parsing rejects duplicate keys, floats and non-finite values. The return passes it.
- There are 71 unique objects: 10 uncertain and 61 speckle or imaging artifacts.
- `verified_empty` is null in all eight windows.
- `in_support` follows the inclusive 30 to 481 rule throughout.

Every evidence string quotes HH and HV backgrounds, peaks and 3×3 and 5×5 means. We recomputed all 568 quoted values with the reviewer's stated 41×41 box minus an 11×11 guard. Of these, 559 agree within 0.05 dB, and 136 of 142 quoted 3×3 maxima fall at the same pixel. The remainder all lie on the image border at x or y of 0, 1, 2 or 511. They differ only in edge handling, by at most 0.33 dB.

## Why A08 was deferred

All figures in this section were reproduced independently. At the HV candidate positions the old threshold margins were −0.10 dB for A08-01 and −0.16 dB for A08-02. Five and eight core pixels respectively cleared the local support threshold. Relative to the unclipped 61-pixel ring excluding an 11-pixel guard, their 3×3 HV contrasts were 4.06 and 4.22 dB. HH at that same scale measured −1.07 and +2.36 dB. The five prior artifact matches had positive margins of 0.34 to 0.78 dB and 3×3 HV contrasts of 4.72 to 5.43 dB. HV brightness alone favoured these artifacts.

The two promotions differ in strength.

- **A08-02** ranks first in its window's pool. Its HH support lies within two pixels of the HV peak at every scale.
- **A08-01** ranks fourth against a budget of four. Its score of 1.62 is the window cutoff itself. The next candidate scores 1.27.
- **A08-01's HH support** is the best of 49 neighbourhood positions, at offsets (2,2), (−3,2) and (3,3). Two of these sit on the edge of the 7×7 search window. Its centre at row 481 is also the last in-support row.

Taking the maximum over 49 noisy positions inflates the score even where no structure exists. A08-01 is therefore a marginal promotion. Neither object is reclassified. Both remain provisional "Uncertain" returns.

## Experimental review queue

[Scorer](../agents/phase76.py) and [case measurements](evidence/phase76.json). For 1, 3 and 5 pixel boxes, average linear power and convert to dB. Normalize with the median and 1.4826 times the median absolute deviation in a 57×57 ring excluding 15×15, with a 0.25 dB scale floor. For each HV peak take the highest HH standardized excess in a 7×7 neighbourhood after subtracting half the pixel distance. Average the weaker band score plus one quarter of the HV score across scales. These choices are heuristics. The scores do not give probabilities.

Preserve HH, dual and strong HV triggers. Fill the previous supported HV allocation in each window from all remaining candidates by score. A zero allocation cannot recover an uncertain peak. No peaks are deleted. Review of the code found no defect in edge handling, guard geometry, numerical floors, tie-breaking or budget preservation. Peaks always lie at least 30 pixels inside the crop, so every 61×61 patch is complete. Overlapping boxes and correlated speckle mean the z-scores are not Gaussian-calibrated. They serve only for ranking inside one window.

`python -B -m agents.phase76 D:/workspace --verify` reproduces the receipt byte for byte.

| In-support matches at 10 pixels | Previous | Experimental |
| --- | ---: | ---: |
| V4 possible vessels, 70 candidates | 2 | 2 |
| V4 artifacts | 3 | 2 |
| V5 uncertain, 24 candidates | 1 | 3 |
| V5 artifacts | 5 | 4 |

A05-03 and A06-06 left the priority queue. A07-04, an artifact, entered it.

## Overfitting assessment

The scorer was last edited 29 minutes after the V5 review was written. It was designed with V4 and V5 exposed. Its construction resembles the reviewer's own method: MAD-standardized multiscale z-scores combined across bands. Agreement with that reviewer's "Uncertain" calls therefore partly measures methodological similarity. Three checks follow.

1. **Construction.** Both V4 possible vessels are HH-only triggers. Every allocation keeps them, so their retention is not evidence for the ranking.
2. **Random allocation.** Draw the same per-window budget at random from the same pool 4,000 times. V5 uncertain matches average 2.0, and at least 3 occur with probability 0.22. Random draws average 1.7 V4 and 3.8 V5 artifact matches. The experimental 2 and 4 are not better than chance.
3. **Sensitivity.** Vary the scale floor, HV weight, distance penalty, HH search radius and scale set over 243 nearby settings. Only 27 reproduce all four claimed counts. V5 uncertain matches split 135 at two and 108 at three.

The apparent improvement is not distinguishable from chance on the exposed data. Further tuning on V4 or V5 would only deepen the overfit. The ranking was therefore frozen without revision before any V6 imagery was decoded.

## Complete development collection and controls

The [development receipt](evidence/phase76_development.json) comes from [replay code](../agents/phase76_eval.py). It ranks all 120 development windows. Workloads are identical by construction. Phase 7.6 changes 206 of the 897 priority slots, about 23%, in 104 windows. It promotes 206 deferred peaks and demotes the same number of supported HV peaks. No labels exist to judge these swaps.

| Track control | Detector | Phase 7.5 | Phase 7.6 | Offset |
| --- | --- | --- | --- | ---: |
| M184, first pass | unique | unique | unique | 52.6 m |
| M184, second pass | unique | unique | unique | 17.9 m |
| MSM123, 2 December 2023 | unique | unique | unique | 55.1 m |

Each matched peak is a strong dual-band trigger. These are protected classes that neither ranking can drop. The controls show that the reranking does not disturb strong vessel returns. They say nothing about weak ones.

## V6 separate passes

The [plan](evidence/phase76_plan.json) uses [MSM123 navigation](https://doi.org/10.1594/PANGAEA.967498) for 29 November and 9 December 2023. Both passes share the 2 December control's research vessel and voyage. They are dependent observations of one platform, not independent samples.

The [pack design](evidence/phase76_pack_plan.json) was committed before any V6 download. The two product folders hold 1.07 GB and 1.06 GB.

- **Offsets.** Private whole-pixel offsets were drawn with `secrets`. Each axis is limited to ±150 pixels with a Chebyshev minimum of 60. The track position is therefore not at the image centre, which removes the centre bias noted earlier.
- **Commitments.** The offsets file hash and the frozen `phase75.py` and `phase76.py` hashes are recorded.
- **Forecasts first.** Both forecasts were written before either crop was decoded.

The [receipt](evidence/phase76_blind.json) binds manifest 74bd10f2…03a7 and the private file. An independent check confirmed the following for both passes:

- archive sizes and MD5 values for all six objects;
- Sentinel-1 identity of every XML;
- descending passes with identical HH and HV grids;
- 47 continuous one-second primary fixes;
- forecast geolocation within 10⁻⁸ pixels;
- calibration within 2.6 × 10⁻⁶ dB using its own decoder;
- complete valid support;
- arrays that differ from all 30 arrays in V2 to V5.

The decoded storage extended 11.8 km and 12.1 km from the centres. Both sites passed the open-water check.

## Isolated reviewer

[Launcher](../agents/phase76_review.py). The reviewer is a fresh `claude -p` session with the pack as working directory. Its environment is minimal and carries no host-session identifiers. It runs with these restrictions:

- `--safe-mode`, so no CLAUDE.md, skills, plugins, hooks or memory;
- `--restricted`, which confines file tools to the pack;
- `--strict-mcp-config`;
- only Read, `Edit(./review.json)` and `Bash(python …)` (file-write rules use Edit syntax, so a `Write(...)` rule never matches);
- `--permission-prompts none`, so any request outside these is denied.

Permission checks are never bypassed. Python can still reach the network or other folders, so this is not an operating-system sandbox. The transcript is therefore logged outside the pack and searched for project paths, earlier packs and network calls.

A dummy pack was tested first. Reads, listings and writes outside the pack were refused, and so was any write other than `review.json`.

### V6 run, 14 December 2026

The reviewer ran on the user's subscription, with Claude Opus 5.5 and the pack as its working directory. It made 18 tool calls. The four refused calls were a scratch-file write and a listing outside the pack, a compound shell command and one Python call. Its scripts opened only the two arrays, `manifest.json` and `review.json`. The transcript shows no network calls and no project or earlier-pack paths. The startup log reports that project memory is off.

The CLI itself injects an attribution reminder and the account email into the context. Three built-in plugins load despite safe mode. None of these carries project information. The transcript and debug log are in the git-ignored `data/public_navigation/phase76/reviewer/` folder.

`review.json` hashes to eb0c7500b18aef7c89cd86aaf98018e810b8ebb0ab72a675288a69f8bb55e3af. It is bound to manifest 74bd10f2…03a7. Strict parsing passes: no duplicate keys, floats or non-finite values. Object IDs are unique and the `in_support` rule holds. `verified_empty` is null in both windows. The reviewer's peak values for A01-01 and A02-01 reproduce to 0.1 dB. The [agreement receipt](evidence/phase76_agreement.json) holds the comparison.

| One-to-one at 10 px, in support | Detector | Phase 7.5 | Phase 7.6 |
| --- | ---: | ---: | ---: |
| Candidates | 205 | 194 | 194 |
| Deferred | 0 | 11 | 11 |
| Probable vessel, 2 returned | 1 | 1 | 1 |
| Uncertain, 2 returned | 2 | 1 | 1 |
| Ice or natural return, 5 returned | 5 | 5 | 5 |
| Peaks with no annotation | 197 | 187 | 187 |

Notes on the table:

- **Workload.** Both rankings cut the review queue by 5.4%. Phase 7.6 changed six of the 194 slots: five in A01 and one in A02. No swap touched a reviewed object, so the two rankings agree on every annotation.
- **A02-02 (Uncertain).** This was the only object lost. It is an HV-only return 15 px from the A02-01 vessel. The reviewer suggests it may be a sidelobe of that vessel. Both rankings deferred it. Under Phase 7.6 it ranked eighth for seven slots, with a score of 1.30 against a cutoff of 1.64.
- **A01-01 (Probable vessel).** It matched no peak in any queue. The reviewer placed it at the centre of a 46-pixel elongated return. The detector's dual peak (356,343) is 12 px away, on the compact HH hot spot the reviewer itself describes. The pre-registered 10-pixel rule was not relaxed. This is a localisation mismatch on an extended target, not a missed detection.

| Track rule (100 m) | Detector | Phase 7.5 | Phase 7.6 | Offset | Nearest review object |
| --- | --- | --- | --- | ---: | --- |
| A01, 29 November | unique | unique | unique | 87.4 m | A01-01, 46.6 m |
| A02, 9 December | unique | unique | unique | 50.6 m | A02-01, 44.3 m |

Both track peaks are protected dual triggers.

This was one vessel on one voyage across two passes. That supports proximity agreement only. No vessel identity is established, labels are not admitted, and precision and recall stay null. V6 therefore cannot separate Phase 7.6 from Phase 7.5. The reviewer and the two rankings simply did not disagree where it mattered.

Contains modified Copernicus Sentinel data. See [source credits](OPEN_DATA.md).
