"""Every flight, moment and edit of this computer in one place.

The library only points at the footage: it never copies, moves or changes a
recording. A flight is known by its content, so it is found again under another
name or in another folder.

Moments come from two places. Those of the edits are read in the .fpv files, and
follow the edit that was saved last. As soon as one is sorted here, or given to a
new edit, the library owns it: later changes in an edit stay in that edit, and
those made here never reach an edit that already exists.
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

import analysis_cache
import exports
import filedates
import motion
import moves
import processes
import recent
import transport
from planner import FPS
from project_files import AUDIO, FORMAT, STATUSES, VIDEO, project_media, read_document, transport_stream
from tags import clean_tags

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
CREATE TABLE IF NOT EXISTS cuts(project TEXT, flight TEXT, start REAL, stop REAL,
    PRIMARY KEY(project, flight, start, stop));
CREATE TABLE IF NOT EXISTS marks(id TEXT PRIMARY KEY, flight TEXT NOT NULL, data TEXT NOT NULL, times TEXT NOT NULL,
    spots TEXT, hidden INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS dates(size INTEGER, mtime INTEGER, first INTEGER, PRIMARY KEY(size, mtime));
CREATE INDEX IF NOT EXISTS files_flight ON files(flight);
CREATE INDEX IF NOT EXISTS moments_flight ON moments(flight);
'''
# Added after the first version. notes holds what was decided about the whole
# flight, spots its places. picked tells an edit made of moments of the library
# from one that owns a whole folder.
COLUMNS = dict(flights=dict(date='REAL', notes='TEXT', sorted='INTEGER', levels='TEXT', spots='TEXT'),
               marks=dict(spots='TEXT'), projects=dict(picked='INTEGER'))
VERSION = 24
log = logging.getLogger('fpvcut')
lock = threading.RLock()        # One writer at a time in this program
known = {}                      # What each file was last time: path, size and date
ready = set()
status = dict(stage='', done=0, total=0)
energy = dict(left=0)            # Flights whose movement is still to be measured
worker = analyst = None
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
        for table, columns in COLUMNS.items():
            have = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
            for name, kind in columns.items():
                if name in have:
                    continue
                db.execute(f'ALTER TABLE {table} ADD COLUMN {name} {kind}')
                if name == 'date':
                    db.execute('UPDATE flights SET date=(SELECT mtime/1e9 FROM files WHERE flight=flights.id)')
                if name == 'spots' and 'place' in have:
                    # 0.24 kept one text. It becomes the first tag.
                    for key, place in db.execute(f'SELECT id,place FROM {table} WHERE place IS NOT NULL').fetchall():
                        db.execute(f'UPDATE {table} SET spots=? WHERE id=?', (json.dumps(split_places(place)), key))
        db.commit()
        filedates.corrected.update({(size, mtime):first for size, mtime, first in db.execute('SELECT * FROM dates')})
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


def wake():
    """Know the corrected dates before anything compares a recording."""
    with database():
        pass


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
        db.execute('UPDATE flights SET date=? WHERE id=?', (stat.st_mtime_ns/1e9, flight))
        adopt(db, flight, path, stat.st_size)
        if row and row['flight'] != flight:
            drop_unused(db, row['flight'])
    known[FOLDER, key] = stamp, flight
    return flight


def adopt(db, flight, path, size):
    """A project was read while its footage was away. Here it is."""
    for old in db.execute("SELECT * FROM flights WHERE id LIKE '?%'").fetchall():
        if old['path'] == str(path) or old['size'] == size and Path(old['path']).name == path.name:
            for table in ('uses', 'moments', 'exports', 'cuts', 'marks'):
                db.execute(f'UPDATE OR REPLACE {table} SET flight=? WHERE flight=?', (flight, old['id']))
            db.execute('UPDATE flights SET notes=?,sorted=?,spots=? WHERE id=?',
                       (old['notes'], old['sorted'], old['spots'], flight))
            db.execute('DELETE FROM flights WHERE id=?', (old['id'],))


def places(db, flight):
    """Where this flight is now. Often one file, sometimes copies of it."""
    return [r['path'] for r in db.execute('SELECT path FROM files WHERE flight=? ORDER BY path', (flight,))
            if os.path.isfile(r['path'])]


def drop_unused(db, flight):
    """Forget a flight that is gone and that nothing refers to."""
    if not db.execute('SELECT 1 FROM files WHERE flight=? UNION ALL SELECT 1 FROM moments WHERE flight=? '
                      'UNION ALL SELECT 1 FROM marks WHERE flight=? AND NOT hidden', (flight,)*3).fetchone():
        db.execute('DELETE FROM flights WHERE id=?', (flight,))


def scan(folder, report=lambda done, total: None, prune=True):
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
    if prune:
        forget_gone(folder)
    with database() as db:
        for flight in set(seen.values()):
            now = places(db, flight)
            last = db.execute('SELECT path FROM flights WHERE id=?', (flight,)).fetchone()
            if now and last and last['path'] not in now:
                db.execute('UPDATE flights SET path=? WHERE id=?',
                           (next((p for p in now if inside(p, folder)), now[0]), flight))
    return seen


def forget_gone(folder):
    """Forget the files that left this folder, and the flights nothing refers to."""
    if not Path(folder).is_dir():
        return
    with database() as db:
        for row in db.execute('SELECT * FROM files').fetchall():
            if inside(row['path'], folder) and not os.path.isfile(row['path']):
                db.execute('DELETE FROM files WHERE path=?', (row['path'],))
                drop_unused(db, row['flight'])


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


def holds(folder):
    """Is this folder shown in the library?"""
    with database() as db:
        return any(str(folder) == f or inside(folder, f) for f in folders(db))


def forget(path):
    """This file went to the Recycle Bin."""
    with database() as db:
        row = db.execute('SELECT flight FROM files WHERE path=?', (str(path),)).fetchone()
        db.execute('DELETE FROM files WHERE path=?', (str(path),))
        known.pop((FOLDER, str(path)), None)
        if not row or places(db, row['flight']):
            return
        for table in ('moments', 'uses', 'exports', 'cuts', 'marks'):
            db.execute(f'DELETE FROM {table} WHERE flight=?', (row['flight'],))
        db.execute('DELETE FROM flights WHERE id=?', (row['flight'],))
    for file in (copy_place(row['flight']), analysis_place(row['flight'])):
        try:
            file.unlink(missing_ok=True)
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


def planned(plans, review=None):
    """What the full edit, the last batch of shorts and the last round of its review show."""
    found = []
    try:
        for entry in plans.get('long', [])[:1]:
            found += ranges(entry['plan'])
        for entry in plans.get('shorts', [])[:1]:
            for plan in entry['batch']['plans']:
                found += ranges(plan)
        for last in ((review or {}).get('rounds') or [])[-1:]:
            for plan in last['plans']:
                found += ranges(plan)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError):
        pass    # Written by hand or by another version.
    return found


def learn(file, data, root, paths=None):
    """Remember a project as it was just opened or saved."""
    file, root = Path(file), Path(root)
    paths = videos(root) if paths is None else paths
    away = {name:s['path'] for name, s in sources_of(data).items()}
    with database() as db:
        flights, uses = {}, []
        for name, path in paths.items():
            try:
                flights[name] = identify(path, db)
                uses.append((str(file), name, flights[name], *filedates.stamp(path)))
            except OSError:
                pass
        clips = [c for c in data.get('clips', []) if isinstance(c, dict) and isinstance(c.get('name'), str)
                 and type(c.get('t')) in (int, float)]
        for name in sorted({c['name'] for c in clips}-set(flights)):
            # The footage is away. Keep the moments until it comes back.
            before = db.execute('SELECT flight FROM uses WHERE project=? AND name=?', (str(file), name)).fetchone()
            stamp = re.fullmatch(r'(\d+)-(\d+)', str((data.get('reviewSources') or {}).get(name, '')))
            size, mtime = map(int, stamp.groups()) if stamp else (None, None)
            path = away.get(name) or str(root/name)
            flights[name] = before['flight'] if before else '?'+hashlib.sha256(path.encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO flights(id,path,size) VALUES(?,?,?)', (flights[name], path, size))
            if not before:
                uses.append((str(file), name, flights[name], size, mtime))
        db.execute('REPLACE INTO projects(file,name,saved,picked) VALUES(?,?,?,?)',
                   (str(file), file.stem, file.stat().st_mtime, int(data.get('picked') is True)))
        db.executemany('REPLACE INTO uses VALUES(?,?,?,?,?)', uses)
        old = {r['flight'] for r in db.execute('SELECT flight FROM moments WHERE project=?', (str(file),))}
        db.execute('DELETE FROM moments WHERE project=?', (str(file),))
        db.executemany('INSERT INTO moments VALUES(?,?,?)', [
            (str(file), flights[c['name']], json.dumps({k:v for k,v in c.items() if k != 'name'})) for c in clips])
        for flight in old-set(flights.values()):
            drop_unused(db, flight)
        if data.get('picked') is not True and not any(root == Path(f) or inside(root, f) for f in folders(db)):
            # A folder that was taken out of the library stays out.
            db.execute('INSERT OR IGNORE INTO folders VALUES(?,1)', (str(root),))
        db.execute('DELETE FROM cuts WHERE project=?', (str(file),))
        db.executemany('INSERT OR IGNORE INTO cuts VALUES(?,?,?,?)', [
            (str(file), flights[name], a, b) for name, a, b in planned(data.get('plans') or {}, data.get('review')) if name in flights])
        decided(db, data, uses)


def decided(db, data, uses):
    """What an edit says about whole flights, until they are sorted here."""
    for _, name, flight, size, mtime in uses:
        row = db.execute('SELECT notes,sorted FROM flights WHERE id=?', (flight,)).fetchone()
        if row and not row['sorted']:
            notes = flight_notes(data, name, size, mtime)
            text = json.dumps(notes, sort_keys=True) if notes else None
            if text and text != row['notes']:
                db.execute('UPDATE flights SET notes=? WHERE id=?', (text, flight))


def flight_notes(data, name, size, mtime):
    """Review status, picture format, crash decisions and excluded ranges of one flight."""
    def part(key):
        value = data.get(key)
        return value if isinstance(value, dict) else {}
    notes = {}
    if part('reviews').get(name) in STATUSES:
        notes['review'] = part('reviews')[name]
    if part('framing').get(name):
        notes['framing'] = part('framing')[name]
    prefix = crash_prefix(name, size, mtime)
    crashes = {k[20:]:v for k, v in part('crashReviews').items() if k.startswith(prefix)}
    if crashes:
        notes['crashes'] = crashes
    # Auto cuts refused in one edit may suit another one. Only keep what was excluded by hand.
    history = data.get('cutHistory')
    cuts = [h for h in history if isinstance(h, dict) and h.get('exclude') and isinstance(h.get('item'), dict)
            and h['item'].get('name') == name and h['item'].get('kind') == 'Manual'] if isinstance(history, list) else []
    if cuts:
        notes['cuts'] = [{k:v for k, v in h['item'].items() if k != 'name'} for h in cuts]
    return notes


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
    paths = videos(root) if root.is_dir() and data.get('picked') is not True else {}
    paths.update({name:path for name, path in find_sources(data)[0].items() if path.suffix.lower() in VIDEO})
    learn(file, data, root, paths)


def sources_of(data):
    """The files an edit takes from other folders than its own, by name."""
    found = data.get('sources', {})
    if not isinstance(found, dict):
        raise ValueError('Invalid list of files.')
    for name, source in found.items():
        path = source.get('path') if isinstance(source, dict) else None
        if (not name or not isinstance(path, str) or not Path(path).is_absolute() or Path(path).suffix.lower() not in VIDEO | AUDIO
                or not isinstance(source.get('flight', ''), str) or type(source.get('passages', False)) is not bool):
            raise ValueError('Invalid list of files.')
    return found


def find_sources(data):
    """Where these files are now: (name: path, names of the missing ones)."""
    found, missing = {}, []
    for name, source in sources_of(data).items():
        path, flight = Path(source['path']), source.get('flight')
        try:
            here = path.is_file() and (not flight or identify(path) == flight)
        except ERRORS:
            here = path.is_file()   # Without the library, trust the name.
        if not here and flight:
            try:
                with database() as db:
                    path = Path(next(iter(places(db, flight)), ''))
                here = path != Path('')
            except ERRORS:
                pass
        if here:
            found[name] = path
        else:
            missing.append(name)
    return found, missing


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
        others = sources_of(data)   # Found one by one. See find_sources().
        uses = [u for u in db.execute('SELECT * FROM uses WHERE project=?', (str(file),)) if u['name'] not in others]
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
        size, mtime = filedates.stamp(path)
        if new != name:
            names[name] = new
        if stamps.get(name) == f"{use['size']}-{use['mtime']}":
            stamps[name] = f'{size}-{mtime}'
        if use['size']:
            crashes[crash_prefix(name, use['size'], use['mtime'])] = crash_prefix(new, size, mtime)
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
        # A project over several folders cannot name one of them, nor can a choice of moments.
        if len(places) == 1 and None not in places and file in projects and not projects[file]['picked']:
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


def near(times, t):
    return min(abs(v-t) for v in times)


def gather(db):
    """Every moment once: the version of the library, or of the edit saved last."""
    projects = {r['file']:dict(r) for r in db.execute('SELECT * FROM projects')}
    found, rows = {}, {}
    for r in db.execute('SELECT * FROM marks'):
        clip = json.loads(r['data'])
        found.setdefault(r['flight'], []).append(dict(
            mark=r['id'], own=True, hidden=bool(r['hidden']), flight=r['flight'], clip=clip,
            spots=None if r['spots'] is None else json.loads(r['spots']),
            times=[*json.loads(r['times']), clip['t']], edits={}))
    for r in db.execute('SELECT * FROM moments'):
        if r['project'] in projects:
            rows.setdefault(r['flight'], []).append((json.loads(r['data']), r['project']))
    for flight, clips in rows.items():
        moments = found.setdefault(flight, [])
        # The version saved last wins. The others only add their project.
        for clip, file in sorted(clips, key=lambda r: -projects[r[1]]['saved']):
            t = clip['t']
            same = [m for m in moments if file not in m['edits']
                    and (m['own'] and m['mark'] == clip.get('mark') or near(m['times'], t) < SAME)]
            if same:
                best = min(same, key=lambda m: (m['mark'] != clip.get('mark'), not m['own'], near(m['times'], t)))
                best['edits'][file] = t
            else:
                moments.append(dict(mark=f'{flight[:24]}-{round(t*1000)}', own=False, hidden=False, flight=flight,
                                    clip=plain(clip), spots=None, times=[t], edits={file:t}))
    return projects, found


def suggested(levels, t):
    """Energy read from the movement of a flight, once it was analysed."""
    return int(levels[min(len(levels)-1, (round(t*FPS)+7)//15)]) if levels else None


def strip(levels, count=40):
    """The energy of a flight from start to end, short enough for a card."""
    if not levels:
        return []
    size = max(1, len(levels)/count)
    parts = [levels[int(i*size):max(int(i*size)+1, int((i+1)*size))] for i in range(min(count, len(levels)))]
    return [round(sum(map(int, part))/len(part)) for part in parts]


def view():
    with database() as db:
        roots = folders(db)
        flights = {r['id']:dict(r) for r in db.execute('SELECT * FROM flights')}
        files = {}
        for r in db.execute('SELECT * FROM files ORDER BY path'):
            files.setdefault(r['flight'], []).append(r)
        projects, found = gather(db)
        marks = db.execute('SELECT project FROM moments').fetchall()
        uses = db.execute('SELECT project,flight FROM uses').fetchall()
        films = {}
        for r in db.execute('SELECT * FROM exports UNION SELECT * FROM cuts'):
            films.setdefault(r['flight'], []).append((r['start'], r['stop'], r['project']))
    for file in projects.values():
        file['exists'] = os.path.isfile(file['file'])
    # Longest folder first: a folder inside another one names its own sessions.
    by_depth = sorted(roots, key=lambda p: -len(Path(p).parts))
    shown, sessions = {}, {}
    for flight in flights.values():
        rows = files.get(flight['id'], ())
        here = [r['path'] for r in rows if os.path.isfile(r['path'])]
        options = here or [flight['path']]
        path, root = next(((p, f) for p in options for f in by_depth if inside(p, f)), (None, None))
        if not path:
            continue
        folder = str(Path(path).parent)
        shown[flight['id']] = dict(id=flight['id'], name=Path(path).name, path=path, session=folder,
                                   seconds=flight['seconds'], width=flight['width'], height=flight['height'],
                                   date=flight['date'], places=json.loads(flight['spots'] or '[]'),
                                   energy=strip(flight['levels']),
                                   corrected=any((r['size'], r['mtime']) in filedates.corrected for r in rows),
                                   review=json.loads(flight['notes'] or '{}').get('review', 'todo'),
                                   missing=not here, moments=0)
        session = sessions.setdefault(folder, dict(path=folder, root=root, name=session_name(Path(folder), root),
                                                   flights=0, moments=0, missing=0, done=0))
        session['flights'] += 1
        session['missing'] += not here
        session['done'] += shown[flight['id']]['review'] == 'done'
    name_sessions(sessions, shown, projects, uses, marks)

    def brief(file):
        return dict(file=file, name=projects[file]['name'], exists=projects[file]['exists'])
    moments = []
    for flight, rows in found.items():
        if flight not in shown:
            continue
        levels = flights[flight]['levels']
        for m in rows:
            if m['hidden']:
                continue
            clip = m['clip']
            # An edit may have moved its own version of the moment.
            used = {f for a, b, f in films.get(flight, ()) if f in projects and a <= m['edits'].get(f, clip['t']) < b}
            by_name = lambda file: (projects[file]['name'].casefold(), file)
            guess = suggested(levels, clip['t'])
            moments.append(dict(
                id=f"{flight}-{round(clip['t']*1000)}", mark=m['mark'], flight=flight, t=clip['t'],
                label=clip.get('label', ''), before=clip['before'], after=clip['after'], rating=clip.get('rating', 3),
                energy=clip.get('energy') or guess, suggested=not clip.get('energy'), tags=clip.get('tags', []),
                places=shown[flight]['places'] if m['spots'] is None else m['spots'], ownPlaces=m['spots'] is not None,
                projects=[brief(f) for f in sorted(used, key=by_name)],
                edits=[brief(f) for f in sorted(set(m['edits'])-used, key=by_name) if projects[f]['exists']]))
            shown[flight]['moments'] += 1
            sessions[shown[flight]['session']]['moments'] += 1
    moments.sort(key=lambda m: (shown[m['flight']]['session'].casefold(), shown[m['flight']]['name'].casefold(), m['t']))
    return dict(folders=[dict(path=f, exists=os.path.isdir(f)) for f in roots],
                sessions=sorted(sessions.values(), key=lambda s: s['name'].casefold()),
                flights=sorted(shown.values(), key=lambda f: (f['session'].casefold(), f['name'].casefold())),
                moments=moments, status=dict(status, energy=energy['left']))


# Sorting: the moments and decisions that belong to the library

def plain(clip):
    """A moment as the library keeps it. A place in the music belongs to an edit."""
    half = clip.get('duration', 4)/2
    found = dict(t=clip['t'], label=clip.get('label', ''), before=clip.get('before', half), after=clip.get('after', half),
                 rating=clip.get('rating', 3), tags=clip.get('tags', []), locked=bool(clip.get('locked')))
    if clip.get('energy'):
        found['energy'] = clip['energy']
    return found


def own(db, mark, flight, clip, before=None, hidden=False):
    """Write the library's version of a moment. before is where it was until now."""
    row = db.execute('SELECT * FROM marks WHERE id=?', (mark,)).fetchone()
    times = json.loads(row['times']) if row else []
    if before is not None and before != clip['t'] and before not in times:
        times.append(before)
    data = json.dumps(plain(clip))
    db.execute('INSERT INTO marks(id,flight,data,times,hidden) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
               'data=excluded.data,times=excluded.times,hidden=excluded.hidden',
               (mark, flight, data, json.dumps(times), int(hidden)))


