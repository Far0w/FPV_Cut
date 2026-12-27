"""Start FPV Cut. The program itself is in the fpvcut folder."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent/'fpvcut'
if not (HERE/'app.py').is_file():
    sys.exit('Extract the full FPV Cut folder first.')
sys.path.insert(0, str(HERE))
# This file has the same name as the module, so never pick itself.
sys.path[:] = [p for p in sys.path if Path(p or '.').resolve() != HERE.parent]

from app import main  # noqa: E402

if __name__ == '__main__':
    main()
