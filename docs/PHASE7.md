# Phase 7 — Newfoundland and Labrador development study

13 December 2026 · [Analysis receipt](evidence/phase7.json) · [Track receipt](evidence/phase7_tracks.json) · [Blind review request](PHASE7_REVIEW_REQUEST.md)

**Keep suppression experimental.** Of 378 suppressed centres, 351 were on mapped land and 22 inside the coastal buffer. Just five were in open water. The study measures changes in candidate counts. It cannot establish that any suppressed centre was a duplicate.

## 7A — Collection

[Collection code](../agents/phase7_collect.py) reuses four exposed [Phase 5 HH/HV passes](PHASE5_HH.md). It checks the sealed plan and six original objects per pass, tiles each parent storage footprint with 512 × 512 crops, excludes any overlap with the original crop, and requires both polarizations to stay within the parent's approved tile sets. It decodes native measurements and applies the calibration LUTs. The complete offline replay reproduced 100 distinct crops, with 257 point checks per band and a maximum difference of 0.0000008 dB.

Phase 5 plus Phase 7 now contains 167 windows including the 47 previously reserved or excluded VV/VH samples. No new pass or site was added. Only the 120 development HH/HV windows at ten anchors enter this analysis. The 100 adjacent crops contributed 829 raw and 824 retained centres. Site and acquisition dependence preclude treating windows as independent draws.

## 7B — Independent observations and blind review

