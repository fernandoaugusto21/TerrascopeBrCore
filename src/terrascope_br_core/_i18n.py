"""Translation of the Brazilian packages' texts.

The texts are written in English in the source, marked with _(). Their
Portuguese (and any other) translations live in each package's own catalogue:
this package's domain is "terrascope_br_core", under
locale/<lang>/LC_MESSAGES/terrascope_br_core.mo. The core supplies the active
language and the catalogue loader (translation()). If the core has no i18n
module (an older Terrascope), the English text is used.

A plugin built on this package (TerrascopeBr, TerrascopeRmsp) gets the same
functions for its own catalogue with translator():

    _, ngettext = translator("terrascope_rmsp", Path(__file__).parent / "locale")
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Callable

try:
    from terrascope.core import i18n as _core_i18n
except ImportError:  # an older Terrascope without translation support
    _core_i18n = None

DOMAIN = "terrascope_br_core"
LOCALE_DIR = Path(__file__).resolve().parent / "locale"


def translator(domain: str, locale_dir: Path) -> tuple[Callable[[str], str], Callable[[str, str, int], str]]:
    """_() and ngettext() for one package's catalogue (domain and locale folder)."""

    @functools.lru_cache(maxsize=None)
    def catalog(language: str):
        """The catalogue for the active language, loaded once per language."""
        return _core_i18n.translation(domain, locale_dir)

    def gettext(message: str) -> str:
        if _core_i18n is None:
            return message
        return catalog(_core_i18n.language()).gettext(message)

    def ngettext(singular: str, plural: str, n: int) -> str:
        """The form of a text for the count n (singular for 1)."""
        if _core_i18n is None:
            return singular if n == 1 else plural
        return catalog(_core_i18n.language()).ngettext(singular, plural, n)

    return gettext, ngettext


_, ngettext = translator(DOMAIN, LOCALE_DIR)


def N_(message: str) -> str:
    """Mark a text for translation where it is defined; translate it with _() where it is shown."""
    return message
