"""One per-user language preference, independent of projects and cloud sessions."""

import os
import tempfile
from pathlib import Path
from .translations import EN

LANGUAGES = {"en": "English", "tr": "Türkçe"}
_current = "en"


def location():
    return Path(os.environ["LOCALAPPDATA"]) / "GCodeUltra" / "language.txt"


def reload_language():
    global _current
    try:
        value = location().read_text("ascii").strip()
    except FileNotFoundError:
        value = "en"
    except (UnicodeError, OSError):
        return _current
    _current = value if value in LANGUAGES else "en"
    return _current


def language():
    return _current


def set_language(code):
    global _current
    if code not in LANGUAGES:
        raise ValueError(tr("Dil seçimi: en veya tr"))
    path = location()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(code.encode("ascii"))
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    _current = code


def tr(source, *values):
    # Format only application templates, never user input, model output or code.
    template = EN.get(source, source) if _current == "en" else source
    if not values:
        return template
    parts = template.split("{}")
    return parts[0] + "".join(
        str(v) + tail for v, tail in zip(values, parts[1:], strict=True)
    )


def language_command(line):
    parts = line.strip().split()
    if not parts or parts[0] not in ("language", "/language", "--language"):
        return False
    if len(parts) > 1:
        set_language(" ".join(parts[1:]).lower())
    print(tr("Dil") + " · " + LANGUAGES[language()] + "   /language en · /language tr")
    return True


reload_language()
