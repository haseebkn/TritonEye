# Phase 8E closure · 28 December 2026

**Closed without a real comparison. No eligible evidence was found.** Phase 7.5
remains the reference ranking. Phase 8C stays experimental, and ranking work is
paused. This is not a finding that the two rankings are equivalent.

## Status at closure

| Item | Result |
|---|---|
| Real windows admitted | 0 |
| Reviews started | 0 |
| Labels admitted, models promoted | 0 |
| Protocol seal | Verified on 28 December 2026 as `2a945adc7a110ff1261a282b7227ccf9ddcc2946314c3dafb4bcb5e5598fe6ad` |

The [public searches](evidence/phase8e_discovery.json) met none of the eight
intake requirements. The frozen code, [protocol](evidence/phase8e_preregistration.json)
and receipts are unchanged, and CI still verifies them.

## Why collecting more data is not the next step

**There is little for 8C to gain.** A ranking only reorders the detector's
candidates. 8C can gain a vessel only when the detector finds it and 7.5 drops it.

| Evidence | Targets | Found by detector | Kept by 7.5 | Room for 8C to gain |
|---|---:|---:|---:|---:|
| [V7](PHASE8B_RESULTS.md) probable and possible vessels | 21 | 21 | 21 | 0 |
| [V8](PHASE8D_RESULTS.md) probable and possible vessels | 7 | 7 | 7 | 0 |
| [Synthetic targets](evidence/phase8e_synthetic.json) | 108 | 95 | 94 | 1 |

The V7 and V8 classes come from provisional reviews, not ground truth. The
protocol needs at least 10 targets on which 7.5 and 8C disagree, spread over at
least five ships. None has been seen so far.

**Close pairs are a weak test of 8C.** Its guard never promotes a candidate
within 20 pixels of a fixed peak. When one ship of a close pair gives a fixed
peak, 8C will rarely be able to add the other.

**The synthetic tie is not evidence of equal performance.** Both rankings
matched 94 of 108 targets because 8C made no swaps in any of the 72 windows. The
two candidate lists were identical, so the test never compared the rankings.
This command reproduces the count without writing anything:

```powershell
$env:PYTHONPATH = 'D:\workspace\triton-phase1-deps\common;D:\workspace\triton-phase1-deps\cp314'
@'
import numpy as np
from agents import phase8b_score, phase8c, phase8d_stress, phase76
windows = swaps = 0
for kind in ("6", "10", "15", "20", "weak", "blank"):
    for seed in range(12, 24):
        image, _ = phase8d_stress.scene(seed, kind)
        image = np.ascontiguousarray(np.rot90(image, seed % 4, axes=(1, 2)))
        q = phase8b_score.queues(phase8c.guarded(phase76.rerank(image)))
        windows += 1
        swaps += len(set(q["priority"]) - set(q["previous"]))
print(windows, "windows,", swaps, "swaps")
'@ | python -B -
```

It prints `72 windows, 0 swaps`.

**The leads would not have filled the cohort.**

- The June 2020 Svalbard pass has no published track for the second ship.
  Polarstern's positions during the pass come entirely from its second-priority
  sensor (47 of 47 seconds), which this project does not accept as primary.
- The 122 Newfoundland passes listed on 28 December 2026 were found from two map
  points. None has a documented ship.

## Reopening

Reopen only as a new, versioned protocol, written before any new image is read.
It should first show real cases where the detector finds a documented vessel and
7.5 drops it. The [known-ship study](PHASE8F.md) will count such cases.

Do not edit or regenerate the Phase 8E seal, reuse its synthetic result as
evidence of equivalence, or treat a missing AIS signal as empty water.
