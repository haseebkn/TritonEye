# Phase 6 — independent validation pilot

[Validation receipt](evidence/phase6_validation.json) · [Collection](PHASE5.md) · [Runner](../agents/phase6.py) · [Scoring](../agents/phase6_scoring.py)

**Decision — withhold accuracy estimates and regional acceptance.**
The new frozen research baseline returned zero candidate centres on the
three validation crops. Vessel presence is unknown. No inference about
the operational detector follows. No test pixels, training or alerts
were involved. Keep this document outside the blind review.

## 6A — cohort and annotation protocol

The runner pins the final Phase 5 aggregate and private index. Only the three
west-site VV/VH validation acquisitions from June 2024 enter the pilot.
Training, test and excluded arrays stay closed. Each 512 by 512 array is
verified against both its file digest and calibrated sample digest. The
review covers the entire chip. Metric support is the central 452 by 452
pixels (zero-based coordinates 30 through 481 inclusive on both axes).
Anonymous IDs follow file hash order. Dates, selection and mapping stay
outside the review pack. All three windows share geography.

The local directory `data/public_navigation/phase6/<collection digest>/`
stores the protocol, separate reference template, observation checks,
manifest digest and predictions. Keep all of it private. The authoritative
reference requires a qualified annotator and a distinct reviewer, recorded
provenance and licence, exhaustive blind coverage, resolution of all
ambiguous objects and explicit confirmation of every empty support.
Score only distinct in-support centres. Never convert a Claude return,
a missing vessel report or an optical search with no results to an empty
reference. An independently adjudicated reference requires a separate
reviewed entry in the currently empty admission registry. Each entry binds
the template and frozen predictions to the SHA-256 of one approved file.
The command line has no trust override.

## 6B — blind review

The [V3 review receipt](evidence/phase6_blind_v3.json) records the
provisional Claude return received on 13 December 2026. The manifest
and all seven listed inputs matched, and the review SHA-256 matched
the separately reported value. The original directory now contains
`review.json`. Any repeat reviewer needs a fresh directory containing
only the three NPY arrays, three PNG previews, instructions and manifest.
Keep the [review request](PHASE6_REVIEW_REQUEST.md) separate from this
report, prior answers and predictions.

The return validator checks the external manifest hash, every input,
coverage, coordinates, alternatives, duplicate IDs and provisional flags.
It pairs in-support probable and possible centres to the frozen proposals
for descriptive agreement only. Coverage and blindness are declarations.
The original validation receipt stays unchanged. The separate review
receipt contains aggregate counts and hashes. Raw annotations remain local.

| Provisional classification | Full windows | Inside evaluation area |
| --- | ---: | ---: |
| Speckle or imaging artifact | 13 | 8 |
| Ice or natural radar return | 4 | 3 |
| Uncertain | 2 | 2 |
| Probable or possible vessel | 0 | 0 |
| Coastal clutter or fixed infrastructure | 0 | 0 |
| **Total** | **19** | **13** |

All three windows have reported full coverage and unknown empty status.
With no proposed vessels on either side there are no positive pairs to
evaluate. Both uncertain returns remain unresolved.

### Independent pixel checks

Contrasts below are VV / VH in dB. Average linear power before taking
the log ratio to background. For the review calculation use a 41 × 41
square excluding a central 9 × 9 square. For the frozen baseline use
the centre pixel and the background defined in 6D.

| Return | Review 3 × 3 mean | Review 5 × 5 mean | Baseline centre |
| --- | ---: | ---: | ---: |
| A01-01 | 3.78 / 3.67 | 2.64 / 2.37 | 4.09 / 4.81 |
| A03-01 | 6.58 / 1.95 | 4.27 / 1.44 | 8.94 / 3.04 |

In A01 the local VV peak is one pixel right and one up from the
reported centre. The VH peak is one pixel below the centre. Their
separate peak contrasts of 5.36 and 5.85 dB therefore occur at different
pixels. A03 has coincident peaks with much weaker VH contrast.
An independent summed-area calculation over each evaluation area gave
maximum weaker-band contrasts of 5.06, 4.87 and 5.00 dB in A01 through
A03. Zero pixels reached the 10 dB dual-band threshold, even before
component filtering. These checks reproduce local measurements only.
The reported random-shift tests and synthetic sensitivity estimates
were not independently replicated.

