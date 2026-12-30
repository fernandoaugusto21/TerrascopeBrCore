"""INMET warnings layer: parsing, areas on the cell grid, cache and failures, the
legend and the info box. The HTTP call is replaced; no test uses the network."""

import json
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from terrascope import api, testing
from terrascope.api import View
from terrascope_br_core import geo
from terrascope_br_core import store
from terrascope_br_core.geo import Ring
from terrascope_br_core.net import SourceError
from terrascope_br_core.sources import inmet

DATA = Path(__file__).parent / "data"
SAMPLE = (DATA / "inmet_avisos_sample.json").read_bytes()
AMAPA_VIEW = View(-51.5, 3.3, 5.0, 182, 50)  # covers the Amapa warning of the sample


SAMPLE_NOW = datetime(2026, 11, 14, 21, 0)   # Brasília time, while the sample's warnings are in force


@pytest.fixture(autouse=True)
def sample_clock(monkeypatch):
    """The layer reads Brasília time to keep the warnings in force: the sample's day."""
    monkeypatch.setattr(inmet, "brasilia_now", lambda: SAMPLE_NOW)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    testing.patch_core(monkeypatch, cache_dir=tmp_path)
    return tmp_path


def _square(low, high):
    """A GeoJSON Polygon text, as the API sends it, with corners at low and high."""
    ring = [[low, low], [high, low], [high, high], [low, high], [low, low]]
    return json.dumps({"type": "Polygon", "coordinates": [ring]})


def _warning(ident, polygon, **extra):
    raw = {"id": ident, "descricao": "Tempestade", "severidade": "Perigo Potencial",
           "aviso_cor": "#FFFE00", "inicio": "2026-11-14 20:00", "fim": "2026-11-14 23:59",
           "estados": "Amapá", "geocodes": "1600204,1600501", "encerrado": False,
           "poligono": polygon}
    raw.update(extra)
    return raw


def _grid(width=10, height=10):
    """A view of lon 0..10, lat 0..10: one cell per degree."""
    return SimpleNamespace(width=width, height=height, origin_lon=0.0, origin_lat=10.0,
                           lon_span=10.0, lat_span=10.0, zoom=1.0)


def test_sample_keeps_each_warning_once():
    alerts = inmet.parse_alerts(SAMPLE)
    assert [alert["id"] for alert in alerts] == ["56405", "56406"]  # 56406 is in both lists
    assert all(alert["color"] == "#fffe00" for alert in alerts)
    assert alerts[0]["event"] == "Tempestade"
    assert alerts[0]["municipalities"] == 342


def test_marker_point_is_the_middle_of_the_area_box():
    alert = inmet.parse_alerts(SAMPLE)[1]  # Amapa, lon -52.66..-50.65, lat 2.12..4.54
    assert alert["lon"] == pytest.approx((-52.66 + -50.65) / 2, abs=0.01)
    assert alert["lat"] == pytest.approx((2.12 + 4.54) / 2, abs=0.01)


def test_warnings_without_a_usable_area_or_closed_are_left_out():
    payload = json.dumps({"hoje": [
        _warning("1", None),
        _warning("2", "not json"),
        _warning("3", json.dumps({"type": "Point", "coordinates": [-50, 2]})),
        _warning("4", _square(0, 1), encerrado=True),
        _warning("", _square(0, 1)),
        _warning("6", _square(0, 1)),
    ], "futuro": []}).encode("utf-8")
    assert [alert["id"] for alert in inmet.parse_alerts(payload)] == ["6"]


def test_a_colour_that_is_not_hex_gets_the_default():
    assert inmet._colour("#FF0000") == "#ff0000"
    assert inmet._colour("red") == inmet.DEFAULT_COLOR
    assert inmet._colour(None) == inmet.DEFAULT_COLOR


@pytest.mark.parametrize("payload", [b"<html>busy</html>", b"[]", b'{"hoje": []}', b"\xff\xfe"])
def test_unexpected_payload_is_rejected(payload):
    with pytest.raises(ValueError):
        inmet.parse_alerts(payload)


def test_an_empty_answer_is_a_valid_answer():
    assert inmet.parse_alerts(b'{"hoje": [], "futuro": []}') == []


def test_cells_inside_the_area_take_its_colour():
    alert = {"id": "a", "color": "#ff0000", "rings": [Ring([[2, 2], [5, 2], [5, 5], [2, 5], [2, 2]])]}
    cells = inmet.warning_cells([alert], _grid())
    # Cell centres 2.5, 3.5, 4.5 lie inside the square (lon 2..5 and lat 2..5), so 3 x 3 cells.
    assert set(cells) == {(x, y) for x in (2, 3, 4) for y in (5, 6, 7)}
    assert set(cells.values()) == {"#ff0000"}


