"""Synthetic Sentinel-1 geometry and rasters for Phase 8F. No real product."""

import math
import struct
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agents.azimuth_motion import ecef

Row = dict[str, Any]
Vector = np.ndarray[Any, Any]
START = datetime(2024, 8, 6, 8, 47, 56)
DT = 0.00148
RADIUS = 7_070_000.0
RATE = 7500 / RADIUS
NEAR_M = 600_000.0  # Ground range of the first pixel, about 34 degrees incidence.
PRODUCT = "S1A_IW_GRDH_1SDH_{}_{}_055090_06B6A1_ABCD.SAFE"
_C = 299792458.0
_E2 = (2 - 1 / 298.257223563) / 298.257223563


def stamp(seconds: float) -> str:
    return (START + timedelta(seconds=seconds)).isoformat(timespec="microseconds")


def geodetic(p: Vector) -> tuple[float, float]:
    """Longitude and latitude of a point on the WGS84 ellipsoid."""
    return (
        math.degrees(math.atan2(p[1], p[0])),
        math.degrees(math.atan2(p[2], (1 - _E2) * math.hypot(p[0], p[1]))),
    )


class Scene:
    """A right-looking circular pass over a chosen point, solved independently."""

    def __init__(
        self,
        lon: float,
        lat: float,
        heading: float,
        size: int,
        step: int,
        terrain: float = 0.0,
    ):
        self.size, self.step, self.terrain = size, step, terrain
        up = ecef(lon, lat)
        up /= np.linalg.norm(up)
        lam = math.radians(lon)
        east = np.array([-math.sin(lam), math.cos(lam), 0.0])
        north = np.cross(up, east)
        north /= np.linalg.norm(north)
        a = math.radians(heading)
        ahead = math.cos(a) * north + math.sin(a) * east
        right = np.cross(ahead, up)
        g = (NEAR_M + 5 * size) / 6_371_000
        # Put the satellite left of the point, so that it looks right at it.
        self.s0 = math.cos(g) * up - math.sin(g) * right
        self.v0 = ahead - self.s0 * float(ahead @ self.s0)
        self.v0 /= np.linalg.norm(self.v0)
        self.middle = size / 2 * DT

    def state(self, t: float) -> tuple[Vector, Vector]:
        a = RATE * (t - self.middle)
        s = RADIUS * (math.cos(a) * self.s0 + math.sin(a) * self.v0)
        v = RADIUS * RATE * (-math.sin(a) * self.s0 + math.cos(a) * self.v0)
        return s, v

    def ground(self, line: float, pixel: float) -> Vector:
        """Ellipsoid point in the zero-Doppler plane at one ground range."""
        s, v = self.state(line * DT)
        up = s / np.linalg.norm(s)
        right = np.cross(v / np.linalg.norm(v), up)
        g = (NEAR_M + 10 * pixel) / 6_371_000
        d = math.cos(g) * up + math.sin(g) * right
        scale = np.array([1.0, 1.0, 1 / math.sqrt(1 - _E2)]) / 6378137.0
        point: Vector = d / np.linalg.norm(d * scale)
        return point

    def raised(self, line: float, pixel: float, height: float) -> Vector:
        """The point at another height that shares this line and slant range."""
        s, _ = self.state(line * DT)
        slant = float(np.linalg.norm(s - self.ground(line, pixel)))

        def lifted(q: float) -> Vector:
            p = self.ground(line, q)
            lon, lat = geodetic(p)
            return p + height * (ecef(lon, lat, 1) - ecef(lon, lat))

        low, high = pixel - 1000, pixel + 1000
        for _ in range(50):
            mid = (low + high) / 2
            near = float(np.linalg.norm(s - lifted(mid))) < slant
            low, high = (mid, high) if near else (low, mid)
        return lifted(low)

    def seen(self, p: Vector, velocity: Vector, epoch: float) -> tuple[float, float]:
        """Line where a moving point has zero Doppler, and its pixel there."""

        def doppler(t: float) -> float:
            s, v = self.state(t)
            return float((s - p - velocity * (t - epoch)) @ (v - velocity))

        low, high = epoch - 1, epoch + 1
        for _ in range(60):
            mid = (low + high) / 2
            low, high = (low, mid) if doppler(mid) > 0 else (mid, high)
        s, _ = self.state(low)
        q = p + velocity * (low - epoch)
        cosine = float(s @ q) / float(np.linalg.norm(s) * np.linalg.norm(q))
        return low / DT, (math.acos(cosine) * 6_371_000 - NEAR_M) / 10

    def below(self, p: Vector) -> tuple[float, float]:
        """Longitude and latitude of a point at the terrain height."""
        lon, lat = geodetic(p)
        for _ in range(5):
            up = ecef(lon, lat, 1) - ecef(lon, lat)
            lon, lat = geodetic(p - self.terrain * up)
        return lon, lat

    @property
    def end(self) -> float:
        return (self.size - 1) * DT

    def hit(self) -> Row:
        name = PRODUCT.format(
            *(
                (START + timedelta(seconds=s)).strftime("%Y%m%dT%H%M%S")
                for s in (0, self.end)
            )
        )
        return {
            "product_name": name,
            "product_id": "00000000-0000-4000-8000-000000000001",
            "acquisition_group": "S1A_055090_06B6A1",
            "start_utc": stamp(0) + "Z",
            "end_utc": stamp(self.end) + "Z",
            "midpoint_utc": stamp(self.end / 2) + "Z",
        }

    def fixes(self, p: Vector, velocity: Vector, epoch: float) -> list[Row]:
        rows = []
        for i in range(-10, math.ceil(self.end) + 11):
            lon, lat = geodetic(p + velocity * (i - epoch))
            rows.append({"time": stamp(i) + "Z", "lon": lon, "lat": lat, "flag": "1"})
        return rows

    def xml(self, band: str) -> tuple[str, str]:
        """Annotation and calibration documents for one band."""
        header = f"""<adsHeader><absoluteOrbitNumber>55090</absoluteOrbitNumber>
<missionDataTakeId>{int("06B6A1", 16)}</missionDataTakeId><missionId>S1A</missionId>
<mode>IW</mode><polarisation>{band}</polarisation>
<imageNumber>{1 if band == "HH" else 2}</imageNumber><productType>GRD</productType>
<swath>IW</swath><startTime>{stamp(0)}</startTime>
<stopTime>{stamp(self.end)}</stopTime></adsHeader>"""
        nodes = sorted({*range(0, self.size - 1, self.step), self.size - 1})
        grid = []
        for line in nodes:
            s, _ = self.state(line * DT)
            for pixel in nodes:
                p = self.raised(line, pixel, self.terrain)
                lon, lat = geodetic(self.ground(line, pixel))
                if self.terrain:
                    lon, lat = self.below(p)
                up = ecef(lon, lat, 1) - ecef(lon, lat)
                ray = s - p
                distance = float(np.linalg.norm(ray))
                angle = math.degrees(math.acos(float(up @ ray) / distance))
                grid.append(
                    f"""<geolocationGridPoint><azimuthTime>{stamp(line * DT)}
</azimuthTime><slantRangeTime>{2 * distance / _C!r}</slantRangeTime><line>{line}</line>
<pixel>{pixel}</pixel><latitude>{lat!r}</latitude><longitude>{lon!r}</longitude>
<height>{self.terrain}</height><incidenceAngle>{angle!r}</incidenceAngle></geolocationGridPoint>"""
                )
        conversions = []
        for line in range(0, self.size + 20, 20):
            s, _ = self.state(line * DT)
            pixels = np.linspace(0, self.size, 25)
            slants = np.array(
                [np.linalg.norm(s - self.ground(line, x)) for x in pixels]
            )
            fit = np.polynomial.Polynomial.fit(slants - slants[0], pixels * 10, 6)
            terms = " ".join(repr(float(c)) for c in fit.convert().coef)
            conversions.append(f"""<coordinateConversion><azimuthTime>{stamp(line * DT)}
</azimuthTime><sr0>{float(slants[0])!r}</sr0><srgrCoefficients>{terms}
</srgrCoefficients></coordinateConversion>""")
        orbits = []
        for t in range(-40, 71, 10):
            s, v = self.state(t)
            axes = [
                "".join(
                    f"<{k}>{float(x)!r}</{k}>" for k, x in zip("xyz", q, strict=True)
                )
                for q in (s, v)
            ]
            orbits.append(f"""<orbit><time>{stamp(t)}</time><frame>Earth Fixed</frame>
<position>{axes[0]}</position><velocity>{axes[1]}</velocity></orbit>""")
        direction = "Ascending" if self.v0[2] > 0 else "Descending"
        product = f"""<product>{header}<generalAnnotation><productInformation>
<pass>{direction}</pass></productInformation><orbitList count="{len(orbits)}">
{"".join(orbits)}</orbitList></generalAnnotation>
<thermalNoiseCorrectionPerformed>false</thermalNoiseCorrectionPerformed>
<imageAnnotation><imageInformation><numberOfSamples>{self.size}</numberOfSamples>
<numberOfLines>{self.size}</numberOfLines><azimuthPixelSpacing>10</azimuthPixelSpacing>
<rangePixelSpacing>10</rangePixelSpacing><azimuthTimeInterval>{DT}</azimuthTimeInterval>
<productFirstLineUtcTime>{stamp(0)}</productFirstLineUtcTime>
<productLastLineUtcTime>{stamp(self.end)}</productLastLineUtcTime>
</imageInformation></imageAnnotation><geolocationGrid>
<geolocationGridPointList count="{len(grid)}">{"".join(grid)}
</geolocationGridPointList></geolocationGrid><coordinateConversion>
<coordinateConversionList>{"".join(conversions)}</coordinateConversionList>
</coordinateConversion></product>"""
        vectors = "".join(
            f"""<calibrationVector><line>{y}</line><pixel>0 {self.size - 1}</pixel>
<sigmaNought>300 320</sigmaNought></calibrationVector>""" for y in (0, self.size - 1)
        )
        lut = f"""<calibration>{header}<calibrationVectorList count="2">{vectors}
</calibrationVectorList></calibration>"""
        return product, lut