## 6C — public evidence

The full Sentinel-1 slice time interval is rounded out to whole seconds.
Require continuous direct one-second coverage before screening great-circle
distance to the survey anchor. The 15 km envelope is deliberately wider
than the chip. A nearby track would require a separate time, motion and
pixel check before any attribution.

| Public input | Result on the three validation windows |
| --- | --- |
| [Merian MSM129/2](https://doi.org/10.1594/PANGAEA.972534) | All three passes outside the envelope |
| [Amundsen navigation](https://doi.org/10.5884/12447) | Two outside, one without a corresponding archived excerpt |
| Local daily AIS inventory | No matching file in the frozen inventory |
| Sentinel-2 search within six hours | No catalogue items |

The track checks replay the pinned voyage archive and [June VV/VH excerpts](evidence/navigation_amundsen_20261212.json).
The optical and AIS checks use the per-window [Phase 5 snapshot](evidence/phase5_observations_complete.json).
The Amundsen HH/HV searches in Phase 5 cover different times. None of
these inputs provides exhaustive coverage. The two vessels represent
only a small fraction of potential traffic.

## 6D — fixed baseline and scoring

This pilot uses a simple dual-band contrast baseline chosen before the
run. Convert sigma-nought dB to power and estimate mean power within a
61 by 61 neighbourhood excluding an 11 by 11 guard. Require at least
10 dB contrast in both bands at the same pixel. Retain eight-connected
groups of three or more qualifying pixels inside support. Use the peak
of the weaker band contrast, breaking ties in row-major order. The design
can miss small returns and vessels weak in one polarization. Never retune
on these validation results.

The scoring implementation maximizes one-to-one pair counts within ten
native pixels, then minimizes summed distance. Pool TP, FP and FN over
all three windows. Compute precision, recall, F1 and false alarms per
nominal square kilometre of acquisition coverage (61.2912 km² summed
across dates, with repeated geography). Undefined ratios stay null.
A zero-candidate run has undefined precision even with complete labels.
[HH/HV validation](HH_HV_METRICS.md) remains a separate eight-window
study with no independently admitted reference.

## 6E — uncertainty and release decision

For admitted data only, report conditional 95% Clopper–Pearson intervals
for precision and recall, an exact Poisson interval for false-alarm density,
and conservative F1 limits from simultaneous Bonferroni bounds on precision
and recall. These intervals assume independent events and do not capture
shared geography or seasonal variation. With one site there is no estimate
of between-site uncertainty. The three reserved test windows also represent
a single site in a different year. Regional claims require additional
independent sites and dates, a predeclared acceptance criterion and a
separate held-out evaluation. None is granted by this pilot.

Prioritize additional open, independently annotated VV/VH scenes with
confirmed vessels and explicitly reviewed empty areas across sites and
years. Check acquisition and site overlap against all reservations
before admitting new data. Keep vessel-enriched sensitivity checks
separate from representative samples used to estimate precision.
Keep the test split sealed and the threshold fixed.

See the [external positive controls](PHASE6_EXTERNAL.md) for the separate 14-chip US comparison.

## Offline commands

Use the Phase 5 caches and the original public voyage archives. Prepare
only into a new, empty destination path outside the repository that
does not yet exist.

```sh
python -m agents.phase6 --verify docs/evidence/phase6_validation.json
python -m agents.phase6 --review D:/workspace/SAR-Blind-V3 --verify docs/evidence/phase6_blind_v3.json
python -m pytest -q tests/unit/test_phase6.py
```

Baseline verification recomputes the predictions and public observations
without requiring the reviewer's folder. The second command also verifies
the pack, review bytes and aggregate counts. Omitting `--verify` from
review intake writes a separate local run summary. The separate
`--truth PATH` mode refuses all unapproved files. A successful replay
confirms integrity even when the scientific decision remains withheld.

Contains modified Copernicus Sentinel data 2024. See the [navigation
credits](NAVIGATION_MOTION.md) and [public sources](OPEN_DATA.md).
