# Phase 9C · Known-vessel retention protocol

30 December 2026 · Version 1 · Written after navigation and catalogue
screening, before requesting any Phase 9C measurement tile. Keep this
document and the sealed inputs unchanged.

## Question

Among previously unopened radar visits where the Phase 7.5 priority list
has a peak within 100 m of an independently forecast research ship, how
often does the [strict rule](PHASE9A.md) retain at least one such peak?
Keep the detector, both thresholds and all assignment gates fixed. A hit
means proximity. It cannot establish identity or precision.

## Sampling

1. Use the 25 eligible records left unselected by the
   [Phase 8F survey](PHASE8F.md). Verify the original survey commitment,
   navigation, metadata and predictions. Exclude the 29 passes checked
   during Phase 9A. Also screen Amundsen Science tracks for July through
   October in 2015 and 2021–2025, 64–82° N and 115–46° W. Require the
   Phase 8F primary navigation coverage, including padding. Amundsen
   requires GPS flag 1 every second. Unknown sources are ineligible.
2. Exclude all earlier exposed, reserved, quarantined and Phase 9B orbits,
   held scenes, and all centres within 50 km of the Phase 9B footprints'
   centres. Include the complete proposed storage tiles. Check named
   histories against the seven project roots and the earlier Windows
   inventory supplement. The only matching archive exceptions are verified
   annotation, listing and TIFF directory metadata. Keep both existing test
   sets sealed. Historical inventory cannot establish pretraining overlap.
3. Use original IW GRDH HH/HV products. Require more than 20 km to
   the slice edge, at least 1 km to mapped land, clearance from protected
   geography and separation from earlier development sites. Use the
   [cohort code](../agents/phase9c_cohort.py) for the exact checks.
4. For the primary group require centres more than 50 km from Phase 8F
   sites and one another. For a separate repeat-area diagnostic allow
   centres over 10 km through 50 km from a Phase 8F site, spaced over
   10 km from all selected centres. Use a different orbit per GPS visit.
   Process the primary group first. Within each group order by the
   canonical digest of `["phase9c.v1", product_id, ship]`. A known hull
   or voyage can recur. Report distinct ships and voyages.
5. Use the [Phase 8F sea-level and motion forecast](../agents/phase8f_forecast.py)
   from both native annotations. Centre one unpadded 512 × 512 crop on
   the rounded forecast. Retain the fractional target. Before acquisition,
   replay selection offline, bind source hashes, actual ranges, all
   targets, environment, analysis code and protocol. Exclude unusable
   metadata before sealing and log the reason. No replacements or changes
   after sealing.

## Separate smaller-vessel diagnostic

Use the two previously archived [NOAA AIS](https://coast.noaa.gov/accessais/)
days with bracketing tracks in the New England search, 8 July and
18 September 2026. The source uses one-minute filtering. AIS identity,
length and motion are reported or inferred. These examples never enter
the direct-navigation result. No measured length labels are admitted.

Use positions in 40.1–44° N and 73–68° W. Require a complete slice
bracket of at most 120 s, unique timestamps, consistent nonempty name,
transceiver class and length, track speed 1–12 m/s, reported velocity
within 0.5 m/s and intermediate position within 25 m of the geodesic.
Exclude competing transmitters with a report within 1 km and 180 s of
the midpoint. Keep at most one visit per transmitter and space centres
over 8 km apart. Shared acquisitions remain clustered. Use the same
digest order with the hashed transmitter ID as the ship key.

Fit constant velocity along the WGS84 bracket, solve the native line time
and apply the orbital Doppler displacement and EGM96 sea-level range.
This prediction uses two reports and assumes steady movement. Never
label interpolated points as direct navigation. Group reported lengths
into 5–24 m, 25–49 m and 50–400 m. No inference across ships or
dates from these bins.

## Scoring and decision

Record each pass as exposed before its first request, including failures.
Fetch each approved storage range at most once, using conditional range
requests and checking byte counts, ETags and hashes. Any plan or integrity
mismatch halts the run. Decode only the approved windows, verify both
calibrations and require complete support. Technical failures stay in the
ledger with no score. Never replace them or count them as misses.

Run Phase 9A once per valid window. Check that every strict peak belongs
to the priority list. Use the [Phase 8F scorer](../agents/phase8f_score.py)
on the 452 × 452 supported core, no shoreline suppression and 10 m per
native pixel. Count at most one hit per forecast and list at each radius.
The inclusive 100 m gate is primary. Show 50, 150 and 250 m descriptively.
Report ambiguity, misses, and priority matches lost to the dual trigger
or the HH contrast cutoff. For each lost target, attribute the loss to
the contrast cutoff if any in-gate priority peak triggered both bands.

Report strict hits divided by priority hits, undefined if the denominator
is zero. Also report raw, priority and strict hits over all scored visits.
The primary decision is **inconclusive** below 25 reference hits on five
ships. Otherwise require the one-sided exact 95% binomial lower bound for
retention to reach 75% and every leave-one-ship-out estimate to reach 75%.
Also require the Phase 8F exact chance test on strict hits over all scored
primary visits to give p ≤ 0.05. Its background is the fraction of eligible
positions over 500 m away covered by a 100 m gate. These calculations
assume independent visits. Repeated ships can make uncertainty larger.
Report the repeat-area and AIS groups descriptively with no pooling.

Publish aggregate evidence only. Keep coordinates, times of individual
passes, identifiers, images and peak locations private. No training,
automatic promotion, regional recall, true false-alarm rate or change
to Phase 7.5 follows from this pilot.
