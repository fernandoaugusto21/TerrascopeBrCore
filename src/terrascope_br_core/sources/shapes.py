"""Outlines of single municipalities, by IBGE code, for the layers that draw a list of them.

They come from the per-state files the municipality outlines layer (br_municipios) and the
city labels keep in the cache: nothing is downloaded here. For each state the view needs, the
file of the zoom's own quality is used when it is there, so the shapes meet the outlines
drawn on the map, else the best other one. The files take up to a second or so to read, so
load() runs on the layer's refresh thread; the UI thread asks for what is ready (get)."""

from __future__ import annotations

import json

from terrascope_br_core import store
from terrascope_br_core.geo import Ring, rings_from_geojson
from terrascope_br_core.sources import ibge

QUALITIES = ("maxima", "intermediaria", "minima")
KEPT_STATES = 6   # states kept in memory, the ones of the last view included


def _parse(data: bytes) -> dict[str, list[Ring]]:
    shapes: dict[str, list[Ring]] = {}
    for feature in json.loads(data.decode("utf-8")).get("features", []):
        code = str(((feature or {}).get("properties") or {}).get("codarea") or "")
        rings = rings_from_geojson({"features": [feature]})
        if code and rings:
            shapes[code] = rings
    return shapes


def best_file(state: str, zoom: float):
    """(file, modification time) of a state's municipalities for this zoom, or None."""
    own = ibge.detail_quality(zoom) or "minima"
    others = QUALITIES[QUALITIES.index(own) + 1:] + QUALITIES[:QUALITIES.index(own)][::-1]
    for quality in (own, *others):
        file = store.path("ibge", f"mun-{state}-{quality}.geojson")
        try:
            return file, file.stat().st_mtime
        except OSError:
            continue
    return None


class MunicipalityShapes:
    def __init__(self) -> None:
        self._wanted: dict[str, tuple] = {}
        self._loaded: dict[str, tuple] = {}   # state -> ((file, time), shapes or None when unreadable)
        self.generation = 0                   # grows with every load: part of a drawing's cache key

    def want(self, states, zoom: float) -> None:
        """The states the view needs now (UI thread)."""
        found = {state: best_file(state, zoom) for state in states}
        self._wanted = {state: file for state, file in found.items() if file is not None}

    def is_due(self) -> bool:
        return any(self._loaded.get(state, (None,))[0] != file for state, file in self._wanted.items())

    def load(self) -> bool:
        """Read the wanted files that are new. Returns whether there was one. A file that cannot
        be read counts as read, with no shapes, until it changes."""
        wanted = dict(self._wanted)
        loaded = dict(self._loaded)
        changed = False
        for state, file in wanted.items():
            if loaded.get(state, (None,))[0] == file:
                continue
            try:
                shapes = _parse(file[0].read_bytes()) or None
            except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
                shapes = None
            loaded.pop(state, None)
            loaded[state] = (file, shapes)
            changed = True
        if changed:
            for state in [state for state in loaded if state not in wanted][:max(0, len(loaded) - KEPT_STATES)]:
                del loaded[state]
            self._loaded = loaded
            self.generation += 1
        return changed

    def get(self, state: str) -> dict[str, list[Ring]] | None:
        """{IBGE code: rings} of a state, or None while it is not read (or cannot be)."""
        return self._loaded.get(state, (None, None))[1]