def claim(marks):
    """These moments go to a new edit. What it changes must stay in it."""
    marks = set(marks)
    with database() as db:
        for m in (m for rows in gather(db)[1].values() for m in rows):
            if m['mark'] in marks and not m['own']:
                own(db, m['mark'], m['flight'], m['clip'])


def give(marks):
    """Moments that leave for an edit: mark: (flight, moment with its projects)."""
    claim(marks)
    seen = {m['mark']:m for m in view()['moments']}
    if not set(marks) <= set(seen):
        raise ValueError('Some of these moments are no longer in the library.')
    with database() as db:
        clips = {r['id']:json.loads(r['data']) for r in db.execute('SELECT id,data FROM marks')}
    return {mark:(seen[mark]['flight'], dict(clips[mark], mark=mark, uses=len(seen[mark]['projects']))) for mark in marks}


def where(flight):
    """The file of a flight, or None when it is missing."""
    with database() as db:
        return next((Path(p) for p in places(db, flight)), None)


def tracks_beside(video):
    """The music kept with a session: in its folder, or above a plain "videos"."""
    folder = Path(video).parent
    found = [folder, folder.parent] if folder.name.casefold() in PLAIN else [folder]
    return [p for f in found for p in sorted(f.iterdir()) if p.suffix.lower() in AUDIO and p.is_file()]