def tiff(path: Path, image: Vector, side: int = 512) -> None:
    """Uncompressed little-endian uint16 TIFF with square tiles."""
    height, width = image.shape
    tiles = [
        image[y : y + side, x : x + side].astype("<u2").tobytes()
        for y in range(0, height, side)
        for x in range(0, width, side)
    ]
    tags = {
        256: width,
        257: height,
        258: 16,
        259: 1,
        262: 1,
        277: 1,
        322: side,
        323: side,
        324: 0,
        325: 0,
    }
    n, first = len(tiles), 8 + 2 + 12 * len(tags) + 4
    data = first + 8 * n
    offsets = [data + sum(map(len, tiles[:i])) for i in range(n)]
    body = struct.pack("<2sHIH", b"II", 42, 8, len(tags))
    for tag, value in sorted(tags.items()):
        if tag in (324, 325):
            at = first + (tag - 324) * 4 * n
            body += struct.pack("<HHII", tag, 4, n, at)
        else:
            body += struct.pack("<HHII", tag, 4, 1, value)
    body += struct.pack("<I", 0)
    body += struct.pack(f"<{n}I", *offsets) + struct.pack(f"<{n}I", *map(len, tiles))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body + b"".join(tiles))


def write(folder: Path, scene: Scene, ship: tuple[float, float], seed: int) -> None:
    """All six archive files, with one bright ship at a native pixel and line."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0 : scene.size, 0 : scene.size]
    glow = np.exp(-((x - ship[0]) ** 2 + (y - ship[1]) ** 2) / 4)
    for band, level, peak in (("HH", 60, 4000), ("HV", 25, 1500)):
        noise = level * np.sqrt(rng.gamma(4.4, 1 / 4.4, (scene.size, scene.size)))
        raster = np.clip(noise + peak * glow, 1, 65535)
        tiff(folder / f"measurement/iw-{band.lower()}.tiff", raster)
        product, lut = scene.xml(band)
        name = f"iw-{band.lower()}.xml"
        target = folder / "annotation/calibration"
        target.mkdir(parents=True, exist_ok=True)
        (folder / "annotation" / name).write_text(product)
        (target / ("calibration-" + name)).write_text(lut)
