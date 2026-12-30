"""INMET warnings drawn by their list of municipalities from MUNICIPALITY_ZOOM on (#32)."""

import json

import numpy as np
import pytest

from terrascope import testing
from terrascope.api import View
from terrascope_br_core import store
from terrascope_br_core.geo import dot_codes
from terrascope_br_core.sources import ibge, inmet, shapes

VIEW = View(-46.5, -23.5, 100, 100, 40)
A, B, C = "3500001", "3500002", "3100001"     # side by side, A and B in state 35, C in state 31


def _ring(west, south, east, north):
    return [[west, south], [east, south], [east, north], [west, north], [west, south]]


def _file(name, features):
    store.write_bytes(store.path("ibge", name), json.dumps({"features": [
        {"type": "Feature", "properties": {"codarea": code}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
        for code, ring in features]}).encode())


def _warning(ident="1", codes=(A, B, C), severity="Perigo", colour="#FF9500"):
    # The polygon: a triangle that crosses the municipalities.
    triangle = [[-46.9, -23.9], [-46.1, -23.9], [-46.1, -23.1], [-46.9, -23.9]]
    return inmet._alert({"id": ident, "descricao": "Chuva", "severidade": severity, "aviso_cor": colour,
                         "geocodes": ",".join(codes), "poligono": json.dumps(
                             {"type": "Polygon", "coordinates": [triangle]})})


@pytest.fixture
def layer(tmp_path, monkeypatch):
    testing.patch_core(monkeypatch, cache_dir=tmp_path, fetching=True)
    ibge._parsed.clear()
    _file("ufs.geojson", [("35", _ring(-47.0, -24.0, -46.4, -23.0)), ("31", _ring(-46.4, -24.0, -46.0, -23.0))])
    _file("mun-35-minima.geojson", [(A, _ring(-46.8, -23.6, -46.6, -23.4)), (B, _ring(-46.6, -23.6, -46.4, -23.4))])
    _file("mun-31-minima.geojson", [(C, _ring(-46.4, -23.6, -46.2, -23.4))])
    made = inmet.InmetAlertsLayer()
    made.enabled = made.shown = True
    made.items = [_warning()]
    made.data_time = inmet.time.time()
    monkeypatch.setattr(made, "stamp_file", lambda: store.path("inmet", "x.json"))
    store.write_bytes(store.path("inmet", "x.json"), b"{}")
    yield made
    ibge._parsed.clear()


def _inside(cells, lon, lat, view=VIEW):
    return view.to_cell(lon, lat) in cells


def test_the_polygon_stays_until_the_files_are_read_without_asking_inmet(layer, monkeypatch):
    monkeypatch.setattr(layer, "fetch", lambda: pytest.fail("INMET was asked for a new outline file"))
    before = layer.render(VIEW).bg_cells
    assert _inside(before, -46.15, -23.7) and not _inside(before, -46.75, -23.45)
    assert layer.is_due()
    layer.refresh_if_due()
    assert not layer.is_due() and layer.dirty
    after = layer.render(VIEW).bg_cells
    assert not _inside(after, -46.15, -23.7) and _inside(after, -46.75, -23.45)


def test_below_the_zoom_the_polygon_is_drawn_and_no_file_is_wanted(layer):
    view = View(-46.5, -23.5, inmet.MUNICIPALITY_ZOOM - 1, 100, 40)
    layer._shapes.want(["35"], 100)
    layer.render(view)
    assert not layer._shapes.is_due() and not layer._areas


def test_the_edge_goes_round_the_group_and_not_between_its_municipalities(layer, monkeypatch):
    monkeypatch.setattr(inmet, "BRAILLE_EDGE_TABS", {"t"})
    layer.tab = "t"
    layer.render(VIEW)
    layer.refresh_if_due()
    [(lines, colour)] = layer.render(VIEW).line_layers
    dots = dot_codes(lines, VIEW) != 0
    assert colour == "#ff9500"
    _x, middle = VIEW.to_cell(-46.5, -23.5)
    west, east = VIEW.to_cell(-46.8, -23.5)[0], VIEW.to_cell(-46.2, -23.5)[0]
    row = np.nonzero(dots[middle])[0]
    # Only the west and east sides: nothing at A|B, nor at B|C, the border of two states' files.
    assert len(row) and all(min(abs(x - west), abs(x - east)) <= 1 for x in row)


def test_a_municipality_out_of_the_list_is_left_out(layer):
    layer.items = [_warning(codes=(A, C))]
    layer.render(VIEW)
    layer.refresh_if_due()
    cells = layer.render(VIEW).bg_cells
    assert _inside(cells, -46.7, -23.5) and _inside(cells, -46.3, -23.5) and not _inside(cells, -46.5, -23.5)


@pytest.mark.parametrize("codes", ((), ("abc",), ("3599999",)))
def test_a_list_that_cannot_be_used_keeps_the_polygon(layer, codes):
    layer.items = [_warning(codes=codes)]
    layer.render(VIEW)
    layer.refresh_if_due()
    assert _inside(layer.render(VIEW).bg_cells, -46.15, -23.7)


def test_an_unreadable_file_keeps_the_polygon_and_is_not_read_again(layer):
    store.write_bytes(store.path("ibge", "mun-31-minima.geojson"), b"not json")
    layer.render(VIEW)
    layer.refresh_if_due()
    assert _inside(layer.render(VIEW).bg_cells, -46.15, -23.7) and not layer.is_due()


def test_offline_the_cached_files_are_read_at_once(layer, monkeypatch):
    testing.patch_core(monkeypatch, fetching=False)
    assert _inside(layer.render(VIEW).bg_cells, -46.75, -23.45)


def test_a_click_inside_selects_the_worst_warning_after_the_marks(layer):
    layer.items = [_warning("bad", severity="Grande Perigo", colour="#FF0000"), _warning("mild", codes=(A, B))]
    layer.render(VIEW)
    layer.refresh_if_due()
    layer.render(VIEW)
    [(distance, item)] = layer.hit_test_all(*VIEW.to_cell(-46.7, -23.42))
    assert item is layer.items[0] and distance > inmet.CLICK_RADIUS
    assert layer.hit_test_all(*VIEW.to_cell(-46.7, -23.7)) == []


def test_the_file_of_the_zoom_comes_first_then_the_best_other(layer):
    assert shapes.best_file("35", 200)[0].name == "mun-35-minima.geojson"
    _file("mun-35-intermediaria.geojson", [(A, _ring(-46.8, -23.6, -46.6, -23.4))])
    assert shapes.best_file("35", 200)[0].name == "mun-35-intermediaria.geojson"
    assert shapes.best_file("35", 40)[0].name == "mun-35-intermediaria.geojson"
    assert shapes.best_file("99", 40) is None
