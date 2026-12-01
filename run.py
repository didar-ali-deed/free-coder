"""Convenience launcher:  python run.py   (works from any folder, uses the current folder as the project)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from freecoder.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
