"""Projects opened lately on this computer."""
import json
import os
from pathlib import Path

STORE = Path.home()/'.fpv-cut'/'recent.json'
LIMIT = 6


def is_project(file):
    """An old .json is only imported. Its first save makes the .fpv that is listed."""
    return Path(file).suffix.lower() == '.fpv'


def files():
    try:
        saved = json.loads(STORE.read_text(encoding='utf-8'))
        return [e['file'] for e in saved if isinstance(e['file'], str) and is_project(e['file'])]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def projects():
    """What the start page lists: only projects that are still there."""
    found = []
    for file in files():
        path = Path(file)
        try:
            if path.is_file():
                found.append(dict(file=file, name=path.stem, folder=str(path.parent),
                                  saved=path.stat().st_mtime))
        except OSError:
            pass
    return found


def remember(path):
    if not is_project(path):
        return
    before = files()
    after = [str(path), *(f for f in before if f != str(path))][:LIMIT]
    if after == before:
        return
    try:
        STORE.parent.mkdir(exist_ok=True)
        part = STORE.with_suffix('.tmp')
        part.write_text(json.dumps([dict(file=f) for f in after], ensure_ascii=False), encoding='utf-8')
        os.replace(part, STORE)
    except OSError:
        pass  # A convenience only.
