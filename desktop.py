import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from gcu.desktop import launch

if __name__ == "__main__":
    sys.exit(launch())