def flight_ids(paths, db):
    """Name: flight. A copy of a flight under a second name does not count twice."""
    found = {}
    for name, path in paths.items():
        try:
            flight = identify(path, db)
        except OSError:
            continue
        if flight not in found.values():
            found[name] = flight
    return found


def session_state(paths):
    """What the library knows about these files, as the state of an edit."""
    state = dict(mode='adaptive', music='', beats=[], clips=[], reviews={}, framing={}, crashReviews={}, cutHistory=[])
    with database() as db:
        ids = flight_ids(paths, db)
        _, found = gather(db)
        for name, flight in ids.items():
            for m in sorted(found.get(flight, ()), key=lambda m: m['clip']['t']):
                if not m['hidden']:
                    state['clips'].append(dict(m['clip'], name=name, mark=m['mark']))
            row = db.execute('SELECT notes FROM flights WHERE id=?', (flight,)).fetchone()
            notes = json.loads(row['notes'] or '{}')
            if 'review' in notes:
                state['reviews'][name] = notes['review']
            if 'framing' in notes:
                state['framing'][name] = notes['framing']
            prefix = crash_prefix(name, *filedates.stamp(paths[name]))
            state['crashReviews'].update({prefix+k:v for k, v in notes.get('crashes', {}).items()})
            state['cutHistory'] += [dict(exclude=True, item=dict(cut, name=name)) for cut in notes.get('cuts', [])]
    return state


