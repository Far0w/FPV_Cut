"""Rebuildable local motion data. Never load executable objects from a project."""
import gzip
import hashlib
import json
import math
import os
import tempfile
import zlib
from pathlib import Path

from motion import Motion, STEP
from planner import FPS
from project_files import subfolder

SCHEMA = 'motion-1'
MUSIC = 'music-2'
MAX_BYTES = 64 * 1024 * 1024


def location(doc, name):
    folder = subfolder(subfolder(doc.directory, '.fpv-cut'), 'analysis')
    return folder / (hashlib.sha256(name.encode()).hexdigest() + '.json.gz')


def load(doc, name, stamp):
    if not doc:
        return None
    try:
        path = location(doc, name)
        if path.is_symlink() or not path.is_file():
            return None
        with gzip.open(path, 'rb') as f:
            raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return None
        key, end, scores, flags = json.loads(raw)
        if key != [SCHEMA, FPS, STEP, name, *stamp] or type(end) is not int or end < 1:
            return None
        if not isinstance(flags, str) or not flags or set(flags)-set('01'):
            return None
        if not isinstance(scores, list) or len(scores) != (len(flags)-1)//STEP:
            return None
        if any(s is not None and (type(s) not in (int,float) or not math.isfinite(s)) for s in scores):
            return None
        return Motion(scores, end, bytes(ord(c)-48 for c in flags))
    except (OSError, EOFError, ValueError, TypeError, RecursionError, OverflowError, zlib.error):
        return None


def load_borders(doc, name, stamp):
    if not doc:
        return None
    try:
        path = location(doc, name).with_suffix('').with_suffix('.borders.json')
        if path.is_symlink() or path.stat().st_size > 1000:
            return None
        key, found = json.loads(path.read_text(encoding='utf-8'))
        if key != ['borders-1', name, stamp] or len(found) != 4 or any(type(v) is not int or v < 0 for v in found):
            return None
        return tuple(found)
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def store_borders(doc, name, stamp, found):
    if doc:
        try:
            path = location(doc, name).with_suffix('').with_suffix('.borders.json')
            path.write_text(json.dumps([['borders-1', name, stamp], found]), encoding='utf-8')
        except (OSError, ValueError):
            pass  # Only a cache. The borders are measured again next time.


def load_music(doc, name, stamp):
    """Loudness of each band. Rhythm and energy are read from them again."""
    if not doc:
        return None
    try:
        path = location(doc, name).with_suffix('').with_suffix('.music.json')
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return None
        key, *bands = json.loads(path.read_text(encoding='utf-8'))
        if key != [MUSIC, name, stamp] or len(bands) != 3 or len(set(map(len, bands))) != 1 or any(
                type(v) is not int or not 0 <= v <= 100000 for band in bands for v in band):
            return None
        return tuple([v/100000 for v in band] for band in bands)
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def store_music(doc, name, stamp, levels):
    if doc:
        try:
            path = location(doc, name).with_suffix('').with_suffix('.music.json')
            rows = [[min(100000, round(v*100000)) for v in band] for band in levels]
            path.write_text(json.dumps([[MUSIC, name, stamp], *rows], separators=(',', ':')), encoding='utf-8')
        except (OSError, ValueError):
            pass  # Only a cache. The track is read again next time.


def store(doc, name, stamp, track):
    if not doc or not getattr(track, 'samples', None):
        return False
    tmp = None
    try:
        path = location(doc, name)
        scores, end, flags = track.samples
        data = [[SCHEMA, FPS, STEP, name, *stamp], end, scores,
                ''.join('1' if v else '0' for v in flags)]
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            out.write(gzip.compress(json.dumps(data, separators=(',', ':')).encode(), compresslevel=3))
        os.replace(tmp, path)
        return True
    except (OSError, ValueError):
        return False
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
