# What the blind HH/HV review found

12 December 2026 · [Aggregate comparison](evidence/hh_hv_review_audit_20261212.json) · [Accuracy requirements](HH_HV_METRICS.md)

**Two probable berth returns line up with the raw detector. Both disappear
from the open-water queue.** The strongest next experiment is a separate
harbour review path that preserves these cases without loosening the
open-water screen. No detector settings, labels or alerts changed.

## Agreement on the same eight windows

The returned review has 640 objects. The original scoring area contains
545, including seven vessel hypotheses and nine uncertain returns. The
20 flagged cases also include four low-priority follow-ups classified as
something else. One more flagged case lies outside the scoring area.

| Claude's provisional class | Reviewed inside area | Paired before filter | Paired after filter |
| --- | ---: | ---: | ---: |
| Probable vessel | 2 | 2 | 0 |
| Possible vessel | 5 | 3 | 3 |
| Uncertain | 9 | 5 | 3 |
| Coastal clutter | 339 | 182 | 0 |
| Fixed infrastructure | 6 | 5 | 0 |
| Ice or natural radar return | 4 | 1 | 1 |
| Speckle or imaging artifact | 180 | 78 | 73 |
| **Total reviewed / paired** | **545** | **276** | **80** |
| TritonEye peaks without a pairing | — | 1,305 | 11 |
| **All TritonEye peaks** | — | **1,581** | **91** |

Each image is matched separately. All classes compete on equal terms.
The [existing assignment](../agents/hh_hv_metrics.py) maximizes one-to-one
pairs within ten native pixels and minimizes their total distance. The
centre uses the original integer column and row. The same probable,
possible and uncertain counts hold at three pixels. Raw coastal clutter
pairings fall from 182 to 24 at the tighter radius. The dense coastal
returns make some wider matches ambiguous. Of the 11 retained peaks without
a pairing, nine have no nearby object and two compete for an object
assigned elsewhere.

**These counts measure spatial overlap only.** Claude reported no exhaustive
windows, no independent reviewer and no verified empty windows. Both
pipelines see the same radar pixels. Neither agreement nor disagreement
establishes a vessel, and unpaired peaks have no negative label. The
[accuracy evaluator](HH_HV_METRICS.md) still abstains. These eight
development-validation images should now be treated as explored data when
designing changes. Reserve fresh imagery for a future evaluation.

## Seven cases to inspect first

| Object | Distance to assigned raw peak | Decision |
| --- | ---: | --- |
| SWN-WC-023 | 0 px | All six nearby peaks mapped to land |
| SWN-SC-041 | 2.83 px | Both nearby peaks mapped to land |
| STL-SC-108 | No pair | Nearest raw peak 18.97 px away |
| STL-SC-043 | No pair | Nearest raw peak 22.36 px away |
| SWN-SC-058 | 1 px | Kept |
| SWN-SO-014 | 2 px | Kept |
| STL-SO-022 | 1 px | Kept |