def keep_session(paths, before, state):
    """Save what changed since before, and nothing else."""
    old = {c['mark']:c for c in before['clips']}
    new = {c['mark']:c for c in state['clips']}
    with database() as db:
        ids = flight_ids(paths, db)
        for mark, clip in new.items():
            if clip['name'] in ids and (mark not in old or plain(clip) != plain(old[mark])):
                own(db, mark, ids[clip['name']], clip, old.get(mark, clip)['t'])
        for mark, clip in old.items():
            if mark not in new and clip['name'] in ids:
                own(db, mark, ids[clip['name']], clip, hidden=True)
        for name, flight in ids.items():
            stamp = filedates.stamp(paths[name])
            notes = flight_notes(state, name, *stamp)
            if notes != flight_notes(before, name, *stamp):
                db.execute('UPDATE flights SET notes=?,sorted=1 WHERE id=?', (json.dumps(notes, sort_keys=True), flight))


def split_places(text):
    return clean_places([part for part in re.split('[,;]', text) if part.strip()])


def clean_places(items, known=()):
    """Places are tags: a flight can be in a forest and in Copenhagen.

    known gives the spelling already in use, so "forêt" joins "Forêt".
    """
    found = clean_tags(items)
    if len(found) > 20:
        raise ValueError('Use at most 20 places.')
    usual = {name.casefold():name for name in known}
    return [usual.get(name.casefold(), name) for name in found]


