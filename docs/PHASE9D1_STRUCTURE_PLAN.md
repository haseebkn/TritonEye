# Phase 9D.1 · Spatial structure plan

30 December 2026 · Record this plan before measuring anything new.
The [joint comparison](PHASE9D1_JOINT.md) showed that HH contrast, HV
margin and support cannot recover the HH-only losses within the review
limits. This study asks whether the radar image **around** the central
3 × 3 patch adds information. Both New England samples and the NL
workload windows have been examined before. Nothing here is an
independent test.

## Inputs and scope

Rebuild the calibrated 512 × 512 windows offline from cached tiles for
the 88 earlier forecasts, the 78 extension forecasts and the 24 opened
Phase 9B windows. Every window must reproduce its recorded pixel and
calibration hashes. Recompute the saved HH contrast, HV contrasts,
support, margin, spread and background for every priority peak and match
the saved values before using a new measurement. No downloads, detector
runs, labels, training or threshold changes. Exclude 9C, the 53 reserve
passes and both sealed NL tests. Phase 7.5 stays the reference.

Keep margin row 2 as the starting companion. As before, only HH-only
priority peaks that failed solely on HH contrast can be added. The known
group sizes are five nearby peaks on four lost forecasts and 57 distant
peaks earlier, three and 38 in the extension, and 165 winter, 8 coastal
and 46 offshore NL water peaks. The limits leave room for 2, 0 and 11.

## Nine measurements

All use calibrated power in the 61 × 61 patch centred on the peak. The
ring is that patch without its central 11 × 11 pixels, as in Phase 7.5.

| Measurement | Bands | Definition | Favoured |
| --- | --- | --- | --- |
| Concentration | HH, HV | Mean of the central 3 × 3 over the mean of the 11 × 11 without its central 5 × 5, dB | Higher |
| Prominence | HH, HV | Mean of the central 3 × 3 over the 99th percentile of all 3 × 3 means lying wholly in the ring, dB | Higher |
| Fine texture | HH, HV | Half the 16th to 84th percentile range of ring pixels, dB | Lower |
| Coarse texture | HH, HV | The same range for the 112 whole 5 × 5 block means in the ring, on a grid centred on the peak, dB | Lower |
| HH sector spread | HH | The Phase 7.5 HV sector spread calculation applied to HH, dB | Lower |

Directions are fixed now. A vessel under 25 m is smaller than the radar
resolution, so its return should be compact and stand out from calm
surroundings. Bright speckle is also compact, so concentration may not
separate them. Report a reversed result as reversed. Do not flip it.

## Questions

**1. Do the measurements separate the cases?** Repeat the earlier pairwise
ranks for each sample separately, over all pairs, over same-pass pairs and
with each pass deleted. Because nine measurements are tried on very few
cases, reassign the case labels at random among eligible peaks within
each pass 10,000 times (seed 20261230). Report how often the best of nine
same-pass shares is at least as high as observed. For more statistical
strength, also compare the first row 2 peak near each retained 5–24 m
forecast with row 2 peaks beyond 250 m. Show HH contrast, support and
margin beside the new measurements. Distant peaks are unlabelled.

**2. Can any of them recover matches within the review limits?** Take
each of the 48 joint rows as a starting filter and add one measurement
at a time, giving 432 rules. Do not fit cutoffs to forecasts. For each
rule use the loosest cutoff that keeps the added NL water peaks within
2, 0 and 11, accepting only values strictly beyond it. Then count
recovered forecasts, passes and added distant peaks in each sample.
Select on one sample by most 5–24 m matches, then fewest added distant
peaks, fewest NL water peaks and rule order. Carry that rule unchanged to
the other sample, in both directions. Apply the five earlier screens (85%
point and held-out retention, 75% bootstrap and deletion bounds, gains
repeated on three passes). Cutoffs fitted to the NL windows understate
new workload, so refit without each NL window and count what the held-out
window would add.

**3. What is the best any combination could do?** Repeat the exact
subset bound for concentration alone, texture alone (the other seven),
all nine, and all nine with HH contrast, margin and support. With many
measurements almost any three peaks look separable, so repeat each bound
on 10,000 randomly relabelled case sets and report how often chance
does at least as well. Treat a bound that chance matches in more than 5%
of draws as uninformative.

Texture can also differ simply because New England and Labrador are
different seas. A measurement that separates the cases from NL peaks but
not from distant peaks on the same pass describes the location. It does
not identify a vessel.

## Decision

Spatial structure is worth carrying forward only if a rule selected on
one sample recovers at least one more match in the other within the NL
limits, and chance does as well in at most 5% of draws. Phase 9D.2 stays
closed unless one rule passes all five screens in both samples. If
neither holds, stop searching for additions to this group. No outcome
changes a threshold, promotes a list or opens a sealed pass. Publish
grouped results only.
