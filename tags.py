"""Trick vocabulary shared by the UI and local projects."""
import json
import os
from pathlib import Path
import tempfile

HOOK = 'Hook'   # Opens a short. See shorts.py.
PRESETS = [
    HOOK, 'Split S', 'Powerloop', 'Trippy Spin', 'Inverted Orbit', 'Matty Flip',
    'Dive', 'Gap', 'Orbit', 'Roll', 'Back Flip', 'Front Flip', 'Barrel Roll',
    'Immelmann', 'Juicy Flick', 'Rewind', "Rubik's Cube", 'Inverted Hang',
    'Thread the Needle', 'Proximity', 'Skimming', 'Carving', 'Swoop', 'Fly Through',
    'Vanny Roll', 'MCK Flip', 'Wall Tap', 'Wall Ride', 'Ladder', 'Yaw Spin',
    'Cinematic', 'Takeoff', 'Landing', 'Crash'
]
STORE = Path.home()/'.fpv-cut'/'tricks.json'


def clean_tags(items):
    if not isinstance(items, list):
        raise ValueError('Tags must be a list.')
    labels = {}
    for item in items:
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > 60:
            raise ValueError('Use 1–60 characters per tag.')
        value = ' '.join(item.split())
        labels.setdefault(value.casefold(), value)
    return list(labels.values())


def vocabulary():
    try:
        extra = clean_tags(json.loads(STORE.read_text(encoding='utf-8')))
    except (ValueError, OSError):
        extra = []
    return clean_tags(PRESETS + extra)


def remember_tags(items):
    existing = vocabulary()
    merged = clean_tags(existing + clean_tags(items))
    if len(merged) == len(existing):
        return
    STORE.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=STORE.parent, delete=False) as f:
        path = Path(f.name)
    try:
        path.write_text(json.dumps(merged[len(PRESETS):], ensure_ascii=False), encoding='utf-8')
        os.replace(path, STORE)
    finally:
        path.unlink(missing_ok=True)
