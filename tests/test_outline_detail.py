"""Levels of detail of the IBGE outlines: national files up to UF_DETAIL_ZOOM, then
one file per state in view ("intermediaria", then "maxima"), and never a national
file for a zoomed-in view."""

import json
import os

import pytest

from terrascope import testing
from terrascope.api import View
from terrascope_br_core import store
from terrascope_br_core.sources import ibge

SP = "35"
RJ = "33"


def _square(west, south, east, north):
    return [[[west, south], [east, south], [east, north], [west, north], [west, south]]]


def _collection(features):
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"codarea": code},
         "geometry": {"type": "Polygon", "coordinates": _square(*box)}}
        for code, box in features
    ]}).encode("utf-8")


@pytest.fixture
def cache(tmp_path, monkeypatch):
    testing.patch_core(monkeypatch, cache_dir=tmp_path)
    testing.patch_core(monkeypatch, fetching=True)
    ibge._parsed.clear()
    # Two "states": SP around the city of São Paulo, RJ well to the east.
    store.write_bytes(store.path("ibge", "ufs.geojson"),
                      _collection([(SP, (-53.0, -25.5, -44.0, -19.5)), (RJ, (-44.3, -23.5, -40.5, -20.5))]))
    return tmp_path


@pytest.fixture
def downloads(monkeypatch):
    urls = []

    def fake_get(url, timeout, **kwargs):
        urls.append(url)
        return 200, _collection([("x", (-46.8, -23.7, -46.4, -23.4))]), {}

    monkeypatch.setattr(ibge, "get", fake_get)
    return urls


def _view(zoom, lon=-46.6, lat=-23.55):
    return View(lon, lat, zoom, 108, 58)


def test_quality_by_zoom():
    assert ibge.detail_quality(8) is None
    assert ibge.detail_quality(ibge.UF_DETAIL_ZOOM) == "intermediaria"
    assert ibge.detail_quality(ibge.UF_MAX_DETAIL_ZOOM - 1) == "intermediaria"
    assert ibge.detail_quality(ibge.UF_MAX_DETAIL_ZOOM) == "maxima"


def test_states_in_view_come_from_the_cached_state_boxes(cache):
    assert ibge.states_in_view(_view(200)) == (SP,)
    assert set(ibge.states_in_view(_view(40, lon=-44.3, lat=-22.5))) == {SP, RJ}
    assert ibge.states_in_view(_view(200, lon=-60.0, lat=-5.0)) == ()


def test_municipalities_use_the_national_file_only_below_the_state_detail_zoom(cache):
    layer = ibge.MunicipalityOutlinesLayer()
    assert layer.pieces_for(_view(4)) == ()
    national = layer.pieces_for(_view(10))
    assert [file.name for file, _url in national] == ["municipios.geojson"]
    for zoom, quality in ((40, "intermediaria"), (200, "maxima")):
        pieces = layer.pieces_for(_view(zoom))
        assert [file.name for file, _url in pieces] == [f"mun-{SP}-{quality}.geojson"]
        assert all("/estados/35?" in url and "intrarregiao=municipio" in url and quality in url
                   for _file, url in pieces)


def test_states_switch_to_one_outline_file_per_state_when_zoomed_in(cache):
    layer = ibge.StateOutlinesLayer()
    assert [f.name for f, _u in layer.pieces_for(_view(3))] == ["ufs.geojson"]
    pieces = layer.pieces_for(_view(200))
    assert [f.name for f, _u in pieces] == [f"uf-{SP}-maxima.geojson"]
    assert "intrarregiao" not in pieces[0][1]


def test_a_zoomed_in_view_never_downloads_a_national_file(cache, downloads):
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    layer.build(_view(200))
    assert layer.is_due()
    assert layer.refresh_if_due() is True
    assert downloads and all("/paises/BR" not in url for url in downloads)
    layer.reload()
    assert layer.items and layer.data_time is not None


def test_without_state_boxes_only_the_small_state_file_is_fetched(cache, monkeypatch):
    # br_ufs switched off and never cached: the municipality layer fetches the boxes itself.
    store.path("ibge", "ufs.geojson").unlink()
    urls = []

    def fake_get(url, timeout, **kwargs):
        urls.append(url)
        if "/paises/BR" in url:
            return 200, _collection([(SP, (-53.0, -25.5, -44.0, -19.5))]), {}
        return 200, _collection([("x", (-46.8, -23.7, -46.4, -23.4))]), {}

    monkeypatch.setattr(ibge, "get", fake_get)
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    assert layer.build(_view(200)).lines is None
    assert layer.is_due()
    layer.refresh_if_due()
    assert len(urls) == 1 and "intrarregiao=UF" in urls[0]   # the state file, never the municipalities
    layer.build(_view(200))
    assert [f.name for f, _u in layer._wanted] == [f"mun-{SP}-maxima.geojson"]
    layer.refresh_if_due()
    layer.reload()
    assert layer.items
    assert all("intrarregiao=municipio" not in url or "/estados/" in url for url in urls)


def test_a_view_over_the_sea_draws_no_outline_and_fetches_nothing(cache, downloads):
    layer = ibge.StateOutlinesLayer()
    layer.enabled = True
    layer.build(_view(200, lon=-38.0, lat=-28.0))   # Atlantic, boxes known
    assert layer._wanted == () and not layer.is_due() and downloads == []