def with_places(before, change, known):
    """The places after a change: places replaces all of them."""
    if 'places' in change:
        return clean_places(change['places'], known)
    away = {p.casefold() for p in clean_tags(change.get('leave', []))}
    return clean_places([p for p in before if p.casefold() not in away]+clean_tags(change.get('join', [])), known)


def known_places(db):
    return [p for table in ('flights', 'marks') for r in db.execute(f'SELECT spots FROM {table} WHERE spots IS NOT NULL')
            for p in json.loads(r['spots'])]


MOVES = {'places', 'join', 'leave'}     # Changes of the places


def level(value):
    if type(value) is not int or not 1 <= value <= 5:
        raise ValueError('Choose a level from 1 to 5.')
    return value


def change_moments(marks, change):
    """Correct moments of the library. Edits that already have them do not change."""
    marks = set(marks)
    with database() as db:
        chosen = [m for rows in gather(db)[1].values() for m in rows if m['mark'] in marks and not m['hidden']]
        if not chosen or len(chosen) != len(marks):
            raise ValueError('Some of these moments are no longer in the library.')
        usual, known = {r['id']:json.loads(r['spots'] or '[]') for r in db.execute('SELECT id,spots FROM flights')}, known_places(db)
        for m in chosen:
            clip = dict(m['clip'])
            if 'rating' in change:
                clip['rating'] = level(change['rating'])
            if 'energy' in change:
                clip.pop('energy', None)
                if change['energy'] is not None:
                    clip['energy'] = level(change['energy'])
            if 'label' in change:
                if not isinstance(change['label'], str) or len(change['label']) > 200:
                    raise ValueError('Invalid name.')
                clip['label'] = change['label'].strip()
            if 'add' in change or 'remove' in change:
                away = {t.casefold() for t in clean_tags(change.get('remove', []))}
                clip['tags'] = clean_tags([t for t in clip.get('tags', []) if t.casefold() not in away]+change.get('add', []))
            own(db, m['mark'], m['flight'], clip, hidden=change.get('hide') is True)
            if MOVES & set(change):
                base = usual.get(m['flight'], [])
                spots = with_places(base if m['spots'] is None else m['spots'], change, known)
                # The places of the video need no copy, so the moment keeps following it.
                same = {p.casefold() for p in spots} == {p.casefold() for p in base}
                db.execute('UPDATE marks SET spots=? WHERE id=?', (None if same else json.dumps(spots), m['mark']))


