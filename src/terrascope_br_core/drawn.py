"""What each layer drew in the view, for a layer that is drawn after it.

The core gives a layer only the view and the land under it. A layer that must fit what is
already on the map (a count beside a city's name, a fill that leaves the rain visible) asks
here for the render of a layer drawn before it: the layers of this package, and every
SourceLayer, note theirs as they draw. Only layers earlier in the draw order (see
Layer.draw_after) are of this frame."""

from __future__ import annotations

import weakref

from terrascope.api import LayerRender, View

from terrascope_br_core.geo import view_key

_noted: dict[str, tuple[weakref.ref, tuple, LayerRender]] = {}


def note(layer, view: View, render: LayerRender) -> LayerRender:
    """Keep `render` as the last one of the layer; returns it."""
    _noted[layer.name] = (weakref.ref(layer), view_key(view), render)
    return render


def render_of(name: str, view: View) -> LayerRender | None:
    """What the layer `name` drew in this view, or None when it drew none of it or is off."""
    entry = _noted.get(name)
    if entry is None:
        return None
    layer, key = entry[0](), entry[1]
    if layer is None or not layer.enabled or not layer.shown or key != view_key(view):
        return None
    return entry[2]
