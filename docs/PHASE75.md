# Phase 7.5 HH/HV research review

The operational pipeline and the Phase 7 generator remain unchanged. This experiment ranks existing peaks. It cannot recover targets missed by the generator. No training, test split access, US pooling or accuracy labels.

## Ranking and replay

The HV background proxy is the tenth percentile of 32 × 32 block means in linear power. It includes sea clutter and instrument noise. There is no instrument-only noise calibration. For each peak use the 61 × 61 ring outside an 11 × 11 guard. Set a threshold at the maximum of the proxy plus 6 dB, the upper-winsorized (99th percentile) local mean plus 6 dB and the local 99th percentile plus 2 dB. Add half the range of four sector medians in dB, capped at 2 dB.

Retain all HH triggers. An HV-only peak needs a margin of at least 4 dB or a nonnegative margin with three pixels above background +3 dB in the 3 × 3 core and mean contrast of at least 3 dB there or 2 dB across 5 × 5. Means use linear power. Rank by evidence category, HV margin and coordinates. These are heuristic review priorities, not calibrated probabilities. Keep deferred records for auditing. The rule uses multiscale support at existing peaks only.

| Development sample | Frozen peaks | Priority | Deferred |
| --- | ---: | ---: | ---: |
| 117 water-sampled windows | 964 | 564 | 400 |
| 3 mixed windows | 1,138 | 333 | 805 |
| 17 V4 windows, included above | 122 | 70 | 52 |

Three mixed windows account for most of the workload reduction. Both exposed V4 possible-vessel centres still pair. The two M184 passes retain unique open-water peaks 52.6 m and 17.9 m from the motion predictions within the prior 100 m gate. They share a vessel and were selected by track. Neither identity nor exhaustive negatives are established. See [replay evidence](evidence/phase75.json).

## Reproduction

Use the repository Python environment with the local verified caches. Omit --verify for initial publication. To rebuild the pack in a new directory substitute build for verify.

```powershell
python -B -m agents.phase75 D:/workspace/SAR-Blind-V4 --verify
python -B -m agents.phase75_collect verify D:/workspace/SAR-Blind-V5
```

The eight V5 images come from non-overlapping areas inside previously read M184 storage tiles. They share acquisition conditions with prior controls. The [receipt](evidence/phase75_blind.json) binds the anonymous manifest and private predictions. Send only the following prompt to a fresh Claude session.

> Work only in D:\workspace\SAR-Blind-V5. Read REVIEW.md and perform the full blind review it specifies. Confirm manifest.json SHA-256 is 9459b8a504453992fe2192016598bc0e7b04694db51cd78f4a3b1deaab95ce8d and verify every listed hash before and after review. Stop if review.json already exists or any input differs. Use a local Python environment only as an interpreter. Do not inspect other project files, prior reviews, predictions or shared notes. Write only review.json in the pack. Report the output SHA-256, coverage, provisional findings and limitations.

After return run `python -B -m agents.phase75_collect compare D:/workspace/SAR-Blind-V5`. This compares provisional centres with each queue. No labels are admitted.

## Additional Labrador pass

The [frozen plan](evidence/phase75_track_plan.json) covers 47 one-second primary fixes from [MSM123](https://doi.org/10.1594/PANGAEA.967498) and a public Sentinel-1 pass on 2 December 2023. The nearest Phase 5 HH development centre is over 330 km away.

**Completed 13 December 2026.** All six original objects now match the archive sizes and single-part ETags. The four XMLs carry the expected mission, orbit 51474, datatake 063678 and polarisation. The forecast was written to the private cache before any amplitude was decoded. It was then replayed byte for byte. The [result](evidence/phase75_track_result.json) shows the following.

| Queue | Peaks | Open water within 100 m | Compensated offset |
| --- | ---: | ---: | ---: |
| Original detector | 9 | 1 | 55.1 m |
| Phase 7.5 priority | 6 | 1 | 55.1 m |

The vessel was effectively stationary at about 0.06 m/s over the primary window. The modelled Doppler displacement is therefore about 3 m. The matched peak is a strong dual-band return, with HH at +5.3 dB σ⁰ and an HV margin of 14.4 dB. The next open-water peak is 1.39 km away. An independent check used its own TIFF decoder, LUT interpolation and geolocation-grid inversion. Calibration agreed within 2.3 × 10⁻⁶ dB. The line and pixel of the forecast agreed within 10⁻⁷ pixels. The HH and HV grids are identical. The 55 m offset is unexplained. Antenna position, hull extent and the zero-height geolocation grid are possible contributors. This pass is a proximity control for one vessel. It does not establish identity or detector accuracy.

Run from the repository with public HTTPS access. The download checks cached objects first and can import original files by name from the supplied directory. Replace download with stage for offline import only.

```powershell
python -B -m agents.phase75_collect download D:/TritonEye/data/public_navigation/phase75/MSM123
python -B -m agents.phase75_track
```

Exit 2 from the track command means incomplete inputs. Then run `python -B -m agents.phase75_track --verify`. The forecast is sealed before reading amplitudes. The comparison uses a descending pass, co-registered bands, guarded offshore crop, public shoreline screening and the original 100 m association rule. A match is evidence of proximity only. Independent acquisitions with reliable positives and exhaustive review remain necessary to assess accuracy.
