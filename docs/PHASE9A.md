# Phase 9A · A shorter HH/HV review list

30 December 2026 · [Ranking code](../agents/phase9a.py) ·
[Development replay](../agents/phase9a_replay.py) ·
[Aggregate counts and hashes](evidence/phase9a_development.json) ·
[Phase 9B test plan](PHASE9B.md)

**Phase 7.5 remains the reference.** Phase 9A supplies a second list for
research. A reviewer can still find every original peak, including weaker
single-band returns and deferred candidates. The operational pipeline,
detector settings, shoreline policy, reservations and labels are unchanged.

## Which candidates make the shorter list?

The fixed rule `phase9a.dual_hh3.v1` takes a subset of the existing ranking.

1. Run [Phase 7.5](../agents/phase75.py) once on a native 512 × 512 window
   of calibrated sigma-zero in dB, HH first and HV second. Both channels
   must be finite and above −60 dB throughout. Only pixel centres 30 through
   481 on each axis have complete support.
2. Require `reason == "dual"`. At the **same component peak**, HH and HV
   must both trigger the [frozen detector](../configs/candidates/hh_hv_local_contrast_v010.json)
   (at least 8 and 6 dB respectively). Adjacent single-band triggers do
   not suffice.
3. Convert HH samples to float64 linear power with `10 ** (dB / 10)`.
   Centre a 61 × 61 square on the peak and exclude the middle 11 × 11.
   Cap the remaining 3,600 samples at their 99th percentile using NumPy's
   linear interpolation. Let B be their arithmetic mean after capping and
   C the uncapped mean power of the central 3 × 3 pixels.
4. Keep the peak only when `10 * log10(C / B) > 8.293354823142675` dB.
   Equality fails. Preserve the Phase 7.5 order. There is no extra
   suppression, shore filter or per-image adjustment.

The cutoff is the maximum across **all 964 raw peaks** in the 117
[Phase 7](PHASE7.md) water-sampled windows, including deferred peaks.
Those windows had water at nine sampled locations. They may contain
ships, land or ice. None of the 964 peaks triggered both channels, so
this sample alone cannot show the benefit of the extra HH requirement.
The three mixed windows did not set the cutoff.

## What the replay shows

The full Phase 7.5 ranking reproduced its [published digest](evidence/phase75.json)
across all 120 development windows. Each row below counts candidate peaks.
The last row is a subset of the preceding row.

| Development windows | Raw | Phase 7.5 priority | Both bands | Phase 9A strict |
| --- | ---: | ---: | ---: | ---: |
| 117 water-sampled | 964 | 564 | 0 | 0 |
| 3 mixed shoreline, all surfaces | 1,138 | 333 | 76 | 34 |
| Same 3, mapped water only | 89 | 26 | 10 | 5 |

The water subset uses Phase 7's stored shoreline classification at each
peak. Of 34 strict peaks, 29 fell on mapped land.
Use the surface field when counting water candidates.

**Trade-off.** Both possible vessels in the [Phase 7 review](PHASE7.md)
triggered in HH alone. Phase 9A omits both. Neither was independently
confirmed. A shorter list does not establish improved accuracy.

In additional offline checks, a strict peak was within 100 m of the
forecast position on all 29 previously scored [Arctic research-ship
passes](PHASE8F_RESULTS.md). In four previously examined
[Labrador winter windows](PHASE8G_D.md), 31 of 745 priority candidates
remained across all surfaces. These crops informed development. They
cannot test generalization or establish vessel identity, regional recall
or false-alarm density. The original Phase 8F statistical result belongs
to Phase 7.5 alone.

## Use and verification

For an already authorized in-memory array, the API returns both ordered
lists in zero-based `[x, y]` window coordinates, the unmodified reference
result, and one diagnostic row per raw peak.

```python
from agents.phase9a import rank

result = rank(sigma0_db, polarizations=("HH", "HV"))
priority = result["priority_xy"]
strict = result["strict_xy"]
```

The offline replay requires the original Phase 7 local caches, NumPy
2.5.4 and SciPy 1.18.1 for exact reproduction. It reads only the indexed
development images, checks their hashes, matches the entire reference
ranking and rechecks the calibration maximum. A mismatch stops the replay.

```sh
python -m agents.phase9a_replay --build
python -m agents.phase9a_replay --verify
python -m pytest -q tests/unit/test_phase9a.py
```

`--build` writes missing files only. `--verify` compares the private lists
and public receipt byte for byte without writing. The tests use synthetic
data and public receipts. Keep `data/public_navigation/phase9a/lists.json`
private. Its `windows` keys are Phase 7 file hashes. Each entry contains
both lists and the reason, HH contrast, strict flag and surface for every
peak. Empty lists are explicit. No label, split, model or alert is created.

Contains modified Copernicus Sentinel data 2022–23. Shoreline data
© OpenStreetMap contributors under ODbL. See [Phase 7](PHASE7.md) for provenance.
