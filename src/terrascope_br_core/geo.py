"""Outlines on the braille grid. Rings are lon/lat polygons kept as numpy
arrays with a bounding box, so rings outside the view are skipped cheaply. A
ring is drawn once for each wrap shift (-360, 0, +360 degrees) at which it falls
inside the view, so the outlines show on both sides of the antimeridian."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from terrascope.api import WRAP_SHIFTS, View

class Ring:
    __slots__ = ("points", "min_lon", "min_lat", "max_lon", "max_lat")

    def __init__(self, coordinates) -> None:
        self.points = np.asarray(coordinates, dtype=np.float64)
        self.min_lon, self.min_lat = self.points.min(axis=0)
        self.max_lon, self.max_lat = self.points.max(axis=0)

    def touches(self, view: View, shift: float = 0.0) -> bool:
        """True when the ring, moved by `shift` degrees of longitude, overlaps the view."""
        west = view.origin_lon
        east = view.origin_lon + view.lon_span
        north = view.origin_lat
        south = view.origin_lat - view.lat_span
        return not (self.max_lon + shift < west or self.min_lon + shift > east
                    or self.max_lat < south or self.min_lat > north)

def rings_from_geojson(payload: dict) -> list[Ring]:
    """Every ring (outer and holes) of a FeatureCollection of Polygon /
    MultiPolygon geometries. Invalid features are skipped."""
    rings: list[Ring] = []
    for feature in payload.get("features", []):
        geometry = (feature or {}).get("geometry") or {}
        kind = geometry.get("type")
        coordinates = geometry.get("coordinates") or []
        polygons = [coordinates] if kind == "Polygon" else coordinates if kind == "MultiPolygon" else []
        for polygon in polygons:
            for ring in polygon:
                if len(ring) >= 2:
                    rings.append(Ring(ring))
    return rings

def draw_outlines(rings: list[Ring], view: View) -> list[str]:
    """Braille lines of the rings that show in the view, wrapped where needed."""
    image = view.new_image()
    draw = ImageDraw.Draw(image)
    scale_x, scale_y = view.scale_x, view.scale_y
    for ring in rings:
        for shift in WRAP_SHIFTS:
            if not ring.touches(view, shift):
                continue
            points = ring.points
            xs = (points[:, 0] + shift - view.origin_lon) * scale_x
            ys = (view.origin_lat - points[:, 1]) * scale_y
            pixels = list(zip(xs.tolist(), ys.tolist()))
            if len(pixels) >= 2:
                draw.line(pixels, fill=255, width=1)
    return view.to_lines(image)

def view_key(view: View) -> tuple:
    return (round(view.origin_lon, 6), round(view.origin_lat, 6),
            round(view.lon_span, 6), round(view.lat_span, 6), view.width, view.height)


def dot_codes(lines: list[str], view: View) -> np.ndarray:
    """A (height, width) array of the braille dot bits of `lines`."""
    codes = np.zeros((view.height, view.width), dtype=np.uint16)
    for row, line in enumerate(lines[:view.height]):
        values = np.frombuffer(line[:view.width].encode("utf-16-le"), dtype="<u2")
        codes[row, :len(values)] = values - 0x2800
    return codes

def dot_lines(codes: np.ndarray) -> list[str]:
    """Braille lines of an array of dot bits (the reverse of dot_codes)."""
    braille = np.ascontiguousarray(codes + 0x2800, dtype="<u2")
    return [row.tobytes().decode("utf-16-le") for row in braille]

def edge_dots(rings: list[Ring], view: View) -> np.ndarray:
    """Dot bits of an area's edge: its outline, doubled one dot inward (the dots
    next to the outline that lie inside the area), so the edge is two dots wide
    and stands out from one-dot outlines. Rings are combined by the even-odd
    rule (a hole stays outside) and wrapped like draw_outlines."""
    stroke = view.new_image()
    draw = ImageDraw.Draw(stroke)
    inside = np.zeros((stroke.height, stroke.width), dtype=bool)
    for ring in rings:
        for shift in WRAP_SHIFTS:
            if not ring.touches(view, shift):
                continue
            xs = (ring.points[:, 0] + shift - view.origin_lon) * view.scale_x
            ys = (view.origin_lat - ring.points[:, 1]) * view.scale_y
            pixels = list(zip(xs.tolist(), ys.tolist()))
            if len(pixels) < 2:
                continue
            draw.line(pixels, fill=255, width=1)
            if len(pixels) >= 3:
                fill = view.new_image()
                ImageDraw.Draw(fill).polygon(pixels, fill=255)
                inside ^= np.asarray(fill) > 0
    outline = np.asarray(stroke) > 0
    padded = np.pad(outline, 1)
    near = np.zeros_like(outline)
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            near |= padded[dy:dy + outline.shape[0], dx:dx + outline.shape[1]]
    edge = outline | (near & inside)
    return dot_codes(view.to_lines(Image.fromarray(edge.astype(np.uint8) * 255)), view)

def _shrunk(mask: np.ndarray) -> np.ndarray:
    """`mask` without its dots next to one outside it; the border of the view is not outside."""
    padded = np.pad(mask, 1, mode="edge")
    kept = np.ones_like(mask)
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            kept &= padded[dy:dy + mask.shape[0], dx:dx + mask.shape[1]]
    return kept

def group_edge_dots(groups: list[list[Ring]], view: View) -> np.ndarray:
    """Dot bits of the edge, two dots wide, of the union of `groups` (each the rings of one
    feature, combined by the even-odd rule): a border between two of them is not an edge. The
    union is made of dots, so neighbours from different files, whose vertices do not match,
    still join."""
    whole = view.new_image()       # features of one ring in view, most of them: filled over one another
    brush = ImageDraw.Draw(whole)
    holed = []                     # the others: each one's own dots
    for rings in groups:
        shapes = []
        for ring in rings:
            for shift in WRAP_SHIFTS:
                if ring.touches(view, shift):
                    xs = (ring.points[:, 0] + shift - view.origin_lon) * view.scale_x
                    ys = (view.origin_lat - ring.points[:, 1]) * view.scale_y
                    shapes.append(list(zip(xs.tolist(), ys.tolist())))
        if len(shapes) == 1:
            brush.polygon(shapes[0], fill=255)
        elif shapes:
            inside = np.zeros((whole.height, whole.width), dtype=bool)
            for shape in shapes:
                fill = view.new_image()
                ImageDraw.Draw(fill).polygon(shape, fill=255)
                inside ^= np.asarray(fill) > 0
            holed.append(inside)
    union = np.asarray(whole) > 0
    for inside in holed:
        union = union | inside
    edge = union & ~_shrunk(_shrunk(union))
    return dot_codes(view.to_lines(Image.fromarray(edge.astype(np.uint8) * 255)), view)

def coloured_edges(areas: list[dict], view: View, outline_lines: list[str] | None = None):
    """The edges of `areas` ({"rings", "color"}, or {"groups", "color"}: see group_edge_dots) as braille lines in their
    colours, [(lines, colour)], and `outline_lines` (one-dot grey outlines drawn
    under them, or None) without the cells those edges take. `areas` goes
    mildest first: where edges meet, the later area's colour shows. A cell an
    edge takes keeps every dot of that cell (the outlines' and the earlier
    edges'), so no line is cut there; only its colour changes."""
    grey = dot_codes(outline_lines or [], view)
    dots = grey.copy()
    owner = np.full(grey.shape, -1, dtype=np.int16)
    colours: list[str] = []
    for area in areas:
        edge = group_edge_dots(area["groups"], view) if area.get("groups") else edge_dots(area["rings"], view)
        if area["color"] not in colours:
            colours.append(area["color"])
        dots |= edge
        owner[edge != 0] = colours.index(area["color"])
    layers = [(dot_lines(np.where(owner == index, dots, 0)), colour) for index, colour in enumerate(colours)]
    return layers, dot_lines(np.where(owner < 0, grey, 0))


# ---- point in polygon: one rule for the package (#21) ----------------------------

EDGE_CHUNK_CELLS = 1 << 21          # edges x grid points tested at once (bounds the temporary arrays)

def inside_ring(lon: np.ndarray, lat: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Crossing-number test of every grid point against one ring, by the even-odd rule
    with half-open edges: an edge counts when the latitude is in [low end, high end) and
    the point is strictly left of it, so a point level with a vertex is counted once. Only the points inside
    the ring's bounding box can be inside it (a point outside crosses its edges an even
    number of times), and the edges are tested in blocks, not one at a time."""
    inside = np.zeros(lon.shape, dtype=bool)
    x0, y0 = points[:, 0], points[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    sloped = y0 != y1
    x0, y0, x1, y1 = x0[sloped], y0[sloped], x1[sloped], y1[sloped]
    if not len(x0):
        return inside
    box = ((lon >= points[:, 0].min()) & (lon <= points[:, 0].max())
           & (lat >= points[:, 1].min()) & (lat <= points[:, 1].max()))
    px, py = lon[box], lat[box]
    if not len(px):
        return inside
    # An edge that spans none of the grid's latitudes crosses no row: a detailed outline seen from
    # afar has thousands of those (#32). Same half-open rule as below: low end <= latitude < high end.
    rows = np.unique(py)
    spans = np.searchsorted(rows, np.minimum(y0, y1)) != np.searchsorted(rows, np.maximum(y0, y1))
    x0, y0, x1, y1 = x0[spans], y0[spans], x1[spans], y1[spans]
    odd = np.zeros(px.shape, dtype=bool)
    step = max(1, EDGE_CHUNK_CELLS // len(px))
    for start in range(0, len(x0), step):
        xa, ya = x0[start:start + step, None], y0[start:start + step, None]
        xb, yb = x1[start:start + step, None], y1[start:start + step, None]
        crosses = (ya > py) != (yb > py)
        x_at = (xb - xa) * (py - ya) / (yb - ya) + xa
        odd ^= np.logical_xor.reduce(crosses & (px < x_at), axis=0)
    inside[box] = odd
    return inside


def inside(rings: list[np.ndarray], lon: float, lat: float) -> bool:
    """Whether one place is inside a feature: the even-odd rule over every ring of
    it (holes included), with the same test as a grid (inside_ring)."""
    x, y = np.array([[lon]], dtype=float), np.array([[lat]], dtype=float)
    hit = False
    for points in rings:
        hit ^= bool(inside_ring(x, y, points)[0, 0])
    return hit