def test_a_damaged_state_file_is_removed_and_reported(cache, monkeypatch):
    bad = store.path("ibge", f"mun-{SP}-maxima.geojson")
    store.write_bytes(bad, b'{"features": [{"geometry": {"type": "Polygon", "coordinates": [[["a", "b"], ["c", "d"]]]}}]}')
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    layer.build(_view(200))
    with pytest.raises(ibge.SourceError):
        layer.refresh_if_due()
    assert not bad.exists() and layer.error


def test_the_old_outlines_stay_while_the_new_level_is_read(cache, downloads):
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    layer.build(_view(200))
    layer.refresh_if_due()
    layer.reload()
    shown = layer.items
    # The intermediaria file is on disk (another session) but not read yet.
    store.write_bytes(store.path("ibge", f"mun-{SP}-intermediaria.geojson"),
                      _collection([("y", (-47.0, -24.0, -46.0, -23.0))]))
    layer.build(_view(40))
    layer.reload()                    # e.g. a reload from elsewhere before the refresh thread ran
    assert layer.items is shown       # not blanked, not parsed on the UI thread
    assert layer.is_due()


def test_parsed_files_are_bounded(cache):
    for index in range(ibge.PARSED_LIMIT + 5):
        file = store.path("ibge", f"mun-{index}-maxima.geojson")
        store.write_bytes(file, _collection([("x", (0, 0, 1, 1))]))
        ibge._cached(file, ibge._parse_rings)
    assert len(ibge._parsed) == ibge.PARSED_LIMIT


def test_files_already_read_are_shown_at_once_when_the_zoom_changes(cache, downloads):
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    layer.build(_view(200))
    layer.refresh_if_due()       # downloads and reads mun-35-maxima in the "background"
    layer.reload()
    detailed = layer.items
    layer.build(_view(40))       # intermediaria: not downloaded yet, the old outlines stay
    assert layer.items is detailed and layer.is_due()
    layer.build(_view(200))      # back: read already, swapped in without a fetch
    assert layer.items and not layer.is_due()


def test_offline_reads_the_cached_files_of_the_new_level_at_once(cache, monkeypatch):
    store.write_bytes(store.path("ibge", f"mun-{SP}-maxima.geojson"),
                      _collection([("x", (-46.8, -23.7, -46.4, -23.4))]))
    testing.patch_core(monkeypatch, fetching=False)
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    layer.build(_view(200))
    assert len(layer.items) == 1


def test_municipality_legend_keeps_the_national_file_age_when_zoomed_out(cache):
    store.write_bytes(store.path("ibge", "municipios.geojson"), _collection([("x", (-50, -20, -49, -19))]))
    layer = ibge.MunicipalityOutlinesLayer()
    layer.reload()
    assert layer.items == [] and layer.data_time is not None


def test_a_view_at_a_state_edge_finds_the_state_past_its_simplified_box(monkeypatch):
    # A box that ends 5 km short of the real coast; the view is 15 km high at zoom 1024.
    monkeypatch.setattr(ibge, "state_boxes", lambda: {"35": (-53.1, -25.3, -44.20, -19.8)})
    view = View(-44.10, -23.5, 1024, 108, 58)   # centre 11 km past the box
    assert view.origin_lon > -44.20             # the view lies wholly outside the box
    assert ibge.states_in_view(view) == ("35",)
    far = View(-43.5, -23.5, 1024, 108, 58)     # 70 km out: not the state's
    assert ibge.states_in_view(far) == ()


# -- gaps found by mutation testing ------------------------------------------------------

def test_state_rings_read_the_cached_state_file_and_never_download(cache, downloads):
    boxes = sorted((ring.min_lon, ring.min_lat, ring.max_lon, ring.max_lat) for ring in ibge.state_rings())
    assert boxes == [(-53.0, -25.5, -44.0, -19.5), (-44.3, -23.5, -40.5, -20.5)]
    assert downloads == []


def test_without_the_state_file_there_are_no_state_rings(tmp_path, monkeypatch):
    testing.patch_core(monkeypatch, cache_dir=tmp_path)
    ibge._parsed.clear()
    assert ibge.state_rings() == []


def test_before_any_view_only_the_states_want_their_national_file():
    assert [file.name for file, _url in ibge.StateOutlinesLayer().start_pieces()] == ["ufs.geojson"]
    assert ibge.MunicipalityOutlinesLayer().start_pieces() == ()


def _shown_states(view):
    layer = ibge.StateOutlinesLayer()
    layer.enabled = True
    layer.build(view)
    layer.reload()
    return layer


def test_switching_off_forgets_the_outlines_and_switching_on_draws_them_again(cache):
    view = _view(3)
    layer = _shown_states(view)
    drawn = layer.build(view).lines
    assert drawn and any(line.strip() for line in drawn)
    layer.toggle()
    assert layer.items == [] and layer.build(view).lines is None
    layer.toggle()
    assert layer.build(view).lines == drawn


def test_new_outlines_for_the_same_view_are_drawn_at_once(cache):
    view = _view(3)
    layer = _shown_states(view)
    before = layer.build(view).lines
    store.write_bytes(store.path("ibge", "ufs.geojson"), _collection([(SP, (-50.0, -24.0, -47.0, -21.0))]))
    ibge.state_rings()                # the refresh thread reads the new file
    layer.reload()
    after = layer.build(view).lines
    assert after and after != before


def test_a_file_written_again_at_the_same_time_is_read_again(cache):
    file = store.path("ibge", "ufs.geojson")
    before, stat = ibge.state_rings(), file.stat()
    store.write_bytes(file, _collection([(SP, (-50.0, -24.0, -47.0, -21.0))]))
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))      # the clock of Windows moves every 15 ms
    assert ibge.state_rings() != before
