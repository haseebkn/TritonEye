# Phase 9D.1 · Do the gains repeat across satellite passes?

30 December 2026 · Fourth development analysis

**One of the two additions repeats. Independent testing stays on hold and
Phase 7.5 remains the reference.** The HV-only addition recovered matches
on three separate passes. The HH-only addition recovered matches on one
pass, the largest, and added nothing on the other six. Carry the simpler
[margin row 2](PHASE9D1_MARGIN.md) as the development candidate and hold
the HH-only path.

Row 2 retained **27 of 32 (84.4%)** small-vessel matches, one short of the
85% target. If its true performance matches what we observed, a test of
the registered design would pass **less than half the time**, however many
passes it used. More development evidence should come first.

## Why 29 of 32 looked stronger than it was

One pass supplied 18 of the 32 matches. Weighted by size, the seven passes
carry about as much information as **2.8 equal ones**.

| Margin row | All seven passes | Largest pass | Other six | Mean of pass rates | Passes keeping every match | Common-rate p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 · prior companion | 24/32 (75.0%) | 16/18 | 8/14 (57.1%) | 50.8% | 1 | 0.086 |
| 2 · add HV-only | 27/32 (84.4%) | 16/18 | 11/14 (78.6%) | 84.1% | 4 | 0.425 |
| 18 · add HH-only | 26/32 (81.3%) | 18/18 | 8/14 (57.1%) | 52.4% | 2 | 0.006 |
| 20 · add both | 29/32 (90.6%) | 18/18 | 11/14 (78.6%) | 85.7% | 5 | 0.067 |

Rows 2 and 20 are identical outside the largest pass. The last column tests
whether one retention rate fits every pass. HH-only additions alone made
the passes differ more. HV-only additions brought them closer together. With
32 matches, the larger p-values do not show that passes agree.

Across all lengths, rows 2 and 20 retained 74/81 and 76/81. Outside the
largest pass both kept 50/55.

## Which additions repeat?

Row 0 missed eight small-vessel forecasts on six passes.

| Addition | Missed forecasts with any single-band peak | Eligible under support row 85 | Recovered at the fixed margin | Verdict |
| --- | ---: | ---: | ---: | --- |
| HV-only | 4 on 4 passes | 3 on 3 passes | **3 on 3 passes** | Repeats |
| HH-only | 4 on 3 passes | 2 on 1 pass | **2 on 1 pass** | Did not repeat |

The [plan](PHASE9D1_PASSES_PLAN.md) required gains on at least three passes,
with no pass supplying more than half. Two other passes had a missed
forecast with an HH-only peak, but support row 85 had already excluded
those peaks. The margin never applied to them. This is thin evidence
against the HH-only path. It gives no reason to rely on it.

The gain locations were partly known when the plan was written. The table
describes this sample. It does not independently confirm the HV-only path.

## Is the selected rule stable?

We repeated the recorded selection on all 126 subsets of the seven passes.
Pooled held-out retention rose from 78.1% with one training pass to 84.4%
with five or six. **Selection turned on the HH-only path exactly when the
largest pass was in the training set**, in all 126 cases. Of the 21 splits
with five training passes, 15 chose row 20 and six chose row 2.

## Does the workload repeat?

Each of the 24 NL windows is a separate pass. For rows 2 and 20 every
deletion density and every available bootstrap endpoint stayed below
0.1 candidates/km², so both met the 9B consistency flag. Row 0 reproduced
the [published 9B ranges](PHASE9B_RESULTS.md) exactly.

| Water group | Row 2 candidates | Row 20 candidates | Deletions pushing the limit above 0.1/km² | Phase 7.5 list dispersion |
| --- | ---: | ---: | ---: | ---: |
| Labrador winter | 2 on 2 of 6 passes | 3 on 3 of 6 | 0 of 6 | 7.1 |
| Coastal | 6 on 4 of 8 passes | 6 on 4 of 8 | **5 of 8** | 3.5 |
| Offshore | 0 on 10 passes | 0 on 10 | 0 of 10 | 6.7 |

**The coastal limit has no slack.** Removing any one of five passes raises
the adjusted upper limit above target. Four of those five had no candidates
at all. Losing their water area is enough. The strict list has the same
coastal count and the same weakness.

Dispersion compares pass-to-pass variance with the Poisson model behind
the limit, where 1 is expected. The longer Phase 7.5 list had 3.5 to 7.1
times that variance. The short companion lists showed no clear clustering
(all p > 0.3), but two to six candidates cannot rule it out.

## Did sea conditions matter?

