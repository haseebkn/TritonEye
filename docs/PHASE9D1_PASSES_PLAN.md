# Phase 9D.1 · Pass consistency plan

30 December 2026 · Development only, after the
[HV margin comparison](PHASE9D1_MARGIN.md). Record this plan before
computing any result below. Reuse the 88 opened New England forecasts and
24 opened NL windows. Exclude Phase 9C, the 69 reserve passes and both
sealed NL tests. No measurements, detector runs, new thresholds, training,
labels or independent testing. **Phase 7.5 remains the reference.**

## Question

Do the gains and the workload of the development candidate repeat from
one satellite pass to the next? If the opened passes cannot settle that,
how many fresh passes would a test need?

**Known before this plan.** Row 20 retained 29/32. The largest pass
supplied 18 of the 32 priority matches. The five gains over row 0 came
from four passes with at most two on any one, and both HH-only gains sat
on the same pass. Held-out selection gave 27/32 and the lower bound was
68.4%. Coastal and offshore counts equal the strict list. These facts
shaped the questions, so parts 1 and 2 describe the data. They are not
tests of a new hypothesis.

## Fixed rules

Examine only margin rows **0** (prior companion), **2** (HV-only additions
at +2 dB), **18** (HH-only additions at −3 dB) and **20** (both). The full
146-row grid is used only to repeat the recorded selection procedure.

## 1. Retention by pass

For 5–24 m and for all sizes, count priority matches and retained matches
per pass. Report the effective number of passes, `(Σn)² / Σn²`, the pooled
rate, the unweighted mean of pass rates, the rate on the largest pass, the
pooled rate on the others, and how many passes kept every match. Test for
a common rate with an exact conditional test. Hold the total hits and pass
sizes fixed, use `Σ h²/n` as the statistic and sum the hypergeometric
probability of every allocation at least as extreme. A large p-value in a
sample this small does not show that passes agree.

## 2. Does each addition path repeat?

An opportunity is a 5–24 m forecast missed by row 0 with at least one
in-gate peak of that trigger family. Count opportunities and passes among
all single-band priority peaks and among those in support row 85. Then
count gains and the passes supplying them, before any margin and at the
fixed margin.

- **Repeats** if gains occur on at least three passes and no pass supplies
  more than half.
- **Untested** if it does not repeat and fewer than three passes had a
  single-band opportunity.
- **Did not repeat** otherwise.

## 3. Is the selected rule stable?

Repeat the recorded selection on each of the 126 proper nonempty subsets
of the seven contributing passes. Score the chosen row on the remaining
passes. For each training size report pooled held-out retention and how
often each row was chosen. Compare rows 0, 2 and 20 on the same held-out
passes. NL counts stay fixed. Six training passes must reproduce 27/32.

## 4. Workload by pass

Each NL window is a separate pass. Earlier checks held these fixed. For
each group and rule report passes with a candidate, the largest count, the
range of density after deleting each pass, and the Phase 9B paired bootstrap
(10,000 draws, seed 20261230, two-sided alpha `2 × 0.05 / 3`). Row 0 must
reproduce the published 9B ranges exactly.

- Recompute the adjusted Poisson limit after each deletion. Count those
  above 0.1/km², separating deletions of passes with no candidates. Those
  fail only because evaluated area was lost.
- Test whether candidates follow water area with an exact conditional
  multinomial test on `Σ c²/a`.
- For the longer Phase 7.5 list report Pearson dispersion, `X² / (k − 1)`,
  and its chi-square tail. Values well above one mean passes differ more
  than the Poisson limit assumes.

Call the workload consistent if every deletion density and every available
bootstrap endpoint stays at or below 0.1/km², the flag used in 9B.

## 5. Pass conditions

Take each pass's median calibrated HH level and median HV level over its
5–24 m priority windows. Report the Spearman correlation of each with row
0 retention and an exact permutation p-value over the seven passes. Report
where the pass holding both HH-only gains ranks. Two exploratory
comparisons, no correction and no causal claim.

## 6. How large should a fresh test be?

**New England.** Simulate the registered criteria: retention of at least
85%, and a one-sided 95% whole-pass bootstrap bound and minimum deletion
rate of at least 75%, with at least 20 matches. Draw pass sizes from the
seven observed. Draw hits from a beta-binomial with mean retention 75, 80,
85, 90 or 95% and within-pass correlation 0, 0.1 or 0.2. Use 5, 7, 10, 15,
20, 25, 30, 40 and 50 contributing passes, 4,000 trials each, seed 20261230
and the registered 10,000 bootstrap draws. Also resample the observed
passes for rows 2 and 20.

The planning case is 90% retention with correlation 0.1. Report the
smallest size from which every larger size reaches 80% power, and the
chance of a false pass at 75%. Convert contributing passes to drawn passes
with the 7 of 16 April–September yield and its 95% binomial interval, then
compare with the 56 April–September passes in reserve.

**NL.** For winter and coastal water compute the exact chance of meeting
0.1/km² if the true density equals row 20's observed density, with the mean
area per window, 6–60 windows and pass-rate coefficients of variation 0,
0.5 and 1. Report the smallest number of windows from which power stays at
80%. Offshore had no candidates to scale.

## What the result can decide

It reuses the selection data, so **no outcome here opens Phase 9D.2.** It
can only decide three things.

- Which paths the development candidate carries. Keep a path that repeats.
  Hold a path that is untested or did not repeat.
- The number of passes and windows a later protocol should request.
- Whether the reserve can supply that many. If not, say so and change the
  design before any pass is opened.

Publish aggregates only. Keep New England counts for individual passes
private. Stop after this analysis.
