"""Every flight, moment and edit of this computer in one place.

The library only points at the footage: it never copies, moves or changes a
recording. A flight is known by its content, so it is found again under another
name or in another folder. Projects stay complete on their own, which means that
the library can always be made again from the .fpv files.
"""
import ctypes
import hashlib
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import moves
import processes
import recent
import transport
from planner import FPS
from project_files import FORMAT, VIDEO, project_media, read_document, transport_stream

FOLDER = Path.home()/'.fpv-cut'/'library'
BACKUP = None           # Found on first use. Tests set their own.
PIECE, PIECES = 64*1024, 5
SAME = .5               # Seconds between two marks of the same trick
CLIPS = 200             # Short previews kept on the disk
LONGEST = 20            # Seconds in one of them
LEAD = 4                # Seconds read before a jump, to reach a key frame
DAY = 86400
ERRORS = OSError, ValueError, sqlite3.Error
TABLES = '''
CREATE TABLE IF NOT EXISTS folders(path TEXT PRIMARY KEY, active INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS flights(id TEXT PRIMARY KEY, path TEXT NOT NULL, size INTEGER, seconds REAL,
    width INTEGER, height INTEGER);
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INTEGER, mtime INTEGER, flight TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects(file TEXT PRIMARY KEY, name TEXT NOT NULL, saved REAL NOT NULL);
CREATE TABLE IF NOT EXISTS uses(project TEXT, name TEXT, flight TEXT NOT NULL, size INTEGER, mtime INTEGER,
    PRIMARY KEY(project, name));
CREATE TABLE IF NOT EXISTS moments(project TEXT, flight TEXT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS exports(project TEXT, flight TEXT, start REAL, stop REAL,
    PRIMARY KEY(project, flight, start, stop));
CREATE INDEX IF NOT EXISTS files_flight ON files(flight);
CREATE INDEX IF NOT EXISTS moments_flight ON moments(flight);
'''
log = logging.getLogger('fpvcut')
lock = threading.RLock()        # One writer at a time in this program
known = {}                      # What each file was last time: path, size and date
ready = set()
status = dict(stage='', done=0, total=0)
worker = None
again = False


# The file that holds the library

def documents():
    """The Documents folder, which Windows may keep somewhere else."""
    if os.name == 'nt':
        buffer = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0:
            return Path(buffer.value)
    return Path.home()/'Documents'


def backup_folder():
    return BACKUP or documents()/'FPV Cut Backup'


def sound(path):
    try:
        db = sqlite3.connect(path)
        try:
            return db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
        finally:
            db.close()
    except sqlite3.Error:
        return False