def change_flights(flights, change):
    """Set the places of videos, or the day of their files. Returns those that failed."""
    failed = []
    day = filedates.parse(change['day']) if change.get('day') else None
    with database() as db:
        rows = {r['id']:r for r in db.execute('SELECT id,path,spots FROM flights')}
        if not flights or not set(flights) <= set(rows):
            raise ValueError('Some of these flights are no longer in the library.')
        if MOVES & set(change):
            known = known_places(db)
            for flight in flights:
                spots = with_places(json.loads(rows[flight]['spots'] or '[]'), change, known)
                db.execute('UPDATE flights SET spots=? WHERE id=?', (json.dumps(spots) if spots else None, flight))
    if 'day' in change:
        def note(size, new, first):
            # Saved before the file changes: a cut in between must not lose it.
            with database() as db:
                db.execute('REPLACE INTO dates VALUES(?,?,?)', (size, new, first))
            filedates.corrected[size, new] = first
        for flight in flights:
            with database() as db:
                found = places(db, flight)
            try:
                if not found:
                    raise OSError('missing')
                for path in found:
                    set_day(flight, path, day, note)
            except OSError as err:
                log.info('Date of %s: %s', rows[flight]['path'], err)
                failed.append(Path(rows[flight]['path']).name)
    return failed