def test_a_hole_in_the_area_stays_empty():
    outer = Ring([[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]])
    hole = Ring([[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]])
    alert = {"id": "h", "color": "#ffa500", "rings": [outer, hole]}
    cells = inmet.warning_cells([alert], _grid())
    assert (5, 4) not in cells and (4, 5) not in cells  # centres inside the hole
    assert (0, 0) in cells and (9, 9) in cells


def test_a_later_warning_is_drawn_over_an_earlier_one():
    first = {"id": "1", "color": "#ffff00", "rings": [Ring([[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]])]}
    second = {"id": "2", "color": "#ff0000", "rings": [Ring([[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]])]}
    cells = inmet.warning_cells([first, second], _grid())
    assert cells[(0, 9)] == "#ffff00"
    assert cells[(2, 7)] == "#ff0000"


def test_build_marks_each_warning_with_its_colour_and_selects_one():
    layer = inmet.InmetAlertsLayer()
    layer.items = inmet.parse_alerts(SAMPLE)
    layer.data_time = time.time() - 60
    render = layer.build(AMAPA_VIEW)
    assert render.bg_cells, "the Amapa area should show on this view"
    assert len(render.markers) == 1 and render.markers[0].glyph == "!"
    assert render.markers[0].bg_color == "#fffe00"
    assert not render.markers[0].selected

    layer.select(dict(layer.items[1]))  # selection is by id, so a copy works
    render = layer.build(AMAPA_VIEW)
    assert render.markers[0].selected
    rows = dict(layer.info_rows())
    assert rows["EVENT"] == "Chuvas Intensas"
    assert rows["VALID"] == "14/11 18:00 - 15/11 23:59"
    assert rows["MUNICIPALITIES"] == "3"  # the Amapa warning lists three municipality codes


def test_old_warnings_are_hidden_and_announced():
    layer = inmet.InmetAlertsLayer()
    layer.items = inmet.parse_alerts(SAMPLE)
    layer.data_time = time.time() - 2 * 3600
    render = layer.build(AMAPA_VIEW)
    assert not render.bg_cells and not render.markers
    assert layer.legend_lines()[1].text.startswith("no update since")


def test_legend_has_one_entry_per_colour_and_says_so_when_there_are_none():
    layer = inmet.InmetAlertsLayer()
    layer.items = inmet.parse_alerts(SAMPLE)
    layer.data_time = time.time()
    layer.render(AMAPA_VIEW)
    lines = layer.legend_lines()
    assert len(lines) == 2 and lines[0].text == layer.source_name and lines[0].bold
    assert lines[1].legend_items == (("■", "#fffe00", "Perigo Potencial"),)

    layer.items = []
    lines = layer.legend_lines()
    assert [line.text for line in lines] == [layer.source_name, "no active warnings"]
    assert all(line.text != "INMET" for line in lines)  # the credit is in the tab attribution


def _shown_layer():
    layer = inmet.InmetAlertsLayer()
    layer.enabled = True
    layer.items = inmet.parse_alerts(SAMPLE)
    layer.data_time = time.time() - 60
    return layer


def test_the_title_line_has_its_own_switch_and_v_flips_it():
    layer = _shown_layer()
    title = layer.legend_lines()[0]
    assert title.action == "br_inmet_alerts.toggle" and title.choices == ("on", "off")
    assert title.choice_index == 0

    assert layer.handle_key(ord("x")) is False
    assert layer.handle_key(ord("V")) is True
    assert layer.shown is False
    assert layer.enabled is True, "the key must not turn the layer off for the tab (its line would vanish)"
    assert [line.choice_index for line in layer.legend_lines()] == [1]  # the title and its switch only

    layer.press_legend("br_inmet_alerts.toggle")
    assert layer.shown is True and layer.legend_lines()[0].choice_index == 0
    layer.handle_key(ord("v"))
    assert layer.shown is False


def test_switched_off_it_draws_nothing_fetches_nothing_and_keeps_its_line(monkeypatch):
    layer = _shown_layer()
    layer.render(AMAPA_VIEW)
    layer.select(dict(layer.items[1]))
    layer.press_legend("br_inmet_alerts.toggle")
    render = layer.render(AMAPA_VIEW)
    assert render.markers == [] and not render.bg_cells
    assert layer.last_markers == [] and layer.selected is None
    assert layer.legend_visible(), "the line carries the switch, so it stays in the legend"

    testing.patch_core(monkeypatch, fetching=True)
    monkeypatch.setattr(inmet, "get", lambda *a, **k: pytest.fail("a switched-off layer must not fetch"))
    assert layer.refresh_if_due(force=True) is False


def test_with_no_warning_in_view_the_legend_keeps_the_switch_and_the_key():
    # TerrascopeRmsp#42: the key follows the switch alone, not what this view drew.
    layer = _shown_layer()
    layer.render(View(-46.6, -23.5, 64.0, 80, 24))  # São Paulo: no warning of the sample there
    assert layer.legend_visible() and not layer.drawn
    lines = layer.legend_lines()
    assert lines[0].action == "br_inmet_alerts.toggle"
    assert len(lines) == 2 and lines[1].legend_items == layer.legend_key()
    layer.toggle_shown()
    assert len(layer.legend_lines()) == 1, "off: the title and its switch only"


