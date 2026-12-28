# Phase 8E | Close pairs, weak returns and independent controls

**Closed on 28 December 2026 without a real comparison. See the [closure note](PHASE8E_CLOSURE.md).**
The protocol was frozen on 26 December 2026 and is kept unchanged. The procedures
below are a record of the design. Do not start intake from them.

[Discovery status](evidence/phase8e_discovery.json) · [Synthetic results](evidence/phase8e_synthetic.json)

Keep Phase 7.5 as the reference. Phase 8C is experimental. No imagery from
the new leads has been opened. No reviewer was launched, no control was
declared empty and no training, threshold change or model promotion occurred.

[8D findings](PHASE8D_RESULTS.md) · [Frozen design](evidence/phase8e_preregistration.json) · [Two-reader procedure](PHASE8E_REVIEW.md)

## What the search established

| Search | Observation | Decision |
|---|---|---|
| [Cached NL navigation](evidence/phase8e_screen.json) | 2,622 catalogue records, 121 HH/HV physical passes, 14 primary-track intersections | Five prior passes, five existing holds, one prior clearance issue, one previously staged pass and two V7 passes. Zero new eligible passes. |
| [Drive inventory](evidence/phase8e_prior.json) | 34 acquisition directories, including the outstanding M212 lead | Exclude prior staging conservatively. Directory presence does not establish that amplitudes were inspected. |
| [Svalbard encounter](evidence/phase8e_encounter.json) | 110 Sentinel-1 GRD catalogue records on 1–9 June 2020. Two native IW GRDH HH/HV slices on one pass, plus their aliases. One slice covers both bracketing Polarstern positions on June 6. | The two partner campaign searches returned no datasets. Separation is unknown. No pair admitted. |

The two roster digests verified locally against all 160 V7 and 40 V8 window
locations. Private records remain on Drive. The public receipts preserve
aggregate counts and source identifiers. Discovery covers the named sources
only. A previous pass or absent catalogue entry does not imply empty water.

