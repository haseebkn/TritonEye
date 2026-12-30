# Phase 9D · Which known-vessel matches did the strict list retain?

30 December 2026 · New England · **Keep the full Phase 7.5 list available.**

The strict rule lost **15 of 32 priority matches for tracks reporting lengths
of 5–24 m**. It retained 53.1%, well below the preregistered 85% target.
Leaving out any one contributing pass gave retention between 42.9% and
57.1%. The conclusion holds across all seven of those checks.

The two-band requirement accounted for 14 of the 15 lost matches in that
group. **Changing the HH contrast cutoff alone could recover at most one.**
For the next experiment, investigate which single-band returns merit review,
starting with HH-only peaks. Keep the current settings fixed for this study.

## The primary 100 m test

Every row counts forecasts, with at most one hit per list per forecast.
The raw detector includes deferred peaks. Phase 7.5 supplies the priority list.
The strict rule requires a dual-band trigger and HH 3 × 3 contrast above
8.293354823142675 dB. A hit is a peak within 100 m of the predicted AIS
position, including exactly 100 m. Proximity cannot identify a vessel.

| Reported length | Scored | Passes | Raw | Priority | Strict | Retention | Decision |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5–14 m | 20 | 5 | 16 | 16 | 7 | 7/16 (43.8%) | underpowered |
| 15–24 m | 16 | 6 | 16 | 16 | 10 | 10/16 (62.5%) | underpowered |
| 25–49 m | 25 | 8 | 25 | 25 | 22 | 22/25 (88.0%) | high retention |
| 50–400 m | 27 | 10 | 24 | 24 | 24 | 24/24 (100.0%) | inconclusive |
| 5–24 m combined | 36 | 7 | 32 | 32 | 17 | 17/32 (53.1%) | material loss |
| All sizes | 88 | 11 | 81 | 81 | 63 | 63/81 (77.8%) | material loss |

The final two rows summarize the same observations. Passes can contribute to
more than one length band. There were **no technical failures**.

The denominator matters. Among **36** forecasts below 25 m, four already
lacked a priority match. The strict list matched **17/36 (47.2%)** of all
those forecasts and retained **17/32 (53.1%)** of priority matches. Across
all lengths, the raw and priority lists matched **81/88 (92.0%)** and the
strict list matched **63/88 (71.6%)**. The strict rule therefore lost 18
priority matches. Seven other forecasts had no raw match in the gate.

## How much did the result depend on the pass?

| Reported length | Priority passes | Retention | 95% interval | 95% lower | Leave one pass out | Naive 95% lower |
|---|---:|---:|---:|---:|---:|---:|
| 5–14 m | 4 | 43.8% | — | — | 40.0–50.0% | 22.7% |
| 15–24 m | 6 | 62.5% | 25.0–77.8% | 33.3% | 44.4–66.7% | 39.1% |
| 25–49 m | 8 | 88.0% | 78.3–96.9% | 80.0% | 85.0–90.9% | 71.8% |
| 50–400 m | 10 | 100.0% | — | — | 100.0–100.0% | 88.3% |
| 5–24 m combined | 7 | 53.1% | 27.8–61.1% | 31.2% | 42.9–57.1% | 37.3% |
| All sizes | 11 | 77.8% | 71.0–87.9% | 72.0% | 75.7–81.8% | 68.8% |

