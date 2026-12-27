"""Projects opened lately on this computer, with their footage folder."""
import json
import os
from pathlib import Path

STORE = Path.home()/'.fpv-cut'/'recent.json'
LIMIT = 6


def entries():
    try:
        saved = json.loads(STORE.read_text(encoding='utf-8'))
        return [dict(file=e['file'], source=e['source']) for e in saved
                if isinstance(e['file'], str) and isinstance(e['source'], str)]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def projects():
    """What the start page lists: only projects that are still there."""
    found = []
    for entry in entries():
        path = Path(entry['file'])
        try:
            if path.is_file():
                found.append(dict(file=str(path), name=path.stem, folder=str(path.parent),
                                  saved=path.stat().st_mtime))
        except OSError:
            pass
    return found


def known(path, source):
    """The user already opened this project with this footage folder."""
    return dict(file=str(path), source=str(source)) in entries()


def remember(path, source):
    entry = dict(file=str(path), source=str(source))
    before = entries()
    after = [entry, *(e for e in before if e['file'] != entry['file'])][:LIMIT]
    if after == before:
        return
    try:
        STORE.parent.mkdir(exist_ok=True)
        part = STORE.with_suffix('.tmp')
        part.write_text(json.dumps(after, ensure_ascii=False), encoding='utf-8')
        os.replace(part, STORE)
    except OSError:
        pass  # A convenience only.
