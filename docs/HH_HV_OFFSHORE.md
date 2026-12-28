# Independent coverage of offshore HH/HV candidates

12 December 2026 · [Aggregate result](evidence/hh_hv_offshore_20261212.json) · [Implementation](../agents/hh_hv_offshore.py)

**All 134 offshore candidates remain unresolved.** The eight development
windows came from the [native replay](POLARIZATION.md). They were selected
before the observation check, so a missing observation cannot remove a
candidate from the denominator of this coverage audit. This study uses
the original peaks, irrespective of later shoreline filtering.

| Independent observation availability | Windows | Candidates | Outcome |
| --- | ---: | ---: | --- |
| No coincident source in the frozen inventory | 6 | 73 | Unknown |
| Daily AIS dated 1 January 2025 | 1 | 15 | 49,933 time-local records, zero in the NL study area |
| Daily AIS dated 6 January 2025 | 1 | 46 | 48,424 time-local records, zero in the NL study area |

The two daily archives contained 13,790,395 records in total. Of those,
98,357 fell within the two image windows extended by five minutes on
both sides. No local receiver file matched any of the eight dates.
The [seven PANGAEA one-second tracks](NAVIGATION_MOTION.md) and
[five Amundsen intervals](POLARIZATION.md#independent-track-check) all
fell outside the relevant times. Those temporal exclusions apply only
to the cached files. No candidate had a usable independent track.

## Method and limitations

- Verify the development result and private evidence hashes, the original
  release, annotation bytes and study polygon. Use the native peak offsets,
  Sentinel-1 annotation grid and per-line azimuth clock. Decline extrapolation
  beyond either grid.
- Check the pinned PANGAEA ZIP files and use their audited start times
  and one-second counts. Check the Amundsen CSV bytes and their first and
  last sample times. A new overlap requires direct fix review before reuse.
- Read the two complete uncompressed historical AIS files, validating
  their local SHA-256 digests. Only time, position and a transmitter token
  enter the screen. The fields match the [NOAA 2025 AIS dictionary](https://coast.noaa.gov/data/marinecadastre/ais/data-dictionary.pdf#page=2).
  Interpret `base_date_time` as UTC. The original publisher checksums and
  retrieval receipts are unavailable. Treat these files as coverage
  diagnostics only. [AccessAIS](https://coast.noaa.gov/accessais/) describes
  its focus on US coastal waters. It cannot establish complete NL coverage.
- Compare positions to each peak within 300 seconds, including fixes just
  outside the study polygon. The broad search radius is 6 km plus 30 m/s
  times the absolute time offset. These are heuristic allowances for
  apparent radar displacement and vessel movement. They have no calibrated
  confidence level. Require same-token observations on both sides of
  the peak time. Reject contradictory positions at the same time and
  implausible speeds. Competing brackets need independent review.
- No track qualified for a Doppler correction. A future nearby track
  would require confirmed timing, direct source quality, orbit-based motion
  estimation, plausible alternative reflectors and blinded adjudication.
  A supported position by itself would establish neither identity nor
  a complete inventory of visible vessels.

The run contributes zero verified positives and zero verified negatives.
Precision and recall remain undefined. No operational thresholds changed.
This report excludes new navigation-led acquisitions such as M184.

## Reproduction

Use the cached development inputs, navigation archives and Amundsen CSVs
from the linked studies. Daily files are stored under
`data/raw/ais-YYYY-MM-DD/ais-YYYY-MM-DD`. The pinned file sizes and hashes
are in the implementation. No new downloads occur. The initial run creates
content-addressed outputs beneath `data/public_navigation/hh_offshore/`.
Only the aggregate result belongs in version control.

```sh
python -m agents.hh_hv_offshore
python -m agents.hh_hv_offshore --verify docs/evidence/hh_hv_offshore_20261212.json
python -m pytest -q tests/unit/test_hh_hv_offshore.py
```

The verification command checks both the published summary and the private
record against a fresh calculation. Unit tests use synthetic observations
and the public reports. The [Sentinel-1, PANGAEA and Amundsen credits](POLARIZATION.md#attribution)
and the [voyage-specific data citations](NAVIGATION_MOTION.md#attribution)
apply to this derived coverage audit.
