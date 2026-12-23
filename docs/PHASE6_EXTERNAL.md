# External VV/VH positive controls

13 December 2026 · [Evidence](evidence/phase6_external.json) · [Runner](../agents/phase6_external.py) · [Local pilot](PHASE6.md)

The frozen baseline proposed 22 centres on 14 ship-centred chips. All 14
publisher centres had a proposal within 10 pixels. Nearest distances
ranged from 1 to 9 pixels. Five chips produced multiple proposals.
After pairing the nearest proposal, five of the eight others were also
within 10 pixels. The remaining distances were 11.31, 12.73 and 24.33
pixels. Multiple peaks from one vessel are plausible. No peak was merged,
discarded or classified as a false alarm.

## Cohort and limits

Use [Embed2Scale S1 single-ship downstream](https://doi.org/10.57967/hf/10683)
at revision f72be474b44c339ef9870f4a2641c99589d7c6b9. Credit Embed2Scale
(CC BY 4.0 for the authors' contributions), Copernicus Sentinel-1 and
Marine Cadastre AIS. See the [dataset card](https://huggingface.co/datasets/embed2scale/S1-single-ship-downstream)
for underlying NOAA, US Coast Guard and AIS terms. No raw images or vessel
identifiers are distributed in the receipt.

Sort the checksum-pinned 2,010 CSV rows by file_name and sample every
150th starting at zero. Retain every selected row. The first chip was
inspected for format before batch evaluation. This is exploratory.
The 14 US samples cover UTM zones 15–19 north and five UTC years
(2020–2024). All timestamps and vessel tokens are distinct. Use the
original filename for lookup and the Unix timestamp for year. See the
[metadata audit](POLARIZATION.md) for filename date discrepancies.
The coordinate bounds exclude the Newfoundland sites. Shared acquisition
lineage cannot be ruled out from timestamps alone. Keep these chips outside
all local splits and training. No test imagery was accessed.

The reader accepts only the pinned publisher bytes in this run. All 14
files are uncompressed interleaved float64 VV/VH GeoTIFFs with 10 m
pixels. The WGS84 UTM affine check gives a maximum deviation of 0.5453
pixels from the declared pixel centre. This validates indexing only.
Interpret the supplied values as dB for this experiment. Independent
sigma-nought calibration and processing equivalence remain unverified.
Use the unchanged dual-band rule on 264 × 264 chips, excluding the
30-pixel margin on every side, with no padding or resampling.

The per-chip VV and VH 95th–5th percentile spreads exclude a 30-pixel
radius around the reference within support. Sample seven has a VH spread
of 22.23 dB. This measures background variation and cannot identify its
cause. The separate synthetic regressions exercise speckle, periodic
swell, one-band spikes and a compact two-band artifact. They cannot
establish real-world false alarm rates.

## Replay

```sh
python -m agents.phase6_external --download --verify docs/evidence/phase6_external.json
python -m agents.phase6_external --verify docs/evidence/phase6_external.json
python -m pytest -q tests/unit/test_phase6_external.py
```

The first command fills missing cache entries over HTTPS with SHA-256
verification. The second is offline. The local run used browser downloads
and verified imports because direct DNS was unavailable.

## Decision

This positive-only sample cannot measure regional precision, recall, F1
or false alarms per square kilometre. No verified empty scenes were found.
Require independent exhaustive annotations on representative public scenes,
including explicit empty supports and rough-water examples, before scoring.
Freeze any proposed duplicate suppression on separate development data
before a fresh evaluation. Keep these exploratory chips out of that evaluation.
