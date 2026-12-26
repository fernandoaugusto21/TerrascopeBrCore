"""The package's catalogue: every message translated, and the texts switch with the language."""

from terrascope import testing
from terrascope_br_core._i18n import LOCALE_DIR, _


def test_every_marked_message_has_a_portuguese_translation():
    testing.check_catalogue(LOCALE_DIR, "terrascope_br_core")


def test_texts_follow_the_active_language():
    testing.check_translation_switches(_, "no data yet", "sem dados ainda")
    with testing.in_language("pt_BR"):
        assert _("no update since %s") % "x" == "sem atualização desde x"


def test_stale_status_is_english_in_english():
    from terrascope_br_core.base import SourceLayer  # noqa: F401  (the status text lives here)
    assert _("no update since %s") % "07/11" == "no update since 07/11"
