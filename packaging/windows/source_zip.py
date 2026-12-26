"""Package project sources only, excluding user data and build output."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[2]
files = [
    root / name
    for name in (
        "README.md",
        "README.tr.md",
        "LICENSE",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "requirements.lock",
        "GCodeUltra.spec",
        "desktop.py",
        "cli_entry.py",
        ".gitignore",
    )
]
for folder in (
    "src",
    "tests",
    "docs",
    "third_party",
    "packaging/windows",
    ".github/workflows",
):
    for p in (root / folder).rglob("*"):
        if p.is_file() and p.suffix in {
            ".py",
            ".md",
            ".txt",
            ".ico",
            ".png",
            ".gif",
            ".iss",
            ".ps1",
            ".yml",
        }:
            files.append(p)
with ZipFile(root / "release/GCodeUltra-source.zip", "w", ZIP_DEFLATED) as archive:
    for p in sorted(files):
        archive.write(p, p.relative_to(root).as_posix())
