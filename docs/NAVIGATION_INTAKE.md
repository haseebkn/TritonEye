# Native Sentinel-1 intake

On 12 December 2026 the [M184 study](M184_VALIDATION.md) verified and
calibrated two 512 × 512 windows. Its [HH/HV report](evidence/navigation_intake_m184_20261212.json)
and [central VV/VH report](evidence/navigation_intake_central_20261212.json)
record the byte counts, separation checks and numerical comparisons.

The [archive inventory](POLARIZATION.md#public-object-listings) identifies
one HH/HV product on the M184 voyage and three VV/VH offshore products.
The [intake command](../agents/navigation_intake.py) targets one product
at a time. M184 uses the original navigation position at the scene midpoint.
The central, west and east sites use the survey centres. The choice is fixed
before reading image values. A navigation-centred crop may support a
targeted check but cannot estimate detection prevalence.

## Acquisition and replay

Use the local study environment with NumPy, the pinned archive listings,
regional references, historical catalogue, navigation records and discovery
outputs. The default is offline. The following example prints the six
public URLs, retrieves missing objects and then replays locally.

```sh
python -m agents.navigation_intake --site M184 --urls
python -m agents.navigation_intake --site M184 --download --stage-only
python -m agents.m184_validation --plan
python -m agents.navigation_intake --site M184
python -m agents.navigation_intake --site central --download
```

The alternative import accepts exact local filenames, including renamed
browser downloads. It matches object sizes, resolves equal sizes by digest
and checks each object's bytes against the recorded single-part ETag.
The ETag comparison is specific to these files. Separate SHA-256 digests
identify the imported bytes for replay. Each object is staged and verified
before publication. Existing files must agree.

```sh
python -m agents.navigation_intake --site M184 --stage-only --import-files iw-hh.tiff iw-hv.tiff iw-hh.xml iw-hv.xml calibration-iw-hh.xml calibration-iw-hv.xml
```

Use `--stage-only` with either acquisition method to cache the inputs
without opening the measurements as imagery. The M184 forecast can then
be checked before decoding the radar window. The direct Python download
client could not resolve the archive host on this machine. The two
products were retrieved over HTTPS and imported from local files.

Imports may be made in batches. Exit code 2 with a missing-object list
indicates partial intake. Exit code 1 indicates a failed check. The command
only produces a calibrated output after both measurements, both annotations
and both calibration tables are present and verified.

Use `--audit` with the chosen site to verify the imported bytes without
decoding imagery. The receipt under `objects/<digest>.json` lists individual
object hashes, sizes and missing keys. It records the inventory at the time of
that check. Repeat the audit after any further imports.

## Scope and safeguards

- Compare mission, orbit, datatake, polarization, timestamps, grid, spacing,
  timing and thermal-noise status between the files. Solve the bilinear
  inverse at the predetermined point. Preserve native line and column offsets.
- Bound the review crop and enclosing storage tiles in the regional
  projection. Reject any scene overlapping a protected test scene. Require
  more than 10 km from the storage envelope to prior areas, planned cells,
  held-out scenes and the earlier MSM123 read envelope. Require the same
  separation between the review crop and other unassigned navigation
  proposals. Record closer storage-only dependencies together for future
  split checks. Reject a storage radius of 20 km or larger.
- Check the full proposal disk against the pinned land and provisional fixed
  installation references. This cannot establish historical ice conditions.
  The TIFF reader decodes only the approved storage tiles and returns the
  requested 512 × 512 native window. No image resizing is performed.
- Interpolate each band's sigma-nought lookup table using its full-scene
  pixel offsets. Reject extrapolation. Convert the squared ratio of digital
  number to interpolated coefficient into decibels. Zero digital numbers get
  the repository's no-data sentinel. Compare every 1,021st valid pixel
  with a pointwise float64 interpolation. A difference of 0.0001 dB or
  greater fails the check. Both computations use the same calibration table.

The ignored `data/public_navigation/intake/<site>/` directory mirrors the
archive keys. Its `runs/<digest>/` directory holds `sigma0.npy` as little-endian
float32 in band, row, column order, the restricted `private.json` record and
`public_summary.json`. The digest is computed over the public summary. Use
`--verify <saved-summary-path>` with the same site to recompute the crop and
check all three files. Only aggregate summaries are suitable for publication.
This command does not assign splits, admit labels or issue alerts.

Contains modified Copernicus Sentinel data 2022 from the
[open Sentinel-1 archive](https://registry.opendata.aws/sentinel-1/).
Land polygons © OpenStreetMap contributors, ODbL. See
[navigation provenance](NAVIGATION_MOTION.md) for track credits.
