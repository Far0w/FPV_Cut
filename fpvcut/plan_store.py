"""Keep computed edits, so an unchanged project opens without planning again.

The .fpv file holds the edits of the last save. The cache folder beside it also
holds later ones. An edit is only reused when a fingerprint of everything that
went into it still matches: markers, accents, options, footage and engine.
"""
import hashlib
import json
import os
import tempfile
from pathlib import Path

import analysis_cache
import moves
from planner import FPS, reused_frames
from project_files import subfolder

# Change this name whenever the same input can give another edit.
ENGINE = 'plan-22a'
KINDS = 'long', 'shorts'
KEEP = 3


def empty():
    return {kind: [] for kind in KINDS}


def fingerprint(*parts):
    raw = json.dumps([ENGINE, analysis_cache.SCHEMA, *parts], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def find(plans, kind, key):
    return next((entry for entry in plans[kind] if entry['key'] == key), None)


def put(plans, kind, key, **values):
    plans[kind] = [dict(values, key=key)] + [e for e in plans[kind] if e['key'] != key][:KEEP-1]


def merge(*sources):
    """Read untrusted entries, the most recent source first."""
    plans = empty()
    for data in sources:
        for kind in KINDS:
            rows = data.get(kind) if isinstance(data, dict) else None
            for entry in rows if isinstance(rows, list) else ():
                if (isinstance(entry, dict) and isinstance(entry.get('key'), str)
                        and len(plans[kind]) < KEEP and not find(plans, kind, entry['key'])):
                    plans[kind].append(entry)
    return plans


def location(doc):
    return subfolder(doc.directory, '.fpv-cut')/f'{doc.name}.plans.json'


def load(doc, saved=None):
    recent = None
    try:
        path = location(doc)
        if path.is_file() and not path.is_symlink() and path.stat().st_size < 16_000_000:
            recent = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        pass  # Only a cache. The edit is planned again.
    return merge(recent, saved)


def store(doc, plans):
    if not doc:
        return
    tmp = None
    try:
        path = location(doc)
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as f:
            tmp = Path(f.name)
            json.dump(plans, f, separators=(',', ':'))
        os.replace(tmp, path)
    except (OSError, ValueError):
        pass
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def joined(plan):
    """Does the last picture of a loop come right before the first one?"""
    first, last = (moves.sources(plan)[k] for k in (0, -1))
    return first[0] == last[0] and last[1]+last[2] == first[1]


def revive(plan, clips, sources):
    """Check a stored edit and restore its types. None when anything is odd."""
    try:
        def number(n, low):
            return type(n) is int and low <= n < 2**40
        segments = [tuple(s) for s in plan['segments']]
        ok = (segments and len(segments) == len(plan['order']) and plan['fps'] == FPS
              and all(name in sources and number(a, 0) and number(n, 1) for name, a, n in segments)
              and all(i is None or number(i, 0) and i < len(clips) and clips[i]['name'] == s[0]
                      for i, s in zip(plan['order'], segments))
              and all(number(p['clip'], 0) and p['clip'] in plan['order'] for p in plan['pairs'])
              and number(plan['start'], 0) and plan['frames'] == sum(n for _, _, n in segments)
              and ('energy' not in plan or len(plan['energy']) == len(segments)
                   and all(type(e) in (int, float) and 0 <= e <= 1 for e in plan['energy']))
              and ('loop' not in plan or number(plan['loop'], 0) and joined(plan))
              and ('shifts' not in plan or len(plan['shifts']) == len(segments) and all(number(abs(n), 0) for n in plan['shifts']))
              and not plan.get('error') and moves.valid(plan.get('moves', [None]*len(segments)), segments)
              and not reused_frames(moves.sources(dict(plan, segments=segments))))
        if not ok:
            return None
        plan = dict(plan, segments=segments)
        if 'excluded' in plan:
            plan['excluded'] = {int(i): str(why) for i, why in plan['excluded'].items()}
        return plan
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
