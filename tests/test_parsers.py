"""Parsers of the public responses, run on trimmed samples from the day of capture."""

import json
from pathlib import Path

import pytest

from terrascope.core.view import View
from terrascope_br_core import net
from terrascope_br_core.geo import draw_outlines, rings_from_geojson


DATA = Path(__file__).parent / "data"


def test_ibge_states_decode_and_draw():
    body = net.decode_body((DATA / "ibge_ufs.geojson.gz").read_bytes(), {"Content-Encoding": "gzip"})
    rings = rings_from_geojson(json.loads(body.decode("utf-8")))
    assert len(rings) >= 27
    lines = draw_outlines(rings, View(-52.0, -15.0, 1.0, 182, 50))
    assert len(lines) == 50
    assert any(char != "⠀" for line in lines for char in line)


def test_gzip_body_is_detected_without_a_header_and_bad_gzip_fails():
    raw = (DATA / "ibge_ufs.geojson.gz").read_bytes()
    assert net.decode_body(raw, {}).startswith(b"{")
    with pytest.raises(net.SourceError):
        net.decode_body(b"\x1f\x8bnot really gzip", {})
