"""`python -m terrascope_br_core`: check that this environment can load the common Brazilian layers.

Terrascope 1.0.0 on PyPI has no plugin support. A plugin installs on it without an
error and never appears, so nothing at runtime can warn about it: the package is not
loaded at all. This command reports what is missing instead. The plugins built on
this package (TerrascopeBr, TerrascopeRmsp) run the same check() for their own tab,
layers and providers.

`python -m terrascope_br_core inmet-token` says where the INMET station key comes
from and whether INMET accepts it.

Exit status: 0 when the core has plugin support and the expected entry points are
registered; 1 otherwise, with one line per problem.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import sys

PACKAGE = "terrascope-br-core"
TAB_GROUP = "terrascope.tabs"
LAYER_GROUP = "terrascope.layers"
PROVIDER_GROUP = "terrascope.weather_providers"
EXPECTED_TABS: tuple[str, ...] = ()
EXPECTED_LAYERS = ("br_global_rain", "br_global_temp", "br_ufs", "br_municipios", "br_inmet_alerts")
EXPECTED_PROVIDERS = ("br",)


def names_registered_by(package: str, group: str) -> set[str]:
    """The entry point names a distribution registers in a group."""
    names = set()
    for entry_point in importlib.metadata.entry_points(group=group):
        dist = getattr(entry_point, "dist", None)
        dist_name = str(dist.metadata["Name"] if dist is not None else "")
        if dist_name.replace("_", "-").lower() == package:
            names.add(entry_point.name)
    return names


def _core_tab_keys() -> frozenset:
    """The tab keys the installed core accepts."""
    from terrascope.core import plugins

    return frozenset(getattr(plugins, "TAB_KEYS", ()))


def check(package: str = PACKAGE, tabs: tuple[str, ...] = EXPECTED_TABS,
          layers: tuple[str, ...] = EXPECTED_LAYERS, providers: tuple[str, ...] = EXPECTED_PROVIDERS) -> list[str]:
    """The problems found, one line each. An empty list means the package's tabs,
    layers and weather providers load."""
    try:
        core = importlib.metadata.version("terrascope")
    except importlib.metadata.PackageNotFoundError:
        return ["terrascope is not installed in this environment"]
    problems = []
    if importlib.util.find_spec("terrascope.core.plugins") is None:
        problems.append(
            f"terrascope {core} has no plugin support (terrascope.core.plugins): "
            "install a Terrascope build with plugins, as the README says"
        )
    elif tabs and "zoom_max" not in _core_tab_keys():
        problems.append(
            f"terrascope {core} does not know a tab's zoom_max, so it would skip the {', '.join(tabs)} tab: "
            "update Terrascope from its main branch, as the README says"
        )
    if importlib.util.find_spec("terrascope.layers.weather.providers") is None:
        # The tabs load without it; the city weather then stays on Open-Meteo.
        problems.append(
            f"terrascope {core} has no weather providers (terrascope.layers.weather.providers): the "
            "tabs load, but the Brazilian city weather is not used; update Terrascope from its main branch"
        )
    else:
        from terrascope.core.layer import Layer

        if not callable(getattr(Layer, "credits", None)):
            problems.append(
                f"terrascope {core} does not draw the layers' own credits (Layer.credits): the "
                "selected city's weather source is not named on the map; update Terrascope from its main branch"
            )
    for group, expected in ((TAB_GROUP, tabs), (LAYER_GROUP, layers), (PROVIDER_GROUP, providers)):
        registered = names_registered_by(package, group)
        for name in expected:
            if name not in registered:
                problems.append(f"entry point {group} / {name} is not registered")
        for name in sorted(registered - set(expected)):
            # An install made before an entry point was taken out still registers it.
            problems.append(f"entry point {group} / {name} is registered but no longer part of {package}: "
                            f"reinstall {package} (pip install -e . in an editable checkout)")
    return problems


def report(package: str, problems: list[str], tabs: tuple[str, ...], layers: tuple[str, ...]) -> int:
    """Print the result of check() as `python -m <package>` does; return the exit status."""
    if problems:
        for line in problems:
            print(f"{package}: {line}")
        return 1
    core = importlib.metadata.version("terrascope")
    what = f"tab {', '.join(tabs)} and " if tabs else ""
    print(f"{package}: OK with terrascope {core}: {what}{len(layers)} layers are registered.")
    return 0


def check_inmet_token() -> int:
    """`python -m terrascope_br_core inmet-token`: say where the INMET station key comes
    from and whether INMET accepts it (one request to the station API)."""
    import os

    from terrascope.layers.weather.city_weather import WeatherFetchError

    from terrascope_br_core.sources import weather_providers as wp

    token = wp.inmet_token()
    file = wp.token_file()
    if not token:
        place = f" or write it in {file}" if file is not None else ""
        print(f"{PACKAGE}: no INMET station key: set {wp.TOKEN_ENV}{place}; "
              "the current conditions come from the keyless nearest-station answer")
        return 1
    where = wp.TOKEN_ENV if os.environ.get(wp.TOKEN_ENV, "").strip() else str(file)
    try:
        accepted, said = wp.try_key(token)   # the same request and rules as the provider
    except WeatherFetchError as error:
        print(f"{PACKAGE}: INMET did not answer for the key from {where}: {error}")
        return 1
    if not accepted:
        print(f"{PACKAGE}: INMET refused the key from {where}: {said}")
        return 1
    print(f"{PACKAGE}: INMET accepted the key from {where} ({said}).")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["inmet-token"]:
        return check_inmet_token()
    return report(PACKAGE, check(), EXPECTED_TABS, EXPECTED_LAYERS)


if __name__ == "__main__":
    sys.exit(main())