**Port aux Basques.** Both probable cases are medium-confidence visual
overrides of Claude's initial uncertain classification. The same site's
winter and summer acquisitions are 541 days apart. After accounting for
the roughly 12.5-pixel horizontal shift, both marks show strong changes
in both bands. The [Canadian Hydrographic Service sailing directions,
chapter 5, paragraphs 142–143](https://publications.gc.ca/collections/collection_2025/mpo-dfo/Fs74-45-2025-6-eng.pdf#page=86)
describe the ferry wharves. That makes a berthed vessel plausible.
Wharf structures and other changes remain possible. No public record found
confirms occupancy at either overpass. Keep these returns available for
harbour review, separate from offshore detections.

**St. Lewis.** The two unpaired possible objects failed before shoreline
screening. TritonEye measures contrast against mean linear power in a
61 × 61 ring with the central 11 × 11 excluded. The cutoffs are 8 dB HH
and 6 dB HV. At the brightest pixel in each band, changing only the ring
statistic gives the following exploratory comparison.

| Object | Frozen HH / HV contrast (dB) | Median background HH / HV contrast (dB) |
| --- | ---: | ---: |
| STL-SC-043 | 1.17 / 2.74 | 9.15 / 8.41 |
| STL-SC-108 | 4.36 / 0.70 | 10.81 / 4.86 |

The brighter parts of a mixed coastal background can raise the mean.
A robust estimate merits a controlled trial using separate data. These
numbers do not simulate component merging, false alarms or a new filter.
Both centres fall inside the existing coastal exclusion zone, so changing
the background alone would still leave a shoreline decision to resolve.

**Open water.** All 73 retained overlaps classified as speckle use
Claude's automatic R5d rule. Treat that group as an audit sample.
Fifty-five of those 73 overlaps are single-pixel components. A blanket
size cutoff would also discard SWN-SO-014 and STL-SO-022. All three
retained possible cases triggered only in HV at the assigned peak.
Review weak HV-only peaks separately before changing thresholds.

## Public checks and limitations

Centres were projected using the original Sentinel-1 annotation and
window offsets. Claude's rounded latitude and longitude are approximate.
A post-review check used a 20 m search around three seasonal aids at
Fox Harbour. The [July 2024 list, page 88](https://publications.gc.ca/collections/collection_2024/mpo-dfo/Fs151-6-1-2024-07-eng.pdf#page=88)
and [Canadian Coast Guard entries 276.3–276.5](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl26999-en)
give the following alternatives in the July 2026 St. Lewis image.

| Object | Provisional class | Nearest aid | Approximate separation |
| --- | --- | --- | ---: |
| STL-SC-068 | Uncertain | NF3 | 5.8 m |
| STL-SC-103 | Uncertain | NF1 | 11.4 m |
| STL-SC-102 | Speckle or imaging artifact | NF2 | 18.4 m |

The third case was outside Claude's follow-up list. The distances compare
nominal positions. No deployment record or field observation establishes
what caused the returns. See the [offshore observation audit](HH_HV_OFFSHORE.md)
for timing and coverage gaps. No available time-matched observation
confirmed any of the seven vessel hypotheses.

## Reproduce locally

The [comparison code](../agents/hh_hv_review_audit.py) pins the six
returned files, checks the archive CRC, the original TIFFs, blank template
and manifest, and verifies the review inventory against the released
collection. The collection seal is the SHA-256 of the original bytes of
`datasets/hh_hv_transfer/v0.1.0/seal.json`. The blind pack did not contain
that file. Claude reported seeing the project blueprint, with no predictions.
Blindness is self-reported. The 15 changes from automatic to final class
are part of the supplied review. The comparison does not execute its script.

The eight calibrated arrays match the frozen digests. All 1,280 reported
band peaks occur inside their supplied boxes within CSV rounding, including
all 14 band maxima for vessel hypotheses. This verifies reported values
against source pixels. It does not validate every segmentation or decision.

Run the following from the repository root with the original imagery,
candidate archives and returned review present.

```sh
python -m agents.hh_hv_review_audit
python -m agents.hh_hv_review_audit --verify docs/evidence/hh_hv_review_audit_20261212.json
python -m agents.hh_hv_case_viewer
python -m pytest -q tests/unit/test_hh_hv_review_audit.py tests/unit/test_hh_hv_case_viewer.py tests/unit/test_hh_hv_metrics.py
```

Open `data/public_navigation/hh_review/comparison_v1/cases.html` offline.
Switch between the two filter stages and hover over either band for
backscatter values. Only the 20 flagged in-area cases appear. Keep the
case data and imagery local. The aggregate above contains no peak locations.

The original submission included a `claude_blind_review` subfolder under
`validation_v1`. Its presence means the directory is no longer blind.
The audit checks each original file separately. The strict fresh-pack
check rejects this extra directory by design. Give any future reviewer
only the original eight TIFFs, template and manifest in a clean folder.

Contains modified Copernicus Sentinel data. Shoreline attribution is
recorded in the [shoreline study](HH_HV_SHORELINE.md).
