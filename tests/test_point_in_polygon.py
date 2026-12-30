"""The even-odd test of the package (geo.inside_ring on a grid of points, and
geo.inside on one place, written on top of it, #21) and the lookup of the
municipalities near a place (weather_providers._codes_near). The rule is half-open:
an edge counts when the place's latitude is in [low end, high end), and only when the
place is strictly left of it, so a place level with a vertex is counted once."""

import numpy as np
import pytest

from terrascope_br_core import geo
from terrascope_br_core.sources import weather_providers as wp


def _closed(*points):
    return np.array([*points, points[0]], dtype=float)


SQUARE = _closed((0, 0), (4, 0), (4, 4), (0, 4))
DIAMOND = _closed((2, 0), (4, 2), (2, 4), (0, 2))
FLAT = _closed((0, 1), (3, 1), (5, 1))                  # a ring without area


def _grid_test(ring, lon, lat):
    return bool(geo.inside_ring(np.array([[lon]], dtype=float), np.array([[lat]], dtype=float), ring)[0, 0])


def _place_test(ring, lon, lat):
    return geo.inside([ring], float(lon), float(lat))


BOTH = pytest.mark.parametrize("inside", [_grid_test, _place_test], ids=["inmet", "weather_providers"])


@BOTH
@pytest.mark.parametrize("ring, lon, lat, expected", [
    (DIAMOND, 2, 2, True),      # level with the left and right vertices: counted once
    (DIAMOND, 5, 2, False),
    (DIAMOND, -1, 2, False),
    (DIAMOND, 2, 0, False),     # the bottom vertex
    (DIAMOND, 2, 4, False),     # the top vertex
    (SQUARE, 0, 2, True),       # on the left edge
    (SQUARE, 4, 2, False),      # on the right edge
    (SQUARE, 2, 0, True),       # on the bottom edge
    (SQUARE, 2, 4, False),      # on the top edge
    (SQUARE, 0, 0, True),       # the corners: only the lower left one is inside
    (SQUARE, 4, 0, False),
    (SQUARE, 0, 4, False),
    (SQUARE, 4, 4, False),
    (FLAT, 1, 1, False),
    (FLAT, 1, 0.5, False),
])
def test_a_place_on_an_edge_or_level_with_a_vertex_follows_the_half_open_rule(inside, ring, lon, lat, expected):
    assert inside(ring, lon, lat) is expected


def _place_reference(rings, lon, lat):
    """The one-place test as first written (weather_providers._inside before #21), kept as the reference."""
    inside = False
    for points in rings:
        x, y = points[:, 0], points[:, 1]
        x2, y2 = np.roll(x, -1), np.roll(y, -1)
        crosses = (y > lat) != (y2 > lat)
        with np.errstate(divide="ignore", invalid="ignore"):
            at = x + (lat - y) * (x2 - x) / (y2 - y)
        inside ^= bool(np.count_nonzero(crosses & (lon < at)) % 2)
    return inside


def test_the_place_test_agrees_with_the_first_place_test_on_any_polygon():
    rng = np.random.default_rng(72)
    lon, lat = rng.uniform(-0.5, 6.5, (2, 400))
    for vertices in (3, 5, 11, 40):
        angles = np.sort(rng.uniform(0, 2 * np.pi, vertices))
        radius = rng.uniform(0.5, 3.0, vertices)
        ring = _closed(*np.column_stack((3 + radius * np.cos(angles), 3 + radius * np.sin(angles))))
        grid = geo.inside_ring(lon, lat, ring)
        assert grid.any() and not grid.all()
        assert [geo.inside([ring], x, y) for x, y in zip(lon.tolist(), lat.tolist())] == grid.tolist()
        assert [_place_reference([ring], x, y) for x, y in zip(lon.tolist(), lat.tolist())] == grid.tolist()


def test_a_hole_takes_the_place_out_of_the_place_test():
    hole = _closed((1, 1), (3, 1), (3, 3), (1, 3))
    assert geo.inside([SQUARE, hole], 0.5, 0.5)
    assert not geo.inside([SQUARE, hole], 2.0, 2.0)


def _feature(code, ring):
    return code, (ring[:, 0].min(), ring[:, 1].min(), ring[:, 0].max(), ring[:, 1].max()), [ring]


def test_a_place_inside_two_overlapping_outlines_takes_the_first_only():
    # Simplified outlines of neighbours can overlap along their border.
    features = [_feature("A", SQUARE), _feature("B", SQUARE + [3.9, 0]), _feature("C", SQUARE + [0, 4.1])]
    assert wp._codes_near(features, 3.95, 2.0) == ["A"]


@pytest.mark.parametrize("lon, lat, expected", [
    (2.0, -0.1, ["A"]),                      # south of the outline, within the tolerance
    (2.0, 4.1, ["A"]),                       # north of it
    (-0.1, 2.0, ["A"]),                      # west
    (4.1, 2.0, ["A"]),                       # east
    (2.0, -0.2, []),                         # beyond the tolerance
    (2.0, 4.2, []),
])
def test_an_outline_within_the_tolerance_of_the_place_is_near(lon, lat, expected):
    assert wp.NEAREST_TOLERANCE == 0.15
    assert wp._codes_near([_feature("A", SQUARE)], lon, lat) == expected


def test_a_detailed_ring_on_a_coarse_grid_matches_the_point_by_point_rule():
    """Edges between two rows of the grid are skipped (#32); vertices level with a row are not."""
    rng = np.random.default_rng(7)
    angle = np.linspace(0, 2 * np.pi, 3000, endpoint=False)
    radius = 4 + np.cumsum(rng.normal(0, 0.02, 3000))
    points = np.column_stack([radius * np.cos(angle), radius * np.sin(angle)])
    points[::50, 1] = np.round(points[::50, 1])            # on the grid's own latitudes
    points = np.vstack([points, points[:1]])
    lon, lat = np.meshgrid(np.arange(-6, 7, 0.5), np.arange(-6.0, 7.0))
    expected = np.zeros(lon.shape, dtype=bool)
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:]):
        crosses = (y0 > lat) != (y1 > lat)
        with np.errstate(divide="ignore", invalid="ignore"):
            expected ^= crosses & (lon < (x1 - x0) * (lat - y0) / (y1 - y0) + x0)
    assert expected.any() and (geo.inside_ring(lon, lat, points) == expected).all()
