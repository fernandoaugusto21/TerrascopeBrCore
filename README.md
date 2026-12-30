English | [Português (Brasil)](README.pt-BR.md)

# TerrascopeBrCore

Shared code and common Brazilian layers for the [Terrascope](https://github.com/fernandoaugusto21/Terrascope) plugins
[TerrascopeBr](https://github.com/fernandoaugusto21/TerrascopeBr) (BRASIL tab) and TerrascopeRmsp (GRANDE SP tab).
It registers layers and a weather provider, but no tab: install it through one of those plugins.

## What it provides

| Entry point | Name | What |
|---|---|---|
| `terrascope.layers` | `br_ufs`, `br_municipios` | IBGE state and municipality outlines, with detail by zoom; left out of the legend unless a fetch fails |
| `terrascope.layers` | `br_inmet_alerts` | INMET active warnings |
| `terrascope.layers` | `br_global_rain`, `br_global_temp` | Global rain and city temperatures cropped to Brazil, one label per municipality from zoom 32 |
| `terrascope.weather_providers` | `br` | City weather for every municipality: INMET forecast (CPTEC/INPE as fallback) and the nearest INMET station |

For the plugins built on it:

- `terrascope_br_core.base`: `SourceLayer`, legend keys, short error texts;
- `terrascope_br_core.net`: paced HTTP `get()` and `SourceError`;
- `terrascope_br_core.store`: cache files; `Store("<folder>")` gives a plugin its own cache folder;
- `terrascope_br_core.geo`: outline rings and their braille drawing;
- `terrascope_br_core._i18n`: `translator(domain, locale_dir)` for a plugin's own gettext catalogue;
- `terrascope_br_core.sources.weather_providers`: `municipality_at()`, the INMET and CPTEC parsers, and `FederalProvider`.

## Global rain and temperature

These two layers reuse the core's code (`terrascope.layers.weather`): the RainViewer fetch and palette, and the
city-temperature layer with its label placement. Changes made to the core's weather code reach this tab.

- **Rain** is drawn only inside the outline of Brazil, from the IBGE state map that `br_ufs` keeps in its cache. The
  layer does not download that map itself: until `br_ufs` has fetched it, the legend says it is waiting. The layer
  keeps its own copy of the newest RainViewer frame, so while both the WEATHER tab and this layer show rain, the
  newest frames are downloaded twice. Sharing the core's frame store would avoid it; that is a core change and is not
  made here.
- **Rain colours** are the core's RainViewer levels, in dBZ. They are not the IAG-USP colours: TerrascopeRmsp's Chuva
  Online radar has its own colour bar in dBZ and is drawn over the global rain wherever both cover the same cell.
- **Temperature** labels only the cities of Brazil from the Natural Earth places list. The colours are relative to
  the coldest and hottest city read so far, as on the WEATHER tab, not to a fixed scale.
- Each layer has its own switch: the key (J, M, V) or the `on | off` choice in its legend line. The tab switches the
  whole layer on.
- The BRASIL and GRANDE SP tabs hide the basemap's capital and city names (`place_names: false`), because the
  temperature labels take their place, as the WEATHER tab does.


## Weather warnings

The INMET layer draws the area of each active warning, filled with the warning's own colour (`aviso_cor`), and a
`!` marker at the middle of the area's box. The legend has one entry per colour in the data, labelled with its
severity. A warning that appears in both lists of the API (today and the next days) is drawn once. Warnings with no
area are left out. The API gives the start and end times without a time zone; they are shown as they come.
From zoom 32 on, a warning covers the municipalities of its own list instead of that area, whose edge crosses
municipalities: the IBGE outlines of the listed ones, joined, with no line between two of them. A click inside selects
the warning. The outlines are the files the municipality layer keeps in the cache; until those of the states in view are
read, or when a warning has no usable list, its area is drawn.

A warning whose area covers the whole view, as when zoomed in far inside a state-wide warning, is not filled: the
legend names it instead, on a `whole view: <severity>, <event>` line in its colour, and its `!` marker, when in view,
still opens the info box.
The layer has its own `on | off` switch on its legend title line, and `V` flips it too: switched off, it draws and
fetches nothing, and its title line stays in the legend.


## City weather in Brazil

This package registers a weather provider (core entry point `terrascope.weather_providers`), used for every city the
core labels with its weather, on any tab. TerrascopeRmsp adds the CGE for the municipality of São Paulo, ahead of it:

| Where | Current conditions | Forecast |
|---|---|---|
| municipality of São Paulo, with TerrascopeRmsp | CGE (city hall's weather centre), station of the place's subprefeitura (the Sé's by default), the missing fields from Open-Meteo | CGE extended forecast: today and two days, with night, morning, afternoon and evening |
| any municipality of Brazil (São Paulo too, without TerrascopeRmsp) | the nearest INMET automatic station, within 50 km and at most 3 h old (see below); else Open-Meteo | INMET by IBGE code (5 days); CPTEC/INPE (7 days) when INMET fails |
| outside Brazil | Open-Meteo | Open-Meteo |

The info box shows SOURCE (for example `Open-Meteo · forecast INMET`), and the forecast title ends with the provider
of the forecast. The INMET forecasts have no hourly values: the forecast box shows their parts of the day instead of the hourly
chart (morning, afternoon, night, for the first days), each with its
icon. INMET also gives the sunrise and sunset, the day's humidity range, its words for the wind (`Fracos SW-W`) and the
trend of the high; the rain and wind rows show the humidity range and those words, as INMET gives no mm or km/h. The
core merges the providers field by field (Terrascope 0.21.0), so Open-Meteo fills what INMET lacks.

The municipality of a city is found in the IBGE outlines: the state in the national state file, then the
municipality in that state's own `minima` file (`mun-<state>-minima.geojson`, downloaded the first time, kept for 30
days). The CPTEC id of a municipality is looked up by name once and kept in `cptec/cptec_ids.json`.

### INMET stations and the station key (token)

The current conditions of a municipality (outside the capital when TerrascopeRmsp is installed) come from the nearest INMET automatic station: its
temperature, wind, gust, humidity, pressure, feels-like temperature, the hour's rain and the time of the reading
(hourly, in UTC at INMET, shown in São Paulo time). Stations have no
sky reading, so the conditions words come from the running part of today's INMET forecast. The info box names the
station, for example `INMET A701 · forecast INMET`.

- **Without a key** (the default), the reading comes from INMET's forecast service, which answers with the nearest
  station of an IBGE municipality and its latest reading (`apiprevmet3.inmet.gov.br/estacao/proxima/<code>`).
- **With a key**, it comes from INMET's station API (`apitempo.inmet.gov.br/token/estacao/...`), from the automatic
  station nearest to the place itself (INMET's station list, kept a day).
- A station more than 50 km away or a reading more than 3 h old is not used: the core's next provider (Open-Meteo)
  answers for the current conditions, with no error on screen.
- A key INMET refuses (HTTP 401 or 403, or the text `CHAVE INVÁLIDA!`, which INMET sends with HTTP 200) is not sent
  again in that run (after an HTTP 401 or 403, which a firewall may send too, it is tried again after 30 minutes); the
  keyless answer stands in. The keyless answer also stands in when the keyed one fails or has no recent reading close
  enough. A city refreshes its weather every 15 minutes: without a key that is one request per municipality; with a
  key the towns that share a station share its answer for 10 minutes.
- The time shown is the place's own (by state: Acre, Amazonas, Rondônia, Roraima, Mato Grosso and Mato Grosso do Sul
  are behind São Paulo), and the conditions words come from the part of today's forecast running there; INMET has no
  overnight part, so from midnight to 6 h the words of today's morning stand in.

How to get a key. INMET publishes no sign-up page; the API manual's address
(`portal.inmet.gov.br/manual/manual-de-uso-da-api-estações`) answered HTTP 404 on 2026-11-21. The channel used by
other projects is an e-mail to INMET's registration desk:

1. Write to `cadastro.act@inmet.gov.br` (the address comes from third-party projects, not from an INMET page; ask
   INMET to confirm the channel in its answer). Say who you are (name, and institution if any), that you want a key
   (token) for the station data API `apitempo.inmet.gov.br`, what for (for example: a free, non-commercial terminal app
   showing the latest reading of the nearest automatic station), and how often it asks (one request per station every
   10 minutes or so). An institutional address is recommended by other projects.
2. Wait for the answer. INMET publishes no deadline and no request limit; third parties report that a request may
   cover at most 6 months of data.
3. Put the key in one of these places (the environment variable wins):
   - PowerShell, for the current window: `$env:TERRASCOPE_BR_INMET_TOKEN = "your key"`; for every new window:
     `[Environment]::SetEnvironmentVariable("TERRASCOPE_BR_INMET_TOKEN", "your key", "User")`;
   - or the file `br\inmet_token.txt` in the Terrascope config folder (`terrascope --show-paths` shows the folder):
     the first line that is not blank or a `#` comment is the key.
4. Check it: `python -m terrascope_br_core inmet-token` says where the key comes from and whether INMET accepts it.

### One label per municipality

Below zoom 32 the temperature layer labels the Natural Earth cities, as the core does (5 of them in the São Paulo
metropolitan area). From zoom 32 on (where the outlines switch to one file per state), it labels the municipalities
of the states in view instead: one point inside each municipality's outline, from the same `minima` file the providers
read, so a click asks the providers for that very municipality. The city of São Paulo is labelled at the Sé
instead (`municipalities.LABEL_POINTS`): the centre of its long outline is 9 km south of the city's. The names come
from the IBGE localities list.

Where labels would overlap, the core's rule keeps the first: municipalities with a Natural Earth city come first, by
that city's population, then the others by area. Only the labelled municipalities (at most the core's
`layers.weather.cities.max_labels`) are fetched, at most `max_concurrent_requests` at a time, and each source host is
asked at most once a second. The state files are read on the layer's refresh thread; until they are ready, the
Natural Earth cities stay.


## IBGE outlines by zoom

The IBGE outlines follow the zoom so that the detail matches the braille dots, up to 256, and stay at their finest
file beyond:

| Zoom | State and municipality outlines | 1 dot (108 x 58 cells) |
|---|---|---|
| up to 32 | national files, `minima` quality (municipalities from zoom 8) | 2.1 km and more |
| 32 to 128 | one file per state in view, `intermediaria` (a vertex every 1.2 km in Greater São Paulo) | 2.1 km to 530 m |
| 128 and closer | one file per state in view, `maxima` (a vertex every 250 m, the finest IBGE file) | 530 m and less |

A zoomed-in view never asks for a national file: the national municipality mesh (3.6 MB) is downloaded and drawn
only for the wide views. The per-state files are downloaded the first time a view shows that state at that level
(São Paulo: 1.0 MB `intermediaria`, 4.9 MB `maxima`; Minas Gerais `maxima`: 8.8 MB), read in the background, and kept
for 30 days. While a new level loads, the previous outlines stay on the screen. The boxes of the states come from the
national state file (about 100 kB), which the tab reads at its home view; a view over the sea or a
neighbouring country draws no IBGE outline. Offline, the cached files of a new level are read at once, which can
pause the screen for up to a second for the largest states.

From zoom 16 on, the core draws the coast from Natural Earth 1:10m (`map.zoom.detail_min`), so it matches the IBGE
outlines at the coast.

## Install

It needs Terrascope 1.1 or later, the first core with the plugin API (`terrascope.api`), which is in the `main` branch
of the Terrascope fork, not in the Terrascope release on PyPI. Install that core first:

```sh
pip install "terrascope @ git+https://github.com/fernandoaugusto21/Terrascope@main"
pip install "terrascope-br-core @ git+https://github.com/fernandoaugusto21/TerrascopeBrCore@main"
python -m terrascope_br_core   # checks the core's plugin API and that the layers and the provider are registered
```

## Development

```sh
pip install -e ".[dev]"
python -m pytest -q
```

The translations are in `src/terrascope_br_core/locale` (domain `terrascope_br_core`). Data sources and their terms are
in `docs/data-terms.md`.

## License

MIT. The data comes from its sources under their own terms (see `docs/data-terms.md`).
