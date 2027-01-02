# TritonEye technical explanation and contributions

## Project introduction

TritonEye is an independent Newfoundland and Labrador maritime AI research
prototype. It processes Sentinel-1 VV/VH, runs a pretrained vessel detector,
classifies returns relative to a coastline, and associates eligible targets with
co-temporal AIS using bounded motion and one-to-one assignment. It records
processing failures, uncertainty and provenance, produces analyst reports, and
provides guarded local model promotion, paired shadow inference and rollback.

Its strongest evidence is reproducible SAR/geospatial engineering. Regional
precision, recall, false-alarm density and useful model improvement remain
unmeasured. This is independent research, not an endorsed operational system.

## Why the harbour diagnosis changed

The earlier diagnosis said the coastline closed St. John's harbour. It relied
on manually placed coordinates that were inadequate evidence for that claim.
Comparison with municipal imagery and recorded positions showed the basin and
The Narrows were water. The mechanism was the coastal eligibility policy:
physical water within 300m of shore was withheld from open-water candidacy.
Berthed AIS positions can also lie just inside a reference quay polygon.

The correction was to retain the open harbour, verify sparse imagery controls,
and separate physical land/water classification from operating eligibility.
Coastal detections now remain available for research. CanVec stayed a comparison
source because it missed a quay control; no province-wide replacement was
justified. The [shoreline report](ST_JOHNS_SHORELINE.md) and
[coastal policy](COASTAL_POLICY.md) retain provenance and limitations.

Be able to explain signed shore distance, the source imagery's age, sparse
control coverage, and why an AIS-supported exclusion count cannot establish
false alarms or all missed vessels.

## Why AIS proximity is incomplete evidence

AIS is partial, self-reported supporting data. Reception gaps, stale positions,
receipt versus onboard-fix timing, vessel motion and competing nearby vessels
can affect a match. SAR geolocation and moving-target displacement add further
uncertainty. A nearby SAR return may be a different vessel or another reflector;
an unmatched return may reflect missing AIS coverage.

The 3/3 observation across two physical VV/VH scenes at 500m has a conditional
exact 95% interval of 29.2%–100%. It measures a selected AIS proximity sample.
It does not establish three independently confirmed identities, total vessel
recall, precision or low false positives. Its interval also assumes independent
trials and does not correct scene clustering or selection bias.
See [the result](AIS_SUBSET_RESULT.md) and
[association protocol](TARGET_CORRELATION.md).

Explain one-to-one assignment and abstention, why zero flagged ambiguities is
not zero wrong identities, and how denser AIS plus independently reviewed
matching cases would support a held-out comparison.

## Why the CROMA heads produced thousands of returns

Three frozen-feature heads trained on **one provisional VV/VH positive**.
Unresolved and unlabelled pixels had no training loss; they supplied no legitimate
negative supervision. The loss could decrease by raising positive scores without
learning reliable background rejection. This is a plausible explanation of the
observed behavior, not a completed causal diagnosis across different datasets.

At >0.15, the three heads produced 2,487–2,601 validation returns. Their low
training losses therefore do not establish useful generalization. Those returns
are not counted as known false alarms without complete reviewed labels, and the
heads' scores cannot be ranked against xView3 as calibrated probabilities.
The xView3 experiment only changed one objectness bias: scores increased while
the validation return count stayed at 14. See
[the six fits, controls and failures](DEVELOPMENT_EXPERIMENTS.md).

Explain the frozen encoder versus trained head, which parameter was changed,
the train/validation separation, why identical bias-fit seeds add no uncertainty
estimate, and what legitimate negatives and a useful recall/false-alarm operating
point would add to the next experiment.

## Why AllenAI remains quarantined

Software and dataset licences are distinct. Annotation-specific permission for
the older 2022 database remains unresolved; a newer licensed archive did not
establish permission for those exact NL labels. The clarification request remains
unsent at the owner's instruction.

AI inspection found five provisional source/first-pass consistencies, four
unresolved alignments and fourteen unresolved classes. Original coordinates
stay unchanged and uncertain contexts stay ignored. Twelve unmarked windows
cannot be accepted as complete negative examples. Prior publisher-label exposure
is disclosed; there is no qualified independent reviewer.

Clipped uint8 DN previews lose original amplitude information and cannot serve
directly as native calibrated xView3 input. Replaying 23 native 256px patch
calibrations establishes implementation consistency, not complete 2048px model
contexts or independently confirmed label alignment. Permission, completeness,
alignment, valid native contexts and pretraining overlap all require resolution.
See [the adoption report](ALLENAI_ADOPTION.md).

## Contributions and AI assistance

Haseeb set the Newfoundland and Labrador focus, prioritized reducing false
alarms and made decisions about which experiments to pursue. AI assistants
contributed substantially to code, tests, experiment execution, documentation
and preliminary image interpretation. The project uses upstream xView3 and
CROMA architectures and pretrained weights.

The repository records the experiments and their outputs. Software tests
check pipeline behavior. Establishing vessel accuracy in NL waters still
requires independent expert review of radar imagery and reference labels.
