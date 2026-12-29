# Phase 8G closure · 28 December 2026

**Closed without a regional result. Detection accuracy in Newfoundland and
Labrador waters remains unmeasured.** The project owner chose this over
resuming human review or collecting a larger pool. It is not a finding that
the detector works or fails in the region.

## Status at closure

| Item | Result |
|---|---|
| Regional precision, recall and false alarms per km² | Not measured |
| Water with complete independent labels | 0 km² |
| Independent readings received | 0 of 2. The reader packet was never sent |
| Labels admitted, splits or thresholds changed, models promoted | 0 |
| Record inquiries sent | 0 of 3 |
| October AIS intervals | 3 unevaluated. NOAA had not published the files |
| Test sets | Both still sealed |
| Frozen evidence, 8G-A to 8G-J | All ten public records replayed on 28 December 2026 |

[Phase 7.5](PHASE8F_RESULTS.md) remains the reference ranking.

## Why it stopped

The [feasibility check](PHASE8G_J.md) gave each remaining source its best
possible outcome. None met the [regional targets](NL_BASELINE.md#provisional-operating-objective)
of five independent blocks, 30 vessels and 90% of water processed and
measured.

- **Outside records could not help.** The flight dates in the inquiries
  match no scoring area, and none of the motion-qualified ship contacts
  falls inside one.
- **The prepared packet was too small.** Its eight windows cover two blocks
  and 13 entries that could be vessels.
- **Reading all 18 validation areas might still fail.** At least 30 of the
  32 recorded entries would have to be vessels, and only 80% of the water
  has been processed.

## What Phase 8G leaves behind

- [Processing coverage](PHASE8G_D.md) rose from 77.02% to 100% of
  157.6466 km² of mapped water in eight HH/HV windows. This shows where the
  detector could run, not how well it detects.
- A [readiness audit](PHASE8G_A.md) of independent blocks, and a
  [feasibility check](PHASE8G_J.md) to run before planning another study.
- An unused [reader workflow](PHASE8G_C.md#independent-readings),
  [border protocol](PHASE8G_E.md#border-protocol-v1) and
  [private intake](PHASE8G_H.md#private-intake) for outside records.
- [Unsent inquiry drafts](PHASE8G_H_REQUESTS.md). None is planned to be sent.

The 8G-A to 8G-J reports stay as written. Where they call review "pending" or
list next steps, this closure replaces them. The local check still prints
`awaiting_readers`, because it reports that no reading was filed. No reading
is in progress.

## Reopening

Reopen only as a new, versioned protocol, frozen before any reading or
scoring. It should first show all of the following:

1. Two qualified independent readers have agreed to read every area.
2. The pool can supply at least five blocks and well over 30 vessels, with
   room for rejected entries. With exactly 30 vessels, two misses would fail
   the recall target.
3. Every area has a clean blind packet. The existing files for the ten
   benchmark areas include first-pass decisions and cannot be used.
4. Processing reaches 90% of the water in every stratum. Four HH/HV benchmark
   areas are currently unsupported.

Do not score the eight-window packet as a regional result, open either test
set to fill a gap, or treat a missing AIS signal as empty water. New October
AIS files would not by themselves be a reason to reopen.