The [June 4 Copernicus account](https://dataspace.copernicus.eu/gallery/2020-6-4-polarstern-resupplied-during-covid-seen-sentinel-1)
cannot establish where three ships were on June 6. The screen used 9,956
ten-minute positions from Rex, Markus (2021), [Polarstern PS122/4 master
tracks](https://doi.org/10.1594/PANGAEA.926829), Alfred Wegener Institute,
PANGAEA, CC BY 4.0. The data do not supply simultaneous partner fixes.
The same PANGAEA query returned six records for the positive control MSM123.
Contains modified Copernicus Sentinel data and metadata. The cached screen
also credits the PANGAEA and Amundsen Science releases in its receipt.

Other candidates reviewed for weak targets and independent controls included
[the DTU Arctic study](https://www.mdpi.com/2072-4292/14/9/2236), whose
availability statement identifies GateHouse as its AIS provider without a
downloadable exhaustive reference, and [OpenSAR Insight](https://opensarinsightweb.web.uah.es/dark_vessel.html),
which uses VV/VH. Neither supplied the required HH/HV evidence in this search.

## Synthetic checks

The [replay result](evidence/phase8e_synthetic.json) uses seeds 12–23 and
four orientations. Each row has 12 windows. The pair rows count windows
where a distinct peak matched each member. The last row counts peaks.

| Synthetic case | Original detector | Phase 7.5 | Phase 8C |
|---|---:|---:|---:|
| Both at 6 pixels | 9 | 9 | 9 |
| Both at 10 pixels | 9 | 9 | 9 |
| Both at 15 pixels | 8 | 8 | 8 |
| Both at 20 pixels | 9 | 8 | 8 |
| Weak isolated targets matched | 12 | 12 | 12 |
| Peaks in blank windows | 232 | 0 | 0 |

Both rankings found 94 of 108 injected targets. They missed the weaker
companion in the same 14 pairs. No target distinguished 8C from 7.5. The
original detector found one additional companion at 20 pixels, while
returning 1,462 peaks across the 72 windows against 94 for each ranking.
The original detector has a different workload. These constructed scenes
cannot establish performance at sea or substitute for the independent study.

## Verification and replay

Use the existing frozen 8B/8D environment with NumPy 2.5.4 and SciPy 1.18.1.
The seal covers the old protocol, new code, sampling rules, analysis,
review procedure and discovery receipts. Do not regenerate it to fix
a mismatch. Any design revision needs a new version before new observations.

```powershell
python -B -m agents.phase8e verify
python -B -m agents.phase8e discovery
python -B -m agents.phase8e_stress
$tests = Get-ChildItem tests/unit/test_phase8*.py
python -B -m pytest -q $tests.FullName
```

The integration test reserves nine synthetic windows, stages both copies,
feeds scripted responses to two offline reader processes, verifies both
passes and replays the score. This checks data handling. It cannot measure
reader judgment or establish isolation on an actual review station.

The following additional checks use the local legacy public cache. The
first reads only metadata. The second rebuilds five previously exposed
Labrador windows from the original HH/HV archive, checks calibration and
requires exact equality with all five saved Phase 5 arrays. These windows
never enter the 8E comparison.

```powershell
python -B -m agents.phase8e_screen --verify
python -B -m agents.phase8e legacy-check
```

The optional `python -B -m agents.phase8e_encounter` contacts public catalogue
APIs and checks the result against the initial receipt. Changes in archive
coverage or campaign indexing can cause drift. Preserve the old receipt.

## Case selection

Real intake is rooted at `G:\My Drive\TritonEye Dataset\phase8e` on Windows.
The program has no local fallback for new study imagery. Public references,
the relevant catalogue metadata and provider listings must be staged first.
Preflight also needs the existing private reservation inventory, including
`data/research/targeted_passes_v010_01/priors.json`, and the V7 and V8
rosters on Drive. A clean checkout alone supports the protocol check,
discovery summary, synthetic replay and unit tests.
Use only sources with permission for the intended use. Check the underlying
documents and timestamps before reservation. The program verifies consistency
and byte identity. It cannot establish that the observer's interpretation,
the claimed licensing or a source's independence is correct.

The [intake code](../agents/phase8e_cohort.py) accepts a private `intake.json`.
[The integration fixture](../tests/unit/test_phase8e.py) shows the shape
using synthetic IDs. Its test coordinates, sources and attestations are
invalid for real use.

| Field | Content |
|---|---|
| `schema`, `selection_before_pixels` | `phase8e.intake.v1` and true. Do not inspect amplitudes or rankings to select cases. |
| `sources` | Object keyed by opaque filename under `sources/`. Each record contains `url` (public HTTPS), `public` true, `licence` and `sha256`. Include underlying reference, environment and clearance evidence. |
| `passes[]` | One original Sentinel-1 IW GRDH HH/HV pass with its existing Phase 8A-style `candidate`, `listing_sha256`, stable `vessel` and `voyage` keys, `clearance` source key and `windows`. Retain prior voyage identifiers for exclusion. |
| `candidate` | Original catalogue record under `catalogue_record`, `product_name`, `product_id`, `acquisition_group`, `classification` equal to interior, `polarization` equal to HH/HV, and start, midpoint and end in `start_utc`, `midpoint_utc`, `end_utc`. |
| `windows[]` | `window` is native [left, top, 512, 512]. Supply `center_lon_lat`, `kind`, `targets` in local [x, y] pixels, `target_hulls` in the same order, `references` and `environment`. |
| `environment` | `ice` is a boolean from mapped ice near the window. Use the same 6 km context as 8D. Document shore distance `shore_m`, significant wave height `wave_m` and the `ice_source`, `coast_source`, `rough_source` keys. Unknown coverage cannot stand for clear conditions. |
| `references[]` | Each item supplies `role`, `source`, `method`, `at_utc` during acquisition, independent evidence flag `independent` true and a nonempty `basis` describing timeliness, motion correction and uncertainty where applicable. |

Every pass has one focal window. Use stable, distinct identities and keep
both members of a pair in the primary vessel's cluster. No member may join
a second cluster. Check that each hull and voyage key has identical spelling
and capitalization throughout the intake before reservation. The scorer
groups hulls by exact key. All documented target centers must be in 30–481 inclusive
on both axes. Position records use `role=position`, the matching `hull` and
`xy`, and positive `uncertainty_m` at most 100. Position evidence comes
from `primary_navigation`, `optical` or `independent_radar`. Use the
motion-compensated location at the observation time on the sensor grid.

- **pair** requires two synchronized positions on distinct hulls. Separation is
  at most 20 pixels, greater than the sum of position uncertainties after
  conversion to metres. Timestamps may differ by at most one second.
  Optional `weaker_index` (0 or 1) needs a separate `weakness_source`.
  Otherwise report the second member without assigning relative strength.
- **weak** requires one position and a separate `weak_isolated` record
  from `independent_radar` or `adjudicated_survey`. Document both isolation and
  weak response independently of the candidate rankings.
- **control** requires an `exhaustive_empty` record from `exhaustive_optical`
  or `adjudicated_survey`. Require complete spatial and temporal
  support before using this category. AIS silence cannot qualify.
- **background** has no asserted targets or reference records. It contributes
  to review burden and remains unverified. Control and background arrays
  for targets and hulls are empty.

The study requires at least five primary hulls and five voyages, at least
ten documented targets, all three evidence types and at most 99 windows.
Centers have at least 7 km separation in a pass and 50 km across new passes.
The V7/V8 center exclusion exceeds 50 km. Check near-coast (<4 km), rough
water (significant wave height ≥2.5 m) and ice separately. Each factor must
vary in at least one acquisition while the other two flags match. These are
minimum contrasts. They do not give a full factorial design or guarantee power.

## Reserve, build and score

Stage the original provider `listing.json` in
`archive/<acquisition_group>/<product_id>/`. Check its digest against
the pass. Use its six original files under `measurement/`, `annotation/`
and `annotation/calibration/` for materialization. No download, fallback
polarization, resampling or imputation occurs in these commands.

```powershell
$root = 'G:\My Drive\TritonEye Dataset\phase8e'
$check = python -B -m agents.phase8e preflight | ConvertFrom-Json
$check
```

Inspect the evidence and omissions. A nonempty `missing` list prevents
reservation. Store the printed digest separately. Reservation fixes the input
and anonymous order before any measurement read. Preserve the first attempt.

```powershell
$roster = python -B -m agents.phase8e reserve --intake $check.intake
$manifest = python -B -m agents.phase8e build --roster $roster
python -B -m agents.phase8e check --roster $roster
```

Retain both digests outside the reviewer copies. Follow [the two-reader
procedure](PHASE8E_REVIEW.md). The operator must provision and verify
separate OS isolation. The CLI audits disclosures and repeatable numerical
coverage. It cannot prove attention, external isolation or independence.
Only after both first returns and explicit acceptance of the exact audit
should the operator run the following command.

```powershell
python -B -m agents.phase8e score --roster $roster --manifest $manifest
```

The private `agreement.json` contains per-case results and must stay on
Drive. Repeating the same score checks for identical output. Keep all
imagery, rosters, positions, review text, transcripts and audit decisions private.

## How the comparison works

The [scorer](../agents/phase8e_score.py) compares the original detector,
7.5 and 8C using distinct one-to-one matches within 10 pixels. The two
rankings must have equal per-window budgets. Each reader's provisional
objects are matched separately from the independent position references.
The two reader streams are also matched to each other, with spatial Dice,
classification agreement, unmatched counts and a class cross-tabulation.

For chance overlap, the scorer clips each 10-pixel disc to the 452×452
support lattice and counts the union once. It multiplies the covered fraction
by the number of targets in that window and sums across windows, separately
for each reviewer and for documented targets. This uniform-location estimate
ignores competition and object clustering. Results include the ice stratum
and each combination of the three context flags within a pass.

Compare documented matches gained and lost by 8C relative to 7.5.
Aggregate within each pass, then average within each primary hull. Fewer
than 10 discordant members or five hulls with nonzero means gives an
inconclusive result. The one-sided exact sign test assumes independent,
symmetric hull signs. At p ≤ 0.05, a positive pooled net gain must survive
the additional safeguards in the [protocol](evidence/phase8e_preregistration.json),
including a positive average after omitting any hull. The best possible
outcome is eligibility for independent replication. This study never
authorizes model promotion or regional precision, recall or false-alarm claims.
