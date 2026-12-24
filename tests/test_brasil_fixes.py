"""Regression tests for the BRASIL fixes: the municipality download gate, the live
legend, the cache and network edge cases, and the antimeridian and parse caching."""

import http.client
import json
from pathlib import Path

import pytest

from terrascope.core import config
from terrascope.core.view import View
from terrascope_br_core import net, store
from terrascope_br_core.geo import Ring, draw_outlines
from terrascope_br_core.net import SourceError
from terrascope_br_core.sources import ibge

DATA = Path(__file__).parent / "data"


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    return tmp_path


# ---- 21: the municipality layer asks for its download from a real build() ----

def test_municipalities_are_requested_after_a_zoomed_build_with_an_empty_cache(cache):
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    assert layer.items == []                       # nothing was ever downloaded
    layer.build(View(-52.0, -15.0, 10.0, 182, 50))  # the path the app takes
    assert layer.is_due() is True


def test_municipalities_are_not_requested_when_zoomed_out(cache):
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    layer.build(View(-52.0, -15.0, 1.0, 182, 50))
    assert layer.is_due() is False


# ---- 22 and 23: the legend reflects the state now, without a reload ---------


# ---- 24: no cache file means "no data yet", not an English error -------------

def test_missing_map_file_gives_no_data_not_an_error(cache):
    layer = ibge.StateOutlinesLayer()
    assert layer.parse() == ([], None)
    layer.reload()
    assert layer.freshness_text() == "no data yet" and not layer.read_error
    assert layer.legend_lines() == []   # not an error: the outlines stay out of the legend (#11)


# ---- 25: a damaged or partly wrong municipality file --------------------------


def test_partly_wrong_municipality_entries_keep_the_valid_ones(cache, monkeypatch):
    body = json.dumps([
        {"municipio-id": 3556354, "municipio-nome": "Vargem", "UF-sigla": "SP"},
        {"municipio-id": "x", "municipio-nome": "Broken", "UF-sigla": "SP"},
        {"municipio-nome": "No code", "UF-sigla": "SP"},
    ]).encode("utf-8")
    monkeypatch.setattr(ibge, "get", lambda *a, **k: (200, body, {}))
    ibge.ensure_municipality_names()
    assert ibge.municipality_names() == {"3556354": ("Vargem", "SP")}
    saved = json.loads(store.read_bytes(store.path("ibge", ibge.NAMES_FILE)).decode("utf-8"))
    assert saved == [{"municipio-id": 3556354, "municipio-nome": "Vargem", "UF-sigla": "SP"}]


def test_an_invalid_municipality_list_is_not_written(cache, monkeypatch):
    monkeypatch.setattr(ibge, "get", lambda *a, **k: (200, b'{"oops": 1}', {}))
    with pytest.raises(SourceError):
        ibge.ensure_municipality_names()
    assert not store.path("ibge", ibge.NAMES_FILE).exists()


# ---- 26: a cut connection is a SourceError, not a crash ----------------------

class _Cut:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    headers = {}
    status = 200

    def read(self, *_):
        raise http.client.IncompleteRead(b"partial")


def test_an_incomplete_read_becomes_a_source_error(monkeypatch):
    monkeypatch.setattr(net.urllib.request, "urlopen", lambda *a, **k: _Cut())
    with pytest.raises(SourceError, match="IncompleteRead"):
        net.get("https://example.invalid/x", 5.0, min_gap=0.0)


def test_a_broken_deflate_body_becomes_a_source_error():
    import zlib

    with pytest.raises(SourceError):
        net.decode_body(b"\x1f\x8b" + zlib.compress(b"x")[:6], {})


# ---- 27: unchanged frames are a success --------------------------------------


# ---- 28: the view can cross the antimeridian ----------------------------------

def test_an_outline_across_the_antimeridian_is_drawn_when_the_view_wraps():
    # A small square at lon -190..-180 is the same place as 170..180 east.
    ring = Ring([(-190.0, -5.0), (-180.0, -5.0), (-180.0, 5.0), (-190.0, 5.0), (-190.0, -5.0)])
    wrapped_view = View(175.0, 0.0, 3.0, 182, 50)
    lines = draw_outlines([ring], wrapped_view)
    assert any(char != "⠀" for line in lines for char in line)


# ---- 29: parsed cache files are reused while unchanged -----------------------

def test_the_municipality_names_are_parsed_once_while_the_file_is_unchanged(cache, monkeypatch):
    store.write_bytes(store.path("ibge", ibge.NAMES_FILE),
                      b'[{"municipio-id": 3556354, "municipio-nome": "Vargem", "UF-sigla": "SP"}]')
    calls = []
    real = ibge._parse_names

    def counting(data):
        calls.append(1)
        return real(data)

    monkeypatch.setattr(ibge, "_parse_names", counting)
    ibge.municipality_names()
    ibge.municipality_names()
    assert len(calls) == 1