[Track checks](../agents/phase7_tracks.py) use pinned PANGAEA archives for [M184](https://doi.org/10.1594/PANGAEA.954821), [MSM120](https://doi.org/10.1594/PANGAEA.964021) and [MSM123](https://doi.org/10.1594/PANGAEA.967498). See [source credits](OPEN_DATA.md). All four acquisition intervals had 27 direct one-second fixes each after rounding outwards. The selected vessel was outside 15 km of every window centre at each sampled second. No close association warranted motion compensation. The older compensated distances in the receipt are historical context from other crops. No claims about other traffic follow.

### V4 blind review follow-up

The [V4 aggregate](evidence/phase7_blind_v4.json) and [replay code](../agents/phase7_v4.py) cover 17 open-water development windows from four passes. These include 13 summer and four winter windows. Each is the lowest image hash for a source and site combination among the 100 new crops. The selection excludes the three mixed shoreline windows responsible for 373 of 378 suppressions. It cannot establish how well suppression works near shore.

The manifest, 35 listed inputs and separately supplied review digest passed verification. Claude reported full coverage, blindness to predictions and low confidence for every object. All empty states remain unknown. The independent numerical check reproduced 174 quoted measurements to one decimal place. For each object and band it checked the centre pixel, mean background and 3 × 3 contrast. Average linear power, reflecting the 41 × 41 background ring at the boundary, exclude a 15 × 15 guard and clip the core to available pixels. The simulation maxima, cross-polarization significance and object identities were not independently verified.

| Provisional class | All | In support | Paired before | Paired after |
| --- | ---: | ---: | ---: | ---: |
| Possible vessel | 2 | 2 | 2 | 2 |
| Uncertain | 6 | 4 | 1 | 1 |
| Ice or natural return | 10 | 7 | 3 | 3 |
| Speckle or imaging artifact | 11 | 8 | 3 | 3 |
| Total | 29 | 21 | 9 | 9 |

One-to-one pairing used the frozen 10-pixel radius across all in-support classes. Eight of nine pairs coincided exactly. A separate vessel-only assignment gave the same two pairs. The raw detector produced 122 peaks. The only removal was an HV-only A02 peak three pixels from a retained one. Neither was annotated. The 112 remaining unpaired peaks have unknown status because the provisional review is selective. No true or false positives can be assigned.

**A11.** Both possible vessels were exact matches before and after suppression. At A11-01 and A11-02 the frozen detector's single-pixel HH contrasts were 9.23 and 8.37 dB. The HV contrasts were −0.60 and −0.33 dB. These measurements use a 61 × 61 ring with an 11 × 11 guard. The review's 3 × 3 HH contrasts were 7.36 and 6.43 dB. Weak HV evidence leaves the interpretation unresolved. Requiring both bands to trigger would discard both leads.

**Uncertain returns.** A08-02 matched exactly. The HH contrasts at A06-01, A12-02 and A16-01 were 7.51, 7.48 and 7.41 dB, below the fixed 8 dB HH cutoff. None met the 6 dB HV cutoff. They were absent before suppression. A08-01 and A10-01 were outside support. None is a confirmed missed vessel.

**Real-window comparison.** Normalize the HH pixel-to-background power ratio to unit mean per chip and fit a gamma shape as its inverse variance. Count 3 × 3 local maxima with fitted upper tail below 0.000001. A08 had 13 such peaks, ten inside support. These are separate from Claude's seven annotated objects in A08. A08 led its 28-window pass by count and A11 led it by maximum in-support 3 × 3 contrast. Across all 100 new windows, five had more peaks than A08 and three exceeded A11's maximum contrast. These correlated windows may contain vessels. Their ranks are descriptive and do not give calibrated probabilities of vessel presence or ice.

**Next decision.** Defer supervised Phase 8 training. Of 122 V4 proposals, 115 triggered in HV alone, including 105 single-pixel components. This pattern also appears in the other 83 new windows, with 613 HV-only peaks among 707 candidates, including 555 HV singletons. Investigate the HV noise floor and spatial support on fresh development passes with independent ship and clutter observations. Preserve HH-only leads. Require verified positives, explicitly reviewed empty areas and a separate harbour comparison before claiming an improvement. No operating thresholds changed.

## 7C — Duplicate suppression

[Analysis code](../agents/phase7_analysis.py) ranks each peak by its weaker channel's local power contrast. Within ten pixels, retain separate peaks if either channel drops at least 6 dB below both endpoints along the connecting line. Only retained peaks may suppress another. Keep all original components and pair links for audit. The radius and valley rule are experimental choices. The method can merge separate vessels or retain multiple peaks on a long hull. The separate [US diagnostic](PHASE6_EXTERNAL.md) changed from 22 to 21 proposals with 14 of 14 reference centres paired both times. Those samples informed development.

## 7D — Environmental screening

The [runner](../agents/phase7.py) applies the frozen HH/HV detector, local clutter diagnostics and the pinned shoreline and fixed infrastructure policy. Three-by-three land sampling describes the window while each candidate is screened individually. Suppression is a separate diagnostic before shoreline exclusions.

| Surface | Raw | After suppression |
| --- | ---: | ---: |
| Mapped land | 1,049 | 698 |
| Coastal buffer | 89 | 67 |
| Open water | 964 | 959 |

The 964 water candidates comprise 48 priority dual-band reviews, one mixed background and 915 ambiguous returns. No open-water component reached the experimental 25-pixel extended-return flag. Ice, waves and ships can all produce compact returns. The flag cannot identify ice. The cached International Ice Patrol seasons end in 2021, before these 2022–23 acquisitions. See [previous source audit](NL_RECEPTION_AND_ICEBERG_SEARCH.md). Independent matching ice observations and more coastal passes remain necessary.

## 7E — Regional evaluation

| Development group | Windows | Raw | After suppression |
| --- | ---: | ---: | ---: |
| Summer | 91 | 1,524 | 1,263 |
| Winter | 29 | 578 | 461 |
| Total | 120 | 2,102 | 1,724 |

The empty admission registry blocks scoring until a separately reviewed exhaustive reference is bound by hash to the template and predictions. Scoring uses one-to-one matches, pooled precision, recall, F1 and false alarms per nominal square kilometre of support. Conditional intervals ignore repeated geography. The denominator includes land where present. These are development comparisons. No independent test was opened. Size-specific recall and cross-polarization accuracy remain unmeasured.

The targets for 50 corroborated vessels, 30 verified empty windows, 40 coastal windows and 30 ice examples remain unmet. Prioritize fresh acquisitions with time-matched public vessel and ice observations. Keep historical US data separate. No operational release or training.

## Replay from the repository root

With the Phase 5 public caches and US diagnostic present, use the following commands. Omit --verify on the collection and track steps for first creation. Use --publish instead of --verify for the first analysis.

```sh
python -m agents.phase7_collect --verify
python -m agents.phase7_tracks --verify
python -m agents.phase7 --verify
python -m agents.phase7_v4 D:/workspace/SAR-Blind-V4
python -m pytest -q tests/unit/test_phase7.py tests/unit/test_phase7_v4.py
```

Use `python -m agents.phase7 --pack NEW_DIRECTORY` only for a clean pack. The original V4 folder now contains the review and must stay outside future blind sessions. To reproduce the vessel-only comparison, use `python -m agents.phase7 --review D:/workspace/SAR-Blind-V4`. Keep the private reference template, local imagery, return and predictions out of version control.

Contains modified Copernicus Sentinel data 2022–23. Shoreline data © OpenStreetMap contributors under ODbL. See [Phase 4](PHASE4.md) and [Phase 5](PHASE5.md) for original sources.
