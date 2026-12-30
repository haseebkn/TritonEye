# Phase 9B · Frozen Newfoundland and Labrador sample

**30 December 2026 · Historical record at the time of the freeze.**

The owner subsequently approved the exact digest below. The
[completed test](PHASE9B_RESULTS.md) opened all 24 passes. Statements
about access and coverage below describe the earlier metadata stage.

The sample contains **24 windows from 24 distinct passes**, grouped into
24 blocks under the [registered rules](PHASE9B.md). The status at the top
of that protocol describes the day it was written. Its text stays unchanged
because its hash is part of this freeze.

The [aggregate record](evidence/phase9b_freeze.json) identifies the exact
plan for owner approval. Its `approval_digest` is

```text
5fd31b2f9e8bd54d9717f5234c76107d48e8436886728fedc65c98a055cd9c1b
```

This digest covers the canonical `plan` object. It binds the private roster,
inputs, environment, selection and proposed reads. **No radar preview,
measurement download, decode or scoring is authorized.** Both existing test
sets remain sealed. No new labels, candidate counts or false-alarm estimates
exist for these windows.

## Planned mapped water

| Group | Visits | Blocks | Full 512 × 512 (km²) | Core 452 × 452 (km²) | Visits near mapped ice |
| --- | ---: | ---: | ---: | ---: | ---: |
| Labrador in February | 6 | 6 | 157.693 | 123.125 | 6 |
| Coastal in late season | 8 | 8 | 177.214 | 140.715 | 0 |
| Offshore in late season | 10 | 10 | 265.841 | 207.185 | 0 |
| **Total** | **24** | **24** | **600.747** | **471.025** | **6** |

Areas are computed on the WGS84 ellipsoid after subtracting mapped land.
Totals use unrounded values. The 30-pixel border supplies context only.
Each group separately exceeds the five-block and `ln(60) / 0.1` km²
requirements for selection. No water has been evaluated. Later coverage
and candidate limits must be assessed separately in each group.

Daily MASIE context was available for every visit. Three winter centres
were coastal and three were offshore. A nearby ice cell describes local
conditions. It cannot identify individual icebergs or establish open water.

## Clearance and selection

- The prior-use check covered seven storage roots and 3,496 catalogue IDs
  including aliases. A read-only Windows inventory covered 65,931 entries
  in the 91 previously inaccessible folders. No listing gaps remained and
  no permissions changed. The supplement records names and sizes at the
  time of clearance. It cannot prove historical contents or rule out
  third-party pretraining overlap.
- Of 1,288 watcher records, seven had processing attempts. Those attempts
  counted even after a reset. Catalogue discovery or eligibility alone
  counted as discovery when the full history showed no attempt. The
  earlier metadata exclusions still applied to every slice alias.
  The combined checks excluded 180 orbits and protected 336 prior
  centres, 104 registered or planned areas and two held scenes.
- One preliminary winter example had only a cloud-optimized product.
  The archive reader requires the original SAFE product. After refreshing
  the exclusions and applying the fixed digest order, six winter visits
  qualified. No radar data or AIS traffic informed selection.
- The [exclusion counts](evidence/phase9b_freeze.json) use different units.
  Prior pass, prior metadata, held-scene overlap and missing original SAFE
  count slices. The remaining reasons count grid points paired with slices.
  The quota count records points left after filling a group.

## Read boundaries and replay

The closest centres were at least 55,461 m apart after snapping to the
native grid. The largest tile footprint fit inside a radius of 16,662 m.
The minimum conservative clearance was at least 18,039 m, above the
required 10,000 m. The frozen metadata includes 96 annotation and
calibration XML files and 240 TIFF directory ranges. The proposed 118
compressed measurement tiles total 114,735,351 bytes. **Zero measurement
tiles were requested.**

Two offline selections produced identical records before publication.
A third offline replay verified the saved files. The private roster digest
is `6f497d57968735010812f1fc023531ae54071f3ae65b692db3691192487b0abc`.
Coordinates, identifiers, water polygons and individual ranges remain local.

Run `python -m agents.phase9b verify` and compare the printed digest with
the one above. This checks the aggregate record, protocol, locked code
and Phase 9A reference without private files. Before acquisition,
`python -m agents.phase9b verify --local` rebuilt the selection against
the then-current directory inventory. The new exposure markers now
exclude these passes. Use `python -m agents.phase9b_test --local` to
verify the completed run offline.

Any change to the plan requires a new version and clearance. After
approval, keep failed visits in planned coverage, leave their counts
missing and never replace them. The [false-alarm test](PHASE9B.md) can
bound workload on the processed water. Regional accuracy, true
false-alarm density, precision and recall remain unmeasured.
