import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import gcu


SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"ghp_[0-9A-Za-z]{36}"),
    re.compile(r"sk-[0-9A-Za-z]{32,}"),
    re.compile(r"C:\\Users\\[^\\\s]+\\", re.I),
]


class Release100Tests(unittest.TestCase):
    def test_version_consistency(self):
        self.assertRegex(gcu.VERSION, r"^\d+\.\d+\.\d+$")
        iss = (ROOT / "packaging/windows/setup.iss").read_text(encoding="utf-8")
        self.assertIn(f"AppVersion={gcu.VERSION}\n", iss)
        self.assertIn("InitializeUninstall", iss)

    def test_required_community_and_license_docs_present(self):
        required = [
            "README.md",
            "LICENSE",
            "SECURITY.md",
            "CONTRIBUTING.md",
            "docs/UNINSTALL.md",
            "third_party/HacxGPT-LICENSE.txt",
            "third_party/LGPLv3.txt",
            "third_party/GPLv3.txt",
        ]
        for rel in required:
            path = ROOT / rel
            self.assertTrue(path.is_file(), f"Eksik yayın belgesi: {rel}")
            self.assertGreater(path.stat().st_size, 50, f"Boş yayın belgesi: {rel}")

    def test_no_secrets_or_personal_paths_in_repo(self):
        scan_roots = [
            ROOT / "src",
            ROOT / "tests",
            ROOT / "docs",
            ROOT / "packaging",
        ]
        scan_files = [
            ROOT / "README.md",
            ROOT / "LICENSE",
            ROOT / "SECURITY.md",
            ROOT / "CONTRIBUTING.md",
            ROOT / "cli_entry.py",
            ROOT / "desktop.py",
        ]
        for folder in scan_roots:
            if folder.is_dir():
                for p in folder.rglob("*"):
                    if p.is_file() and p.suffix.lower() in (".py", ".md", ".iss", ".ps1", ".yml", ".json"):
                        scan_files.append(p)

        self_path = Path(__file__).resolve()
        hits = []
        for path in scan_files:
            if path.resolve() == self_path:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat in SECRET_PATTERNS:
                m = pat.search(text)
                if m:
                    hits.append((str(path.relative_to(ROOT)), pat.pattern, m.group(0)))
        self.assertEqual(hits, [], f"Gizli anahtar veya kişisel yol bulundu: {hits}")


if __name__ == "__main__":
    unittest.main()
