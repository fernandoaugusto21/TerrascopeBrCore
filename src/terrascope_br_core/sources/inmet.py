"""INMET warnings (avisos ativos): the warnings of the national weather service,
drawn as the areas they cover.

One request gives two lists, "hoje" (today) and "futuro" (the next days). A
warning can be in both, so each id is kept once. Only the warnings in force today
are drawn: not ended yet, and started or starting by the end of today, in Brasília
time, as the "Hoje" map of INMET's site shows them. The others wait for their day
(see current_alerts). Where areas overlap the worst severity shows: Perigo
Potencial is painted first, then Perigo, then Grande Perigo (see warning_cells). Its area comes as GeoJSON text
in lon/lat order, and each warning has its own colour (aviso_cor). The cells
inside each area are filled with that colour; a marker at the centre of the
area's box is the one the info box describes. From TINT_ZOOM on, where an area
is usually bigger than the view, only its edge cells get the full colour; the
cells inside get a tint of it over the land or water background, so the map
under a warning stays readable. An area that covers every cell of the view is
not drawn at all, at any zoom: it would only repaint the whole map, since every
place in view is under it. The legend names it instead ("whole view: ..."), and
its marker, when in view, still opens the info box.

From MUNICIPALITY_ZOOM on, a warning covers the municipalities of its own list
(`geocodes`) instead of the drawn polygon, whose edge crosses municipalities: the
union of their IBGE outlines (see shapes.py), once the files of the states in view
are read. Until then, and for a warning with no readable list, the polygon stays.
A click inside such an area selects the warning, after anything else at the click.

Warnings with no usable area are left out. Times are shown as the API gives
them; they are read as Brasília time (the API does not name a zone, and its
"Hoje" list follows that clock).

When the data is older than the stale limit the areas are hidden and the legend
says when the service last answered, so an expired warning is not shown as
current.

The layer has its own on/off switch on its legend title line, flipped by V too
(see SourceLayer.switch_action): switched off, it draws nothing and fetches
nothing, and its title line stays in the legend so it can be switched back on."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from terrascope import api
from terrascope.api import CFG, CLICK_RADIUS, LayerRender, Marker, SidebarLine, View, parse_rgba

from terrascope_br_core import drawn, store
from terrascope_br_core._i18n import _
from terrascope_br_core.base import SourceLayer, key
from terrascope_br_core.geo import Ring, coloured_edges, inside_ring, rings_from_geojson, view_key
from terrascope_br_core.net import SourceError, get
from terrascope_br_core.sources import ibge
from terrascope_br_core.sources.shapes import MunicipalityShapes

ALERTS_URL = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
DEFAULT_COLOR = "#ffd60a"           # used when a warning has no usable colour
MARKER_COLOR = "#000000"            # the mark drawn on a warning's own colour
COLOR_PATTERN = re.compile(r"#[0-9a-fA-F]{6}")
TINT_ZOOM = 8.0                     # from this zoom on, the inside of an area is only tinted
MUNICIPALITY_ZOOM = ibge.UF_DETAIL_ZOOM   # from here on, the listed municipalities, not the polygon
FULL_COLOUR = 160                   # a cell with a channel over this is in a full colour; a tint is under it
TINT_STRENGTH = 0.28                # share of the warning colour in that tint
# Tabs (Tab.name, told to the layer by the core as Layer.tab) on which the edges of
# a zoomed-in area are braille lines in its colour, two dots wide, instead of
# full-colour cells, which cover the names on a map of a few cities. A plugin
# adds its tab here; the others (BRASIL) keep the cells, which show from afar.
BRAILLE_EDGE_TABS: set[str] = set()
BRASILIA_TIME = ZoneInfo("America/Sao_Paulo")   # the clock of the warnings' start and end
# Severity order, mildest first: the worse warning is painted over the milder one.
SEVERITY_RANK = {"perigo potencial": 1, "perigo": 2, "grande perigo": 3}


def brasilia_now() -> datetime:
    """Now in Brasília time, without the zone (as the warnings' times are written)."""
    return datetime.now(BRASILIA_TIME).replace(tzinfo=None)


def _time(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def current_alerts(alerts: list[dict], now: datetime) -> list[dict]:
    """The warnings in force on the day of `now`: not ended by `now`, and starting
    before the next midnight. A warning whose times cannot be read, or that has
    none (a subclass's items, such as the CGE states), is kept."""
    midnight = datetime(now.year, now.month, now.day) + timedelta(days=1)
    current = []
    for alert in alerts:
        start, end = _time(alert.get("start", "")), _time(alert.get("end", ""))
        if end is not None and end < now:
            continue
        if start is not None and start >= midnight:
            continue
        current.append(alert)
    return current


def severity_rank(alert: dict) -> int:
    """1 Perigo Potencial, 2 Perigo, 3 Grande Perigo; 0 for a severity not known
    (a subclass's items keep their own order)."""
    return SEVERITY_RANK.get(" ".join(str(alert.get("severity") or "").lower().split()), 0)


def by_severity(alerts: list[dict]) -> list[dict]:
    """Mildest first, in the API's order within one severity."""
    return sorted(alerts, key=severity_rank)

def shown_colour(colour) -> tuple[int, int, int]:
    """The RGB a map background colour shows on screen: any form the core accepts
    (false / "#rgb" / "#rgba" / "#rrggbb" / "#rrggbbaa"), its alpha composited over
    map.transparent_blend_color as the core does."""
    red, green, blue, alpha = parse_rgba(colour)
    blend = parse_rgba(CFG["map"].get("transparent_blend_color") or "#000000")[:3]
    return tuple(round(c * alpha + b * (1 - alpha)) for c, b in zip((red, green, blue), blend))

def tint(colour: str, base, strength: float = TINT_STRENGTH) -> str:
    """`colour` ("#rrggbb") mixed over the shown colour of `base` (see shown_colour)."""
    top = parse_rgba(colour)[:3]
    under = shown_colour(base)
    mixed = (round(u + (t - u) * strength) for t, u in zip(top, under))
    return "#" + "".join(f"{value:02x}" for value in mixed)

def name_cells(markers: list[Marker], cells: dict[tuple[int, int], str],
               strength: float = TINT_STRENGTH) -> dict[tuple[int, int], str]:
    """The `cells` in a full colour under a text of `markers`, in the tint of that colour over the
    land: a name cannot be read on the full yellow or red of a warning (TerrascopeRmsp#81)."""
    land = CFG["map"]["land_color"]
    under = {}
    for marker in markers:
        if not marker.label or not any(char.isalnum() for char in marker.label):
            continue
        for cell in ((int(marker.x) + dx, int(marker.y)) for dx in range(len(marker.label))):
            colour = cells.get(cell)
            if colour is not None and max(shown_colour(colour)) > FULL_COLOUR:
                under[cell] = tint(colour, land, strength)
    return under

def _edges(inside: np.ndarray) -> np.ndarray:
    """Cells of `inside` with a neighbour (up, down, left, right) outside the area.
    The border of the view does not count as outside."""
    padded = np.pad(inside, 1, mode="edge")
    outside_next = (~padded[:-2, 1:-1]) | (~padded[2:, 1:-1]) | (~padded[1:-1, :-2]) | (~padded[1:-1, 2:])
    return inside & outside_next

def _colour(raw) -> str:
    text = str(raw or "").strip()
    return text.lower() if COLOR_PATTERN.fullmatch(text) else DEFAULT_COLOR

def _area(raw) -> list[Ring]:
    """Rings of the warning's area. The API sends the GeoJSON as text."""
    value = raw
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if not isinstance(value, dict):
        return []
    try:
        return rings_from_geojson({"features": [{"geometry": value}]})
    except (ValueError, TypeError, IndexError):
        return []

def _codes(codes) -> list[str]:
    return [code.strip() for code in str(codes or "").split(",") if code.strip()]

def _when(text: str) -> str:
    """'2026-11-14 20:00' -> '14/11 20:00'. Other text is shown as it is."""
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M").strftime("%d/%m %H:%M")
    except ValueError:
        return text

def _alert(raw: dict) -> dict | None:
    """One warning as the layer uses it, or None when it has no area or is closed."""
    if raw.get("encerrado") is True:
        return None
    rings = _area(raw.get("poligono"))
    if not rings:
        return None
    ident = str(raw.get("id") or raw.get("codigo") or "").strip()
    if not ident:
        return None
    lon = (min(ring.min_lon for ring in rings) + max(ring.max_lon for ring in rings)) / 2
    lat = (min(ring.min_lat for ring in rings) + max(ring.max_lat for ring in rings)) / 2
    return {
        "id": ident,
        "event": str(raw.get("descricao") or _("unnamed warning")).strip(),
        "severity": str(raw.get("severidade") or "").strip(),
        "color": _colour(raw.get("aviso_cor")),
        "start": str(raw.get("inicio") or ""),
        "end": str(raw.get("fim") or ""),
        "states": str(raw.get("estados") or "").strip(),
        "municipalities": len(_codes(raw.get("geocodes"))),
        "codes": frozenset(code for code in _codes(raw.get("geocodes")) if re.fullmatch(r"\d{7}", code)),
        "rings": rings,
        "lon": lon,
        "lat": lat,
    }

def parse_alerts(payload: bytes) -> list[dict]:
    """The warnings of "hoje" and "futuro", each id once. Raises ValueError when the
    payload does not have the two lists. An empty list is a valid answer."""
    document = json.loads(payload.decode("utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("hoje"), list) \
            or not isinstance(document.get("futuro"), list):
        raise ValueError("no hoje and futuro lists")
    alerts: list[dict] = []
    seen: set[str] = set()
    for raw in document["hoje"] + document["futuro"]:
        if not isinstance(raw, dict):
            continue
        ident = str(raw.get("id") or raw.get("codigo") or "")
        if ident in seen:
            continue
        seen.add(ident)
        alert = _alert(raw)
        if alert is not None:
            alerts.append(alert)
    return alerts

def warning_cells(alerts: list[dict], view: View, land: np.ndarray | None = None,
                  covering: list[dict] | None = None, edges: bool = True) -> dict[tuple[int, int], str]:
    """Colour of each terminal cell of `view` whose centre lies inside a warning's
    area. Rings are combined by the even-odd rule, so holes stay empty; an alert with
    "groups" (lists of rings, one per municipality) covers all of them. A worse
    severity is drawn over a milder one (see severity_rank); within one severity,
    later warnings in the list are drawn over earlier ones. From TINT_ZOOM on, only the
    edge cells get the full colour; the others get a tint of it over the land
    colour where `land` (a (rows, cols) bool array) is True, and over the water
    colour elsewhere.

    With a `covering` list, a warning whose area covers every cell of the view is
    not drawn but appended to it, in the order of `alerts`. With `edges` False, the
    edge cells are tinted like the inside: a layer that draws its own outlines (as
    braille lines) leaves them to those."""
    tinted = view.zoom >= TINT_ZOOM
    if tinted:
        land_colour = CFG["map"]["land_color"]
        water_colour = CFG["map"]["water_color"]
        if land is None or land.shape != (view.height, view.width):
            land = np.ones((view.height, view.width), dtype=bool)
    cols = np.arange(view.width) + 0.5
    rows = np.arange(view.height) + 0.5
    lons = view.origin_lon + cols * view.lon_span / view.width
    # Wrapped to [-180, 180) as in chuva_online.py, so a view across the antimeridian works.
    lons = (lons + 180.0) % 360.0 - 180.0
    lats = view.origin_lat - rows * view.lat_span / view.height
    grid_lon, grid_lat = np.meshgrid(lons, lats)
    west, east, south, north = lons.min(), lons.max(), lats.min(), lats.max()
    cells: dict[tuple[int, int], str] = {}
    outlines: list[tuple[np.ndarray, str]] = []
    rank = None
    for alert in by_severity(alerts):
        if tinted and severity_rank(alert) != rank:
            # The edges of a severity before the next severity's areas: a milder
            # outline does not cross a worse area, as if it were a second one.
            _paint_edges(cells, outlines)
            outlines = []
            rank = severity_rank(alert)
        inside = np.zeros(grid_lon.shape, dtype=bool)
        for rings in alert.get("groups") or [alert["rings"]]:
            part = None
            for ring in rings:
                if (ring.max_lon < west or ring.min_lon > east
                        or ring.max_lat < south or ring.min_lat > north):
                    continue
                hit = inside_ring(grid_lon, grid_lat, ring.points)
                part = hit if part is None else part ^ hit
            if part is not None:
                inside |= part
        if covering is not None and inside.all():
            covering.append(alert)
            continue
        if not tinted:
            ys, xs = np.nonzero(inside)
            for y, x in zip(ys.tolist(), xs.tolist()):
                cells[(x, y)] = alert["color"]
            continue
        over_land, over_water = tint(alert["color"], land_colour), tint(alert["color"], water_colour)
        ys, xs = np.nonzero(inside)
        for y, x in zip(ys.tolist(), xs.tolist()):
            cells[(x, y)] = over_land if land[y, x] else over_water
        if edges:
            outlines.append((_edges(inside), alert["color"]))
    # Within one severity, every edge after every inside: a later area's tint must
    # not hide an earlier area's outline where they overlap.
    _paint_edges(cells, outlines)
    return cells

def _paint_edges(cells: dict[tuple[int, int], str], edges: list[tuple[np.ndarray, str]]) -> None:
    for edge, colour in edges:
        ys, xs = np.nonzero(edge)
        for y, x in zip(ys.tolist(), xs.tolist()):
            cells[(x, y)] = colour

def _covering_label(alert: dict) -> str:
    """'Perigo Potencial, Chuvas Intensas': the severity and the event, or the one there is."""
    return ", ".join(part for part in (alert["severity"], alert["event"]) if part)

class InmetAlertsLayer(SourceLayer):
    name = "br_inmet_alerts"
    # Over the Sabesp pressure-reduction sectors (TerrascopeRmsp), whose tint would otherwise
    # cover the warning inside the sectors and leave it only in the gaps between them
    # (TerrascopeRmsp#43): an active warning is more urgent than a standing operating regime.
    # The sectors' outlines stay, since a warning only tints cells. A name that is not
    # installed is ignored. After the city temperatures, to keep their names readable (name_cells).
    draw_after = ("br_global_temp", "sabesp_pressao")
    toggle_key = "v"
    switch_action = "br_inmet_alerts.toggle"
    source_name = _("INMET warnings")
    info_title = _("WARNING")
    credit = "INMET"
    refresh_seconds = 1800
    stale_after_seconds = 3600
    # An area over every cell of the view is named in the legend, not drawn (see the
    # module text). A subclass whose colours carry the information (the CGE states)
    # sets this to False and keeps the fill.
    skip_covering_fill = True
    # From TINT_ZOOM on, the edge cells of an area get the full colour (see
    # warning_cells). A layer that draws its edges as braille lines turns this off.
    edge_cells = True

    def __init__(self) -> None:
        super().__init__()
        self._cells_key = None
        self._cells: dict[tuple[int, int], str] = {}
        self._edge_layers: list[tuple[list[str], str]] = []   # braille edges (BRAILLE_EDGE_TABS)
        self._covering: list[dict] = []   # the warnings over the whole view, not drawn
        self._current: list[dict] = []    # the warnings in force today (current_alerts)
        self._land_mask = None   # the land mask of the frame being drawn (render_with_land)
        self._shapes = MunicipalityShapes()
        self._view: View | None = None    # the last view drawn (hit_test_all)
        self._areas: list[dict] = []      # the warnings drawn by their municipalities in it

    # -- the municipalities of a warning (MUNICIPALITY_ZOOM) ----------------------------
    def is_due(self) -> bool:
        return super().is_due() or self._shapes.is_due()

    def refresh_if_due(self, force: bool = False) -> bool:
        if self.is_on() and api.fetching_enabled() and self._shapes.load():
            self.dirty = True
        # Not is_due() above: a new outline file does not ask INMET again.
        return super().refresh_if_due(force) if force or SourceLayer.is_due(self) else False

    def _by_municipality(self, alerts: list[dict], view: View) -> list[dict]:
        """`alerts` with "groups", the outlines of the listed municipalities of the states in
        view, for each warning whose states are all read; the others as they are."""
        states = set(ibge.states_in_view(view)) if view.zoom >= MUNICIPALITY_ZOOM else set()
        needed = {alert["id"]: {code[:2] for code in alert.get("codes") or ()} & states for alert in alerts}
        self._shapes.want(sorted(set().union(*needed.values())), view.zoom)
        if not states:
            return alerts
        if not api.fetching_enabled():
            self._shapes.load()   # offline nothing is refreshed: the cached files are read here
        areas = []
        for alert in alerts:
            shapes = [self._shapes.get(state) for state in needed[alert["id"]]]
            if not alert.get("codes") or any(shape is None for shape in shapes):
                areas.append(alert)
                continue
            groups = [shape[code] for shape in shapes for code in sorted(alert["codes"] & shape.keys())]
            if groups:
                areas.append(dict(alert, groups=groups))
            elif shapes:
                areas.append(alert)   # no code of the list is in the files: the polygon
            # else: none of its municipalities is in a state of the view; nothing to draw
        return areas

    def hit_test_all(self, x: int, y: int, radius: float | None = None):
        """A warning's mark; then, drawn by its municipalities, a click inside it: the worst one
        there, farther than any mark or name of the other layers near the click."""
        hits = super().hit_test_all(x, y, radius)
        view = self._view
        if hits or view is None or not self.drawn:
            return hits
        lon = np.array([[view.origin_lon + (x + 0.5) * view.lon_span / view.width]])
        lat = np.array([[view.origin_lat - (y + 0.5) * view.lat_span / view.height]])
        for area in reversed(self._areas):
            for rings in area["groups"]:
                inside = False
                for ring in rings:
                    if ring.min_lon <= lon[0, 0] <= ring.max_lon and ring.min_lat <= lat[0, 0] <= ring.max_lat:
                        inside ^= bool(inside_ring(lon, lat, ring.points)[0, 0])
                if inside:
                    item = next((alert for alert in self._current if alert["id"] == area["id"]), None)
                    return [((CLICK_RADIUS if radius is None else radius) + 1.0, item)] if item else []
        return []

    def render_with_land(self, view: View, land_mask, *extra) -> LayerRender:
        # The core passes the land mask of the frame; the tint of a zoomed-in area
        # follows it (land or water colour under the warning).
        self._land_mask = land_mask
        try:
            return self.render(view)
        finally:
            self._land_mask = None

    def _land_cells(self, view: View):
        """(rows, cols) bool array of land cells, or None without a mask. Smoothed
        like the core's land/water background, so cells cut by a country border or
        at the coast follow the colour shown under them."""
        mask = self._land_mask
        if mask is None or view.zoom < TINT_ZOOM:
            return None
        return view.to_cell_coverage(mask) >= 0.5

    def stamp_file(self):
        return store.path("inmet", "avisos_ativos.json")

    def fetch(self) -> None:
        _status, body, _headers = get(ALERTS_URL, 30.0, min_gap=1.0)
        try:
            parse_alerts(body)
        except (ValueError, UnicodeDecodeError) as error:
            raise SourceError(f"INMET returned an unexpected payload: {error}") from error
        store.write_bytes(self.stamp_file(), body)

    def parse(self):
        file = self.stamp_file()
        data = store.read_bytes(file)
        if data is None:
            return [], None
        return parse_alerts(data), time.time() - (store.age(file) or 0.0)

    def clear(self) -> None:
        super().clear()
        self._cells_key = None
        self._cells = {}
        self._edge_layers = []
        self._covering = []
        self._current = []
        self._areas = []

    def build(self, view: View) -> LayerRender:
        if not self.items or self.data_time is None or self.is_stale():
            self._covering = []
            self._current = []
            self._areas = []
            return LayerRender(None, DEFAULT_COLOR)  # old warnings are not shown as current
        # The next days' warnings wait for their day; the list changes as they start and end.
        self._current = self._in_force()
        self._view = view
        areas = self._by_municipality(self._current, view)
        by_list = tuple(area["id"] for area in areas if "groups" in area)
        # The tint depends on the land under the view (the core may swap in more
        # detailed coasts) and on the map colours, so both are part of the key.
        mask = self._land_mask
        mask_print = None if mask is None or view.zoom < TINT_ZOOM else hash(mask.tobytes())
        colours = (CFG["map"]["land_color"], CFG["map"]["water_color"],
                   CFG["map"].get("transparent_blend_color"))
        current_ids = tuple(alert["id"] for alert in self._current)
        braille = self._braille_edges(view)
        cells_key = (view_key(view), self.data_time, mask_print, colours, current_ids, braille,
                     len(areas), by_list, self._shapes.generation if by_list else 0)
        if cells_key != self._cells_key:
            covering: list[dict] | None = [] if self.skip_covering_fill else None
            self._cells = warning_cells(areas, view, self._land_cells(view), covering,
                                        edges=self.edge_cells and not braille)
            self._covering = covering or []
            covered = {alert["id"] for alert in self._covering}
            self._areas = [area for area in by_severity(areas) if "groups" in area and area["id"] not in covered]
            self._edge_layers = []
            if braille:
                # Mildest first, as the cells: a worse area's edge shows where edges meet.
                edged = [area for area in by_severity(areas) if area["id"] not in covered]
                self._edge_layers = coloured_edges(edged, view)[0]
            self._cells_key = cells_key
        markers = []
        for alert in self._current:
            cell = view.to_cell(alert["lon"], alert["lat"])
            if cell is None:
                continue
            markers.append(Marker(cell[0], cell[1], MARKER_COLOR, glyph="!", item=alert,
                                  bg_color=alert["color"], selected=self._is_selected(alert)))
        names = drawn.render_of("br_global_temp", view)
        under = name_cells(names.markers, self._cells) if names else {}
        return LayerRender(None, DEFAULT_COLOR, markers=markers, bg_cells=self._cells | under if under else self._cells,
                           line_layers=self._edge_layers or None)

    def _braille_edges(self, view: View) -> bool:
        """Whether the edges are drawn as braille lines (see BRAILLE_EDGE_TABS): only
        zoomed in (TINT_ZOOM), where the inside is tinted, and only by a layer that
        leaves its edges to warning_cells (edge_cells)."""
        return (self.edge_cells and view.zoom >= TINT_ZOOM
                and getattr(self, "tab", "") in BRAILLE_EDGE_TABS)

    def _in_force(self) -> list[dict]:
        """The warnings in force today (see current_alerts)."""
        return current_alerts(self.items, brasilia_now())

    def _is_selected(self, alert: dict) -> bool:
        selected = self.selected
        return selected is not None and selected.get("id") == alert["id"]

    def legend_key(self):
        # One entry per colour in the data, labelled with the severity it has.
        seen: dict[str, str] = {}
        for alert in by_severity(self._in_force()):
            seen.setdefault(alert["color"], alert["severity"] or alert["event"])
        return key(*seen.items())

    def legend_lines(self) -> list[SidebarLine]:
        # The base layer's: the title with its on/off switch, then the key while a
        # warning is in view, or what is wrong. A day with no warnings at all gets
        # its own message, which the base layer would leave out with the empty key.
        # A warning over the whole view is not drawn, so a line names it.
        lines = SourceLayer.legend_lines(self)
        if not self.shown or self.has_problem():
            return lines
        if not self._in_force():
            return lines[:1] + [SidebarLine(text=_("no active warnings"))]
        if self._covering:
            # INMET publishes one warning per area, so several with the same severity
            # and event can cover the view: name each kind once.
            entries = dict.fromkeys(
                (alert["color"], _("whole view: %s") % _covering_label(alert)) for alert in self._covering)
            lines.append(SidebarLine(text="", legend_items=key(*entries)))
        return lines

    def info_rows(self) -> list[tuple[str, str]]:
        alert = self.selected
        if not alert:
            return []
        return [
            (_("EVENT"), alert["event"]),
            (_("SEVERITY"), alert["severity"] or _("N/A")),
            (_("VALID"), f"{_when(alert['start'])} - {_when(alert['end'])}"),
            (_("STATES"), alert["states"] or _("N/A")),
            (_("MUNICIPALITIES"), str(alert["municipalities"])),
        ]
