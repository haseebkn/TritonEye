# HH/HV candidate precision and recall

**Precision and recall remain unmeasured.** The [12 December 2026
report](evidence/hh_hv_metrics_20261212.json) records an abstention. The
[shoreline filter](HH_HV_SHORELINE.md) reduced the validation review queue
from 1,581 to 91 candidates. We cannot infer how many of the 1,490
withheld returns were vessels.

The [returned blind review](HH_HV_BLIND_REVIEW.md) compares provisional
AI annotations with both detector stages. It found two probable berth
returns withheld by the land mask. The review is ineligible for accuracy
scoring. Keep its outputs separate from any fresh blind handoff.

## Why the evaluation stopped

The [development replay](POLARIZATION.md) contains 16 windows. The eight
validation windows come from four acquisitions over two geographic groups.
Their 21 existing annotations and context samples are all ignored for
accuracy. The [admission register](LABEL_ADMISSION.md) confirms that none
of these windows has verified exhaustive labels. An isolated public ship
track can corroborate a particular return. It cannot establish the number
of vessels missed across these images or classify every unmatched return.
The earlier [Statoil task](STATOIL_BASELINE.md) evaluates preselected chips,
which cannot supply the missing detection denominators.

The [evaluator](../agents/hh_hv_metrics.py) reads the published metadata
without opening any test imagery. Use the first command for a public replay.
The second also checks both local candidate archives and their pairing.

```sh
python -m agents.hh_hv_metrics --verify docs/evidence/hh_hv_metrics_20261212.json
python -m agents.hh_hv_metrics --local --verify docs/evidence/hh_hv_metrics_20261212.json
python -m pytest -q tests/unit/test_hh_hv_metrics.py
```

## Prediction-blind review pack

The [pack builder](../agents/hh_hv_review_pack.py) created
`data/public_navigation/hh_review/validation_v1/`. It contains only eight
unchanged validation GeoTIFFs, a blank `template.json` and a checksum
`manifest.json`. Each 512 by 512 image stores HH then HV in sigma-nought
dB. Both TIFF directories were checked for unexpected tags. Text fields
contain only the reference system, nodata value and band descriptions.
The manifest SHA-256 is
`da481aea22361091a80bf6755a6f2d0187da100ce5d01cd58c908494d9323176`.

Use the first command only for a fresh local pack. The second checks both
the original images and the exact pack contents. Keep review outputs,
viewer sidecars and working copies outside this directory. Give reviewers
only the pack, since other project reports reveal counts and decisions.

```sh
python -m agents.hh_hv_review_pack
python -m agents.hh_hv_review_pack --verify
```

## What a future independent release needs

A blank inventory is available without locations of predicted candidates,
filter decisions or earlier labels. It references the [original
images](../datasets/hh_hv_transfer/v0.1.0/collection.json) by checksum.

```sh
python -m agents.hh_hv_metrics --template data/public_navigation/hh_review/template.json
```

1. Preserve the template and prepare a separate versioned review. Record
   the source, licence, original annotator, distinct independent reviewer,
   qualifications and evidence of a review blind to predictions. Only a
   completed, independently approved accuracy release qualifies. The
   evaluator checks declarations and digests. It cannot authenticate a
   reviewer or verify their expertise.
2. Review both bands over all eight validation windows. For each, document
   every vessel centre as an integer `[x, y]` in `vessels`. Coordinates use
   zero-based column and row indices in the original 512 by 512 window.
   Use centres from 30 through 481 inclusive on each axis. This leaves
   1,634,432 supported pixels across the eight windows. Both the original
   and filtered arms include coastal vessels in the denominator.
3. Require complete coverage and zero unresolved objects in each window.
   A zero-vessel list needs affirmative independent confirmation with
   `verified_empty` set to true. A nonempty list requires false. Never
   infer an empty window from missing AIS data. Preserve the original
   annotations, ignore masks and train, validation and test roles.
4. Verify the separately published SHA-256 of the review file before using
   it. The following command requires the original local candidate archives.

```sh
python -m agents.hh_hv_metrics --review data/public_navigation/hh_review/review.json --review-sha256 EXPECTED_SHA256
```

## Scoring protocol

The two arms share the same peaks and reviewed support. Within each window
the assignment maximizes the number of one-to-one pairs, then minimizes
total Euclidean distance. The fixed inclusive radius is ten native pixels,
about 100 m at nominal sampling. This analysis choice follows the scale
of the [coastal benchmark](../agents/coastal_benchmark.py). It describes
pixel separation and carries no calibrated position-error guarantee.

Each pair contributes one true positive. Extra predictions count as false
positives and unpaired vessels as false negatives. Both arms pool counts
across windows before dividing. Precision divides true positives by
predictions. Recall divides true positives by reviewed vessels. Empty
denominators return null. The paired comparison reports the net change
in missed vessels after filtering and the number of candidates with
competing matches.

Breakdowns cover coastal versus offshore windows, geographic group, epoch,
platform and relative orbit. Exact 95% binomial intervals condition on
independent trials. Repeated passes, shared geography and clustered returns
limit that interpretation. This is a development study with previous
exposure to aggregate counts. Even a successful review cannot authorize
operational alerts or model promotion.
