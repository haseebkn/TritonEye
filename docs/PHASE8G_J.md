# Phase 8G-J · Can the outstanding records unblock regional scoring?

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026, Newfoundland time · [Implementation plan](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[Previous check](PHASE8G_I.md) · [Frozen evidence](evidence/phase8gj_feasibility.json)

**No.** Full answers to all three unsent inquiries and the missing October
AIS files would still leave regional scoring blocked. Only independent
human readings can move it, and the eight-window packet prepared for that
is too small on its own.

Independent coverage remains **0 km²**. No label, split, ranking, threshold
or reservation changed. Both test sets stay sealed, no satellite image was
opened, no detector ran, and no inquiry was sent.

## Best possible outcome for each source

The [feasibility check](../agents/phase8gj.py) gives each source its best
result and compares it with the [regional targets](NL_BASELINE.md#provisional-operating-objective).

| If this succeeded completely | Areas read | Independent blocks (need 5) | Recorded entries that could be vessels (need 30 confirmed) | Water processed (need 90%) | Targets still unmet |
| --- | ---: | ---: | ---: | ---: | --- |
| Three inquiries and October AIS | 0 | 0 | 0 | 80% | All four |
| Eight-window packet read twice | 8 | 2 | 13 | 100% | Blocks, vessels |
| Ten benchmark areas read twice | 10 | 3 | 19 | 62% | Blocks, vessels, processing |
| All 18 areas read twice | 18 | 5 | 32 | 80% | Processing |

"Entries" are first-pass annotations marked vessel or unresolved. They are
not labels. A reader may reject them or add new ones. Percentages are
overall figures, and every region, polarization and coastal stratum must
also reach 90%. The processed figures combine two different methods, the
HH/HV background rule from [8G-D](PHASE8G_D.md) and the VV/VH
[baseline](NL_BASELINE_V020.md). A combined study still needs one frozen
protocol.

### Why the records cannot help

- **Flight tracks.** The inquiry asks about 5, 6, 7 and 22 February 2026.
  None is an acquisition date for the 18 scoring areas. Those dates
  belong to the four Labrador passes, which are
  [development-only](PHASE8G_D.md#prior-use-and-reference-data).
- **Radio assignments and hull lengths.** None of the six motion-qualified
  contacts falls inside a validation area. Two fall inside training areas.
  Only two of the five identities have a Canadian radio prefix. Across all
  85 timed contacts, three fall inside validation areas, against 30
  vessels required.
- **October AIS.** It would check three of the same six contacts.

### What even a full reading would need

- **Almost every recorded entry must be a vessel.** Reaching 30 needs 94%
  of the 32 entries confirmed, or new objects found.
- **Very few misses.** With exactly 30 vessels, the detector must find 29
  to support 70% recall under the frozen adjusted interval. With 50 it
  needs 45, and with 100 it needs 84.
- **Few false alarms.** The eight windows allow at most 4 and all 18 areas
  at most 17. The [HH/HV filter](HH_HV_METRICS.md) keeps 91 candidates in
  the eight windows, so it would need a stricter operating point unless
  nearly all are vessels.
- **A second clean packet.** The ten benchmark areas supply three of the
  five blocks. Their [existing reader files](NL_BENCHMARK_V020.md#reviewer-package-and-reproduction)
  include first-pass decisions and AIS support, so they cannot support a
  blind reading.

## Searches repeated for the areas that count

The 8G-E and 8G-G satellite searches covered only the four development
passes. The ten benchmark areas were outside every 8G search. The [pool search](../agents/phase8gj_pool.py)
ran 40 full-day queries over 61°W–51°W, 46°N–57°N for the eight
acquisition dates and compared the footprints locally.

| Source | Products | Areas wholly covered, of 18 | Closest pass covering any part of an area | Same time |
| --- | ---: | ---: | ---: | ---: |
| Canadian radar, three collections | 338 | 16 | 262 s | 0 |
| Sentinel-2 and Landsat | 518 | 10 | 4 h 40 min | 0 |
| [Ice Patrol sightings](PHASE8G_E.md#iceberg-sightings), benchmark areas only | 16,713 rows | 0 | 251 km away | 0 |

**Eleven areas have a Canadian radar pass within 15 minutes that covers
them completely.** This is the first other satellite observation that 8G has
found close in time to areas that could be scored. Gaps run between whole product
intervals, so the real gap at an area can be up to about 100 seconds longer. Areas can appear in more than one row.

| Pass within 15 minutes | Areas | Access |
| --- | ---: | --- |
| RADARSAT-2, vessel detection mode | 8 | Raw format, licensed by MDA Space, no download listed |
| RCM, 50 m | 2 | Not listed as public for Canadian maritime areas. A vetted account may be needed |
| RCM, 100 m | 2 | Free public account |

[Public RCM users](https://www.asc-csa.gc.ca/eng/satellites/radarsat/access-to-data/about.asp)
can get 100 m products over world maritime areas. That is too coarse to
confirm small vessels. [Vetted access](https://www.asc-csa.gc.ca/eng/satellites/radarsat/access-to-data/how-to-become-a-user.asp)
is described for governments, academia and organizations, with security
screening and no stated timeline. The pages do not say whether an
independent researcher qualifies.

A second radar pass could help separate fixed returns from moving ones.
It is not simultaneous, shares radar failure modes, and cannot replace a
complete independent reading. No image or account was requested.

## October publication

The [NOAA index and October listing](PHASE8G_H.md#october-publication-status)
are byte-identical to 8G-I. The three October intervals remain
**unevaluated**, with a `null` match count. The 2026 files were uploaded in
three batches on 26 August, 18 September and 7 December, 148, 80 and 68
days after each quarter ended. If that pattern holds, October arrives
between about 9 March and 28 May 2027. Checking earlier is unlikely to help.

## Decision for the project owner

**Decided on 28 December 2026: option 1.** See the [closure note](PHASE8G_CLOSURE.md).

Further record searches cannot unblock regional scoring. Three options remain.

1. **Close Phase 8G without a regional result (recommended unless two
   qualified readers are available).** Report regional accuracy as
   unmeasured, as [Phase 8E](PHASE8E_CLOSURE.md) did. The evidence, tools
   and sealed test sets stay available.
2. **Resume human review.** Two independent qualified readers would need
   all 18 areas. First prepare a clean packet for the ten benchmark areas,
   freeze one scoring protocol, and process the four unsupported HH/HV
   benchmark areas. The vessel count could still fall short.
3. **Collect a larger pool.** Add new validation acquisitions chosen for
   vessel traffic, aiming for well over 30 vessels. This takes the longest
   and still needs readers.

The inquiries are optional. If any is sent, use the revised ice-service
draft, which adds 13 January 2025 and 6 and 8 July 2026. Those are the
Labrador acquisitions in the scoring pool. The assignment and measurement
inquiries have little value for scoring.

## Verification

```powershell
python -m agents.phase8gj --verify
python -m agents.phase8gj --verify --local
python -m pytest -q tests/unit/test_phase8gj.py
```

The public command recomputes the feasibility table from tracked files and
checks the [8G-I](PHASE8G_I.md) commitments. The local command also needs
the 8G-B traffic inputs, the 8G-E Ice Patrol files, and
`data/research/phase8gj/{catalogue,october}/`. Both run offline. Contact
results are counts only. Identities, positions and drafts stay outside Git.

Retain the [Sentinel and shoreline credits](PHASE8G_D.md#attribution) and
the [Ice Patrol citation](PHASE8G_E.md#iceberg-sightings).
