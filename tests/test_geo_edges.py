"""Braille edges of an area (geo.edge_dots / coloured_edges): two dots wide, in the
area's colour, keeping every dot already in the cells they take."""

import numpy as np

from terrascope.core.view import View
from terrascope_br_core.geo import Ring, coloured_edges, dot_codes, dot_lines, draw_outlines

VIEW = View(-46.6, -23.6, 4096, 40, 20)


def _box(x0, y0, x1, y1):
    lon = lambda x: VIEW.origin_lon + x * VIEW.lon_span / VIEW.width   # noqa: E731
    lat = lambda y: VIEW.origin_lat - y * VIEW.lat_span / VIEW.height  # noqa: E731
    w, e, n, s = lon(x0), lon(x1), lat(y0), lat(y1)
    return [Ring([[w, s], [e, s], [e, n], [w, n], [w, s]])]


def _count(codes) -> int:
    return int(np.unpackbits(codes.view(np.uint8)).sum())


def test_dot_codes_and_dot_lines_are_each_others_reverse():
    lines = draw_outlines(_box(10, 5, 30, 15), VIEW)
    assert dot_lines(dot_codes(lines, VIEW)) == lines


def test_the_edge_keeps_the_dots_under_it_and_doubles_the_line_inward():
    box = _box(10, 5, 30, 15)
    east = box[0].points[1][0]
    s, n = box[0].points[0][1], box[0].points[2][1]
    other = [Ring([[east, s], [east + 0.001, s], [east + 0.001, n], [east, n], [east, s]])]  # a neighbour
    outlines = draw_outlines(box + other, VIEW)
    layers, grey = coloured_edges([{"rings": box, "color": "#ff3b30"}], VIEW, outlines)
    (edge, colour), = layers
    assert colour == "#ff3b30"
    single, double = dot_codes(draw_outlines(box, VIEW), VIEW), dot_codes(edge, VIEW)
    assert ((single & double) == single).all()                  # every dot of the outline is kept
    assert _count(double) > _count(single)                      # and doubled
    neighbour = dot_codes(outlines, VIEW)
    taken = double != 0
    assert ((double[taken] & neighbour[taken]) == neighbour[taken]).all()   # the neighbour's dots stay
    assert not dot_codes(grey, VIEW)[taken].any()               # the grey leaves the taken cells


def test_without_outlines_only_the_edges_are_drawn_and_the_later_colour_wins():
    layers, grey = coloured_edges([{"rings": _box(5, 3, 25, 13), "color": "#ffff00"},
                                   {"rings": _box(15, 8, 35, 17), "color": "#ff0000"}], VIEW)
    assert [colour for _lines, colour in layers] == ["#ffff00", "#ff0000"]
    yellow, red = (dot_codes(lines, VIEW) != 0 for lines, _colour in layers)
    assert yellow.any() and red.any() and not (yellow & red).any()   # one colour per cell
    assert not dot_codes(grey, VIEW).any()
    # Where the edges cross, the cell is red (the later, worse area).
    crossing = dot_codes(draw_outlines(_box(5, 3, 25, 13), VIEW), VIEW) & dot_codes(
        draw_outlines(_box(15, 8, 35, 17), VIEW), VIEW)
    assert red[crossing != 0].all()
