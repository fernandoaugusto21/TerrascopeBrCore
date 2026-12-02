# TerrascopeBrCore

Shared code and common Brazilian layers for the [Terrascope](https://github.com/fernandoaugusto21/Terrascope) plugins
[TerrascopeBr](https://github.com/fernandoaugusto21/terrascope-br) (BRASIL tab) and TerrascopeRmsp (GRANDE SP tab).
It registers layers and a weather provider, but no tab: install it through one of those plugins.

## What it provides

| Entry point | Name | What |
|---|---|---|
| `terrascope.layers` | `br_ufs`, `br_municipios` | IBGE state and municipality outlines, with detail by zoom |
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

## Install

The weather providers and the other plugin hooks it uses are in the `main` branch of the Terrascope fork, not in the
Terrascope release on PyPI. Install that core first:

```sh
pip install "terrascope @ git+https://github.com/fernandoaugusto21/Terrascope@main"
pip install "terrascope-br-core @ git+https://github.com/fernandoaugusto21/TerrascopeBrCore@main"
python -m terrascope_br_core   # checks that the layers and the provider are registered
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
