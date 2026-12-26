"""The `python -m terrascope_br_core` check, which the plugins reuse with their own entry points."""

from __future__ import annotations

import importlib.metadata

from terrascope_br_core import __main__ as check_command

EXPECTED_LAYERS = check_command.EXPECTED_LAYERS


class _Dist:
    def __init__(self, name: str) -> None:
        self.metadata = {"Name": name}


class _EntryPoint:
    def __init__(self, name: str, dist: str = "terrascope-br-core") -> None:
        self.name = name
        self.dist = _Dist(dist)


def _tables(monkeypatch, tabs=(), layers=EXPECTED_LAYERS, core="1.1.0", providers=("br",)):
    table = {
        check_command.TAB_GROUP: [_EntryPoint(name) for name in tabs],
        check_command.LAYER_GROUP: [_EntryPoint(name) for name in layers],
        check_command.PROVIDER_GROUP: [_EntryPoint(name) for name in providers],
    }
    monkeypatch.setattr(
        importlib.metadata, "entry_points",
        lambda group=None, **_: list(table.get(group, [])),
    )
    monkeypatch.setattr(importlib.metadata, "version", lambda name: core)


def test_check_passes_when_the_core_has_the_api_and_everything_is_registered(monkeypatch, capsys):
    _tables(monkeypatch)
    assert check_command.check() == []
    assert check_command.main() == 0
    assert "OK with terrascope 1.1.0" in capsys.readouterr().out


def test_a_core_without_the_plugin_api_is_reported(monkeypatch, capsys):
    """Terrascope 1.0.0 (PyPI) and the plugin builds before 1.1 have no terrascope.api."""
    import sys

    import terrascope

    _tables(monkeypatch, core="1.0.0")
    monkeypatch.delattr(terrascope, "api", raising=False)
    monkeypatch.setitem(sys.modules, "terrascope.api", None)   # import terrascope.api raises ImportError
    assert check_command.main() == 1
    assert "has no plugin API (terrascope.api)" in capsys.readouterr().out


def test_a_core_with_another_api_major_is_reported(monkeypatch):
    from terrascope import api

    _tables(monkeypatch, core="2.0.0")
    monkeypatch.setattr(api, "API_VERSION", (2, 0))
    assert check_command.check() == ["terrascope 2.0.0 has plugin API 2.0; this package needs 1.x"]
    monkeypatch.setattr(api, "API_VERSION", (1, 7))   # a later minor is fine
    assert check_command.check() == []


def test_missing_layer_entry_point_is_reported(monkeypatch):
    _tables(monkeypatch, layers=[name for name in EXPECTED_LAYERS if name != "br_inmet_alerts"])
    problems = check_command.check()
    assert len(problems) == 1
    assert "br_inmet_alerts" in problems[0]


def test_a_layer_left_from_an_old_install_is_reported(monkeypatch):
    _tables(monkeypatch, layers=[*EXPECTED_LAYERS, "br_gauges"])
    problems = check_command.check()
    assert len(problems) == 1
    assert "br_gauges" in problems[0] and "reinstall" in problems[0]


def test_entry_points_of_other_packages_do_not_count(monkeypatch):
    table = [_EntryPoint(name, dist="someone-else") for name in EXPECTED_LAYERS]
    monkeypatch.setattr(
        importlib.metadata, "entry_points",
        lambda group=None, **_: list(table) if group == check_command.LAYER_GROUP else [],
    )
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "1.1.0")
    problems = check_command.check()
    assert any("br_ufs" in problem for problem in problems)


def test_a_plugin_checks_its_own_tab_layers_and_providers(monkeypatch):
    """TerrascopeBr and TerrascopeRmsp call check() with their package and entry points."""
    table = {
        check_command.TAB_GROUP: [_EntryPoint("brasil", dist="terrascope-br")],
        check_command.LAYER_GROUP: [_EntryPoint("br_fires", dist="terrascope-br")],
    }
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda group=None, **_: list(table.get(group, [])))
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "1.1.0")
    problems = check_command.check("terrascope-br", ("brasil",), ("br_fires", "br_quakes"), ())
    assert problems == ["entry point terrascope.layers / br_quakes is not registered"]


def test_core_not_installed_is_reported(monkeypatch):
    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert check_command.check() == ["terrascope is not installed in this environment"]


def test_missing_weather_provider_entry_point_is_reported(monkeypatch):
    _tables(monkeypatch, providers=())
    assert any("terrascope.weather_providers / br" in line for line in check_command.check())