def prepare(store):
    """Create the library, or bring back its backup when it is lost or damaged."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    if store.is_file() and not sound(store):
        os.replace(store, store.with_name('damaged.db'))
        log.warning('The library was damaged')
    copy = backup_folder()/'library.db'
    if not store.is_file():
        known.clear()
    if not store.is_file() and copy.is_file() and sound(copy):
        duplicate(copy, store)
    db = sqlite3.connect(store, timeout=15)
    try:
        db.executescript(TABLES)
    finally:
        db.close()


@contextmanager
def database():
    store = FOLDER/'library.db'
    with lock:
        if store not in ready or not store.is_file():
            prepare(store)
            ready.add(store)
        db = sqlite3.connect(store, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()


def duplicate(source, dest):
    part = dest.with_name(f'{secrets.token_hex(8)}.part')
    a, b = sqlite3.connect(source), sqlite3.connect(part)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()
    os.replace(part, dest)


def back_up():
    """Keep a copy in Documents, and the one of an earlier day beside it."""
    folder, store = backup_folder(), FOLDER/'library.db'
    if not folder.parent.is_dir() or not store.is_file():
        return
    copy, before = folder/'library.db', folder/'library (before).db'
    if copy.is_file() and copy.stat().st_mtime >= store.stat().st_mtime:
        return
    folder.mkdir(exist_ok=True)
    if copy.is_file() and (not before.is_file() or time.time()-before.stat().st_mtime > DAY):
        os.replace(copy, before)
        os.utime(before)
    with lock:
        duplicate(store, copy)


# Files and flights

def inside(path, folder):
    return Path(folder) in Path(path).parents


def videos(root):
    """The flights of a folder, by their name in a project."""
    found = {}
    for path in project_media(root):
        ext = path.suffix.lower()
        if ext in VIDEO and path.is_file() and (ext != '.ts' or transport_stream(path)):
            found[path.relative_to(root).as_posix()] = path
    return found


def fingerprint(path, size):
    """Recognise a recording from its size and small pieces of its content."""
    digest = hashlib.sha256(str(size).encode())
    with open(path, 'rb') as f:
        for i in range(PIECES):
            f.seek(max(0, (size-PIECE)*i//(PIECES-1)))
            digest.update(f.read(PIECE))
    return digest.hexdigest()


def identify(path, db=None):
    """The flight in this file. Reads it only when it is new or has changed."""
    path = Path(path)
    stat = path.stat()
    key, stamp = str(path), (stat.st_size, stat.st_mtime_ns)
    if db is None:
        if known.get((FOLDER, key), (None,))[0] == stamp:
            return known[FOLDER, key][1]
        with database() as db:
            return identify(path, db)
    row = db.execute('SELECT * FROM files WHERE path=?', (key,)).fetchone()
    if row and (row['size'], row['mtime']) == stamp:
        flight = row['flight']
    else:
        flight = fingerprint(path, stat.st_size)
        db.execute('REPLACE INTO files VALUES(?,?,?,?)', (key, *stamp, flight))
        db.execute('INSERT OR IGNORE INTO flights(id,path,size) VALUES(?,?,?)', (flight, key, stat.st_size))
        adopt(db, flight, path, stat.st_size)
        if row and row['flight'] != flight:
            drop_unused(db, row['flight'])
    known[FOLDER, key] = stamp, flight
    return flight


def adopt(db, flight, path, size):
    """A project was read while its footage was away. Here it is."""
    for old in db.execute("SELECT * FROM flights WHERE id LIKE '?%'").fetchall():
        if old['path'] == str(path) or old['size'] == size and Path(old['path']).name == path.name:
            for table in ('uses', 'moments', 'exports'):
                db.execute(f'UPDATE OR REPLACE {table} SET flight=? WHERE flight=?', (flight, old['id']))
            db.execute('DELETE FROM flights WHERE id=?', (old['id'],))


def places(db, flight):
    """Where this flight is now. Often one file, sometimes copies of it."""
    return [r['path'] for r in db.execute('SELECT path FROM files WHERE flight=? ORDER BY path', (flight,))
            if os.path.isfile(r['path'])]


def drop_unused(db, flight):
    """Forget a flight that is gone and that nothing refers to."""
    if not db.execute('SELECT 1 FROM files WHERE flight=? UNION ALL SELECT 1 FROM moments WHERE flight=?',
                      (flight, flight)).fetchone():
        db.execute('DELETE FROM flights WHERE id=?', (flight,))


def scan(folder, report=lambda done, total: None):
    """Bring the library up to date with one folder. Returns name: flight."""
    folder = Path(folder)
    if not folder.is_dir():
        return {}
    found, seen = videos(folder), {}
    for i, (name, path) in enumerate(found.items()):
        report(i, len(found))
        try:
            seen[name] = identify(path)
        except OSError:
            pass    # Being copied, or open in another program. Next time.
    with database() as db:
        for row in db.execute('SELECT * FROM files').fetchall():
            if inside(row['path'], folder) and not os.path.isfile(row['path']):
                db.execute('DELETE FROM files WHERE path=?', (row['path'],))
                drop_unused(db, row['flight'])
        for flight in set(seen.values()):
            now = places(db, flight)
            last = db.execute('SELECT path FROM flights WHERE id=?', (flight,)).fetchone()
            if now and last and last['path'] not in now:
                db.execute('UPDATE flights SET path=? WHERE id=?',
                           (next((p for p in now if inside(p, folder)), now[0]), flight))
    return seen


def add_folder(folder):
    with database() as db:
        # Its sessions keep their names, now under the folder that holds them all.
        for row in db.execute('SELECT path FROM folders').fetchall():
            if inside(row['path'], folder):
                db.execute('DELETE FROM folders WHERE path=?', (row['path'],))
        db.execute('REPLACE INTO folders VALUES(?,1)', (str(folder),))


def remove_folder(folder):
    """Stop showing a folder. Nothing changes on the disk."""
    with database() as db:
        db.execute('UPDATE folders SET active=0 WHERE path=?', (str(folder),))


def folders(db):
    return [r['path'] for r in db.execute('SELECT path FROM folders WHERE active ORDER BY path')]


def forget(path):
    """This file went to the Recycle Bin."""
    with database() as db:
        row = db.execute('SELECT flight FROM files WHERE path=?', (str(path),)).fetchone()
        db.execute('DELETE FROM files WHERE path=?', (str(path),))
        known.pop((FOLDER, str(path)), None)
        if not row or places(db, row['flight']):
            return
        for table in ('moments', 'uses', 'exports'):
            db.execute(f'DELETE FROM {table} WHERE flight=?', (row['flight'],))
        db.execute('DELETE FROM flights WHERE id=?', (row['flight'],))
    try:
        copy_place(row['flight']).unlink(missing_ok=True)
    except OSError:
        pass    # Still in the player. See tidy().


def locate(old, new):
    """The footage of a folder is now in another one. Match it by content."""
    old, new = str(old), Path(new).resolve()
    if not new.is_dir():
        raise ValueError('Folder not found.')
    with database() as db:
        if old not in folders(db):
            raise ValueError('Unknown folder.')
        lost = [dict(r) for r in db.execute('SELECT * FROM flights').fetchall()
                if inside(r['path'], old) and not places(db, r['id'])]
    seen = scan(new)
    here = {}
    for name, flight in seen.items():
        here.setdefault(flight, name)
    # A flight that was never seen, only read in a project, may be known now.
    with database() as db:
        left = {r['id'] for r in db.execute('SELECT id FROM flights')}
    moved = [f for f in lost if f['id'] in here or f['id'] not in left]
    if not moved:
        raise ValueError(f'None of the missing flights are in {new}. Nothing was changed.')
    rows = []
    with database() as db:
        for flight in lost:
            name = Path(flight['path']).relative_to(old).as_posix()
            if flight in moved:
                if here.get(flight['id'], name) != name:
                    rows.append(dict(name=name, state='renamed', to=here[flight['id']]))
                continue
            rows.append(dict(name=name, state='other' if name in seen else 'absent'))
            db.execute('UPDATE flights SET path=? WHERE id=?', (str(new/name), flight['id']))
        if not Path(old).is_dir():
            db.execute('DELETE FROM folders WHERE path=?', (old,))
            for row in db.execute('SELECT path FROM files').fetchall():
                if inside(row['path'], old):
                    db.execute('DELETE FROM files WHERE path=?', (row['path'],))
        db.execute('REPLACE INTO folders VALUES(?,1)', (str(new),))
    return dict(old=old, new=str(new), found=len(moved), total=len(lost), check=rows)


# Projects

def ranges(plan):
    return [(name, a/FPS, (a+n)/FPS) for name, a, n in moves.sources(plan)]


def finished(data, directory):
    """What an edit made before the library exported, as far as it still says."""
    if not any((directory/folder).is_dir() and any((directory/folder).glob('*.mp4')) for folder in ('Exports', 'Shorts')):
        return []
    plans = data.get('plans')
    found = []
    try:
        for entry in plans.get('long', []):
            found += ranges(entry['plan'])
        for entry in plans.get('shorts', []):
            for plan in entry['batch']['plans']:
                found += ranges(plan)
    except (AttributeError, KeyError, TypeError, ValueError):
        pass    # Written by hand or by another version.
    return found


def learn(file, data, root, paths=None):
    """Remember a project as it was just opened or saved."""
    file, root = Path(file), Path(root)
    paths = videos(root) if paths is None else paths
    with database() as db:
        new = not db.execute('SELECT 1 FROM projects WHERE file=?', (str(file),)).fetchone()
        flights, uses = {}, []
        for name, path in paths.items():
            try:
                flights[name] = identify(path, db)
                stat = path.stat()
                uses.append((str(file), name, flights[name], stat.st_size, stat.st_mtime_ns))
            except OSError:
                pass
        clips = [c for c in data.get('clips', []) if isinstance(c, dict) and isinstance(c.get('name'), str)
                 and type(c.get('t')) in (int, float)]
        for name in sorted({c['name'] for c in clips}-set(flights)):
            # The footage is away. Keep the moments until it comes back.
            before = db.execute('SELECT flight FROM uses WHERE project=? AND name=?', (str(file), name)).fetchone()
            stamp = re.fullmatch(r'(\d+)-(\d+)', str((data.get('reviewSources') or {}).get(name, '')))
            size, mtime = map(int, stamp.groups()) if stamp else (None, None)
            path = str(root/name)
            flights[name] = before['flight'] if before else '?'+hashlib.sha256(path.encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO flights(id,path,size) VALUES(?,?,?)', (flights[name], path, size))
            if not before:
                uses.append((str(file), name, flights[name], size, mtime))
        db.execute('REPLACE INTO projects VALUES(?,?,?)', (str(file), file.stem, file.stat().st_mtime))
        db.executemany('REPLACE INTO uses VALUES(?,?,?,?,?)', uses)
        old = {r['flight'] for r in db.execute('SELECT flight FROM moments WHERE project=?', (str(file),))}
        db.execute('DELETE FROM moments WHERE project=?', (str(file),))
        db.executemany('INSERT INTO moments VALUES(?,?,?)', [
            (str(file), flights[c['name']], json.dumps({k:v for k,v in c.items() if k != 'name'})) for c in clips])
        for flight in old-set(flights.values()):
            drop_unused(db, flight)
        if not any(root == Path(f) or inside(root, f) for f in folders(db)):
            # A folder that was taken out of the library stays out.
            db.execute('INSERT OR IGNORE INTO folders VALUES(?,1)', (str(root),))
        if new:
            export(db, file, finished(data, file.parent), flights)


def export(db, file, parts, flights):
    db.executemany('INSERT OR IGNORE INTO exports VALUES(?,?,?,?)', [
        (str(file), flights[name], a, b) for name, a, b in parts if name in flights])


def exported(file, plans, paths):
    """These edits are finished films now."""
    with database() as db:
        flights = {name:identify(paths[name], db) for plan in plans for name, _, _ in plan['segments']}
        for plan in plans:
            export(db, file, ranges(plan), flights)


def project_files():
    with database() as db:
        return [r['file'] for r in db.execute('SELECT file FROM projects')]


def read_project(file):
    """Add a saved project that is not open."""
    data, _ = read_document(file)
    source = data.get('sourceFolder')
    if data.get('format') != FORMAT or not isinstance(source, str) or not Path(source).is_absolute():
        raise ValueError('Not a project.')
    root = Path(source)
    learn(file, data, root, videos(root) if root.is_dir() else {})


def find_projects(folder):
    """Read every project of a folder. Never writes to them."""
    done, failed = 0, []
    for file in sorted(Path(folder).rglob('*.fpv')):
        if '.fpv-cut' in file.parts or not file.is_file():
            continue
        try:
            read_project(file)
            done += 1
        except (*ERRORS, RecursionError) as err:
            log.info('Cannot read %s: %s', file, err)
            failed.append(file.name)
    return dict(done=done, failed=failed)


def rename(value, names):
    """Follow renamed files through a project, whatever part names them."""
    if isinstance(value, dict):
        return {names.get(k, k): v if k == 'label' else rename(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [rename(v, names) for v in value]
    return names.get(value, value) if isinstance(value, str) else value


def crash_prefix(name, size, mtime):
    """How app.py names the crash suggestions of a flight."""
    return hashlib.sha256(json.dumps([name, [size, mtime]]).encode()).hexdigest()[:20]


def follow(file, data, prefer=None):
    """Find the footage of a project again. Returns its folder and the project, or None."""
    with database() as db:
        uses = db.execute('SELECT * FROM uses WHERE project=?', (str(file),)).fetchall()
        now = {u['name']:(u, places(db, u['flight'])) for u in uses}
    votes = {}
    for name, (_, paths) in now.items():
        parts = Path(name).parts
        for path in map(Path, paths):
            if len(path.parts) > len(parts):
                # Files that kept their name say more about the folder.
                root = path.parents[len(parts)-1]
                votes[root] = votes.get(root, 0)+(10 if path.parts[-len(parts):] == parts else 1)
    old = Path(data.get('sourceFolder') or '.')
    root = prefer or max(votes, key=lambda r: (votes[r], r == old), default=old)
    names, stamps, crashes = {}, dict(data.get('reviewSources') or {}), {}
    for name, (use, paths) in now.items():
        near = [Path(p) for p in paths if inside(p, root)]
        if not near:
            continue
        path = next((p for p in near if p == Path(root)/name), near[0])
        new = path.relative_to(root).as_posix()
        stat = path.stat()
        if new != name:
            names[name] = new
        if stamps.get(name) == f"{use['size']}-{use['mtime']}":
            stamps[name] = f'{stat.st_size}-{stat.st_mtime_ns}'
        if use['size']:
            crashes[crash_prefix(name, use['size'], use['mtime'])] = crash_prefix(new, stat.st_size, stat.st_mtime_ns)
    if not votes:
        return None
    # Two files that swapped names, or a new file under an old name, would mix up.
    if len(set(names.values())) != len(names):
        return None
    data = rename(dict(data, reviewSources=stamps), names)
    seen = data.get('crashReviews')
    if isinstance(seen, dict):
        data['crashReviews'] = {crashes.get(k[:20], k[:20])+k[20:]: v for k, v in seen.items()}
    data['sourceFolder'] = str(root)
    return Path(root), data


# What the pages show

# Folders that only say what they hold. Their session takes the name of the folder above.
PLAIN = {'video', 'videos', 'vidéo', 'vidéos', 'footage', 'clips', 'rushes', 'raw', 'dvr', 'dcim', 'source', 'sources'}


def session_name(path, folder):
    parent = Path(folder)
    parts = [parent.name or str(parent), *path.relative_to(parent).parts]
    while len(parts) > 1 and parts[-1].casefold() in PLAIN:
        parts.pop()
    while len(parts) == 1 and parts[0].casefold() in PLAIN and parent.parent.name:
        parent = parent.parent
        parts = [parent.name]
    return ' / '.join(parts)


def name_sessions(sessions, shown, projects, uses, marks):
    """Name each session after its project. Without one, its folder names it."""
    where, count = {}, {}
    for use in uses:
        flight = shown.get(use['flight'])
        where.setdefault(use['project'], set()).add(flight and flight['session'])
    for row in marks:
        count[row['project']] = count.get(row['project'], 0)+1
    found = {}
    for file, places in where.items():
        # A project over several folders cannot name one of them.
        if len(places) == 1 and None not in places and file in projects:
            found.setdefault(*places, []).append(file)
    for folder, files in found.items():
        above = [part.casefold() for part in Path(folder).parts]
        # Between several edits: the one named like the folder, then the one with the most moments.
        best = min(files, key=lambda f: (projects[f]['name'].casefold() not in above, -count.get(f, 0), f))
        sessions[folder]['name'] = projects[best]['name']
    names = [s['name'].casefold() for s in sessions.values()]
    for session in sessions.values():
        if names.count(session['name'].casefold()) > 1:
            session['name'] += ' · '+'/'.join(Path(session['path']).parts[-2:])


def view():
    with database() as db:
        roots = folders(db)
        flights = {r['id']:dict(r) for r in db.execute('SELECT * FROM flights')}
        files = {}
        for r in db.execute('SELECT path,flight FROM files ORDER BY path'):
            files.setdefault(r['flight'], []).append(r['path'])
        projects = {r['file']:dict(r) for r in db.execute('SELECT * FROM projects')}
        marks = db.execute('SELECT * FROM moments').fetchall()
        uses = db.execute('SELECT project,flight FROM uses').fetchall()
        films = {}
        for r in db.execute('SELECT * FROM exports'):
            films.setdefault(r['flight'], []).append((r['start'], r['stop'], r['project']))
    for file in projects.values():
        file['exists'] = os.path.isfile(file['file'])
    # Longest folder first: a folder inside another one names its own sessions.
    by_depth = sorted(roots, key=lambda p: -len(Path(p).parts))
    shown, sessions = {}, {}
    for flight in flights.values():
        here = [p for p in files.get(flight['id'], ()) if os.path.isfile(p)]
        options = here or [flight['path']]
        path, root = next(((p, f) for p in options for f in by_depth if inside(p, f)), (None, None))
        if not path:
            continue
        folder = str(Path(path).parent)
        shown[flight['id']] = dict(id=flight['id'], name=Path(path).name, path=path, session=folder,
                                   seconds=flight['seconds'], width=flight['width'], height=flight['height'],
                                   missing=not here, moments=0)
        session = sessions.setdefault(folder, dict(path=folder, root=root, name=session_name(Path(folder), root),
                                                   flights=0, moments=0, missing=0))
        session['flights'] += 1
        session['missing'] += not here
    name_sessions(sessions, shown, projects, uses, marks)
    groups = {}
    for row in marks:
        if row['flight'] in shown and row['project'] in projects:
            groups.setdefault(row['flight'], []).append((json.loads(row['data']), projects[row['project']]))
    moments = []
    for flight, rows in groups.items():
        merged = []
        # The version saved last wins. The others only add their project.
        for clip, project in sorted(rows, key=lambda r: -r[1]['saved']):
            same = next((m for m in merged if abs(m['clip']['t']-clip['t']) < SAME and project['file'] not in m['edits']), None)
            if same:
                same['edits'][project['file']] = project
            else:
                merged.append(dict(clip=clip, edits={project['file']:project}))
        for m in merged:
            clip = m['clip']
            half = clip.get('duration', 4)/2
            used = {f for a, b, f in films.get(flight, ()) if a <= clip['t'] < b and f in projects}
            moments.append(dict(
                id=f"{flight}-{round(clip['t']*1000)}", flight=flight, t=clip['t'], label=clip.get('label', ''),
                before=clip.get('before', half), after=clip.get('after', half), rating=clip.get('rating', 3),
                energy=clip.get('energy'), tags=clip.get('tags', []),
                edits=[dict(file=p['file'], name=p['name']) for p in m['edits'].values() if p['exists']],
                used=sorted({projects[f]['name'] for f in used})))
            shown[flight]['moments'] += 1
            sessions[shown[flight]['session']]['moments'] += 1
    moments.sort(key=lambda m: (shown[m['flight']]['session'].casefold(), shown[m['flight']]['name'].casefold(), m['t']))
    return dict(folders=[dict(path=f, exists=os.path.isdir(f)) for f in roots],
                sessions=sorted(sessions.values(), key=lambda s: s['name'].casefold()),
                flights=sorted(shown.values(), key=lambda f: (f['session'].casefold(), f['name'].casefold())),
                moments=moments, status=dict(status))


def home():
    """The few things the start screen shows."""
    seen = view()
    names = {f['id']:f for f in seen['flights']}
    best = sorted(seen['moments'], key=lambda m: (names[m['flight']]['missing'], is_crash(m), -m['rating']))
    pictures = {}
    for moment in best:
        for edit in moment['edits']:
            pictures.setdefault(edit['file'], moment['id'])
    # One picture per flight first, for variety.
    order, count = [], {}
    for moment in best:
        count[moment['flight']] = count.get(moment['flight'], 0)+1
        order.append((count[moment['flight']], moment['id']))
    order.sort(key=lambda o: o[0])
    return dict(sessions=len(seen['sessions']), flights=len(names), moments=len(seen['moments']),
                pictures=[i for _, i in order[:8]], edits=pictures, status=seen['status'])


def is_crash(moment):
    return any(t.casefold() == 'crash' for t in moment['tags'])


# Pictures, previews and playback copies

def copy_place(flight):
    return FOLDER/'copies'/f'{flight}.mp4'


def footage(flight):
    """The best file to read a flight from: (file, is it a playback copy)."""
    copy = copy_place(flight)
    if copy.is_file():
        return copy, True
    with database() as db:
        found = places(db, flight)
    if not found:
        raise ValueError('This flight is missing. Find its folder first.')
    return Path(found[0]), False


def readable(path):
    return transport.source(path) if path.suffix.lower() == '.ts' else str(path)


def parse(moment):
    match = re.fullmatch(r'([0-9a-f]{64})-(\d{1,10})', moment)
    if not match:
        raise ValueError('Unknown moment.')
    return match[1], int(match[2])/1000


def picture(ffmpeg, moment, background=False):
    """A small picture of a moment. It stays when the flight goes missing."""
    flight, t = parse(moment)
    dest = FOLDER/'pictures'/f'{moment}.jpg'
    if dest.is_file():
        return dest
    path, copy = footage(flight)
    dest.parent.mkdir(parents=True, exist_ok=True)
    stage = dest.with_name(secrets.token_hex(8)+'.jpg')
    try:
        # In a recording, start earlier: right after a jump, pictures miss their references.
        lead = 0 if copy else min(t, LEAD)
        for jump, wait in ((t-lead, lead), (max(0, t-LEAD), 0), (0, 0)):
            processes.run([ffmpeg, '-nostdin', '-v', 'error', '-y', '-ss', str(jump), '-i', readable(path), '-ss', str(wait),
                           '-map', '0:v:0', '-frames:v', '1', '-vf', "scale='min(480,iw*sar)':-2,setsar=1", '-pix_fmt', 'yuvj420p',
                           '-q:v', '4', str(stage)], background=background, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if stage.is_file() and stage.stat().st_size:
                os.replace(stage, dest)
                return dest
    finally:
        stage.unlink(missing_ok=True)
    raise ValueError('No picture for this moment.')


def preview(ffmpeg, moment, before, after):
    """A few seconds around a moment, small and silent."""
    flight, t = parse(moment)
    start = max(0, t-min(before, LONGEST/2))
    length = min(LONGEST, max(1, t+after-start))
    folder = FOLDER/'previews'
    dest = folder/f'{moment}-{round(start*1000)}-{round(length*1000)}.mp4'
    if dest.is_file():
        os.utime(dest)
        return dest
    path, copy = footage(flight)
    folder.mkdir(parents=True, exist_ok=True)
    stage = folder/(secrets.token_hex(8)+'.part.mp4')
    lead = 0 if copy else min(start, LEAD)
    try:
        processes.run([ffmpeg, '-nostdin', '-v', 'error', '-y', '-ss', str(start-lead), '-i', readable(path), '-ss', str(lead),
                       '-t', str(length), '-map', '0:v:0', '-an', '-vf', f"fps={FPS},scale='min(960,iw)':-2", '-c:v', 'libx264',
                       '-preset', 'superfast', '-crf', '28', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(stage)],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not stage.is_file() or not stage.stat().st_size:
            raise ValueError('This moment cannot be played.')
        os.replace(stage, dest)
    finally:
        stage.unlink(missing_ok=True)
    old = sorted((p for p in folder.glob('*.mp4') if '.part' not in p.name), key=lambda p: -p.stat().st_mtime)[CLIPS:]
    for file in old:
        try:
            file.unlink()
        except OSError:
            pass    # Playing.
    return dest


def measure(ffmpeg, flight, path):
    """Length and picture size, from the header of the file."""
    text = processes.run([ffmpeg, '-nostdin', '-hide_banner', '-i', readable(Path(path))],
                         capture_output=True).stderr.decode(errors='replace')
    clock = re.search(r'Duration:\s*(\d+):(\d+):([\d.]+)', text)
    size = re.search(r'Stream #[^\n]*Video:[^\n]*?\b([1-9]\d*)x([1-9]\d*)\b', text)
    seconds = sum(float(v)*60**i for i, v in enumerate(reversed(clock.groups()))) if clock else 0
    return (seconds, *(map(int, size.groups()) if size else (0, 0)), flight)


# Keeping up to date, without making anyone wait

def tidy():
    """Remove the copies and pictures of flights that nothing refers to."""
    with database() as db:
        kept = {r['id'] for r in db.execute('SELECT id FROM flights')}
    for file in [*(FOLDER/'copies').glob('*.mp4'), *(FOLDER/'pictures').glob('*.jpg')]:
        if len(file.stem) >= 64 and file.stem[:64] not in kept:
            try:
                file.unlink()
            except OSError:
                pass


def step(stage, done=0, total=0):
    status.update(stage=stage, done=done, total=total)


def update(ffmpeg):
    with database() as db:
        seen = {r['file'] for r in db.execute('SELECT file FROM projects')}
    for file in recent.files():
        if file not in seen and Path(file).is_file() and Path(file).suffix.lower() == '.fpv':
            step('Reading your projects')
            try:
                read_project(Path(file))
            except (*ERRORS, RecursionError) as err:
                log.info('Cannot read %s: %s', file, err)
    with database() as db:
        roots = folders(db)
    for root in roots:
        step('Looking for new flights')
        scan(root, lambda done, total: step('Looking for new flights', done, total))
    tidy()
    with database() as db:
        todo = [(r['id'], found[0]) for r in db.execute('SELECT id FROM flights WHERE seconds IS NULL').fetchall()
                if (found := places(db, r['id']))]
    with ThreadPoolExecutor(3) as pool:
        for i, row in enumerate(pool.map(lambda job: measure(ffmpeg, *job), todo)):
            step('Reading your flights', i, len(todo))
            with database() as db:
                db.execute('UPDATE flights SET seconds=?,width=?,height=? WHERE id=?', row)
        seen = view()
        missing = {f['id'] for f in seen['flights'] if f['missing']}
        wanted = [m['id'] for m in seen['moments'] if m['flight'] not in missing
                  and not (FOLDER/'pictures'/f"{m['id']}.jpg").is_file()]

        def draw(moment):
            try:
                picture(ffmpeg, moment, True)
            except ERRORS:
                pass    # Tried again when it is shown.
        for i, _ in enumerate(pool.map(draw, wanted)):
            step('Making pictures', i, len(wanted))
    back_up()


def refresh(ffmpeg):
    """Look at the folders again in the background."""
    global worker, again
    with lock:
        if worker and worker.is_alive():
            again = True
            return

        def work():
            global again
            while True:
                again = False
                try:
                    update(ffmpeg)
                except Exception:
                    if not processes.stopped:
                        log.exception('The library is not up to date')
                    break
                if not again:
                    break
            step('')
        step('Looking for new flights')
        worker = threading.Thread(target=work, daemon=True)
        worker.start()


def safely(task, *args):
    """The library must never stop someone from editing or saving."""
    try:
        return task(*args)
    except (*ERRORS, KeyError, TypeError):
        log.exception('Library')
        return None