def test_fetch_writes_the_cache_with_pacing(cache, monkeypatch):
    calls = []

    def answer(url, timeout, **kwargs):
        calls.append((url, kwargs))
        return 200, SAMPLE, {}

    monkeypatch.setattr(inmet, "get", answer)
    layer = inmet.InmetAlertsLayer()
    layer.enabled = True
    assert layer.refresh_if_due(force=True) is True
    assert calls == [(inmet.ALERTS_URL, {"min_gap": 1.0})]
    assert store.path("inmet", "avisos_ativos.json").read_bytes() == SAMPLE
    layer.reload()
    assert len(layer.items) == 2 and not layer.has_problem()


def test_an_html_answer_is_an_error_and_the_old_cache_stays(cache, monkeypatch):
    store.write_bytes(store.path("inmet", "avisos_ativos.json"), SAMPLE)
    monkeypatch.setattr(inmet, "get", lambda *args, **kwargs: (200, b"<html>busy</html>", {}))
    layer = inmet.InmetAlertsLayer()
    layer.enabled = True
    with pytest.raises(SourceError) as failure:
        layer.refresh_if_due(force=True)
    assert "unexpected payload" in str(failure.value)
    assert store.path("inmet", "avisos_ativos.json").read_bytes() == SAMPLE
    layer.reload()
    assert len(layer.items) == 2


def test_a_failed_fetch_keeps_the_last_good_warnings(cache, monkeypatch):
    store.write_bytes(store.path("inmet", "avisos_ativos.json"), SAMPLE)

    def down(*args, **kwargs):
        raise SourceError("HTTP 503")

    monkeypatch.setattr(inmet, "get", down)
    layer = inmet.InmetAlertsLayer()
    layer.enabled = True
    with pytest.raises(SourceError):
        layer.refresh_if_due(force=True)
    layer.reload()
    assert len(layer.items) == 2
    assert layer.status == "update failed: HTTP 503"


def test_no_cache_and_no_answer_says_no_data_yet(cache):
    layer = inmet.InmetAlertsLayer()
    layer.reload()
    assert layer.items == []
    assert layer.legend_lines()[1].text == "no data yet"


def test_an_empty_answer_from_the_service_is_no_warnings(cache, monkeypatch):
    monkeypatch.setattr(inmet, "get", lambda *args, **kwargs: (200, b'{"hoje": [], "futuro": []}', {}))
    layer = inmet.InmetAlertsLayer()
    layer.enabled = True
    layer.refresh_if_due(force=True)
    layer.reload()
    assert layer.items == []
    assert layer.legend_lines()[1].text == "no active warnings"


def test_offline_never_fetches(cache, monkeypatch):
    calls = []
    monkeypatch.setattr(inmet, "get", lambda *args, **kwargs: calls.append(args) or (200, SAMPLE, {}))
    testing.patch_core(monkeypatch, fetching=False)
    layer = inmet.InmetAlertsLayer()
    layer.enabled = True
    assert layer.refresh_if_due(force=True) is False
    assert calls == []


def test_warning_texts_switch_to_portuguese(cache):
    layer = inmet.InmetAlertsLayer()
    layer.items = []
    layer.data_time = time.time()
    with testing.in_language("pt_BR"):
        assert layer.legend_lines()[1].text == "sem avisos ativos"
    assert layer.legend_lines()[1].text == "no active warnings"


# ---- zoomed in: edge in full colour, the inside tinted over land or water ----

def _zoomed(width=20, height=12):
    from terrascope.api import View
    return View(-46.6, -23.5, inmet.TINT_ZOOM * 2, width, height)


def _covering(view, colour="#ffff00"):
    """A warning much bigger than the view."""
    w, s = view.origin_lon - 5, view.origin_lat - view.lat_span - 5
    e, n = view.origin_lon + view.lon_span + 5, view.origin_lat + 5
    return {"id": "big", "color": colour, "rings": [Ring([[w, s], [e, s], [e, n], [w, n], [w, s]])]}


def test_tint_mixes_the_colour_over_the_base():
    assert inmet.tint("#ffffff", "#000000", 0.5) == "#808080"
    assert inmet.tint("#ff0000", "#0f0f15ff", 0.0) == "#0f0f15"   # alpha of the base ignored


