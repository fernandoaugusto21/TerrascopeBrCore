"""drawn.render_of: a layer reads what the layers under it drew, only while that is on the map."""

import gc

from terrascope.api import LayerRender, Marker, View

from terrascope_br_core import drawn
from terrascope_br_core.base import SourceLayer
from terrascope_br_core.sources import global_weather as gw

VIEW = View(-46.6, -23.6, 128, 160, 50)
OTHER_VIEW = View(-46.7, -23.6, 128, 160, 50)


class Named(SourceLayer):
    name = "test_named"

    def build(self, view):
        return LayerRender(None, "#ffffff", markers=[Marker(1, 2, "#ffffff", label="Somewhere")])


def test_the_render_of_a_layer_is_read_only_in_its_view_and_while_it_is_on():
    layer = Named()
    layer.enabled = True
    assert drawn.render_of("test_named", VIEW) is None          # not drawn yet
    render = layer.render(VIEW)
    assert drawn.render_of("test_named", VIEW) is render
    assert drawn.render_of("test_named", OTHER_VIEW) is None
    layer.shown = False                                         # its own switch
    assert drawn.render_of("test_named", VIEW) is None
    layer.shown, layer.enabled = True, False                    # the tab's
    assert drawn.render_of("test_named", VIEW) is None


def test_a_layer_that_is_gone_is_not_kept():
    layer = Named()
    layer.enabled = True
    layer.render(VIEW)
    del layer
    gc.collect()
    assert drawn.render_of("test_named", VIEW) is None


def test_the_global_rain_and_the_city_temperatures_are_noted():
    for layer in (gw.GlobalRainLayer(), gw.GlobalTempLayer()):
        layer.enabled = True
        layer.shown = True
        assert drawn.render_of(layer.name, VIEW) is None
        render = layer.render(VIEW)
        assert drawn.render_of(layer.name, VIEW) is render
