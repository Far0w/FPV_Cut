"""Run from the main folder with python -m unittest discover -v."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'fpvcut'))
