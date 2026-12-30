"""The finished films of every edit, read from the Exports and Shorts folders.

Nothing is remembered: a file that was moved or deleted is simply not listed.
"""
import hashlib
import os
import secrets
import subprocess
from pathlib import Path

import processes

KINDS = dict(Exports='Full edit', Shorts='Short')
known = {}      # The files that may be played, by id. Never any other path.


def collect(projects):
    """The films beside these .fpv files, the latest first."""
    folders, found = {}, []
    for file in projects:
        folders.setdefault(Path(file).parent, []).append(Path(file))
    for directory, files in folders.items():
        # Two projects in one folder: the longest name that fits.
        files.sort(key=lambda f: -len(f.stem))
        for folder, kind in KINDS.items():
            try:
                rows = [(e.name, e.stat()) for e in os.scandir(directory/folder) if e.is_file() and e.name.lower().endswith('.mp4')]
            except OSError:
                continue
            for name, stat in rows:
                path = directory/folder/name
                owner = next((f for f in files if name.startswith(f.stem)), files[-1])
                key = hashlib.sha256(str(path).encode()).hexdigest()[:32]
                known[key] = path
                found.append(dict(id=key, name=path.stem, kind=kind, project=str(owner), edit=owner.stem, date=stat.st_mtime,
                                  size=stat.st_size, stamp=f'{stat.st_size}-{stat.st_mtime_ns}'))
    return sorted(found, key=lambda f: (-f['date'], f['name']))


def path(key):
    found = known.get(key)
    if not found or not found.is_file():
        raise ValueError('This export is no longer in its folder.')
    return found


def picture(ffmpeg, key, store):
    """Its cover when it has one, or else a picture of the film."""
    film = path(key)
    cover = film.with_name(film.stem+'_cover.jpg')
    if cover.is_file():
        return cover
    stat = film.stat()
    dest = Path(store)/f'{key}-{stat.st_size}-{stat.st_mtime_ns}.jpg'
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    stage = dest.with_name(secrets.token_hex(8)+'.jpg')
    try:
        for start in ('1', '0'):
            processes.run([ffmpeg, '-nostdin', '-v', 'error', '-y', '-ss', start, '-i', str(film), '-map', '0:v:0', '-frames:v', '1',
                           '-vf', "scale='min(480,iw)':-2", '-pix_fmt', 'yuvj420p', '-q:v', '4', str(stage)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if stage.is_file() and stage.stat().st_size:
                for old in dest.parent.glob(key+'-*.jpg'):
                    old.unlink(missing_ok=True)     # The film was made again.
                os.replace(stage, dest)
                return dest
    finally:
        stage.unlink(missing_ok=True)
    raise ValueError('No picture for this export.')
