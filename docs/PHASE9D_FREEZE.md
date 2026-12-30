# Phase 9D · Frozen New England vessel-size sample (Gate 1)

**30 December 2026 · Gate 1 complete. Awaiting separate Gate 2 owner approval
before opening any Sentinel-1 measurement tiles.**

The sample contains **88 windows across 88 distinct AIS transmitters** from
**11 contributing satellite passes** (21 slices), drawn deterministically
from 20 cleared New England HH/HV passes under the [registered protocol](PHASE9D.md).
The protocol text stays unchanged because its LF SHA-256 is bound into this
freeze.

The [aggregate preregistration record](evidence/phase9d_preregistration.json)
identifies the exact plan for Gate 2 owner approval. Its `plan_sha256` digest
is

```text
d1b1e257b28efee5ba31833e338d122937657cf977097c5724fa2dc667da9df3
```

This digest binds the private roster, protocol, analysis code, Phase 9A–9C
commitments, environment, clearance audit, AIS/permit receipts, and planned
storage byte ranges. **No Sentinel-1 radar preview, measurement download,
decode or scoring is authorized.** Phase 7.5 remains the reference, Phase 8G
remains closed, and both existing NL test sets stay sealed.

## Planned sample by reported vessel length

| Reported length bin | Planned windows | Distinct contributing orbits |
| --- | ---: | ---: |
| `5–14 m` (`5to14`) | 20 | 5 |
| `15–24 m` (`15to24`) | 16 | 6 |
| ↳ `5–24 m` roll-up | 36 | 7 |
| `25–49 m` (`25to49`) | 25 | 8 |
| `50–400 m` (`50plus`) | 27 | 10 |
| **All sizes** | **88** | **11** |

- **Transceiver classes:** 45 Class A, 43 Class B.
- **Permit-corroborated sensitivity flag:** 13 corroborated, 75 uncorroborated
  (checked against a private local snapshot of
  [NOAA GARFO 2026 vessel permits](https://apps-garfo.fisheries.noaa.gov/permits/),
  3,877 distinct hulls with numeric length, 3,155 unique normalized names).
  Name matching alone does not prove identity or verified physical hull size.
- **Platforms:** 35 windows on Sentinel-1C, 53 on Sentinel-1D.
- **Subregions:** 32 in South of New England, 2 in Gulf of Maine, 54 in other
  open-box waters (all ≥ 1 km from mapped OSM land and > 20 km from slice
  edges).
- **Seasonality note:** All 20 drawn passes (16 `Apr–Sep`, 4 `Oct–Mar`) were
  acquired and screened with zero technical failures, but all 88 qualifying
  windows came from 11 `Apr–Sep` passes. The 4 `Oct–Mar` passes had roughly
  4× fewer transmitters in the box (403–413 MMSIs each, mostly moored or
  outside the narrower winter swaths), and one `Apr–Sep` pass had a ~6-minute
  NOAA AIS cadence gap across the slice interval; none of the preregistered
  gates was relaxed and no pass was replaced.

## Clearance, 20-pass draw and unopened reserve

- Live Copernicus OData queries (`2025-01-01` through `2026-09-30` UTC over
  `40.1–44.0° N, 73.0–68.0° W`) returned 378 online non-COG IW GRDH HH/HV
  slices across 196 orbits. Of those, 102 covered under 1,000 km² of open US
  water (after the 20 km edge trim) and 5 overlapped prior-use records
  (1 Phase 9B orbit, 3 Phase 9C orbits and 1 orbit in an external archive
  root), leaving **89 cleared orbits** (`72 apr_sep`, `17 oct_mar`; `57 S1C`,
  `32 S1D`).
- Full prior-use checks covered all seven project roots, 1,288 watcher
  records (7 attempted), 91 supplemented restricted folders (65,931 entries,
  0 remaining access gaps) and 393 prior anchors.
- All 20 deterministically drawn passes (`16 apr_sep`, `4 oct_mar`; `11 S1C`,
  `9 S1D`, 20 distinct UTC days) verified clean original SAFE archives and
  HH/HV annotations/calibrations on S3 (`safe_exclusions: {}`).
- **69 cleared orbits remain unopened in reserve** (`56 apr_sep`,
  `13 oct_mar`; digest
  `ff11327353ea7a17b1212e5d6500f27cd34f19b4033b31872ab07ddf0dfd8e44`). No AIS
  or radar data was downloaded for any reserve orbit.

## AIS screening and planned storage reads

- All 20/20 daily NOAA AccessAIS `.csv.zst` archives downloaded and verified
  against `Content-Length` and `Content-MD5` (`5,302,212,111` compressed
  bytes, `178,090,735` rows scanned, `0` failed days). Each archive was
  streamed to a ±300 s padded New England extract (`74,058` rows, `7.20 MB`
  total across 20 extracts) and removed immediately to keep local storage
  bounded.
- Screening produced 139 steady tracks before isolation, 119 after the 1 km /
  ±180 s competitor gate, and 101 at least 1 km from mapped OSM land. Greedy
  canonical-token selection removed 7 repeat transmitters across passes and
  6 within-pass targets ≤ 8 km apart, leaving **88 targets** with zero
  native forecast or storage-radius exclusions.
- Staged metadata comprises 84 XML annotation/calibration files and 210 TIFF
  IFD directory ranges. The proposed Gate 2 acquisition covers **372 unique
  compressed tile ranges** totaling **312,512,460 bytes** (~298.0 MiB), with
  a maximum storage radius of **17,776 m** (≤ 20,000 m). **Zero measurement
  tiles were requested.**

## Verification

Two independent offline replays produced identical private rosters
(`5ac462da9bd3cf756725379135679fb3178930ccf7787193665da3b9f22e92a7`) and
public plans before writing; a third offline replay (`verify --local`)
confirmed both saved files byte for byte. Coordinates, MMSIs, vessel names,
product IDs, orbit IDs, individual pass dates, AIS extracts, permits and
byte ranges remain strictly local and git-ignored.

```sh
python -m agents.phase9d verify
python -m pytest -q tests/unit/test_phase9d.py
```

On the staging machine, `python -m agents.phase9d verify --local` also checks
the staging directory (confirming zero measurement tiles or temporary `.zst`
files) and replays the selection offline from cached metadata, AIS extracts
and permits.

Data sources: Copernicus Sentinel-1 metadata (2025–2026);
[NOAA AccessAIS](https://coast.noaa.gov/accessais/);
[NOAA GARFO vessel permits](https://apps-garfo.fisheries.noaa.gov/permits/);
shoreline © OpenStreetMap contributors under ODbL; EGM96 geoid.
