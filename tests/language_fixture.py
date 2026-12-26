"""Keep locale-specific regression tests independent of the host account."""
import tempfile
from unittest.mock import patch
from pathlib import Path
from gcu import i18n


def use_language(test, code):
    old = i18n.language()
    test.addCleanup(setattr, i18n, "_current", old)
    folder = test.enterContext(tempfile.TemporaryDirectory())
    test.enterContext(patch.object(i18n,"location",return_value=Path(folder)/"language.txt"))
    i18n.set_language(code)
