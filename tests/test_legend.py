"""The legend of each layer stays within two lines, and says something only when the data is not fine."""

import time

import pytest

from terrascope.core.config import CFG  # noqa: F401  (settings are loaded)
from terrascope_br_core.sources import ibge, inmet


def _layers():
    states = ibge.StateOutlinesLayer()
    municipalities = ibge.MunicipalityOutlinesLayer()
    warnings = inmet.InmetAlertsLayer()
    warnings.items = []
    return [states, municipalities, warnings]


@pytest.mark.parametrize("layer", [inmet.InmetAlertsLayer()], ids=lambda layer: layer.name)
def test_fresh_layer_has_title_and_at_most_one_key_line(layer):
    layer.items = []
    layer.data_time = time.time()
    layer.error = ""
    lines = layer.legend_lines()
    assert len(lines) <= 2
    assert lines[0].text == layer.source_name and lines[0].bold
    assert all(line.text != "updated" for line in lines)  # "updated" is not repeated in the legend


@pytest.mark.parametrize("layer", [ibge.StateOutlinesLayer(), ibge.MunicipalityOutlinesLayer()],
                         ids=lambda layer: layer.name)
def test_the_ibge_outlines_stay_out_of_the_legend_while_their_data_is_fine(layer):
    """The outlines are the map's base drawing and need no key (#11): no line while the data is
    fresh, old or not fetched yet (the municipalities wait for a zoom)."""
    layer.error = layer.read_error = ""
    for data_time in (time.time(), time.time() - 365 * 24 * 3600, None):
        layer.data_time = data_time
        assert layer.legend_lines() == []


@pytest.mark.parametrize("layer", _layers(), ids=lambda layer: layer.name)
def test_problem_replaces_the_key_with_one_message(layer):
    layer.data_time = time.time() - 365 * 24 * 3600 if layer.name == "br_ufs" else None
    layer.error = "HTTP 503"
    lines = layer.legend_lines()
    assert len(lines) == 2
    assert lines[1].text == layer.status


