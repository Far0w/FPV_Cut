"""Run from the main folder with python -m unittest discover -v."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'fpvcut'))

# Never touch the library of the person who runs the tests.
import library  # noqa: E402
scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
library.FOLDER = Path(scratch.name).resolve()/'library'
library.BACKUP = Path(scratch.name).resolve()/'backup'
