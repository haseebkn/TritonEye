# Phase 8F results · Known-ship detection study · 28 December 2026

**Decision — `supported`.** On 29 unseen Sentinel-1 IW GRDH HH/HV passes across
five research ships and 13 voyages, Phase 7.5 listed all **29 of 29 (100.0%)**
known ship positions within the pre-registered 100 m gate, with zero technical
failures and zero ships dropped by ranking.

**Phase 7.5 remains the reference ranking.** No model was trained, tuned or
promoted (`automatic_promotion: false`, `labels_admitted: 0`), and no
operational surveillance claim is made.

See [the frozen protocol](PHASE8F.md) and the
[public aggregate summary](evidence/phase8f_summary.json).

## 1. Pre-imagery provenance and order of events

The protocol, code, rules and private pass list were frozen and published before
any radar measurement was downloaded or opened.

| Event | Record |
|---|---|
| Protocol frozen before imagery | Commit `fb15519`, merged into `main` via [PR #53](https://github.com/haseebkn/TritonEye/pull/53) (`c87d039`) with all four CI checks passing |
| Protocol seal SHA-256 | `6f9af5fbf81d6fa0bd0f8719cfcaef63f0811bb553b8458d350596e514f79aae` |
| Owner imagery approval | Recorded 28 December 2026, 19:22:32 UTC; private `approval.json` SHA-256 `2a29620553aea685c6c8378fa40b4231327be6d7e4d09f2e410e622435b03b06` |
| Acquisition and cropping | `python -m agents.phase8f fetch --discard-rasters`; all 29 passes checksum-verified, cropped and cleared from staging (`0` TIFF rasters retained) |
| Frozen scoring | `python -m agents.phase8f score` once under `numpy==2.5.4`, `scipy==1.18.1` |
| Private result SHA-256 | `ae92b74ad71fda5fdf5e97ea21284df5200ab9313c260b65765597f1a07fb7f8` (kept on Google Drive; names no product, position or time in Git) |
| Public summary SHA-256 | `9cb77ce35cc869cba74b57bbbafcfdca2b890188a525fcbd44a2e5306023047a` ([phase8f_summary.json](evidence/phase8f_summary.json)) |

The frozen seal verified before approval and after scoring.

## 2. Pre-registered decision

All three pre-registered decision criteria were met with all 29 passes scored.

| Criterion | Observed | Requirement | Pass |
|---|---:|---:|:---:|
| Scored passes and ships | 29 passes, 5 ships, 13 voyages (0 technical failures) | ≥ 25 passes and ≥ 5 ships | Yes |
| Listed by Phase 7.5 within 100 m | **29 / 29 (100.0%)** | — | — |
| One-sided 95% exact binomial lower bound | **90.18%** | ≥ 75.0% (at least 26 / 29) | Yes |
| Exact Poisson-binomial chance test | **p = 3.19 × 10⁻⁵¹** (1.6281 expected by chance) | p ≤ 0.05 | Yes |
| Leave-one-ship-out listed share | **100.0%** leaving out each ship in turn | ≥ 75.0% each time | Yes |

The pooled binomial bound treats passes as independent. Passes from the same
ship are not fully independent, so true uncertainty is wider than the pooled
interval. Results by ship and by voyage are reported below beside the pooled
figure.

## 3. Results by ship and by voyage

| Ship | In V7 or V8 | Scored | Detector listed (≤ 100 m) | Phase 7.5 listed (≤ 100 m) | Leave-one-ship-out share |
|---|---|---:|---:|---:|---:|
| Maria S. Merian | Yes, other voyages | 12 | 12 | 12 | 100.0% |
| Polarstern | No | 9 | 9 | 9 | 100.0% |
| Heincke | No | 4 | 4 | 4 | 100.0% |
| Meteor | Yes, another voyage | 2 | 2 | 2 | 100.0% |
| Healy | No | 2 | 2 | 2 | 100.0% |
| **Total** | — | **29** | **29** | **29** | — |

| Ship | Voyage | Scored | Detector listed | Phase 7.5 listed |
|---|---|---:|---:|---:|
| Healy | HLY1802 | 1 | 1 | 1 |
| Healy | HLY2101 | 1 | 1 | 1 |
| Heincke | HE560 | 1 | 1 | 1 |
| Heincke | HE628 | 1 | 1 | 1 |
| Heincke | HE666 | 2 | 2 | 2 |
| Maria S. Merian | MSM110 | 1 | 1 | 1 |
| Maria S. Merian | MSM130 | 3 | 3 | 3 |
| Maria S. Merian | MSM139 | 3 | 3 | 3 |
| Maria S. Merian | MSM144 | 2 | 2 | 2 |
| Maria S. Merian | MSM146 | 3 | 3 | 3 |
| Meteor | M201 | 2 | 2 | 2 |
| Polarstern | PS150 | 7 | 7 | 7 |
| Polarstern | PS156 | 2 | 2 | 2 |

## 4. Descriptive findings (no hypothesis tests)

### Radii, offsets and ambiguity

- **Listed by radius:** **24 / 29** within 50 m; **29 / 29** within 100 m,
  150 m and 250 m.
- **Distance to nearest Phase 7.5 candidate** (aggregate from private
  `result.json`): median **30.0 m**, range **5.4–86.0 m**. The five passes
  beyond 50 m had nearest candidates at 51.7, 55.6, 77.4, 78.5 and 86.0 m.
- **Ambiguous passes (> 1 Phase 7.5 candidate within 100 m):** **1 / 29**
  (two ranked candidates within 100 m, nearest at 36.9 m, open water, ≥ 4 km
  from shore, ship under way, with two ranked candidates > 500 m away).

### Ships dropped by Phase 7.5

- **0 of 29** passes were found by the detector within 100 m and dropped by
  Phase 7.5. Combined with 0 of 28 provisional probable/possible vessel returns
  in [V7](PHASE8B_RESULTS.md) and [V8](PHASE8D_RESULTS.md), no real-imagery
  case has yet shown Phase 7.5 dropping a detected vessel. Ranking changes
  (Phase 8C) remain paused.

### Strata

Every stratum was 100% listed by both the detector and Phase 7.5:

| Stratum | Group | Scored | Detector listed | Phase 7.5 listed |
|---|---|---:|---:|---:|
| Sea ice nearby (MASIE) | Open water | 20 | 20 | 20 |
| Sea ice nearby (MASIE) | Ice nearby | 9 | 9 | 9 |
| Shoreline distance | ≥ 4 km | 27 | 27 | 27 |
| Shoreline distance | < 4 km | 2 | 2 | 2 |
| Ship speed | Under way (≥ 1.0 m/s) | 18 | 18 | 18 |
| Ship speed | Slow / stationary (< 1.0 m/s) | 11 | 11 | 11 |
| Orbit direction | Ascending | 14 | 14 | 14 |
| Orbit direction | Descending | 15 | 15 | 15 |
| Prior ship appearance | Unseen ship (not in V7 or V8) | 15 | 15 | 15 |
| Prior ship appearance | Seen in V7 or V8 (new voyage) | 14 | 14 | 14 |

### Unverified candidate workload (> 500 m from ship)

Across **569.7 km²** of scored area more than 500 m from the forecast ship
position:

| Scope | Passes | Scored area (km²) | Detector (/ 100 km²) | Phase 7.5 (/ 100 km²) | Reduction |
|---|---:|---:|---:|---:|---:|
| **Pooled (pre-registered descriptive)** | **29** | **569.70** | **959.10** | **204.67** | **78.7%** |
| Open water *(exploratory split)* | 20 | 392.90 | 118.61 | 77.12 | 35.0% |
| Ice nearby *(exploratory split)* | 9 | 176.81 | 2,826.84 | 488.11 | 82.7% |

In the exploratory split from private `result.json` aggregates, the nine
ice-nearby windows accounted for 4,998 of 5,464 detector candidates (91.5%) and
863 of 1,166 Phase 7.5 candidates (74.0%), with a mean per-window chance gate
coverage of 14.0% versus 1.9% in open water.

**Candidates more than 500 m from the ship are unverified and must not be called
false alarms.** Some may be ice, sea clutter, land or other vessels.

## 5. What this result does and does not establish

- **Establishes:** On 29 unseen Arctic/sub-Arctic Sentinel-1 IW GRDH HH/HV
  passes over five large research ships, the frozen detector and Phase 7.5
  ranking listed a candidate within 100 m of the motion-compensated sea-level
  ship position in every pass while reducing unverified surrounding candidates
  by 78.7%.
- **Does not establish:** Detection of small boats, accuracy in Newfoundland
  and Labrador waters, precision or false-alarm rate, dark-vessel detection,
  vessel identity or operational readiness. Proximity within 100 m is consistent
  with the ship's position and does not prove identity.
- **Does not satisfy regional backlog items:** Independent, complete-area
  Newfoundland and Labrador validation (see
  [the regional backlog](IMPLEMENTATION_PLAN_land_mask_and_heads.md)) remains
  open.

## 6. Verification and replay

```powershell
python -m agents.phase8f verify   # Verifies the frozen protocol seal
pytest -q tests/unit/test_phase8f.py
```

The private crops, approval receipt, roster and full per-pass results remain on
Google Drive under `G:\My Drive\TritonEye Dataset\phase8f\`. Because
`--discard-rasters` was used to stay within local disk space, reproducing the
crops from scratch would re-download the 31.8 GB of Sentinel-1 measurements from
the Copernicus archive; `score` reproduces the summary directly from the
retained checksum-verified crops.
