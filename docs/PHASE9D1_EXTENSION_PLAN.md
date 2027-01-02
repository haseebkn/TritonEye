# Phase 9D.1 · Sixteen additional development passes

30 December 2026 · Owner authorized opening 16 April–September reserve
passes for development after the [pass consistency study](PHASE9D1_PASSES.md).
Record this plan locally before drawing any pass. This is a new development
cohort. The original Phase 9D freeze remains a historical record.
Phase 7.5 stays the reference. Independent testing remains closed.

## Allocate before access

1. Verify the [original freeze](PHASE9D_FREEZE.md), private roster,
   catalogue receipts and 69-orbit reserve commitment. Restrict to that
   reserve. Reconstruct seasons from cached UTC catalogue dates. Verify
   56 warm and 13 cool passes, distinct days and disjointness from the
   original study.
2. Sort the 56 warm passes by the original canonical digest of
   `["phase9d.v1", "pass", "apr_sep", orbit]`. Dedicate the first 16
   permanently to development, without inspecting traffic or imagery.
   Save the private partition and public commitments before contacting
   NOAA or the radar archive. The remaining 40 warm and all 13 cool
   passes form the new sealed reserve. Never backfill an empty, failed
   or disqualified pass. Do not open either existing NL test set.
3. Recheck the original prior-use guards and directory inventory for the
   selected orbits, including aliases. Exclude unresolved histories.
   Use a separate private cache. Keep orbit and product identifiers,
   dates, vessel information, locations and per-pass outcomes private.

## Stage and freeze

Use the [Phase 9D](PHASE9D.md) track, geometry, isolation, native forecast,
length, permit and storage rules without tuning. Verify the original SAFE
metadata for the selected passes and NOAA checksums for their daily AIS
extracts. Use the frozen permit snapshot. Apply the existing non-9D
anchor protections. Exclude transmitters already used in the original
88 windows and all original measurement range keys. Keep one window per
transmitter, over 8 km separation within a pass and at most 30 windows
per pass. Treat locations on repeat ground tracks as development data.

Freeze the eligible roster and exact deduplicated HH/HV range union with
a digest and offline replay before any measurement access. Commit the
freeze and analysis code locally. Restrict the authorized opening to
these 16 passes and frozen ranges. Mark the products and storage footprints
exposed before reading them. Verify receipts, lengths and content hashes.
Record failures without substitutions. Passes with no eligible forecasts
remain allocated to development and require no radar requests.

## Fixed comparisons

Rank each valid unpadded 512 × 512 calibrated crop once. Preserve the
complete priority list. Compare [margin rows 0, 2 and 20](PHASE9D1_MARGIN.md)
without changing any threshold or reselecting a rule. Row 2 is the
development candidate. Row 0 is the prior companion and row 20 diagnoses
the incremental HH-only path. Use the inclusive 100 m gate around the
fractional forecast and count at most one hit per forecast per list.

Report the new cohort separately, with planned, failed, scored and
priority-matched counts by original length band, 5–24 m and overall.
For 5–24 m, report pass-clustered retention and deletion sensitivity via
the original Phase 9D functions. Count gains of row 2 over 0 and row 20
over 2 by contributing pass. Use the prior repetition screen of at least
three passes with gains and no single pass supplying over half. Check the
85% retention target, 75% bootstrap lower bound and 75% minimum deletion
rate descriptively. Flag fewer than 20 matches or five contributing
passes, and unavailable bounds. Keep the earlier results separate.
No retraining, promotion, new NL accuracy claim or Phase 9D.2 opening.