def set_day(flight, path, day, note):
    found = filedates.write(path, day, note)
    size = os.path.getsize(path)
    with database() as db:
        # Same content under a new date: no need to read it again.
        db.execute('REPLACE INTO files VALUES(?,?,?,?)', (path, size, found, flight))
        db.execute('UPDATE flights SET date=? WHERE id=?', (found/1e9, flight))
        if filedates.corrected.get((size, found)) == found:
            # Back to the first date.
            db.execute('DELETE FROM dates WHERE size=? AND mtime=?', (size, found))
            del filedates.corrected[size, found]
    known[FOLDER, path] = (size, found), flight


def home():
    """The few things the start screen shows."""
    seen = view()
    names = {f['id']:f for f in seen['flights']}
    best = sorted(seen['moments'], key=lambda m: (names[m['flight']]['missing'], is_crash(m), -m['rating']))
    pictures = {}
    for moment in best:
        for edit in moment['projects']+moment['edits']:
            pictures.setdefault(edit['file'], moment['id'])
    # One picture per flight first, for variety.
    order, count = [], {}
    for moment in best:
        count[moment['flight']] = count.get(moment['flight'], 0)+1
        order.append((count[moment['flight']], moment['id']))
    order.sort(key=lambda o: o[0])
    return dict(sessions=len(seen['sessions']), flights=len(names), moments=len(seen['moments']),
                pictures=[i for _, i in order[:8]], edits=pictures, status=seen['status'])


def edits():
    """Every edit that is still there, the last saved first."""
    seen, found = view(), {}
    session = {f['id']:f['session'] for f in seen['flights']}
    with database() as db:
        for r in db.execute('SELECT * FROM projects'):
            if os.path.isfile(r['file']):
                found[r['file']] = dict(file=r['file'], name=r['name'], saved=r['saved'], folder=str(Path(r['file']).parent),
                                        moments=0, sessions=[], picture=None)
        for r in db.execute('SELECT project,COUNT(*) AS n FROM moments GROUP BY project'):
            if r['project'] in found:
                found[r['project']]['moments'] = r['n']
        used = db.execute('SELECT DISTINCT project,flight FROM moments').fetchall()
    for r in used:
        folder = session.get(r['flight'])
        if folder and r['project'] in found and folder not in found[r['project']]['sessions']:
            found[r['project']]['sessions'].append(folder)
    # A picture of what it shows, or else of what it holds.
    best = sorted((m for m in seen['moments'] if not is_crash(m)), key=lambda m: -m['rating'])
    for key in ('projects', 'edits'):
        for m in best:
            for p in m[key]:
                if p['file'] in found and not found[p['file']]['picture']:
                    found[p['file']]['picture'] = m['id']
    films = exports.collect(found)
    for edit in found.values():
        edit['exports'] = sum(f['project'] == edit['file'] for f in films)
    return dict(edits=sorted(found.values(), key=lambda e: -e['saved']), exports=films)


def is_crash(moment):
    return any(t.casefold() == 'crash' for t in moment['tags'])


# Pictures, previews and playback copies

def copy_place(flight):
    return FOLDER/'copies'/f'{flight}.mp4'