This comparison is exploratory. Median HH level varied by 11 dB between
the seven passes, from −28.6 to −17.4 dB. Row 0 tended to retain less on
passes with brighter HH backgrounds (Spearman −0.67, exact p = 0.11). HV
level showed no relationship (0.04, p = 0.96). The pass with both HH-only
gains had the **lowest HH background** of the seven. That fits a calm-water
effect. Seven passes cannot establish one, and incidence angle also changes
the HH level.

## How large should a fresh test be?

The simulation applied the registered criteria to new samples of nine
sizes from 5 to 50 contributing passes. Each cell gives the chance of
passing.

| Assumed behaviour | 7 contributing passes | 15 | 25 | 40 |
| --- | ---: | ---: | ---: | ---: |
| True retention 90%, correlation 0.1 (planning case) | 42% | **81%** | 88% | 93% |
| Passes like those observed, row 20 | 25% | 61% | 82% | 92% |
| Passes like those observed, row 2 | 31% | 44% | 44% | 41% |
| True retention 75%, correlation 0.1 (should fail) | 7% | 7% | 3% | 1% |

- **Seven passes were too few.** Even a rule with 90% true retention would
  have cleared the criteria only 42% of the time.
- **The planning case first reaches 80% at 15 contributing passes.** In 9D, 7 of 16
  April–September passes contributed. At that rate 15 needs about 35 drawn,
  and 40 for an 80% chance of getting them. The 95% interval on the yield
  is wide, at 20–70%.
- **Row 2 does not match the planning case.** Its observed rate sits just
  under 85%, so extra passes do not help. The evidence file marks the
  reserve as sufficient for the planning case only.
- **Row 20 would need 25 contributing passes** at its observed variation,
  about 58 drawn. The reserve has 56 from April–September.
- **A perfect result can fail.** When every pass has the same rate, the
  bootstrap bound is unavailable and the criteria are not met. A later
  protocol should define that case in advance.

These figures assume the seven observed pass sizes are typical. Allowing
one window per transmitter will reduce the yield as passes accumulate.

For NL water, assume the true density equals the observed one. Repeating
the same eight coastal windows would meet the limit only **61%** of the
time. An 80% chance needs 12–14 coastal windows and 6–7 winter windows,
depending on how much passes vary.

## Decision

1. **Do not open Phase 9D.2.** This analysis reused the selection data and
   could not have opened it under any result.
2. **Carry row 2.** Hold the HH-only path until it recovers matches on more
   passes.
3. **Stop analysing these windows for new rules.** They hold too few
   independent passes to settle the question.

**Proposed next step, not approved.** Draw 16 of the 56 April–September
reserve passes for development by the existing hash order, before looking
at their AIS or radar data. At the 9D yield that adds about seven contributing
passes, doubling the current number. It leaves 40 sealed for a later test.
Compare rows 0, 2 and 20 there without changing them. The trade-off is
permanent, since an opened pass can never be used for testing.

We looked for another source first. The New England catalogue for January
2025 to September 2026 has 65 other April–September orbits, set aside for
low water coverage. Of these, 62 have no usable open water after the 20 km
edge trim and none has 500 km². This count used cached metadata and was
added after the plan.

## Limits

The New England matches are warm-season AIS tracks. The NL candidates have
no vessel labels. Proximity does not verify identity. Vessel accuracy,
false alarms and ice classification in NL remain unmeasured. The four rules
were chosen on this sample, so every rate here is likely optimistic.

## Verification

The plan was recorded in `cba024d` before any result was computed. The
[analysis](../agents/phase9d1_passes.py) and [runner](../agents/phase9d1_passes_run.py)
first reproduced all 146 margin rows from the saved rankings, then the
27/32 held-out result. No measurements were read, no detector ran and
nothing was downloaded. All 69 reserve passes and both NL test sets remain
sealed. The [aggregate report](evidence/phase9d1_passes.json) omits New
England counts for individual passes beyond the largest.

```powershell
python -m agents.phase9d1_passes_run --verify
python -m pytest -q tests/unit/test_phase9d1_passes.py
python -m agents.phase9d1_passes_run --local
```

The last command needs the private rankings, rosters and shoreline inputs.
A separate recount without the new modules matched the pass totals, both
path tables, all 126 selections and every NL check. It confirmed the exact
tests by random shuffling. Nine design cells simulated again with new
draws differed by at most 2.1 percentage points.

Canonical report SHA-256
`79de2467f054f6baa86f62f22b728a0b4889cb5ce2a6a50edd19fd6e76f3d7cf`.

Derived from modified Copernicus Sentinel data, NOAA AccessAIS forecasts
and OpenStreetMap shoreline data © OpenStreetMap contributors under ODbL.
