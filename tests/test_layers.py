"""Layer behaviour that needs no network: cache, refresh failures, legend text,
the info box and the municipality zoom rule."""

from pathlib import Path

import pytest

from terrascope.core import config
from terrascope.core.view import View
from terrascope_br_core import store
from terrascope_br_core.sources import ibge

DATA = Path(__file__).parent / "data"


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    return tmp_path


def test_store_age_and_atomic_write(cache):
    file = store.path("demo", "value.txt")
    assert store.age(file) is None
    store.write_bytes(file, b"x")
    assert file.read_bytes() == b"x"
    assert not file.with_name(file.name + ".tmp").exists()
    assert store.age(file) < 60


def test_municipality_outlines_wait_for_a_zoom(cache):
    layer = ibge.MunicipalityOutlinesLayer()
    layer.enabled = True
    layer.visible(View(-52.0, -15.0, 1.0, 182, 50))
    assert layer.is_due() is False
    layer.visible(View(-52.0, -15.0, 8.0, 182, 50))
    assert layer.is_due() is True


def test_municipality_names_come_from_the_cache_only(cache):
    assert ibge.municipality_names() == {}
    store.write_bytes(store.path("ibge", ibge.NAMES_FILE),
                      b'[{"municipio-id": 3556354, "municipio-nome": "Vargem", "UF-sigla": "SP"}]')
    assert ibge.municipality_names()["3556354"] == ("Vargem", "SP")
