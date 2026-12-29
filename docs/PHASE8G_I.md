# Phase 8G-I · Checking the Canadian registration lead

**Phase 8G was [closed without a regional result](PHASE8G_CLOSURE.md) on
28 December 2026. The rest of this page is kept as written.**

28 December 2026, Newfoundland time · [Implementation plan](IMPLEMENTATION_PLAN_land_mask_and_heads.md) ·
[Previous search](PHASE8G_H.md) · [Frozen evidence](evidence/phase8gi_registration.json)

**One record in a private copy of the Canadian Register of Large Vessels
matches both the December registration entry and the vessel name.**
It supplies a plausible hull identifier and a positive registered length.
The issuing authorities have yet to confirm the assignment and a dated
measurement. All six motion-qualified intervals remain excluded.

No corrected flight track or visibility mask was obtained. Independent
coverage remains **0 km²**. The previously mapped 105.5070 km² remains
development-only. The eight-window packet is unsent and both independent
readings remain pending. No label, ranking, split or reservation changed.
Both test sets remain sealed. No new satellite imagery was accessed and
no detector or regional evaluation was run.

## What the registration establishes

The [station check](../agents/phase8gi_station.py) used the original three
[ITU List V amendments](https://www.itu.int/en/ITU-R/terrestrial/mars/Pages/UpdatesListV.aspx).
It rechecked the printed column positions and compared two widths on each
of four matching rows for two of the five motion-qualified radio identifiers.
Only the December entry had a registration number. Its notifying
administration was Canada, consistent with its radio prefix. The extracted
fields do not provide a separate flag or an assignment history.

The [register check](../agents/phase8gi_registry.py) used a workbook from
the project's Drive. Its file digest matched Drive's SHA-256. The workbook
metadata gives 30 June 2026 UTC as the last modification time. It contains
3,581,373 bytes. The [Transport Canada resource](https://open.canada.ca/data/en/dataset/bf00b7f4-e370-46b7-94e4-0bdedc98531b/resource/0b5a739d-b01e-43df-8757-7fc1453baec5)
listed 5,992,667 bytes and a modification date of 20 June 2025. Direct
retrieval returned HTTP 403 and the registry API returned HTTP 500. The
catalogue cannot authenticate the Drive copy. Neither file timestamp dates
an individual record.

An initial positional comparison missed the entry because column A was
blank. The final reader maps headers by cell address, preserving empty
cells and leading zeroes. It found 27,667 rows and 27,665 distinct
official numbers. Two unrelated numbers repeat. The target six-digit
number matched exactly once. The name, compared after case folding and
whitespace normalization, matched the same row exactly once. The IMO
number was unique and passed its check digit. A duplicate key, a name
conflict or a failed check digit stops the comparison.

The [data dictionary](https://open.canada.ca/data/dataset/bf00b7f4-e370-46b7-94e4-0bdedc98531b/resource/7c94c208-13c2-429c-a00b-c72d53bfbec2/download/large-vessel-registry-data-dictionary_dictionnaire-de-donnees-du-registre-des-grands-navires_met.pdf)
describes a bow-to-stern length. The certificate or registration date
precedes September 2026. It supplies neither an effective interval for
the radio assignment nor a dated survey of length overall. The check
digit only tests number format. Keep the value out of size thresholds,
reference labels and association scores.

## Cross-checks

- The [DFO Pacific directory](https://www-ops2.pac.dfo-mpo.gc.ca/vrnd-rneb/index-eng.cfm?pg=VRNdirOutput)
  had 3,810 licence rows, 1,878 distinct vessel registration numbers and
  1,853 names. None matched the name after normalizing case, accents and
  punctuation. A [DFO registration number](https://www.pac.dfo-mpo.gc.ca/fm-gp/licence-permis/commercial/docs/commercial-licence-permis-ref/registration-immatriculation-eng.html)
  belongs to a different numbering system. No numeric join was made.
- The 99 entries in the earlier [NAFO register](https://www.nafo.int/Fisheries/Monitoring-Control-and-Surveillance/Vessel-Register)
  matched none of the name, call sign or IMO number.
- The [AIS comparison](../agents/phase8gi_ais.py) searched all 69,980,522
  records in the eight previously verified [NOAA files](PHASE8G_F.md#vessel-identity-and-measured-length).
  They cover 5, 6, 7 and 22 February, 1 and 8 July, and 18 and 22 September
  2026 UTC. No record matched the original radio number, the IMO number
  with an optional IMO prefix, or the trimmed case-insensitive call sign.
  The limited dates, geography and static data quality preclude any
  conclusion about whether a vessel was present.
- Fresh copies of the [NOAA index](https://noaaocm.blob.core.windows.net/ais/csv2/csv2026/index.html)
  and [October listing](https://noaaocm.blob.core.windows.net/ais/?restype=container&comp=list&prefix=csv2/csv2026/ais-2026-10-)
  were byte-identical to 8G-H. Neither listed the required days. All
  three October intervals remain **unevaluated**. The match count is
  `null`. Use the [publication check](PHASE8G_H.md#october-publication-status)
  with separate snapshots when files appear.

## Flight records

For 5, 6, 7 and 22 February, the [flight search](../agents/phase8gi_flights.py)
checked discovery sources. Flight occurrence remains **unknown**.

- The [Canadian completed access request summaries](https://open.canada.ca/data/en/dataset/0797e893-751e-4695-8229-a5066e4fe43c)
  included 13,658 records for completion year 2026. One Canadian Ice
  Service reference concerned budgeting. Fourteen summaries contained
  ice terms, none also matched the selected aviation terms and none
  mentioned icebergs. These summaries omit some requests and do not
  include the underlying records.
- The [NCEI bulletin selector](https://www.ncei.noaa.gov/products/weather-climate-models/service-records-retention)
  offered 324 choices across 239 codes. None began with IBCN or IBUS.
  The choices do not inventory individual messages.
- The [Polar Data Catalogue](https://www.polardata.ca/pdcsearch/) requires
  agreement to its terms to browse the Canadian Ice Service collection.
  No agreement, query behind that step or order was submitted.

## Coordinator follow-up

Three [process inquiries](PHASE8G_H_REQUESTS.md) are ready as private
unsent drafts. They contain no vessel identifiers or reader materials.
The routes below are for asking about records and secure submission.
No message, application, purchase or case-specific lookup was made.

1. Ask [Canadian Ice Service client services](https://www.canada.ca/en/environment-climate-change/services/ice-forecasts-observations/latest-conditions/contact-canadian-ice-service.html)
   for corrected tracks, UTC leg times, gaps and documented limits of visibility.
2. Ask the [ISED district office](https://ised-isde.canada.ca/site/spectrum-management-telecommunications/en/licences-and-certificates/radiocom-information-circulars-ric/ric-66-addresses-and-telephone-numbers-district-offices)
   for the custodian of [Canadian radio assignments](https://ised-isde.canada.ca/site/spectrum-management-telecommunications/en/licences-and-certificates/national-maritime-information-database).
   The Newfoundland and Labrador office is a routing contact. Obtain the
   full history, including cancellations and corrections, before linking
   the radio identifier to a hull.
3. Ask [Transport Canada](https://tc.canada.ca/en/marine-transportation/vessel-licensing-registration/request-transcript-historical-research-vessel/how-apply)
   to confirm the official number and hull history, then obtain a survey
   certificate or equivalent measurement with effective dates.

After authorization, retain replies and competing records privately.
Verify provenance, usage rights and hashes separately. Apply the
[private intake](PHASE8G_H.md#private-intake) with documented timing
uncertainty. A successful check alone cannot admit a label.

## Verification

```powershell
python -m agents.phase8gi --verify
python -m agents.phase8gi --verify --local
python -m agents.phase8gi --verify --local --rebuild
```

The [public command](../agents/phase8gi.py) verifies the entire frozen
receipt, its public protocol and the prior evidence chain. The local
command rechecks source digests, repeats the register and directory
comparisons and verifies the reader state. It checks the eight compressed
files against the original inventory before accepting cached AIS counts.
Use `--rebuild` to decompress and rescan them with Python 3.14 or
`backports.zstd`. All three commands run offline.

Private inputs under `data/research/phase8gi/` comprise the original
`drive/large.xlsx`, catalogue response and DFO projection in `registry/`,
`station/stations.json`, `ais/diagnostic.json`, the two `october/` listings
and `flights/{counts.json,types.txt}`. Keep the 8G-F and 8G-H caches.
Station replay checks saved fields against their digest and the original
page roster. The optional `phase8gi_station.extract()` can rebuild a missing
projection from the three PDFs with `pypdfium2==5.13.0`. Local replay
verifies the 14 ordered summary pages' counts and hashes. Only the
aggregates and commitments were retained, so it cannot repeat the keyword
search on the original prose. Changed upstream releases require new evidence.

Contains information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada)
from Transport Canada and the Treasury Board of Canada Secretariat.
The private directory projection was adapted from Fisheries and Oceans
Canada, Pacific Region, for research under [DFO terms](https://www.dfo-mpo.gc.ca/terms-avis/terms-conditions-avis-eng.htm).
© International Telecommunication Union 2026. See [ITU terms](https://www.itu.int/en/about/Pages/terms-of-use.aspx).
Source rows, vessel names, identifiers and dimensions remain private.
