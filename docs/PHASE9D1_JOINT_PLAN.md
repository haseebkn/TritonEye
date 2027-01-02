# Phase 9D.1 · Joint HV margin and support plan

30 December 2026 · Record this plan before testing new combinations.
The [HH-only investigation](PHASE9D1_HH.md) already examined the three
missed extension peaks and their 38 distant counterparts. Its findings
informed this exploratory design. Neither cohort is an independent test.

## Inputs and scope

Verify the original commitments and replay the saved scores for the
88 earlier and 78 extension forecasts separately. Use the 24 already
opened Phase 9B NL development windows, their cached geolocation XML
and the frozen shoreline for the review-volume check. Verify surface
hashes and baseline counts. No new measurements, detector runs, labels,
training or operational changes. Exclude 9C, all 53 reserve passes and
both sealed NL tests. Keep the full Phase 7.5 priority list available.

## Fixed comparison

Start at margin row 2. Keep every peak it retains in Phase 7.5 order.
Only consider adding HH-only priority peaks that failed solely on HH
contrast, exactly the group investigated earlier. They have 3 × 3 HH
contrast below 10 dB, 3 × 3 HV contrast at least 0 dB and sector spread
at most 2 dB. Preserve all other decisions. No forecast, length, position,
pass or shoreline attribute enters the decision.

Row zero makes no additions. For the next 48 rows intersect these
conditions using the earlier studies' settings, in order, support fastest.

| Minimum | Values |
| --- | --- |
| HH contrast, dB | none, 6, 8 |
| HV margin, dB | none, −6, −3, 0 |
| HV support, pixels | 0, 1, 3, 5 |

Use full precision and inclusive minima. Margin is the HV peak above
the Phase 7.5 local threshold. Support counts pixels in the central
3 × 3 patch more than 3 dB above the local HV background. Zero disables
the support check. Compare the baseline and four families of additions
with neither check, margin only, support only and both. Include all rows.

## Recovery and workload

- Count each forecast once within 100 m of the fractional forecast.
  Reproduce the previous counts by length band and rows 0, 2 and 20
  before interpreting additions. Report each rule's retained matches by
  band, overall and at 5–24 m. The two small-vessel targets are 28/32
  earlier and 24/28 in the extension. Never pool cohorts.
- Count all added peaks across 5–24 m windows, including those outside
  the gate. Separately count peaks strictly beyond 250 m as before.
  Report how many passes supply gains. These peaks are unlabelled.
- In each NL stratum count every retained water peak, including near
  shore. Reuse the registered Phase 9B water areas and one-sided Poisson
  upper limits with tail 0.05/3. A rule must stay at or below 0.1
  candidates/km² separately in Labrador winter, coastal and offshore
  water. These reused screens do not estimate false-alarm rates or
  correct for searching across rules.
- Within the limits maximize 5–24 m matches, then minimize total NL
  water peaks, added distant peaks in the training windows, active
  margin/support conditions and row number, in that order. Compare
  families with the baseline available as a fallback. Carry the earlier
  choice unchanged to the extension. Show the separate in-sample optima
  and whether any single row meets both point targets and all NL limits.
- For each sample repeat selection omitting each contributing small-vessel
  pass, removing all of its windows from the tie-break too. Keep NL fixed.
  Pool held-out matches once per forecast within that sample. For the
  full choice use the original 10,000-draw whole-pass bootstrap and
  deletion range. Require 85% full and held-out retention and available
  one-sided lower and minimum deletion rates of at least 75%. Check for
  gains on at least three passes with none supplying over half. No outcome
  promotes a list or opens an independent test.

## Upper bounds

Check whether the grid missed a solution. Use only eligible in-gate
peaks on lost small-vessel forecasts as witnesses. Enumerate all subsets
of the eight known witnesses from both samples. For each subset accept
every eligible peak at least as strong as one complete witness in both
margin and support. Repeat with HH contrast as a third increasing feature.
Count distinct recovered forecasts, distant peaks and NL water peaks
using unions. Any rule monotone in the specified measurements that
accepts those witnesses must accept at least this union. The empty subset
is the baseline. This gives an exact descriptive ceiling for each family
within the stated eligibility conditions, including rules with stepped
boundaries. Report attainable gain pairs within all NL limits and
minimum unavoidable counts for recovering all three extension matches.
Do not publish or deploy data-derived cutoffs. Stop after this comparison.
