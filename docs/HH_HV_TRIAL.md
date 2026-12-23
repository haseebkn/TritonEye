# HH/HV harbour and offshore trial

**Research only, 12 December 2026.** The single-image trial, seasonal
berth check and harbour suppression preserve the original detector and
the open-water policy.
They do not train a model, admit labels or enable operational alerts.
The [second blind review](#second-blind-review) has been reconciled
against predictions frozen before the review. The two crops are now
exposed for development. Neither is an untouched test set.

## What changed

1. **Harbour review.** A return near shore needs local support in both
   bands, at least two supported samples in one band, a maximum bounding
   dimension of 75 pixels and either a multi-pixel component or strong
   dual-band evidence. Water inside the existing 300 m buffer can enter
   this queue. On mapped land at least two of eight surrounding probes
   must be water. Probe radius is about 10 samples, extended to 20 for
   components of at least 25 samples with at least five supported core
   samples per band. This is a waterfront proxy. It does not delineate
   navigable berths. The separate seasonal check is described below.
2. **Adaptive background.** The [second detector](../agents/hh_hv_adaptive.py)
   uses the same full 61 by 61 reference square with an 11 by 11 guard,
   the same 8 dB HH and 6 dB HV thresholds and eight-connected grouping.
   Per band, when the arithmetic and geometric mean powers differ by
   at least 3 dB, use the exact median in dB. Preserve all frozen peaks.
   An adaptive peak within two pixels of a frozen peak is recorded against
   that nearest original, with ties settled in original order. Keep the
   remainder as additional peaks. One object can still produce several peaks.
3. **Sea clutter.** [Local evidence](../agents/hh_hv_clutter.py) compares
   a 3 by 3 core with 840 surrounding samples, using empirical quantiles,
   contrast, repeated spikes, cross-band support and variation across
   four sectors. Unreliable contexts abstain from clutter rejection.
   On open water, weak single-band singletons that pass only through
   spatial support can also enter the clutter queue if the margin is at
   most 1 dB, sector variation at most 3 dB and at least four core pixels
   respond. Adjacent samples can be correlated. Small vessels can also
   satisfy this rule. Every peak remains available for audit.
4. **Charted aids.** The [pinned inventory](HH_HV_AIDS.md) covers 38 buoys
   and 21 lights in five selected areas. A hit within 20 m is set aside
   for review. The existing fixed-installation screen takes precedence.
   Positions and schedules do not verify historical presence.
5. **Fresh review.** Two native 512 by 512 HH/HV crops were selected
   before decoding. [Source receipts and frozen results](evidence/hh_hv_trial_fresh_20261212.json)
   include product IDs, calibration summaries, spatial guards, input
   hashes and the prediction digest. The anonymous folder contains only
   arrays, paired previews, instructions and a manifest. Keep project
   files, this page, source coordinates and all predictions away from
   the reviewer.

## Previously reviewed development windows

The [eight-window replay](evidence/hh_hv_trial_20261212.json) exactly
reproduced the frozen candidate lists and image hashes. It added 466
adaptive peaks to 1,581 originals. Of the 2,047 retained records, 139
entered harbour review, 40 entered open-water review, 253 were tagged
as likely clutter, four were near charted aids and 1,611 were withheld.
There were 91 open-water peaks under the earlier policy. **The new
shortlist grew to 179** because it deliberately includes waterfront
returns. A smaller open-water queue does not guarantee better precision.

These counts compare with the [original provisional review](HH_HV_BLIND_REVIEW.md).
They use one-to-one matching across all classes at a ten-pixel radius.
The JSON also reports three-pixel sensitivity. Each row is matched
separately, so pairs can change when the population changes.

| Population | Peaks | Probable | Possible | Uncertain | Speckle or artifact | Coastal clutter |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen raw | 1,581 | 2 | 3 | 5 | 78 | 182 |
| Earlier open-water queue | 91 | 0 | 3 | 3 | 73 | 0 |
| Combined raw | 2,047 | 2 | 5 | 7 | 81 | 232 |
| New single-image shortlist | 179 | 1 | 3 | 3 | 29 | 56 |

The table omits other classes and unmatched records. The combined raw
population pairs with all seven provisional vessel-like objects at both
radii. The single-image shortlist drops SWN-WC-023 on mapped land,
STL-SC-108 for insufficient local dual-band support and SWN-SO-014 as
possible sea clutter. It brings STL-SC-043 and SWN-SC-041 into review.
No detector accuracy follows from matching an AI review, especially
after examining those cases during development.

### Seasonal berth check

[Paired change screening](../agents/hh_hv_berth.py) uses only the two
earlier coastal winter/summer pairs. It aligns clipped dual-band images
by normalized correlation over shifts within 24 pixels, checks the
reverse shift and abstains on weak or ambiguous alignment. Among large,
coherent components with at least one water probe and no aid or fixed
installation hit, it compares the central 5 by 5 median with the
brightest 5 by 5 median within three pixels of the aligned position in
each band. Both bands must brighten by at least 6 dB. Seasonal ice,
waterline movement and changes to infrastructure can mimic this signal.

The [seasonal supplement](evidence/hh_hv_berth_20261212.json) aligned
southwest Newfoundland with a 13-pixel horizontal shift. Of nine eligible
checks, two flagged change. SWN-SC-041 was already in harbour review.
SWN-WC-023 had just one water probe and is the sole extra review item.
The two matched the earlier provisional berth positions within three
pixels. St. Lewis aligned but had no eligible extended returns. The fresh
imagery lacks paired seasons, so this supplement does not apply to it.

## Multi-temporal harbour suppression

The [persistence filter](../agents/hh_hv_persistence.py) moves repeat
land returns from the single-image shortlist to a separate review queue.
It compares a coastal pass only with earlier HH/HV acquisitions on
distinct UTC dates covering the same area, relative orbit and direction.
It uses the original peaks and calibrated pixels. Claude annotations
and the seasonal supplement play no part in the decision.

1. Register each pair in both directions with the seasonal alignment
   routine. Keep the candidate if the shifts disagree by more than two
   pixels, the data are incomplete or the alignment is unreliable.
2. Require a unique match in both directions within three pixels.
   All peaks compete, including withheld peaks. Both peaks must be
   harbour candidates on mapped land with at least three component
   pixels, no charted aid or fixed installation hit and at most a
   twofold difference in component size.
3. In each band, require the 5 by 5 median and mean of the brightest
   four samples to agree within 3 dB. Keep any peak or aligned local
   change of at least 6 dB in either direction. Smoothed neighbourhood
   correlation must reach 0.65 in both bands. Every comparable earlier
   date must agree. With no history the shortlist stays unchanged.

The [replay](evidence/hh_hv_persistence_20261212.json) moved **3 of 71**
harbour peaks with earlier coverage to the separate queue. Each summer
pass had just one earlier date.

| Summer pass | Prior pass | Harbour before | Harbour after | Suppressed |
| --- | --- | ---: | ---: | ---: |
| Southwest Newfoundland, 1 July 2026 | 6 January 2025 | 51 | 48 | 3 |
| St. Lewis, 8 July 2026 | 13 January 2025 | 20 | 20 | 0 |

Across the eight development windows the single-image shortlist went
from 179 to 176. All 40 open-water peaks stayed in review. The summer
berth case stayed on the shortlist and the winter berth case remains
in the separate seasonal supplement. All 30 V2 candidates were retained,
including 25 harbour peaks at Argentia, which lacks an earlier pass.
Stationary vessels can also produce repeat returns. These counts measure
review workload and cannot establish infrastructure identity or accuracy.

As a separate check, pairing each shortlist with the first provisional
review at three and ten pixels preserved the probable and possible
vessel matches. None of the three suppressed peaks paired at three
pixels. At ten pixels one paired with coastal clutter and two remained
unpaired. Unpaired peaks have no verified class.

After publishing the development and fresh single-image trials, run
the following commands from the repository root with the original
calibrated development crops available.

```powershell
python -m agents.hh_hv_persistence --publish
python -m agents.hh_hv_persistence --verify
python -m pytest -q tests/unit/test_hh_hv_persistence.py
```

The local file `data/public_navigation/hh_trial/persistence_v1.json`
preserves the original rows in `shortlist` and `suppressed`, with source
indices and per-date reasons in `checks`. The public summary records
counts, registration, thresholds and hashes. Verification recomputes
both files. The [targeted tests](../tests/unit/test_hh_hv_persistence.py)
use synthetic inputs and require no downloads.

## Fresh imagery and blind handoff

Twelve public archive objects totaling 1,958,220,077 bytes matched the
recorded sizes and single-part ETags. Each source also has its own
SHA-256. The closest storage-envelope separation from protected areas
was 26,457 m. These are targeted samples from 2022, new to this study.
The first centre uses the [Argentia terminal coordinates](https://www.marineatlantic.ca/sailing-information/terminals/argentia-nl).
The second uses a separate M184 acquisition selected using public
navigation data. Both choices bias the sample. They cannot estimate
regional traffic, an empty-scene rate or generalization.

| Acquisition | Frozen raw | Adaptive additions | Harbour | Open water | Likely clutter | Charted aid | Withheld |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Argentia, 23 Aug 2022 | 269 | 150 | 25 | 1 | 35 | 1 | 357 |
| Offshore, 30 Aug 2022 | 13 | 0 | 0 | 4 | 9 | 0 | 0 |

The Argentia aid hit was 19.4 m from LL29, the [front range light](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl144-en).
The fresh shortlist consists of 30 review candidates, including one
open-water priority return. The other 402 remain in the audit record.

## Second blind review

**Both the original open-water queue and the updated shortlist retained
the two vessel-like returns.** The offshore peak has supporting navigation
evidence. The Argentia peak is near a charted buoy. These two scenes do
not demonstrate an improvement in recall or identify either reflector.

The 41,756-byte return matched the supplied SHA-256. Rebuilding the six
input files from the source data reproduced the manifest. Both the final
return and its earlier NumPy backup contained 34 distinct objects, 25 in
Argentia and nine offshore. Four centres moved by one pixel in the final
file. No class, confidence or support flag changed. The handoff's reference
to 30 object measurements does not specify a subset. The detector's 30
shortlisted peaks are a separate count.

Seven objects were outside the eligible area, including one uncertain
return. The 27 eligible objects comprised one probable vessel, one possible
vessel, two uncertain returns, three fixed structures, six cases of coastal
clutter and 14 speckle or imaging artifacts. The review reports full
coverage of both images but groups some weak and extended returns. Its
object list is not exhaustive.

| Return | Claude's provisional reading | Frozen match | Updated route |
| --- | --- | --- | --- |
| A02-01, offshore | Probable vessel, medium confidence | 2.236 pixels from the reported centre | Open-water priority |
| A01-01, Argentia | Possible vessel, low confidence | Exact pixel match | Open-water review |
| A01-02 | Uncertain | Outside support | Excluded from comparison |
| A01-03 | Uncertain | No combined peak within 10 pixels | No shortlist match |
| A01-04 | Uncertain | Adaptive addition 1.414 pixels away | Withheld |

The [one-to-one comparison](evidence/hh_hv_trial_return_20261212.json)
matches each population separately against all eligible classes.

| Population | Peaks | Matched within 3 pixels | Matched within 10 pixels |
| --- | ---: | ---: | ---: |
| Frozen raw | 282 | 8 | 11 |
| Earlier open-water queue | 14 | 3 | 3 |
| Combined raw | 432 | 11 | 14 |
| Updated shortlist | 30 | 4 | 5 |

The new open-water queue retained five of the 14 earlier candidates.
Both vessel-like returns stayed in it. The one earlier speckle match
moved to likely clutter. Of the 25 harbour candidates, two matched fixed
infrastructure at both radii. A third matched coastal clutter only at
10 pixels. The remaining 22 harbour and three open-water candidates
had no listed match at 10 pixels. Do not count these as false positives.

### Public observations after review

The [retrospective check](evidence/hh_hv_return_context_20261212.json)
preserves all detector scores, thresholds and assignments.

- **Offshore.** The [M184 one-second public track](https://doi.org/10.1594/PANGAEA.954821)
  supplied 47 fixes for the local radar line time on 30 August 2022.
  The matched peak was 17.1 m from the projected location before motion
  correction and 17.9 m after it. The earlier study's 100 m radius
  contained this peak alone among all 13 raw peaks. At 50, 150 and
  250 m the counts were one, three and three. The same track was used
  to select this crop. This is a targeted location check. The
  [cruise report, page 9](https://www.ldf.uni-hamburg.de/meteor/wochenberichte/wochenberichte-meteor/m181-m190/scr-m184.pdf#page=9)
  lists station M184_97-1 at 09:53 UTC, about 21 minutes after the
  09:32 UTC observation. It supplies no simultaneous second observation.
- **Argentia.** The weak return was 31.0 m from the nominal position of
  [light buoy A10, entry 28](https://www.notmar.gc.ca/publications/list-lights/newfoundland/nl144-en).
  This exceeds the frozen 20 m screening radius. The buoy is a plausible
  alternative. Its actual 2022 position is unverified. Keep this ambiguous
  and evaluate wider advisory distances on new data before changing policy.

[Phase 4](PHASE4.md) checked the weak return and both infrastructure
matches against two later Argentia acquisitions. It also evaluated wider
aid advisory distances. Use new areas selected independently of vessel
tracks for any test of general detection performance.

## Reproduce

Run from the repository in the configured Python environment. The
development replay needs the existing local source cache, pinned
shoreline polygons and previous review. For the fresh run, list the
twelve public URLs, download their original bytes and pass the local
paths to `python -m agents.hh_hv_fresh --import-files`. Browser suffixes
are allowed. Audit refuses missing sources before calibration. The
example uses a fresh directory outside the repository.

```powershell
python -m agents.hh_hv_trial --publish
python -m agents.hh_hv_berth --publish
python -m agents.hh_hv_fresh --urls
python -m agents.hh_hv_fresh --audit
$folder = 'D:/workspace/SAR-Blind-V2'
python -m agents.hh_hv_fresh_pack --release $folder
python -m agents.hh_hv_trial --fresh $folder --publish
```

For another blind reader, use a new folder containing only the original
six inputs. The completed V2 folder also contains the return. The
original local archive at `data/public_navigation/hh_trial/SAR-Blind-V2.zip`
was verified against the six inputs and contains no review. Give only the
clean inputs to a new Claude session. Ask it to follow
`REVIEW.md`, verify the manifest against the digest below, use only
those files and produce `review.json`. A returned JSON file must
remain provisional, include every image and leave verified emptiness
null. If the review is detached, keep the original folder pristine and
pass the separate path as the return argument.

```powershell
$seal = '40c01d636ce49a500735231346e2d6e2b3f036278b8fa12ccacc829524776e8a'
python -m agents.hh_hv_fresh_pack --verify $folder
python -m agents.hh_hv_blind_return $folder --manifest-sha256 $seal
python -m agents.hh_hv_trial --fresh $folder --review "$folder/review.json" --publish
python -m agents.hh_hv_return_context $folder --publish
```

For an existing reviewed folder, skip `--release` and start with
`--verify`. The context command binds this specific comparison and
source receipt. Keep subsequent returns separate. The original V2
review is also archived locally as
`data/public_navigation/hh_trial/claude_review_v2.json`.

Reconciliation checks the stored prediction digest and source receipt
before reading the return. It never executes reviewer code. Partial
or unreadable windows are excluded from pairing. File checks cannot
verify that a reviewer remained blind or found every object. Precision
and recall remain unset until independent, exhaustive labels exist.