def analysis_place(flight):
    return FOLDER/'analysis'/f'{flight}.json.gz'


def load_analysis(flight):
    """The movement of a flight, measured once for every edit."""
    return analysis_cache.read(analysis_place(flight), [flight])


def store_analysis(flight, track):
    place = analysis_place(flight)
    place.parent.mkdir(parents=True, exist_ok=True)
    kept = analysis_cache.write(place, [flight], track)
    with database() as db:
        db.execute('UPDATE flights SET levels=? WHERE id=?', (''.join(map(str, track.levels)), flight))
    return kept


def borrow_analyses():
    """Take over the analyses that earlier edits kept for themselves."""
    with database() as db:
        rows = db.execute("SELECT * FROM uses WHERE flight IN (SELECT id FROM flights WHERE levels IS NULL AND id NOT LIKE '?%')"
                          ).fetchall()
    done = set()
    for i, row in enumerate(rows):
        step('Reading the energy of your flights', i, len(rows))
        if row['flight'] not in done:
            track = (load_analysis(row['flight']) or
                     analysis_cache.read(analysis_cache.beside(Path(row['project']).parent, row['name']),
                                         [row['name'], row['size'], row['mtime']]))
            if track:
                store_analysis(row['flight'], track)
                done.add(row['flight'])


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
    for file in [*(FOLDER/'copies').glob('*.mp4'), *(FOLDER/'pictures').glob('*.jpg'), *(FOLDER/'analysis').glob('*.gz')]:
        if len(file.name) > 64 and file.name[:64] not in kept:
            try:
                file.unlink()
            except OSError:
                pass


def step(stage, done=0, total=0):
    status.update(stage=stage, done=done, total=total)


def update(ffmpeg):
    with database() as db:
        # Projects read before 0.24 did not say yet which moments they show.
        old = db.execute('PRAGMA user_version').fetchone()[0] < VERSION
        files = [r['file'] for r in db.execute('SELECT file FROM projects')]
    seen = set() if old else set(files)
    for file in dict.fromkeys([*recent.files(), *(files if old else ())]):
        if file not in seen and Path(file).is_file() and Path(file).suffix.lower() == '.fpv':
            step('Reading your projects')
            try:
                read_project(Path(file))
            except (*ERRORS, RecursionError) as err:
                log.info('Cannot read %s: %s', file, err)
    with database() as db:
        db.execute(f'PRAGMA user_version={VERSION}')
        roots = folders(db)
    for root in roots:
        step('Looking for new flights')
        scan(root, lambda done, total: step('Looking for new flights', done, total), prune=False)
    # Only now: a flight may have moved from one folder to another.
    for root in roots:
        forget_gone(root)
    tidy()
    borrow_analyses()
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


def analyse(ffmpeg):
    """Measure the energy of the flights that no edit opened yet, one by one."""
    global analyst
    with lock:
        if analyst and analyst.is_alive():
            return

        def work():
            failed = set()
            while not processes.stopped:
                with database() as db:
                    rows = db.execute("SELECT * FROM flights WHERE levels IS NULL AND seconds>0 AND id NOT LIKE '?%'").fetchall()
                    roots = folders(db)
                    todo = [(r, found[0]) for r in rows if r['id'] not in failed and (found := places(db, r['id']))
                            and any(inside(found[0], f) for f in roots)]
                energy.update(left=len(todo))
                if not todo:
                    return
                row, path = todo[0]
                try:
                    if not load_and_keep(row['id']):
                        lowres = path.lower().endswith('.mov') and row['width'] >= 640 and 'mjpeg' in stream(ffmpeg, path)
                        store_analysis(row['id'], motion.scan(ffmpeg, readable(Path(path)), math.floor(row['seconds']*FPS),
                                                              lowres, None, (), True))
                except ERRORS as err:
                    log.info('Energy of %s: %s', path, err)
                    failed.add(row['id'])

        def safe():
            try:
                work()
            except Exception:
                if not processes.stopped:
                    log.exception('Energy of the flights')
            energy.update(left=0)
        analyst = threading.Thread(target=safe, daemon=True)
        analyst.start()


def load_and_keep(flight):
    """An edit may have measured this flight in the meantime."""
    track = load_analysis(flight)
    if track:
        store_analysis(flight, track)
    return track


def stream(ffmpeg, path):
    text = processes.run([ffmpeg, '-nostdin', '-hide_banner', '-i', readable(Path(path))], capture_output=True).stderr
    return text.decode(errors='replace')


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
            analyse(ffmpeg)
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
