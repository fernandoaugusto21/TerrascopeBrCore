"""Test setup: isolated config and cache folders (removed at exit), the pt_BR catalogue compiled, English."""

import pathlib

from terrascope import testing

testing.isolate("terrascope-br")   # before anything imports the core's settings

LOCALE = pathlib.Path(__file__).resolve().parents[1] / "src" / "terrascope_br_core" / "locale"
testing.compile_catalogues(LOCALE, "terrascope_br_core")
testing.start_in_english()   # tests read English unless they switch; the machine may be pt-BR
