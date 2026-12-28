# Phase 8F · Known-ship detection study

**Completed on 28 December 2026 — decision: `supported` (29/29 listed). See
[Phase 8F results](PHASE8F_RESULTS.md) and the
[public summary](evidence/phase8f_summary.json).** The protocol below was frozen
before any radar image was opened ([PR #53](https://github.com/haseebkn/TritonEye/pull/53),
merge commit `c87d039`) and is kept as a record of the pre-imagery design.

Protocol SHA-256 `6f9af5fbf81d6fa0bd0f8719cfcaef63f0811bb553b8458d350596e514f79aae`

The public [seal](evidence/phase8f_preregistration.json) binds the rules, the
code and a private list of passes. It names no product, position or time.

## Question

When a research ship is known to be at a position, how often does TritonEye list
a radar candidate there, and how many other candidates must an analyst check?

The study tests the frozen HH/HV detector and the Phase 7.5 ranking as they are.
Phase 7.6 and 8C are left out. Nothing is trained or tuned.

Development data gives a reason to expect success. All 22 known-ship windows in
[V7](PHASE8B_RESULTS.md) and [V8](PHASE8D_RESULTS.md) had a 7.5 candidate within
100 m. Those windows have already been examined, so they are not counted here.

## What the result can and cannot show

| It can estimate | It cannot estimate |
|---|---|
| How often a large research ship is listed | Detection of small boats |
| Ships the detector finds but 7.5 drops | Precision or false-alarm rate |
| Candidates per 100 km² around a known ship | Accuracy in Newfoundland and Labrador waters |
| Differences between ice and open water, descriptively | Dark-vessel detection or ship identity |

A nearby candidate is consistent with the ship. It does not prove identity.
Other candidates are unverified and must not be called false alarms.

## Cohort

The search used public metadata only: PANGAEA ship tracks, R2R navigation for
Healy, and the Copernicus catalogue. It covered positions north of 63° N since
October 2014.

| Step | Passes |
|---|---:|
| Leads that passed the footprint, prior-use and protected-area checks | 61 |
| With complete primary-sensor positions | 59 |
| Also at least 1 km from the mapped shoreline | 54 |
| Archive files, annotations and forecast all valid | 54 |
| Chosen by the selection rule | 29 |

| Ship | Passes | In V7 or V8 |
|---|---:|---|
| Maria S. Merian | 12 | Yes, other voyages |
| Polarstern | 9 | No |
| Heincke | 4 | No |
| Meteor | 2 | Yes, another voyage |
| Healy | 2 | No |

The 29 passes cover 13 voyages from 2018 to 2026. Nine have mapped sea ice
nearby and two are within 4 km of shore. In 18 the ship was moving at 1 m/s or
more. The others remove most of the moving-ship position error, so they may be
easier. Fourteen passes are ascending and 15 descending.

### Eligibility

1. Original Sentinel-1 IW GRDH HH/HV product with both bands, annotations and
   calibration files.
2. Orbit never used, held or staged before, and voyage never used before.
3. Ship more than 10 km inside the footprint and accepted by the existing
   geographic checks.
4. Primary-sensor positions for the whole slice plus 10 seconds either side.
   For PANGAEA this means flag 1. For R2R it means GPS quality 1 or 2, with a fix
   within one second on each side of every whole second. Healy's fixes are
   stamped between whole seconds, so they are interpolated onto them.
5. Ship at least 1 km from the mapped shoreline, to exclude harbours.
6. At least 50 km from every V7, V8 and other selected window.

### Selection rule

Choose one pass at a time from the ship with the fewest passes, then from its
voyage with the fewest. Break ties by the SHA-256 of the product name. Keep the
50 km spacing and stop a ship at 12 passes. Freeze the resulting list. Never
replace a pass because of what its image shows.

## Method

1. Stage listings and annotations only. Forecast the ship's image position at
   the radar line time. *Done.*
2. Centre one 512 × 512 pixel window on each forecast. *Done.*
3. Freeze the pass list, forecasts, code, rules and hashes. *Done.*
4. After approval, download the radar files, check them against the frozen
   listing and cut out the windows. This step shows no detection result.
5. Run the detector and 7.5 once, and score automatically against the
   forecasts. No image reviewer is needed, because the reference is the ship's
   own navigation.

### Position forecast

The Doppler shift of a moving ship uses the unchanged Phase 8D model. Three
steps around it were corrected before the freeze:

- **Range at sea level.** Sentinel-1 annotation grids follow terrain height.
  Near mountains, reading a ship's position from the grid can put it in the wrong
  place. One of these 29 passes would have been 714 m off, and the other 28 by up
  to 74 m. The forecast now uses the satellite-to-ship distance at sea level, with
  the EGM96 geoid for the height of the sea surface.
- **Local metres.** Positions are placed in the grid in metres, not degrees.
  Degrees gave errors of up to 48 m above 80° N.
- **Ascending passes** are accepted. Phase 8D had only met descending ones.

The corrections were checked on 20 windows already examined in V7, using saved
candidate positions. The average offset in range fell from 24 m to 3 m, and the
largest distance from 61 m to 53 m. All 20 still have a 7.5 candidate within
100 m. These windows helped to choose the method, so they are not independent
evidence.

### Scoring

A pass counts as **listed** when at least one 7.5 candidate lies within 100 m of
the forecast. Several candidates within 100 m still count as listed, but are
reported separately as ambiguous. The recorded position is the ship's antenna or
reference point, which can be tens of metres from its radar centre. Results at
50, 150 and 250 m are descriptive and never decide the outcome.

A pass with no candidate near the ship counts as a miss. A technical failure
after the freeze is reported, not replaced and not scored. It means a file that
no longer matches its frozen checksum or cannot be obtained, or a window that
cannot be decoded. It is recorded before any detection result is shown.

## Analysis

**Primary result.** The share of passes where 7.5 lists the ship, with a
one-sided 95% exact lower bound.

**Chance check.** In cluttered ice, a candidate could fall near the ship by luck.
For each window, measure the fraction of positions more than 500 m from the ship
that have a 7.5 candidate within 100 m. Positions too close to the window edge
to see the full 100 m are left out. The sum of these fractions is the number
of matches expected by chance. Test the observed count against it with the exact
Poisson-binomial tail.

**Decision rule**

| Outcome | Requirement |
|---|---|
| Supported | Lower bound at least 75%, chance test p ≤ 0.05, and at least 75% listed after leaving out each ship in turn |
| Not supported | Enough data, but any requirement fails |
| Inconclusive | Fewer than 25 scored passes or fewer than five ships |

With 29 passes, the first requirement means at least 26 listed:

| Listed of 29 | Lower bound | Chance of doing at least this well if the true rate is 90% / 95% |
|---:|---:|---:|
| 25 | 71% | 84% / 99% |
| **26** | **75%** | **67% / 95%** |
| 28 | 85% | 20% / 57% |

The bound treats passes as independent. Passes by one ship are not fully
independent, so the true uncertainty is wider. Results by ship and by
voyage must be published beside the pooled figure. Healy supplies only two
passes, and losing both would make the study inconclusive.

**Also reported, without tests**

- Ships found by the detector but dropped by 7.5. This is the evidence needed
  before any further ranking work.
- 7.5 and detector candidates per 100 km², excluding those within 500 m of the
  ship. Each window has 20.4 km² of scored area.
- Results by ice, distance from shore, ship speed and whether the ship appeared
  in V7 or V8. Sea state is not analysed because most wave data is missing.

No outcome promotes a model or supports an operational claim.

## Owner decisions

| Question | Decision, 28 December 2026 |
|---|---|
| Threshold | Keep the 75% lower bound |
| Healy's fixes between whole seconds | Accept |
| Build and freeze | Approved |
| Open imagery | **Not yet requested or approved** |
| Storage | Open. See below |

The 29 passes need 31.8 GB of radar files. The code can keep them all, or delete
each pass after hashing and cropping it, which needs about 10 GB free at a time.
Deleting them means a later replay must download them again. Neither choice
changes the result.

## Commands

```powershell
python -m agents.phase8f verify   # Check the public seal
python -m agents.phase8f replay   # Repeat the survey from private saved files
python -m agents.phase8f fetch    # Refused without approval of this digest
python -m agents.phase8f score    # Refused without approval of this digest
```

## Data credits

- Ship tracks from PANGAEA, CC BY 4.0. DOIs 10.1594/PANGAEA followed by
  .925314, .963875, .984837 (Heincke), .953083, .973866, .987466, .997199,
  .999013 (Maria S. Merian), .973890 (Meteor), .987833 and .998482 (Polarstern).
- Healy navigation for HLY1802 and HLY2101 from Rolling Deck to Repository, CC0.
- EGM96 geoid from the US National Geospatial-Intelligence Agency, public
  domain, as published by OSGeo.
- MASIE sea ice extent from the US National Ice Center and NSIDC. Shoreline
  polygons © OpenStreetMap contributors, ODbL.
- Contains modified Copernicus Sentinel metadata.

The list of passes, positions and forecasts stays private.