The first three uncertainty columns after retention use satellite passes
as clusters. The last column assumes independent forecasts and is shown
only as a comparison. See [methods](#acquisition-and-reproducibility).

- **5–14 m and 15–24 m.** Each yielded only 16 priority matches, below the
  minimum of 20. The smaller band had matches on four of its five passes,
  also below the minimum of five. Treat both bands as descriptive.
- **5–24 m combined.** The planned combined group passed both sample
  requirements and failed all three retention criteria. Overall retention
  also met the protocol's material-loss definition.
- **25–49 m.** This group met the 85% retention target, both 75% lower
  limits and the empirical chance criterion.
- **50–400 m.** All 24 priority matches survived. Every pass resample
  gave 100%, so the protocol marks the bootstrap bound unavailable. This
  group met the sample requirement but could not clear the high-retention
  decision rule without that bound. Three of its 27 forecasts had no raw
  match at 100 m.

## Where the strict list lost matches

| Reported length | No dual trigger | Below HH cutoff | Multiple priority peaks | Multiple strict peaks |
|---|---:|---:|---:|---:|
| 5–14 m | 9 | 0 | 4 | 0 |
| 15–24 m | 5 | 1 | 3 | 0 |
| 25–49 m | 1 | 2 | 5 | 1 |
| 50–400 m | 0 | 0 | 3 | 0 |
| 5–24 m combined | 14 | 1 | 7 | 0 |
| All sizes | 15 | 3 | 15 | 1 |

The first two columns assign one cause per loss. A dual-band peak anywhere
inside the gate assigns the loss to the HH cutoff. Otherwise the priority
peaks triggered only one band. The final columns count forecasts with more
than one peak on that list. A strict match can survive even when other
nearby peaks disappear.

Across all sizes, 11 losses had only HH peaks, one had strong HV and three
had supported HV. Three other matches failed the HH contrast cutoff.
All nine losses in the 5–14 m band had only HH peaks. In the combined
5–24 m group, the corresponding counts were ten HH-only, one strong HV,
three supported HV and one below the HH cutoff.

For each matched forecast the contrast summary uses the first strict
peak in rank order if retained, otherwise the first priority peak in the
gate. Below 25 m the median HH contrast was 13.92 dB for retained matches
and 8.94 dB for losses. Median HV peak contrast was 12.31 and 5.28 dB,
respectively. HV peak contrast is peak power in dB minus the local Phase 7.5
HV background in dB. The [aggregate evidence](evidence/phase9d_results.json)
contains the five-number summaries, all three match rates, ambiguity and
miss counts, confidence intervals and the pass counts for each metric.

### Sensitivity to forecast error

Each cell gives strict hits divided by priority hits. Only 100 m was used
for decisions.

| Reported length | 50 m | 100 m | 150 m | 250 m |
|---|---:|---:|---:|---:|
| 5–14 m | 6/15 | 7/16 | 7/16 | 7/16 |
| 15–24 m | 9/15 | 10/16 | 10/16 | 10/16 |
| 25–49 m | 21/24 | 22/25 | 22/25 | 22/25 |
| 50–400 m | 21/21 | 24/24 | 25/25 | 27/27 |
| 5–24 m combined | 15/30 | 17/32 | 17/32 | 17/32 |
| All sizes | 57/75 | 63/81 | 64/82 | 66/84 |

Increasing the gate to 250 m left the 5–24 m counts unchanged. In the
largest band both lists gained three matches. Larger gates can admit
unrelated peaks as well as returns displaced from the forecast.

### Other descriptive checks

| Group | Passes | Scored | Raw | Priority | Strict | Retention |
|---|---:|---:|---:|---:|---:|---:|
| Class A | 10 | 45 | 42 | 42 | 42 | 100.0% |
| Class B | 8 | 43 | 39 | 39 | 21 | 53.8% |
| Permit corroborated | 7 | 13 | 13 | 13 | 8 | 61.5% |
| No permit corroboration | 10 | 75 | 68 | 68 | 55 | 80.9% |
| Gulf of Maine | 2 | 2 | 2 | 2 | 2 | 100.0% |
| Other in the search box | 8 | 54 | 50 | 50 | 33 | 66.0% |
| South of New England | 10 | 32 | 29 | 29 | 28 | 96.6% |
| April–September | 11 | 88 | 81 | 81 | 63 | 77.8% |
| October–March | 0 | 0 | 0 | 0 | 0 | — |

All 18 strict-list losses occurred on Class B tracks. Length, transceiver
class, traffic, location and pass conditions can vary together, so this
breakdown cannot isolate a cause. Permit corroboration means one normalized
name match and agreement within the prespecified length tolerance. It does
not prove vessel identity or measured length. No cold-season forecast met
the selection rules. The empty seasonal row supplies no performance estimate.

### Chance control

| Reported length | Strict matches | Expected by chance | Tail probability | Zero coverage windows |
|---|---:|---:|---:|---:|
| 5–14 m | 7 | 0.027 | 0 | 14 |
| 15–24 m | 10 | 0.012 | 0 | 11 |
| 25–49 m | 22 | 0.034 | 0 | 18 |
| 50–400 m | 24 | 0.039 | 0 | 20 |
| 5–24 m combined | 17 | 0.040 | 0 | 25 |
| All sizes | 63 | 0.113 | 0 | 63 |

The empirical background is the fraction of eligible positions more than
500 m from the forecast covered by a 100 m gate around a strict peak. Across
88 windows, **63 had zero estimated background coverage**. Under the
independent Poisson-binomial model, at most 25 windows could produce chance
hits, fewer than the observed 63. This gives a zero tail within the model.
The same limitation affects each band. These zeros reflect sparse observed
backgrounds and cannot establish certainty. Shared passes further limit the
independence assumption.

## Next experiment and scope

Use Phase 9D for development only from here. Test a selective way to retain
single-band evidence on development data, then preregister the chosen rule
before opening a fresh sample from the 69 reserve passes. Pair that study
with unseen NL windows to check candidate density. Neither the reserve nor
the two NL test sets should be used to tune the rule.

The study concerns isolated moving AIS transmitters, reported lengths and
modelled positions in the New England search area. It cannot measure
non-transmitting boats, verify physical hull length, establish vessel recall
or precision, or estimate false alarms in Newfoundland and Labrador.
Phase 7.5 remains the reference. A reviewer using Phase 9A to prioritize
contacts should retain access to the other priority peaks.

## Acquisition and reproducibility

The [protocol](PHASE9D.md) and [freeze record](PHASE9D_FREEZE.md) describe
the study before imagery. The owner approved the exact
[plan digest](evidence/phase9d_preregistration.json). All four checks
passed on `8458850` and [PR #57](https://github.com/haseebkn/TritonEye/pull/57)
merged as `bbd5f5f`. Gate 1 replayed offline after the merge. Gate 2 code
and synthetic tests were recorded locally in `f2392c7` before acquisition.
The acquisition receipt binds those analysis modules separately from the
original Gate 1 selection and reference commitments.

- Twenty passes were drawn using metadata alone. Nine yielded no eligible
  windows. All 88 forecasts were from different transmitters on 11 passes
  in April–September 2026. Neither the nine empty passes nor any reserve
  pass supplied a measurement. No replacements or threshold changes occurred.
- The [reader](../agents/phase9d_acquire.py) recorded exposure for 21
  products and their storage footprints before requesting measurements.
  The windows referred to 384 tile ranges including duplicates. All 372 unique
  conditional reads succeeded, totaling 312,512,460 bytes. The cache was
  verified against SHA-256 receipts.
- The [window checks](../agents/phase9d_windows.py) required complete
  calibrated HH/HV support above −60 dB in each unpadded 512 × 512 crop.
  The frozen detector ran once per valid crop. The scorer checked that
  strict peaks form an ordered subset of the Phase 7.5 priority peaks.
  It used the fractional forecast, 10 m nominal pixels, a 452 × 452 core
  and no shoreline suppression.
- The [analysis](../agents/phase9d_counts.py) uses whole-pass bootstrap
  samples with replacement, 10,000 draws and seed `20261230`. Each metric
  includes passes contributing to its denominator. Match rates use scored
  forecasts. Retention uses only priority matches. The reported ratio
  weights each contributing forecast equally. Interval endpoints are
  the 2.5th and 97.5th percentiles and the one-sided lower bound is the
  5th percentile. A dash denotes unavailable estimates, including fewer
  than five passes or a constant bootstrap distribution.

### Verification

The first two commands check public commitments. The last command needs
the original private files. It verifies the receipts, recalibrates the
crops and recomputes the statistics from saved rankings without calling
the detector or fetching new data.

```powershell
python -m agents.phase9d verify
python -m agents.phase9d_run --verify
python -m agents.phase9d_run --local
```

| Record | Canonical SHA-256 |
|---|---|
| Gate 1 plan | `d1b1e257b28efee5ba31833e338d122937657cf977097c5724fa2dc667da9df3` |
| Acquisition | `074ae8740698feb04ebb07c157b9578504a642327b68563728d7f82d9ff18a18` |
| Gate 2 report | `dee7bf1aee6c4a6e1b74e63e7b67e1d5d0090c0d5b0c67ff9b4cd920e33faf42` |

The detector-free replay reproduced the report digest. A separate recount
used saved peak lists to check distances, ambiguity, loss causes, background
coverage by distance transform, chance tails by convolution, pass-level
intervals and leave-one-pass-out ranges. All checks agreed.

Keep all 11 opened passes and their storage footprints excluded from
future unseen samples. The 69 reserve orbits and both existing NL test
sets remain sealed. Third-party pretraining overlap remains unknown.
No new labels, model training, operational alerts or promotion followed.

Contains modified Copernicus Sentinel data 2026. AIS positions from
[NOAA AccessAIS](https://coast.noaa.gov/accessais/). Permit comparison
from [NOAA GARFO](https://apps-garfo.fisheries.noaa.gov/permits/).
Shoreline © OpenStreetMap contributors under ODbL. EGM96 geoid from
the US National Geospatial-Intelligence Agency via OSGeo.
