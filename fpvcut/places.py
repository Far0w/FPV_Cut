"""Where the files that come with FPV Cut are, extracted or installed."""
import sys
from pathlib import Path

# The Windows application keeps the same folders beside its own modules.
ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))
