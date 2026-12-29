# Phase 8G-H · Flight tracks and dated vessel evidence

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026, Newfoundland time · [Implementation plan](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[Previous search](PHASE8G_G.md) · [Frozen results](evidence/phase8gh_records.json) ·
[Unsent requests](PHASE8G_H_REQUESTS.md)

**Two of the five radio identifiers in the motion-qualified group appear
in the 2026 station amendments.** One entry provides a registration lead.
Neither establishes a dated hull assignment or an independently measured
length at observation time. All six intervals remain excluded.

No corrected Labrador flight track or visibility mask was obtained.
Independent coverage remains **0 km²**. The 105.5070 km² of mapped water
in four visits remains available for development only. The reader packet
is unsent, with zero of two readings received. No label, split, ranking
or exposure decision changed. Both test reservations remain sealed.
There was no new satellite image access, inference or regional scoring.

## Station amendments

The [station search](../agents/phase8gh_hulls.py) compared the 55 original
radio identifiers locally with the [ITU List V amendments](https://www.itu.int/en/ITU-R/terrestrial/mars/Pages/UpdatesListV.aspx).
The six motion-qualified acquisition intervals cover five distinct
identifiers. Repeated entries count once in each distinct total.

| 2026 compilation | Nine-digit entries extracted | Distinct study identifiers found | Motion-qualified identifiers found |
| --- | ---: | ---: | ---: |
| June | 128,499 | 6 | 1 |
| September | 168,223 | 6 | 1 |
| December | 232,284 | 45 | 2 |
| All three | 529,006 | 45 | 2 |

The search read the MMSI column across 12,992 pages after skipping the
two introductory pages of each file. There were 236,918 distinct numbers.
These are amendments to the station database. Column extraction can miss
unusual layouts, and a missing entry cannot rule out a vessel or assignment.

A separate review of the two matching motion identifiers checked the
registration field and wrapped notes in the original documents. One
occurred in all three compilations with a blank registration field.
The other appeared in December with a six-digit registration entry. No
separate seven-digit IMO number or dated assignment action was identified.
An apparent number in the additional information belonged to a beacon
note. The [field guide](https://www.itu.int/en/ITU-R/terrestrial/mars/Pages/ListVDescriptionoffields.aspx)
explains the identification fields. A December entry cannot establish
which hull used a number in September or October. The registration check
supplements the reproducible first-column counts.

© International Telecommunication Union 2026. See the
[ITU terms](https://www.itu.int/en/about/Pages/terms-of-use.aspx).
The original documents and column extracts remain in the local research
cache. Only aggregate findings are shared. No identifier was submitted
to a remote lookup.

## Canadian ice reconnaissance

The [flight search](../agents/phase8gh_flights.py) checked four
[Polar Data Catalogue](https://www.polardata.ca/api/guide) title queries.
Of six distinct records, five ended before February 2026.
[Observed Sea Ice Charts, CCIN11838](https://www.polardata.ca/api/metadata/title/ice%20chart?page=0)
describes aircraft and ship observations. It has an unspecified end date,
no listed distribution and a last modification date of 19 February 2015.
It cannot establish coverage on 5, 6, 7 or 22 February 2026 UTC.

Six searches of the [WIS2 discovery catalogue](https://eccc-msc.github.io/open-data/en/wmo-wis2/)
returned 29 results for “ice reconnaissance” and zero for each other
query. None of the 29 titles or descriptions contained a relevant aircraft,
flight, reconnaissance, iceberg or message-code term. These are catalogue
records. They cannot establish whether individual bulletins were sent
or flights took place. Flight occurrence remains unknown.

## October publication status

The [NOAA daily index](https://noaaocm.blob.core.windows.net/ais/csv2/csv2026/index.html)
and [October object listing](https://noaaocm.blob.core.windows.net/ais/?restype=container&comp=list&prefix=csv2/csv2026/ais-2026-10-)
were fetched again. Both matched their 8G-G digests. The 273 dates ended
on 30 September. The three October intervals remain **untested**.
The match count is `null`. No daily file was downloaded for this check.

To check later publication, put new copies named `index.html` and
`listing.xml` in a separate directory. Confirm their origin and hashes
separately, then run the [offline check](../agents/phase8gh_october.py).

```powershell
python -m agents.phase8gh_october --snapshot $newFolder --index-sha256 $indexHash --listing-sha256 $listingHash
```

This reports missing, partial, complete or conflicting publication.
Resolve disagreements before using the files. A listing alone does not
evaluate a track. Verify the new daily bytes and repeat the relevant
[traffic comparison](PHASE8G_F.md#vessel-identity-and-measured-length)
separately. Preserve the existing evidence.

## Private intake

The [coordinator check](../agents/phase8gh_references.py) accepts separately
verified original documents and a normalized JSON manifest. It never
writes to the study or reader packet. Obtain permission, verify source
lineage, preserve all competing histories and confirm the manifest hash
through a separate channel. A digest cannot authenticate a declaration.

Use the [8G-F bundle layout](PHASE8G_F.md#future-reference-submissions)
and original `files/<sha256>` convention. Leave `observations` empty here.
Use 8G-F for identified image rows. Include empty arrays for unused tables.
The [synthetic example](../tests/unit/test_phase8gh_references.py) exercises
both types of evidence with invented records.

```powershell
python -m agents.phase8gh --references $manifest --sha256 $confirmedHash --uncertainty-us $combinedErrorUs
```

### Hull histories

None of the six motion intervals overlaps any of the twelve image windows
in the existing row-based intake. The new check recovers all six from the
frozen traffic and catalogue files and verifies a digest covering each
radio identifier and acquisition start and end. Do not supply a guessed row.

Populate `assignments` and `lengths` as in 8G-F. The nonnegative integer
`--uncertainty-us` is required if either table has records. Use a documented
worst-case bound for the submitted histories. Each assignment and measured
length must cover the full closed acquisition interval plus that margin.
The symmetric check rounds an odd microsecond duration outwards, adding
one microsecond at the end. Source validity ends are exclusive.
Conflicting histories, measurement definitions and unverified values are
withheld. Even a candidate requires separate association checks. The
[original exclusions](PHASE8G_B.md) remain in effect.

### Corrected flight legs

Normalize the final track and revision history using
[MANICE §4.1.2](https://www.canada.ca/en/environment-climate-change/services/weather-manuals-documentation/manice-manual-of-ice/chapter-4.html).
Preserve original timestamps, day rollovers, breaks and the final endpoint.
Do not claim sub-minute accuracy from a minute-coded message. The reporting
limits for small icebergs cannot establish visibility for other target types.

Each `surveys` row supplies `source`, `licence` and `source_sha256` for
the corrected track and a `flight_leg` object with these fields.

| Fields | Meaning |
| --- | --- |
| `flight`, `revision`, `corrections_verified` | Stable private flight key, final revision identifier and a verified correction flag set to true |
| `start_utc`, `end_utc` | Explicit UTC endpoints with `Z` or `+00:00` |
| `from_lon_lat`, `to_lon_lat` | Two WGS84 longitude/latitude pairs |
| `visual_nm`, `radar_nm` | Separate left/right pairs in nautical miles, using `null` for an unreported side |
| `conditions` | Visibility, interruptions, weather, sea state and limitations |

A track alone has zero candidate area. For a continuously observed polygon
also supply all [8G-F survey fields](../agents/phase8gf_survey.py), a
registered `mask_source_sha256`, `documented_mask` set to true, `method`
of `visual` or `radar`, and `side` of `left` or `right`. Use one row per
method, side and continuous interval. Repeated masks for a leg must agree
on the leg metadata. Split turns into straight segments. No connection is
inferred across missing segments.

The screen rejects conflicting revisions, overlapping legs, inconsistent
shared endpoints and masks outside their declared time, side or range.
It checks vertices in a WGS84 azimuthal equidistant frame at the leg start.
This is a geometric consistency check. It cannot prove continuous visibility.
Only supplied masks enter the existing time, lineage, uncertainty and
mapped-water checks. Duplicate coverage is unioned per visit. No buffer
is generated and no automatic label or verified area is awarded.

## Replay and follow-up

```sh
python -m agents.phase8gh --verify
python -m agents.phase8gh --local --verify
python -m pytest -q tests/unit/test_phase8gh.py tests/unit/test_phase8gh_flights.py tests/unit/test_phase8gh_hulls.py tests/unit/test_phase8gh_october.py tests/unit/test_phase8gh_references.py
```

The [public command](../agents/phase8gh.py) verifies the prior commitments,
current protocol and aggregate digest. Offline local replay additionally
uses the earlier traffic, radar timing and reader commitments. Under the
ignored `data/research/phase8gh/` directory, retain the following inputs.

- `flights/<key>.json` holds the ten responses listed by `queries()`.
- `october/` holds the two unchanged NOAA responses.
- `hulls/` holds the three original PDFs and text projections named
  `1st`, `2d` and `3rd`. Replay checks both sets of hashes before matching.
  Optional re-extraction uses `agents.phase8gh_hulls.extract()` with
  `pypdfium2==5.13.0` and verifies the projection digests. The normal
  verifier needs no PDF reader.

The next step is to obtain authorized responses to the
[three records requests](PHASE8G_H_REQUESTS.md). No messages, applications
or orders were sent. Prioritize checking the December registration lead
with the issuing administration and requesting corrected flight evidence.
Keep human review pending. Retain the [border protocol](PHASE8G_E.md#border-protocol-v1)
and [source credits](PHASE8G_D.md#attribution).