def test_an_area_covering_a_zoomed_in_view_is_only_tinted():
    view = _zoomed()
    land = np.zeros((view.height, view.width), dtype=bool)
    land[:, : view.width // 2] = True
    cells = inmet.warning_cells([_covering(view)], view, land)
    assert len(cells) == view.width * view.height
    colours = set(cells.values())
    assert "#ffff00" not in colours        # no edge inside the view: nothing in full colour
    from terrascope import api
    assert cells[(0, 0)] == inmet.tint("#ffff00", api.CFG["map"]["land_color"])
    assert cells[(view.width - 1, 0)] == inmet.tint("#ffff00", api.CFG["map"]["water_color"])


def test_the_edge_of_an_area_keeps_the_full_colour_when_zoomed_in():
    view = _zoomed()
    lon_step, lat_step = view.lon_span / view.width, view.lat_span / view.height
    w, n = view.origin_lon + 4 * lon_step, view.origin_lat - 3 * lat_step
    e, s = view.origin_lon + 12 * lon_step, view.origin_lat - 9 * lat_step
    alert = {"id": "box", "color": "#ff0000", "rings": [Ring([[w, s], [e, s], [e, n], [w, n], [w, s]])]}
    cells = inmet.warning_cells([alert], view)
    assert cells[(4, 3)] == "#ff0000" and cells[(11, 8)] == "#ff0000"     # corners: edge
    assert cells[(8, 6)] != "#ff0000"                                     # inside: tinted


def test_without_edges_the_edge_is_tinted_like_the_inside():
    view = _zoomed()
    lon_step, lat_step = view.lon_span / view.width, view.lat_span / view.height
    w, n = view.origin_lon + 4 * lon_step, view.origin_lat - 3 * lat_step
    e, s = view.origin_lon + 12 * lon_step, view.origin_lat - 9 * lat_step
    alert = {"id": "box", "color": "#ff0000", "rings": [Ring([[w, s], [e, s], [e, n], [w, n], [w, s]])]}
    with_edges = inmet.warning_cells([alert], view)
    cells = inmet.warning_cells([alert], view, edges=False)
    assert cells.keys() == with_edges.keys()                   # the same area
    assert "#ff0000" not in cells.values()                     # no cell in the full colour
    assert cells[(4, 3)] == cells[(8, 6)]                      # the corner tinted like the inside
    layer = inmet.InmetAlertsLayer()
    assert layer.edge_cells                                    # the INMET layer keeps its edges


def test_wide_views_keep_the_full_fill():
    alert = {"id": "a", "color": "#ff0000", "rings": [Ring([[2, 2], [5, 2], [5, 5], [2, 5], [2, 2]])]}
    assert set(inmet.warning_cells([alert], _grid()).values()) == {"#ff0000"}


class _FilledLayer(inmet.InmetAlertsLayer):
    skip_covering_fill = False


def test_the_layer_takes_the_land_from_the_frame():
    from PIL import Image
    view = _zoomed()
    layer = _FilledLayer()   # an area over the whole view keeps its tint only when the fill is kept
    layer.items = [dict(_covering(view), lon=-46.6, lat=-23.5, event="x", severity="Perigo Potencial")]
    layer.data_time = time.time()
    mask = Image.new("L", (view.width * 2, view.height * 4), 0)   # all water
    render = layer.render_with_land(view, mask)
    from terrascope import api
    assert set(render.bg_cells.values()) == {inmet.tint("#ffff00", api.CFG["map"]["water_color"])}


def test_tint_accepts_every_map_colour_form_of_the_core(monkeypatch):
    testing.patch_core(monkeypatch, values={"map.transparent_blend_color": "#000000"})
    assert inmet.tint("#ffffff", False, 0.5) == "#808080"            # transparent: over the blend colour
    assert inmet.tint("#000000", "#fff", 0.0) == "#ffffff"           # 3-digit form
    assert inmet.tint("#000000", "#ffffff80", 0.0) == "#808080"      # alpha composited, not dropped


def test_an_earlier_edge_is_not_hidden_by_a_later_area():
    view = _zoomed()
    lon_step, lat_step = view.lon_span / view.width, view.lat_span / view.height

    def box(x0, y0, x1, y1, colour, ident):
        w, n = view.origin_lon + x0 * lon_step, view.origin_lat - y0 * lat_step
        e, s = view.origin_lon + x1 * lon_step, view.origin_lat - y1 * lat_step
        return {"id": ident, "color": colour, "rings": [Ring([[w, s], [e, s], [e, n], [w, n], [w, s]])]}

    small = box(6, 4, 12, 9, "#ffff00", "small")
    big = _covering(view, "#ff8800")
    cells = inmet.warning_cells([small, big], view)
    assert cells[(6, 4)] == "#ffff00"            # the small area's corner stays in its colour


def test_the_cells_follow_a_new_land_mask_for_the_same_view():
    from PIL import Image
    view = _zoomed()
    layer = _FilledLayer()   # an area over the whole view keeps its tint only when the fill is kept
    layer.items = [dict(_covering(view), lon=-46.6, lat=-23.5, event="x", severity="Perigo Potencial")]
    layer.data_time = time.time()
    water = Image.new("L", (view.width * 2, view.height * 4), 0)
    land = Image.new("L", (view.width * 2, view.height * 4), 255)
    first = set(layer.render_with_land(view, water).bg_cells.values())
    second = set(layer.render_with_land(view, land).bg_cells.values())
    assert first != second


def _inside_ring_one_edge_at_a_time(lon, lat, points):
    """The crossing-number test as first written (one edge per step), kept as the reference."""
    inside = np.zeros(lon.shape, dtype=bool)
    x0, y0 = points[:, 0], points[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    for xa, ya, xb, yb in zip(x0.tolist(), y0.tolist(), x1.tolist(), y1.tolist()):
        if ya == yb:
            continue
        crosses = (ya > lat) != (yb > lat)
        x_at = (xb - xa) * (lat - ya) / (yb - ya) + xa
        inside ^= crosses & (lon < x_at)
    return inside


def test_inside_ring_matches_the_one_edge_at_a_time_test(monkeypatch):
    # Small edge blocks too, so the blocked loop runs more than once.
    monkeypatch.setattr(geo, "EDGE_CHUNK_CELLS", 4096)
    rng = np.random.default_rng(7)
    lon, lat = np.meshgrid(np.linspace(-47.0, -46.0, 97), np.linspace(-24.0, -23.0, 61))
    for vertices in (3, 17, 250):
        angles = np.sort(rng.uniform(0, 2 * np.pi, vertices))
        radius = rng.uniform(0.1, 0.45, vertices)
        ring = np.column_stack((-46.5 + radius * np.cos(angles), -23.5 + radius * np.sin(angles)))
        ring[::5, 1] = ring[0, 1]   # some horizontal edges
        assert np.array_equal(geo.inside_ring(lon, lat, ring), _inside_ring_one_edge_at_a_time(lon, lat, ring))
    far = np.array([[10.0, 10.0], [11.0, 10.0], [11.0, 11.0]])   # outside the grid entirely
    assert not geo.inside_ring(lon, lat, far).any()


# -- a warning over the whole view -------------------------------------------------------

def test_an_area_over_every_cell_is_handed_back_not_drawn():
    whole = inmet._alert(_warning("1", _square(-1, 11)))
    part = inmet._alert(_warning("2", _square(2, 4), aviso_cor="#ff0000"))
    covering = []
    cells = inmet.warning_cells([whole, part], _grid(), covering=covering)
    assert covering == [whole]
    assert set(cells.values()) == {"#ff0000"}, "only the partial area is drawn"
    assert len(inmet.warning_cells([whole, part], _grid())) == 100, "without the list, both are drawn as before"


def test_an_area_with_a_hole_in_view_is_drawn_as_usual():
    holed = {"type": "Polygon", "coordinates": [
        [[-1, -1], [11, -1], [11, 11], [-1, 11], [-1, -1]],
        [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]]}
    alert = inmet._alert(_warning("1", json.dumps(holed)))
    covering = []
    cells = inmet.warning_cells([alert], _grid(), covering=covering)
    assert covering == [] and cells


SAO_PAULO_VIEW = View(-46.6, -23.5, 64.0, 80, 24)


def _layer_with(*raws):
    layer = inmet.InmetAlertsLayer()
    layer.enabled = True
    layer.items = [inmet._alert(raw) for raw in raws]
    layer.data_time = time.time() - 60
    return layer


def test_a_warning_over_the_whole_view_is_named_in_the_legend_instead():
    layer = _layer_with(_warning("1", _square(-60, -10), aviso_cor="#ffd60a", descricao="Chuvas Intensas"))
    render = layer.render(SAO_PAULO_VIEW)
    assert not render.bg_cells, "the view keeps the map's own colours"
    lines = layer.legend_lines()
    assert lines[0].action == "br_inmet_alerts.toggle"
    assert lines[-1].legend_items == (("■", "#ffd60a", "whole view: Perigo Potencial, Chuvas Intensas"),)

    layer.render(View(-35.0, -5.0, 64.0, 80, 24))  # out of the area: nothing drawn, no "whole view" item
    items = [item for line in layer.legend_lines()[1:] for item in line.legend_items]
    assert items and not any(label.startswith("whole view") for _glyph, _colour, label in items)


def test_two_warnings_of_the_same_kind_over_the_whole_view_get_one_line():
    same = dict(aviso_cor="#ffd60a", descricao="Tempestade")
    layer = _layer_with(_warning("1", _square(-60, -10), **same), _warning("2", _square(-61, -9), **same),
                        _warning("3", _square(-60, -10), aviso_cor="#ff9500", descricao="Chuvas Intensas"))
    layer.render(SAO_PAULO_VIEW)
    assert layer.legend_lines()[-1].legend_items == (
        ("■", "#ffd60a", "whole view: Perigo Potencial, Tempestade"),
        ("■", "#ff9500", "whole view: Perigo Potencial, Chuvas Intensas"))


def test_a_subclass_can_keep_the_fill_over_the_whole_view():
    class Filled(inmet.InmetAlertsLayer):
        skip_covering_fill = False

    layer = Filled()
    layer.enabled = True
    layer.items = [inmet._alert(_warning("1", _square(-60, -10)))]
    layer.data_time = time.time() - 60
    assert layer.render(SAO_PAULO_VIEW).bg_cells
    assert all("whole view" not in str(line.legend_items) for line in layer.legend_lines())


def test_the_whole_view_line_switches_to_portuguese():
    with testing.in_language("pt_BR"):
        layer = _layer_with(_warning("1", _square(-60, -10), descricao="Chuvas Intensas"))
        layer.render(SAO_PAULO_VIEW)
        assert layer.legend_lines()[-1].legend_items[0][2] == "vista inteira: Perigo Potencial, Chuvas Intensas"


# ---- the warnings in force, and the severity order (issue #5) ------------------------------

def _timed(ident, start, end, severity="Perigo Potencial"):
    return {"id": ident, "start": start, "end": end, "severity": severity}


def test_only_the_warnings_in_force_today_are_current():
    now = datetime(2026, 12, 23, 9, 30)
    alerts = [
        _timed("today", "2026-12-23 00:00", "2026-12-23 23:59"),
        _timed("since yesterday", "2026-12-22 00:00", "2026-12-23 23:59"),
        _timed("later today", "2026-12-23 10:00", "2026-12-25 22:00"),   # INMET's "Hoje" lists it
        _timed("tomorrow", "2026-12-24 00:00", "2026-12-24 23:59"),
        _timed("christmas", "2026-12-25 00:00", "2026-12-25 23:59"),
        _timed("ended", "2026-12-22 00:00", "2026-12-23 09:00"),
        _timed("no times", "", ""),
        {"id": "a CGE state", "severity": "Atenção"},
    ]
    assert [alert["id"] for alert in inmet.current_alerts(alerts, now)] == [
        "today", "since yesterday", "later today", "no times", "a CGE state"]


def test_the_23_12_payload_draws_only_the_seven_warnings_of_today():
    """The answer of 23/12/2026 at about 10:00 (ids and times; one square per warning):
    hoje 7 warnings, futuro 10, of which 3 are also in hoje and 7 start on 24-26/12."""
    hoje = [("56801", "2026-12-22 00:00", "2026-12-23 23:59", "Perigo Potencial"),
            ("56821", "2026-12-23 09:00", "2026-12-23 23:59", "Perigo Potencial"),
            ("56814", "2026-12-23 10:00", "2026-12-25 22:00", "Perigo Potencial"),
            ("56819", "2026-12-23 09:00", "2026-12-23 23:59", "Perigo Potencial"),
            ("56808", "2026-12-23 00:00", "2026-12-23 23:59", "Perigo"),
            ("56816", "2026-12-23 09:00", "2026-12-28 23:59", "Grande Perigo"),
            ("56822", "2026-12-23 00:00", "2026-12-23 23:59", "Perigo")]
    futuro = [("56811", "2026-12-25 00:00", "2026-12-25 23:59", "Perigo Potencial"),
              ("56815", "2026-12-26 00:00", "2026-12-26 23:59", "Perigo Potencial"),
              ("56812", "2026-12-25 00:00", "2026-12-25 23:59", "Perigo"),
              ("56813", "2026-12-25 00:00", "2026-12-25 23:59", "Perigo Potencial"),
              ("56817", "2026-12-26 00:00", "2026-12-26 23:59", "Perigo Potencial"),
              ("56820", "2026-12-26 00:00", "2026-12-26 23:59", "Perigo"),
              ("56824", "2026-12-24 00:00", "2026-12-24 23:59", "Perigo")]
    futuro += [warning for warning in hoje if warning[0] in ("56814", "56816", "56808")]

    def raw(ident, start, end, severity):
        return _warning(ident, _square(0, 1), inicio=start, fim=end, severidade=severity)

    payload = json.dumps({"hoje": [raw(*w) for w in hoje], "futuro": [raw(*w) for w in futuro]}).encode()
    alerts = inmet.parse_alerts(payload)
    assert len(alerts) == 14
    current = inmet.current_alerts(alerts, datetime(2026, 12, 23, 10, 0))
    assert [alert["id"] for alert in current] == [warning[0] for warning in hoje]


def _box(x0, y0, x1, y1, colour, ident, severity):
    """An area over cells x0..x1-1, rows y0..y1-1 of _grid() (one degree per cell)."""
    w, e, n, s = x0, x1, 10 - y0, 10 - y1
    return {"id": ident, "color": colour, "severity": severity,
            "rings": [Ring([[w, s], [e, s], [e, n], [w, n], [w, s]])]}


def test_the_worst_severity_shows_where_areas_overlap():
    red = _box(0, 0, 6, 6, "#f80703", "red", "Grande Perigo")
    orange = _box(2, 2, 8, 8, "#f96602", "orange", "Perigo")
    yellow = _box(4, 4, 10, 10, "#fffe00", "yellow", "Perigo Potencial")
    cells = inmet.warning_cells([red, yellow, orange], _grid())   # the API's order: red first
    assert cells[(5, 5)] == "#f80703"     # inside all three
    assert cells[(7, 7)] == "#f96602"     # orange and yellow
    assert cells[(9, 9)] == "#fffe00"
    assert cells[(0, 0)] == "#f80703"


def test_one_severity_keeps_the_api_order():
    first = _box(0, 0, 6, 6, "#fffe00", "1", "Perigo Potencial")
    second = _box(3, 3, 9, 9, "#ffff00", "2", "Perigo Potencial")
    assert inmet.warning_cells([first, second], _grid())[(4, 4)] == "#ffff00"
    assert inmet.warning_cells([second, first], _grid())[(4, 4)] == "#fffe00"


def test_a_milder_outline_does_not_cross_a_worse_area_when_zoomed_in():
    view = _zoomed()
    lon_step, lat_step = view.lon_span / view.width, view.lat_span / view.height

    def box(x0, y0, x1, y1, colour, ident, severity):
        w, n = view.origin_lon + x0 * lon_step, view.origin_lat - y0 * lat_step
        e, s = view.origin_lon + x1 * lon_step, view.origin_lat - y1 * lat_step
        return {"id": ident, "color": colour, "severity": severity,
                "rings": [Ring([[w, s], [e, s], [e, n], [w, n], [w, s]])]}

    yellow = box(2, 2, 14, 10, "#fffe00", "yellow", "Perigo Potencial")
    red = box(8, 0, 20, 12, "#f80703", "red", "Grande Perigo")
    cells = inmet.warning_cells([red, yellow], view)
    red_tint = inmet.tint("#f80703", api.CFG["map"]["land_color"])
    assert cells[(10, 2)] == red_tint     # yellow's top edge, inside the red area: the red tint
    assert cells[(2, 2)] == "#fffe00"     # yellow's own corner, outside red
    assert cells[(8, 5)] == "#f80703"     # red's edge over yellow's inside


def test_the_layer_draws_marks_and_keys_only_the_current_warnings(monkeypatch):
    today = _warning("today", _square(-52, -51), inicio="2026-12-23 00:00", fim="2026-12-23 23:59")
    later = _warning("later", _square(-52, -51), inicio="2026-12-25 00:00", fim="2026-12-25 23:59",
                     severidade="Perigo", aviso_cor="#F96602")
    layer = inmet.InmetAlertsLayer()
    layer.items = inmet.parse_alerts(json.dumps({"hoje": [today], "futuro": [later]}).encode())
    layer.data_time = time.time()
    view = View(-51.5, -51.5, 5.0, 182, 50)   # over the squares at lon and lat -52..-51
    monkeypatch.setattr(inmet, "brasilia_now", lambda: datetime(2026, 12, 23, 12, 0))
    render = layer.render(view)
    assert [marker.item["id"] for marker in render.markers] == ["today"]
    assert set(render.bg_cells.values()) <= {"#fffe00"}
    assert layer.legend_key() == inmet.key(("#fffe00", "Perigo Potencial"))

    monkeypatch.setattr(inmet, "brasilia_now", lambda: datetime(2026, 12, 25, 12, 0))
    render = layer.render(view)
    assert [marker.item["id"] for marker in render.markers] == ["later"]
    assert set(render.bg_cells.values()) <= {"#f96602"}

    monkeypatch.setattr(inmet, "brasilia_now", lambda: datetime(2026, 12, 27, 12, 0))
    layer.render(view)
    assert [line.text for line in layer.legend_lines()][1:] == ["no active warnings"]


# ---- braille edges on the tabs that ask for them (BrCore#9) ----------------

def _boxed_layer(monkeypatch, tab):
    view = _zoomed(40, 20)
    lon_step, lat_step = view.lon_span / view.width, view.lat_span / view.height
    w, n = view.origin_lon + 8 * lon_step, view.origin_lat - 4 * lat_step
    e, s = view.origin_lon + 30 * lon_step, view.origin_lat - 15 * lat_step
    polygon = json.dumps({"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]})
    layer = _layer_with(_warning("1", polygon, aviso_cor="#ff0000"))
    monkeypatch.setattr(inmet, "BRAILLE_EDGE_TABS", {"grande_sp"})
    layer.tab = tab
    return layer, view


def test_on_a_braille_edge_tab_the_edge_is_braille_in_the_warning_colour(monkeypatch):
    layer, view = _boxed_layer(monkeypatch, "grande_sp")
    render = layer.render(view)
    assert render.bg_cells and "#ff0000" not in render.bg_cells.values()   # tinted, no full-colour cell
    (lines, colour), = render.line_layers
    assert colour == "#ff0000"
    edge = {(x, y) for y, line in enumerate(lines) for x, char in enumerate(line) if char not in "\u2800 "}
    assert (8, 4) in edge and (29, 14) in edge and (18, 9) not in edge    # the corners, not the inside


def test_other_tabs_keep_the_full_colour_edge_cells(monkeypatch):
    for tab in ("brasil", ""):                     # "" = a core that does not tell the tab
        layer, view = _boxed_layer(monkeypatch, tab)
        render = layer.render(view)
        assert "#ff0000" in render.bg_cells.values() and not render.line_layers


def test_wide_views_keep_the_fill_on_a_braille_edge_tab(monkeypatch):
    layer, _view = _boxed_layer(monkeypatch, "grande_sp")
    assert not layer.render(View(-46.6, -23.5, inmet.TINT_ZOOM / 2, 40, 20)).line_layers


# -- gaps found by mutation testing ------------------------------------------------------

def test_a_view_across_the_antimeridian_draws_the_area_past_it():
    # Cell centres run from lon 175.5 to 184.5, that is -175.5 past 180.
    view = SimpleNamespace(width=10, height=10, origin_lon=175.0, origin_lat=10.0,
                           lon_span=10.0, lat_span=10.0, zoom=1.0)
    alert = {"id": "a", "color": "#ff0000", "rings": [Ring([[-179, 2], [-176, 2], [-176, 5], [-179, 5], [-179, 2]])]}
    assert set(inmet.warning_cells([alert], view)) == {(x, y) for x in (6, 7, 8) for y in (5, 6, 7)}


@pytest.mark.parametrize("zoom, tinted", [(inmet.TINT_ZOOM, True), (np.nextafter(inmet.TINT_ZOOM, 0), False)])
def test_the_inside_is_tinted_from_the_tint_zoom_on(zoom, tinted):
    view = SimpleNamespace(width=10, height=10, origin_lon=0.0, origin_lat=10.0,
                           lon_span=10.0, lat_span=10.0, zoom=zoom)
    alert = {"id": "a", "color": "#ff0000", "rings": [Ring([[2, 2], [5, 2], [5, 5], [2, 5], [2, 2]])]}
    cells = inmet.warning_cells([alert], view)
    assert cells[(2, 5)] == "#ff0000"                  # an edge cell keeps the full colour either way
    assert (cells[(3, 6)] != "#ff0000") is tinted      # the middle cell of the 3 x 3 area


def test_switching_off_forgets_the_warnings(cache):
    layer = _layer_with(_warning("1", _square(-60, -10)))
    layer.render(SAO_PAULO_VIEW)
    layer.toggle()
    assert not layer.enabled and layer.items == []


def test_the_warnings_are_drawn_over_the_sabesp_sectors():
    # TerrascopeRmsp#43: the sectors' tint would otherwise cover the warning inside them.
    assert "sabesp_pressao" in inmet.InmetAlertsLayer.draw_after


def test_only_the_full_colour_under_a_name_is_softened():
    from terrascope.api import Marker
    cells = {(3, 2): "#ffff00", (4, 2): "#525210", (9, 2): "#ff0000", (3, 3): "#ffff00"}
    names = [Marker(2, 2, "#ffffff", label="• Goiânia"), Marker(3, 3, "#ffffff", label=" "),
             Marker(3, 3, "#ffffff", glyph="!")]
    land = inmet.CFG["map"]["land_color"]
    assert inmet.name_cells(names, cells) == {(3, 2): inmet.tint("#ffff00", land), (9, 2): inmet.tint("#ff0000", land)}


def test_the_names_of_the_cities_are_read_over_a_warning():
    # Zoomed out a warning is in the full colour all over (TerrascopeRmsp#81).
    from terrascope.api import LayerRender, Marker
    from terrascope_br_core import drawn
    layer = _shown_layer()
    plain = layer.render(AMAPA_VIEW).bg_cells
    x, y = next(cell for cell, colour in plain.items() if max(inmet.shown_colour(colour)) > inmet.FULL_COLOUR)

    class Cities:
        name, enabled, shown = "br_global_temp", True, True
    cities = Cities()
    drawn.note(cities, AMAPA_VIEW, LayerRender(None, "#000000", markers=[Marker(x, y, "#ffffff", label="A")]))
    named = layer.render(AMAPA_VIEW).bg_cells
    assert named[(x, y)] == inmet.tint(plain[(x, y)], inmet.CFG["map"]["land_color"])
    assert {cell: colour for cell, colour in named.items() if cell != (x, y)} == {
        cell: colour for cell, colour in plain.items() if cell != (x, y)}
    cities.shown = False
    assert layer.render(AMAPA_VIEW).bg_cells == plain
