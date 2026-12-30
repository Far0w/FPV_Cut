"""FPV Cut · local marker editor and FFmpeg export. Python 3.9+."""
import argparse
import base64
import hashlib
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from planner import FPS, PACES, Placement, time_limits, reused_frames, window
import analysis_cache
import exports
import library
import processes
import recent
from places import ROOT
import plan_store
import transport
import ties
import trash
from shorts import Shorts, variants
from tags import vocabulary, remember_tags
from motion import scan
import effects
import filedates
import framing
import identity
import improve
import moves
import verdicts
import vertical
from rhythm import stretch
from music import LEVELS, Music, check_energy, corrected, levels
from adaptive import Adaptive
from review_cuts import exclusions, filtered_track, review_ranges, verify_ranges, rejected_rows, replace_local
from project_files import (AUDIO, Document, FootageError, FORMAT, LIMIT, VIDEO, check_options, project_media, read_document,
                           transport_stream, validate, subfolder)

VERSION = '0.27.0'
EXCLUDED = 'Uses footage you excluded since. Build another round to replace it.'
HURRY = 'Stopped for something more urgent.'
WEB = ROOT/'fpvcut'/'web'
DEMOS = ROOT/'demos'
SPARE = 2*1024**3        # Disk space left to everything else
COPY_RATE = 350_000       # Bytes in a second of playback copy, on noisy footage
BLEND = .08              # Seconds of music shared by both ends of a loop
# Options that only change the rendering, never the planned sequence.
LOOK = ('layout', 'layouts', 'switching', 'contrast', *effects.KEYS, *identity.KEYS)


def accent_times(data):
    """Projects made before 0.22 also gave stars to the accents. The track decides now."""
    return [b['t'] if isinstance(b, dict) else b for b in data.get('beats', [])]


def find_ffmpeg():
    # The Windows application always uses the FFmpeg it was tested with.
    found = None if getattr(sys,'frozen',False) else shutil.which('ffmpeg')
    if not found:
        try:
            import imageio_ffmpeg
            found = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            raise ValueError("Install FFmpeg or run python -m pip install imageio-ffmpeg")
    return found


class NoSpace(OSError):
    """The disk is full, or about to be."""


class Turns:
    """Let two copies run at once. The latest request goes first.

    Someone who skips through the flights waits for the one on screen, not for
    all those they have already left.
    """
    def __init__(self, limit=2):
        self.free, self.waiting, self.change = limit, [], threading.Condition()

    def __enter__(self):
        ticket = object()
        with self.change:
            self.waiting.append(ticket)
            self.change.wait_for(lambda: self.free and self.waiting[-1] is ticket)
            self.waiting.pop()
            self.free -= 1
            self.change.notify_all()

    def __exit__(self, *error):
        with self.change:
            self.free += 1
            self.change.notify_all()


class Project:
    def __init__(self, root, cache, sorting=False, data=None):
        self.root = root
        # An edit can take flights and tracks from any folder. picked says that it
        # has no footage folder at all: only what was chosen in the library.
        self.picked = bool(data) and data.get('picked') is True
        self.links = {}
        self.incoming = None    # Moments sent from the library, for the page to add.
        self.sorting = sorting  # One session, opened from the library to mark it.
        self.known = None       # What the library holds about it.
        self.start = None       # Moments that a new edit takes from the library.
        library.safely(library.wake)
        self.cache = Path(cache)
        self.progress = {}
        self.paths = {}
        self.media = []
        self.document = self.saved = self.parent = None
        self.import_name = ''
        self.shared = sorting   # Uses the playback copies of the library.
        self.moved = False      # Another footage folder than in the saved file.
        for path in project_media(root):
            ext = path.suffix.lower()
            if ext not in VIDEO | AUDIO or not path.is_file() or root not in path.resolve().parents:
                continue
            if ext=='.ts' and not transport_stream(path):
                continue
            if self.picked and ext in VIDEO:
                continue
            # Folders inside a session are sessions of their own.
            if sorting and (path.parent != root or ext in AUDIO):
                continue
            name = path.relative_to(root).as_posix()
            self.paths[name] = path
            self.media.append(self.entry(name, path))
        found, self.lost = library.find_sources(data) if data else ({}, [])
        self.lost = {name:data['sources'][name] for name in self.lost}
        for name, path in found.items():
            if name not in self.paths:
                self.paths[name] = path
                self.links[name] = dict(data['sources'][name], path=str(path))
                self.media.append(self.entry(name, path))
        self.media.sort(key=lambda m: (Path(m['name']).name.casefold(), m['name'].casefold(), m['name']))
        self.reference = next((m['name'] for m in self.media if m['kind']=='video'), None)
        self.proxy_lock, self.turns = threading.Lock(), Turns()
        self.headers = {}
        self.used = {}
        self.scanning = {}
        self.disk = threading.Lock()
        self.copying, self.pinned, self.copied = {}, Counter(), {}
        self.exported = {}
        self.ts_locks = {name:threading.Lock() for name,p in self.paths.items() if p.suffix.lower()=='.ts'}
        self.motion = {}
        self.scan_status = {}
        self.review_base = self.review_prefix = None
        self.review_warning = ''
        self.scan_locks = {m['name']:threading.Lock() for m in self.media if m['kind']=='video'}
        self.copy_locks = {name:threading.Lock() for name in self.scan_locks}
        self.short_batch = None
        self.short_edits = {}
        self.plans = plan_store.empty()
        self.planning = {}
        self.unreadable = {}
        self.borders = {}
        self.tracks = {}
        self.music_lock = threading.Lock()
        self.hurry = False      # Someone waits for a shot that was shifted.
        self.border_locks = {name:threading.Lock() for name in self.scan_locks}
        self.ffmpeg = find_ffmpeg()
        self.plan_key = self.last_plan = None

    @staticmethod
    def entry(name, path):
        return {'name': name, 'kind': 'video' if path.suffix.lower() in VIDEO else 'audio', 'size': path.stat().st_size}

    def sources(self):
        """What this edit takes from other folders, also what is missing today."""
        return {**self.lost, **self.links}

    def link(self, path, flight=None, passages=False):
        """Use a file of another folder, where it is. Returns its name in this edit.

        passages: FPV Cut may also look for unmarked passages in this flight.
        """
        path = Path(path).resolve()
        name = next((n for n, p in self.paths.items() if p.resolve() == path or
                     flight and n in self.scan_locks and self.flight_id(n) == flight), None)
        if not name:
            folder = library.session_name(path.parent, path.parent)
            name, number = f'{folder}/{path.name}', 2
            while any(m['name'] == name for m in self.media) or name in self.lost:
                name, number = f'{folder} ({number})/{path.name}', number+1
            entry = self.entry(name, path)
            self.links[name] = dict(path=str(path), **(dict(flight=flight) if flight else {}))
            self.paths[name] = path
            if entry['kind'] == 'video':
                self.scan_locks[name], self.copy_locks[name], self.border_locks[name] = (threading.Lock() for _ in range(3))
                if path.suffix.lower() == '.ts':
                    self.ts_locks[name] = threading.Lock()
                self.reference = self.reference or name
            # At the end: the page and running copies know files by their place here.
            self.media.append(entry)
        if passages and name in self.links:
            self.links[name]['passages'] = True
        return name

    def receive(self, key, filler, flights):
        """Take moments and whole flights from the library."""
        given = library.give([*key, *(m for m in filler if m not in key)])
        flights = list(dict.fromkeys(flights))
        needed = list(dict.fromkeys([flight for flight, _ in given.values()]+flights))
        files = {flight:library.where(flight) for flight in needed}
        away = sum(path is None for path in files.values())
        if away:
            raise ValueError(f'{away} of the flights you chose {"is" if away == 1 else "are"} missing. Find the folder in the library first.')
        names = {flight:self.link(path, flight, flight in flights) for flight, path in files.items()}
        for path in files.values():
            for track in library.tracks_beside(path):
                self.link(track)
        state = library.session_state({name:self.paths[name] for name in names.values()})
        state['clips'] = [dict(clip, name=names[flight], sync=True, role='key' if mark in key else 'filler')
                          for mark, (flight, clip) in given.items()]
        if self.incoming:
            sent = {c['mark'] for c in state['clips']}
            state['clips'] = [c for c in self.incoming['clips'] if c['mark'] not in sent]+state['clips']
            for part in ('framing', 'crashReviews', 'reviews'):
                state[part] = {**self.incoming[part], **state[part]}
            state['cutHistory'] = self.incoming['cutHistory']+[h for h in state['cutHistory'] if h not in self.incoming['cutHistory']]
        self.incoming = state
        self.plan_key = self.review_base = self.review_prefix = self.short_batch = None

    def scope(self, data):
        """Flights to load, and those where no unmarked passage may be taken.

        A flight chosen only for a filler moment gives that moment, nothing else.
        """
        marked = {c['name'] for c in data['clips']}
        free = {c['name'] for c in data['clips'] if c.get('role') != 'filler'}
        if data.get('allFlights', True):
            free |= {n for n in self.flights() if n not in self.links or self.links[n].get('passages')}
        return sorted(free | marked), marked-free

    def refresh_music(self):
        for path in {p.parent:p for n, p in self.paths.items() if n in self.links and n in self.scan_locks}.values():
            if path.parent.is_dir():
                for track in library.tracks_beside(path):
                    self.link(track)
        # Keep existing media indexes stable for players and active copies.
        for path in project_media(self.root):
            if path.suffix.lower() not in AUDIO or not path.is_file():
                continue
            name = path.relative_to(self.root).as_posix()
            if all(m['name'] != name for m in self.media) and self.root in path.resolve().parents:
                self.paths[name] = path
                self.media.append(self.entry(name, path))
        return self.media

    def run(self, args, *, cwd=None, expected=None, report=None, background=False, ahead=False):
        command = [self.ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y']
        if expected or report:
            command.extend(['-progress', 'pipe:1', '-nostats'])
        command.extend(map(str, args))
        frames = None
        # Drain progress continuously, with stderr separate to avoid pipe deadlocks.
        with tempfile.TemporaryFile() as errors, processes.start(
                command, background=background, stdout=subprocess.PIPE, stderr=errors, cwd=cwd) as proc:
            for line in proc.stdout:
                if ahead and self.hurry:
                    proc.kill()
                    raise ValueError(HURRY)
                if line.startswith(b'frame='):
                    frames = int(line.split(b'=')[1])
                    if report:
                        report(frames)
            if proc.wait():
                errors.seek(0)
                text = errors.read().decode(errors='replace').strip()
                # A filter can fill pages. What went wrong stands around it.
                raise ValueError(text if len(text) < 1000 else f'{text[:400]} … {text[-400:]}' or 'FFmpeg failed.')
        if expected and frames != expected:
            raise ValueError('A source ended before the planned cut. Check the original file and try a different marker.')

    def step(self, stage, done=0, total=0):
        """Tell the page what planning is doing. Never estimate what is unknown."""
        self.planning = dict(stage=stage, done=done, total=total)

    def begin_export(self, data, plans):
        self.progress = dict(job=data.get('job'), done=0, total=sum(p['frames'] for p in plans),
                             index=1, count=len(plans))

    def readable(self, name):
        """The part of a recording that FFmpeg should read. Skip an empty tail."""
        path = self.paths[name]
        if name not in self.ts_locks:
            return str(path)
        stamp = self.source_id(name)
        if self.used.get(name, (None,))[0] != stamp:
            self.used[name] = stamp, transport.source(path)
        return self.used[name][1]

    @contextmanager
    def room(self, name, prefetch=False):
        """Make sure an indexed copy fits on the disk, removing older ones."""
        need = self.paths[name].stat().st_size
        with self.disk:
            while True:
                free = shutil.disk_usage(self.cache).free-sum(self.copying.values())
                if free >= need+SPARE:
                    break
                # Another short may need these again. Copying is quick enough.
                old = sorted((used, dest) for dest,(used, source) in self.copied.items() if not self.pinned[source])
                if prefetch or not old:
                    if free >= need*1.1 and not prefetch:
                        break
                    raise NoSpace(f'Not enough disk space. Free about {math.ceil((need+SPARE-free)/1024**3)} GB '
                                  f'on the disk that holds {self.cache.parent}, then try again.')
                del self.copied[old[0][1]]
                try:
                    old[0][1].unlink(missing_ok=True)
                except OSError:
                    pass  # Still open in the player. Windows keeps it.
            self.copying[name] = need
        try:
            yield
        finally:
            with self.disk:
                del self.copying[name]

    @contextmanager
    def keep(self, names):
        """Copies that a cut is using stay until it is rendered."""
        names = set(names)
        with self.disk:
            self.pinned.update(names)
        try:
            yield
        finally:
            with self.disk:
                self.pinned.subtract(names)

    def indexed_source(self, name, prefetch=False):
        # Direct input seeking in a transport stream can land between key
        # frames, freezing a cut until the next IDR. Rewrap the original
        # video once, on demand, for both browser seeking and precise cuts.
        path = self.paths[name]
        if name not in self.ts_locks:
            return path
        with self.ts_locks[name]:
            st = path.stat()
            key = hashlib.sha256(json.dumps([name,st.st_size,st.st_mtime_ns]).encode()).hexdigest()
            dest = self.cache/f'dvr-{key}.mp4'
            if dest.is_file():
                with self.disk:
                    self.copied[dest] = time.monotonic(), name
                return dest
            stage = self.cache/(secrets.token_hex(12)+'.mp4')
            args = ['-fflags','+genpts','-i',self.readable(name),'-map','0:v:0','-c:v','copy',
                    '-abort_on','empty_output','-movflags','+faststart']
            if self.video_info(name)[2]=='hevc':
                args += ['-tag:v','hvc1']
            with self.room(name, prefetch):
                try:
                    # A DVR microphone can start slightly earlier than video.
                    # Place the first image at zero, like the motion scanner.
                    audio = re.search(r'Audio:\s*(\w+)',self.header(name))
                    if audio:
                        try:
                            audio_codec = 'copy' if audio[1]=='aac' else 'aac'
                            self.run([*args,'-map','0:a:0','-c:a',audio_codec,
                                      '-bsf:v','setts=pts=PTS-STARTPTS:dts=DTS-STARTPTS',stage])
                        except ValueError:
                            # Some recorders use audio that MP4 cannot carry.
                            self.run([*args,'-an',stage])
                    else:
                        self.run([*args,'-an',stage])
                    os.replace(stage,dest)
                finally:
                    stage.unlink(missing_ok=True)
            with self.disk:
                self.copied[dest] = time.monotonic(), name
            return dest

    def probe(self, path):
        result = processes.run([self.ffmpeg,'-nostdin','-hide_banner','-i',str(path)],capture_output=True)
        return result.stderr.decode(errors='replace')

    def header(self, name):
        # The bundled imageio-ffmpeg installation may have no ffprobe binary.
        stat = self.paths[name].stat()
        stamp = stat.st_size, stat.st_mtime_ns
        cached = self.headers.get(name)
        if not cached or cached[0] != stamp:
            cached = stamp, self.probe(self.readable(name))
            self.headers[name] = cached
        return cached[1]

    def duration(self, name):
        pattern = r'Duration:\s*(\d+):(\d+):([\d.]+)'
        match = re.search(pattern,self.header(name))
        if name in self.ts_locks and (not match or not any(map(float,match.groups()))):
            # Missing duration on a readable TS, e.g. after a recording
            # was interrupted. The indexed container has a sample table.
            match = re.search(pattern,self.probe(self.indexed_source(name)))
        if not match:
            raise ValueError(f'Cannot read the duration of {name}.')
        h, m, seconds = map(float, match.groups())
        return h * 3600 + m * 60 + seconds

    def video_info(self, name):
        info = self.header(name)
        stream = re.search(r'^\s*Stream #\d+:\d+[^\n]*?Video:\s*(\w+)[^\n]*?\b([1-9]\d*)x([1-9]\d*)\b', info, re.M)
        if not stream:
            raise ValueError(f'Cannot read video dimensions for {name}. Check this file and reopen the folder.')
        width, height = int(stream[2]), int(stream[3])
        if min(width, height) < 2:
            raise ValueError(f'Invalid video dimensions for {name}.')
        details = re.split(r'\n\s*Stream #', info[stream.end():], maxsplit=1)[0]
        rotation = re.search(r'(?:rotation of |rotate\s*:\s*)(-?[\d.]+)', details, re.I)
        if rotation and round(float(rotation[1])) % 180 == 90:
            width, height = height, width
        return width, height, stream[1]

    def video_shape(self, name):
        """Display aspect, frame rate and color matrix from the file header."""
        width, height, _ = self.video_info(name)
        line = next(l for l in self.header(name).splitlines() if 'Stream #' in l and 'Video:' in l)
        display = width/height
        dar = re.search(r'DAR (\d+):(\d+)', line)
        if dar and int(dar[1]) and int(dar[2]):
            display = int(dar[1])/int(dar[2])
            size = re.search(r'\b([1-9]\d*)x([1-9]\d*)\b', line)
            if int(size[1]) != width:  # Rotated by 90 degrees
                display = 1/display
        rate = re.search(r'([\d.]+) fps', line) or re.search(r'([\d.]+) tbr', line)
        if re.search('bt470bg|smpte170m|bt601', line):
            matrix = 'bt601'
        else:
            matrix = 'bt709' if 'bt709' in line or min(width, height) >= 720 else 'bt601'
        return display, float(rate[1]) if rate else FPS, matrix

    def listen(self, name):
        """Hits, tempo and drops of a track. None when it cannot be read."""
        stamp = self.source_id(name)
        # The Music step and a build can ask for the same track at once.
        with self.music_lock:
            if self.tracks.get(name, (None,))[0] != stamp:
                found = analysis_cache.load_music(self.document, name, stamp)
                if not found:
                    self.step('Listening to the music')
                    try:
                        found = levels(self.ffmpeg, self.paths[name])
                    except (OSError, ValueError):
                        found = None
                    if found:
                        analysis_cache.store_music(self.document, name, stamp, found)
                self.tracks[name] = stamp, Music(*found) if found else None
            return self.tracks[name][1]

    def weigh(self, data, follow=True):
        """The accents, with the strength of the track at each one, from 1 to 5."""
        times = accent_times(data)
        heard = self.listen(data['music']) if times and follow else None
        parts = corrected(heard.sections, data.get('energy',{}).get('levels',[])) if heard else ()
        return [dict(t=t, rating=heard.weight(t, parts) if heard else 3) for t in times]

    def music_view(self, name):
        """What the Music step draws. Times in seconds."""
        if not any(m['name'] == name and m['kind'] == 'audio' for m in self.media):
            raise ValueError('Choose a track of this project.')
        heard = self.listen(name)
        if not heard:
            raise ValueError(f'Cannot listen to {Path(name).name}.')
        # A point every tenth of a second is enough on screen.
        volume = [round(max(heard.volume[i:i+10]), 3) for i in range(0, len(heard.volume), 10)]
        return dict(length=heard.length, tempo=heard.tempo, volume=volume, curve=[round(v, 3) for v in heard.curve],
                    sections=heard.sections, drops=heard.drops, bass=heard.moments, levels=LEVELS,
                    hits=[(t, strength, bass) for (t, strength), bass in zip(heard.hits, heard.bass)],
                    paces={k:pace[0] for k,pace in PACES.items() if pace}, stretch=[round(stretch(k/100), 3) for k in range(101)])

    def find_borders(self, name):
        stamp = self.source_id(name)
        with self.border_locks[name]:
            if name in self.borders and self.borders[name][0] == stamp:
                return self.borders[name][1]
            found = analysis_cache.load_borders(self.document, name, stamp)
            if found:
                self.borders[name] = stamp, found
                return found
            width, height, _ = self.video_info(name)
            seconds = self.duration(name)
            def sample(i):
                # Key frames only: fast, never a picture with missing references,
                # and no need to index a transport stream first.
                result = processes.run([self.ffmpeg, '-nostdin', '-v', 'error',
                    '-ss', str((i+.5)*seconds/framing.SAMPLES), '-noaccurate_seek', '-skip_frame', 'nokey',
                    '-i', self.readable(name), '-filter_complex', '[0:v:0]'+framing.border_filter(width, height),
                    '-an', '-frames:v', '1', '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1'],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                return result.stdout
            with ThreadPoolExecutor(4) as pool:
                profiles = [p for p in pool.map(sample, range(framing.SAMPLES))
                            if len(p) == 32*max(width, height)]
            found = framing.find_borders(profiles, width, height)
            self.borders[name] = stamp, found
            analysis_cache.store_borders(self.document, name, stamp, found)
            return found

    def picture(self, name, setting=None):
        if name not in self.scan_locks:
            raise ValueError('Choose a video from this folder.')
        width, height, _ = self.video_info(name)
        return framing.picture(width, height, self.video_shape(name)[0], self.find_borders(name), setting)

    def picture_check(self, data):
        """A still in the chosen format, so a stretched circle is easy to spot."""
        name = data['name']
        pic = self.picture(name, data.get('setting'))
        offset = self.frame(name, data.get('t', 0), VIDEO)[0]
        source, seek, start_at, _ = self.cut_input(name, offset)
        height = 270
        width = framing.even(height*pic['ratio'])
        vf = 'setpts=PTS-STARTPTS,' if not start_at else ''
        vf += (f'fps={FPS}:start_time=0:round=up,trim=start_frame={offset-seek*FPS},'
               f'{framing.cover(pic, width, height, self.video_shape(name)[2])}')
        still = processes.run([self.ffmpeg, '-nostdin', '-v', 'error', *map(str, start_at), '-i', str(source),
            '-map', '0:v:0', '-an', '-vf', vf, '-frames:v', '1', '-c:v', 'mjpeg', '-q:v', '4',
            '-strict', 'unofficial', '-f', 'image2pipe', 'pipe:1'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
        return dict(pic, image='data:image/jpeg;base64,'+base64.b64encode(still).decode() if still else '')

    def output_size(self):
        if not self.reference:
            raise ValueError('Open a folder with at least one video.')
        return self.video_info(self.reference)[:2]

    def proxy_path(self, index, version=3):
        """Where a playback copy goes. Since 0.23 all edits share those of a flight.

        Version 2 is a copy beside one project, version 1 a small one from before 0.22.
        """
        item = self.media[index]
        suffix = '.m4a' if item['kind']=='audio' else '.mp4'
        if self.document or self.shared:
            if version == 3 and item['kind']=='video':
                flight = library.safely(library.identify, self.paths[item['name']])
                if flight:
                    return library.copy_place(flight)
        if self.document:
            version = min(version, 2)
            dest = self.document.proxy(self.paths[item['name']],suffix,version)
            if dest.is_symlink():
                raise ValueError('Unexpected playback copy link.')
            return dest
        return self.cache/f'proxy-{index}{suffix}'

    def playable(self, index):
        """The best copy there is: the small ones made before 0.22 still help."""
        options = [self.proxy_path(index, version) for version in (3, 2, 1)]
        return next((dest for dest in options if dest.is_file()), options[-1])

    def copies(self):
        found = {}
        for i,m in enumerate(self.media):
            if m['name'] in self.paths and self.playable(i).is_file():
                name = f'proxy-{i}'+('.m4a' if m['kind']=='audio' else '.mp4')
                found[i] = name if self.good_copy(i) else name+'?old'
        return found

    def good_copy(self, index):
        return self.proxy_path(index).is_file() or self.proxy_path(index, 2).is_file()

    def share_copies(self):
        """Give the copies kept beside this project to every edit."""
        for i,m in enumerate(self.media):
            if m['kind'] == 'video' and m['name'] in self.paths:
                own, shared = self.proxy_path(i, 2), self.proxy_path(i)
                if own != shared and own.is_file():
                    try:
                        if shared.is_file():
                            own.unlink()
                        else:
                            shared.parent.mkdir(parents=True, exist_ok=True)
                            os.replace(own, shared)
                    except OSError:
                        pass  # On another disk, or in use. It still plays from there.

    def adopt_copies(self, before):
        """Move the copies made while the project had no folder into it."""
        for i,path in before.items():
            if path.is_file() and path != self.proxy_path(i):
                self.settle(path, self.proxy_path(i))

    @staticmethod
    def settle(stage, dest):
        """Give a finished copy its name, even on another disk."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        if stage.parent != dest.parent:
            near = dest.with_name(secrets.token_hex(12)+dest.suffix)
            shutil.move(stage, near)
            stage = near
        os.replace(stage, dest)

    def copy_options(self, name):
        """Decoder options, then the options that make a playback copy.

        540 lines are enough to judge a flight, and 30 pictures per second are
        those of the edit. A key frame every second keeps seeking quick.
        """
        width, height, codec = self.video_info(name)
        decoder = ['-lowres:v', '1'] if codec == 'mjpeg' and max(width, height) >= 1920 else []
        vf = (f"fps={FPS}:round=up,"
              "scale='max(2,2*trunc(min(960,min(iw,540*dar))/2))':"
              "'max(2,2*trunc(min(540,min(iw/dar,960/dar))/2))':flags=fast_bilinear,setsar=1")
        if name in self.ts_locks:
            vf = 'setpts=PTS-STARTPTS,'+vf
        return decoder, ['-map', '0:v:0', '-an', '-vf', vf, '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                         '-preset', 'superfast', '-crf', '30', '-threads', '2', '-g', str(FPS)]

    def check_room(self, name):
        """Refuse a copy that would fill the disk."""
        need = min(self.paths[name].stat().st_size, COPY_RATE*self.duration(name))
        folder = self.proxy_path(self.index(name)).parent
        folder.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(folder).free
        if free < need+SPARE:
            raise NoSpace(f'Not enough disk space for a playback copy. Free about {math.ceil((need+SPARE-free)/1024**3)} GB, then try again.')

    def index(self, name):
        return next(i for i,m in enumerate(self.media) if m['name'] == name)

    def has_copy(self, name):
        return self.good_copy(self.index(name))

    def store_copy(self, name, stage):
        """Keep a finished copy, in place of the small one of an older version."""
        with self.proxy_lock:
            index = self.index(name)
            if name not in self.paths or not stage.is_file() or not stage.stat().st_size:
                raise ValueError(f'No playback frames for {name}.')
            self.settle(stage, self.proxy_path(index))
            if self.document:
                try:
                    self.proxy_path(index, 1).unlink(missing_ok=True)
                except OSError:
                    pass  # Still in the player. Small enough to stay.

    def playback_copy(self, index):
        if type(index) is not int or not 0 <= index < len(self.media):
            raise ValueError('Unknown media file.')
        item = self.media[index]
        name = item['name']
        if name not in self.paths:
            raise ValueError(f'{name} is no longer in the folder.')
        url = f'proxy-{index}{self.proxy_path(index).suffix}'
        if item['kind'] == 'audio':
            with self.proxy_lock:
                dest = self.proxy_path(index)
                if not dest.is_file():
                    self.make_copy(name, ['-vn', '-c:a', 'aac'], dest)
            return url
        with self.turns:
            if not self.has_copy(name):
                self.check_room(name)
                try:
                    # A flight that was never analysed gets both at once.
                    self.scan_motion(name, copy=True)
                except (OSError, ValueError):
                    pass  # The copy may still work, and the scan reports its own error.
            with self.copy_locks[name]:
                if not self.has_copy(name):
                    decoder, options = self.copy_options(name)
                    try:
                        self.make_copy(name, options, None, decoder)
                    except ValueError:
                        if not decoder:
                            raise
                        self.make_copy(name, options, None)
        return url

    def make_copy(self, name, options, dest, decoder=(), background=False):
        """Encode a playback copy. Without dest, it is the copy of a video."""
        stage = self.cache/(secrets.token_hex(12)+(dest.suffix if dest else '.mp4'))
        frames = max(1, self.duration(name)*FPS) if not dest else 1
        try:
            self.run([*decoder, '-i', self.readable(name), *options, stage], background=background,
                     report=None if dest else lambda done: self.scanning.update({name:min(1, done/frames)}))
            if dest:
                self.settle(stage, dest)
            else:
                self.store_copy(name, stage)
        finally:
            self.scanning.pop(name, None)
            stage.unlink(missing_ok=True)

    def remove(self, name):
        """Send a flight to the Recycle Bin and forget it."""
        if name not in self.scan_locks or name not in self.paths:
            raise ValueError('Choose a video from this folder.')
        if self.root == DEMOS or DEMOS in self.root.parents:
            raise ValueError('The demo footage stays in place.')
        if sum(m['kind'] == 'video' and m['name'] in self.paths for m in self.media) < 2:
            raise ValueError('This is the only flight of the project. It stays in place.')
        index, path = self.index(name), self.paths[name]
        made = [self.proxy_path(index, version) for version in (2, 1)] + [d for d,(_, n) in self.copied.items() if n == name]
        if self.document:
            made.append(analysis_cache.location(self.document, name))
        for attempt in range(6):
            # A scan that was stopped may start again once, without its copy.
            processes.release(path)
            try:
                trash.recycle(path)
                break
            except OSError:
                if attempt == 5 or not path.exists():
                    raise
                time.sleep(.3)
        # The numbers of the other files must not change under the page.
        del self.paths[name]
        self.links.pop(name, None)
        if self.document:
            trash.record(subfolder(self.document.directory,'.fpv-cut'), name)
        library.safely(library.forget, path)
        with self.disk:
            self.copied = {d:v for d,v in self.copied.items() if v[1] != name}
        # The library removes the shared copy, unless the same recording is also elsewhere.
        for file in made:
            try:
                file.unlink(missing_ok=True)
            except OSError:
                pass  # Still in the player. Only a copy.
        self.motion.pop(name, None)
        self.reference = next(m['name'] for m in self.media if m['kind']=='video' and m['name'] in self.paths)
        self.plan_key = self.review_base = self.review_prefix = self.short_batch = None
        return dict(name=name)

    def flights(self):
        """Every flight that is still there."""
        return [name for name in self.scan_locks if name in self.paths]

    def frame(self, name, t, extensions):
        if name not in self.paths or self.paths[name].suffix.lower() not in extensions:
            raise ValueError('File missing from the selected folder.')
        if not isinstance(t, (int, float)) or not math.isfinite(t) or not 0 <= t < self.duration(name):
            raise ValueError(f'Marker outside the duration of {name}.')
        end = math.floor(self.duration(name) * FPS)
        if end < 1:
            raise ValueError('File is shorter than one frame.')
        return min(end - 1, round(t * FPS)), end

    def source_id(self, name):
        return '{}-{}'.format(*filedates.stamp(self.paths[name]))

    def scan_motion(self, name, force=False, copy=False, background=False):
        """The movement of a flight. With copy, also make its playback copy on the way."""
        if name not in self.scan_locks:
            raise ValueError('Choose a video from this folder.')
        path = self.paths[name]
        with self.scan_locks[name]:
            stamp = filedates.stamp(path)
            if not force and name in self.motion and self.motion[name][0] == stamp:
                return self.motion[name][1]
            # A damaged file can take minutes to fail. Try again on demand only.
            if not force and self.unreadable.get(name, (None,))[0] == stamp:
                raise ValueError(self.unreadable[name][1])
            track = None if force else self.load_scan(name, stamp)
            status = 'Loaded from disk'
            if track is None:
                w, _, codec = self.video_info(name)
                end = math.floor(self.duration(name) * FPS)
                stage = self.cache/(secrets.token_hex(12)+'.mp4')
                # Motion JPEG is read at another size for each purpose.
                both = copy and codec != 'mjpeg' and not self.has_copy(name)
                try:
                    if both and background:
                        self.check_room(name)
                except OSError:
                    both = False
                try:
                    track = scan(self.ffmpeg, self.readable(name), end, w>=640 and codec=='mjpeg',
                                 lambda frames: self.scanning.update({name:min(1, frames/max(1, end))}),
                                 [*self.copy_options(name)[1], stage] if both else (), background)
                    if both:
                        try:
                            self.store_copy(name, stage)
                        except (OSError, ValueError):
                            pass  # Tried again on its own.
                except ValueError as err:
                    self.unreadable[name] = stamp, str(err)
                    raise
                finally:
                    self.scanning.pop(name, None)
                    stage.unlink(missing_ok=True)
                status = 'Saved to disk' if self.store_scan(name,stamp,track) else 'In memory'
            self.scan_status[name] = status
            self.motion[name] = stamp, track
            self.unreadable.pop(name, None)
            self.plan_key = self.review_base = self.review_prefix = self.short_batch = None
            if force:
                self.plans = plan_store.empty()
            return track

    def flight_id(self, name):
        """This flight in the library. None for the demos."""
        if DEMOS in self.paths[name].parents:
            return None
        return library.safely(library.identify, self.paths[name])

    def load_scan(self, name, stamp):
        """An analysis made before, in this project or in any other one."""
        flight, track = self.flight_id(name), analysis_cache.load(self.document, name, stamp)
        if flight and track and not library.analysis_place(flight).is_file():
            library.safely(library.store_analysis, flight, track)
        elif flight and not track:
            track = library.safely(library.load_analysis, flight)
            if track:
                analysis_cache.store(self.document, name, stamp, track)
        return track

    def store_scan(self, name, stamp, track):
        flight = self.flight_id(name)
        shared = flight and library.safely(library.store_analysis, flight, track)
        return analysis_cache.store(self.document, name, stamp, track) or shared

    def scan_flight(self, name, copy):
        """What the page asks for on its own: never in the way of anything else."""
        track = self.scan_motion(name, copy=copy, background=True)
        # The analysis may come from the disk, without a copy beside it.
        if copy and not self.playable(self.index(name)).is_file():
            try:
                with self.copy_locks[name]:
                    if not self.has_copy(name):
                        self.check_room(name)
                        self.make_copy(name, self.copy_options(name)[1], None, background=True)
            except (OSError, ValueError):
                pass  # Opening the flight tries again and tells why.
        return track

    def record(self, data):
        """Tell the library about this project, as opened or saved."""
        if self.document and self.document.path.suffix.lower() == '.fpv':
            paths = {name:self.paths[name] for name in self.flights()}
            library.safely(library.learn, self.document.path,
                           dict(data, plans=self.plans, sources=self.sources(), picked=self.picked), self.root, paths)

    def library_state(self):
        """The moments and decisions of the library about these flights."""
        return library.session_state({name:self.paths[name] for name in self.flights()})

    def keep_sorted(self, data):
        """Save a session that is being sorted, straight into the library."""
        if not self.sorting:
            raise ValueError('Open this session from the library.')
        state = validate(data, self.media)
        marks = [c.get('mark') for c in state['clips']]
        if not all(marks) or len(set(marks)) != len(marks):
            raise ValueError('Invalid moments.')
        library.keep_session({name:self.paths[name] for name in self.flights()}, self.known, state)
        self.known = self.saved = state

    def store_scans(self):
        for name in list(self.motion):
            with self.scan_locks[name]:
                stamp, track = self.motion[name]
                if analysis_cache.store(self.document,name,stamp,track):
                    self.scan_status[name] = 'Saved to disk'

    def plan(self, data):
        clips, draw = data['clips'], data.get('draw',0)
        beats = [dict(t=t) for t in accent_times(data)]
        check_energy(data.get('energy',{}))
        mode = data.get('mode','adaptive')
        if mode not in ('adaptive','classic'):
            raise ValueError('Unknown editing mode.')
        marked = {c['name'] for c in clips}
        names, quiet = self.scope(data) if mode=='adaptive' else (sorted(marked), set())
        stamps = []
        for name in names+[data['music']]:
            if name not in self.paths:
                raise ValueError('File missing from the selected folder.')
            stamps.append((name,self.source_id(name)))
        rows = rejected_rows(data)
        # 0.13 API clients can still submit a direct list of blocked ranges.
        legacy = data.get('reviewExclusions', []) if mode=='adaptive' else []
        fixed = data.get('reviewPairs') if legacy else None
        base = json.dumps([mode,clips,beats,data['music'],stamps,legacy,fixed,data.get('excludeCrashes',False),draw,data.get('energy',{}).get('levels',[]),*([sorted(quiet)] if quiet else [])],sort_keys=True)
        key = json.dumps([base,rows])
        if key == self.plan_key:
            return self.last_plan
        stored_key = plan_store.fingerprint(base)
        saved = plan_store.find(self.plans,'long',stored_key) if mode=='adaptive' else None
        if saved:
            saved = self.revive_long(saved,clips,rows,data)
        if saved and saved['rows']==rows:
            self.plan_key, self.last_plan = key, saved['plan']
            return saved['plan']
        self.open_sources(marked | {data['music']})
        points = [self.frame(c['name'], c['t'], VIDEO) for c in clips]
        anchors = [self.frame(data['music'], b['t'], AUDIO)[0] for b in beats]
        if len(set(anchors)) != len(anchors):
            raise ValueError('Two music accents fall on the same frame.')
        beats = self.weigh(data)
        music_end = math.floor(self.duration(data['music']) * FPS)
        initial = list(legacy)
        if data.get('excludeCrashes'):
            for clip, point in zip(clips,points):
                if any(t.casefold()=='crash' for t in clip.get('tags',[])):
                    initial.append([clip['name'],*window(clip,point)])
        blocked = exclusions(initial, self.paths)
        if mode=='adaptive':
            tracks, skipped = {}, []
            for i,name in enumerate(names):
                self.step('Loading motion analysis',i,len(names))
                try:
                    tracks[name] = self.scan_motion(name)
                except (OSError,ValueError):
                    if name in marked:
                        raise
                    skipped.append(name)
            self.step('Matching tricks with the music')
            def prepare():
                filtered = {n:filtered_track(t,blocked.get(n)) for n,t in tracks.items()}
                engine = Adaptive(clips,beats,points,anchors,music_end,filtered,draw,quiet)
                for i,(frame,_) in enumerate(points):
                    if any(a<=frame<b for a,b in blocked.get(clips[i]['name'],())):
                        engine.excluded[i] = 'Excluded range or crash'
                return engine
            def rebuild(pairs):
                engine = prepare()
                if not engine.candidates:
                    message = ('No synced footage left. Review exclusions and crash settings.' if blocked
                               else 'No moving synced moment found. Mark an active passage or switch to Classic.')
                    return engine, dict(pairs=[],frames=0,fps=FPS,excluded=engine.excluded,error=message)
                if pairs and not any(pair['clip'] in engine.candidates for pair in pairs):
                    pairs = None
                return engine, engine.optimize(pairs)
            def block(items):
                for name,lo,hi in items:
                    exclusions([[name,lo,hi]],self.paths)
                    blocked.setdefault(name,[]).append((lo,hi))

            # A new rejection usually just appends one mask. Replaying all prior
            # repairs is only necessary on undo or a changed base edit.
            # built is the number of rejections known to the engine in use.
            offset = built = 0
            prefix = self.review_prefix
            if prefix and prefix[0]==base and rows[:len(prefix[1])]==prefix[1]:
                _, prior, engine, plan, built = prefix
                offset = len(prior)
                block(prior)
            elif saved and rows[:len(saved['rows'])]==saved['rows']:
                offset, built, plan = len(saved['rows']), saved['built'], saved['plan']
                block(rows[:built])
                engine = prepare()
                block(rows[built:offset])
            elif self.review_base and self.review_base[0]==base:
                _,engine,plan = self.review_base
            elif saved:
                engine,plan = prepare(),saved['first']
                self.review_base = base,engine,plan
            else:
                engine,plan = rebuild(fixed)
                self.review_base = base,engine,plan
            fallback = False
            for i,row in enumerate(rows[offset:],offset):
                self.step('Replacing excluded cuts',i,len(rows))
                block([row])
                fallback = False
                replacement = replace_local(plan,engine,row,blocked)
                if replacement is None:
                    engine,plan = rebuild(plan['pairs'])
                    fallback, built = True, i+1
                else:
                    plan = replacement
            self.review_prefix = base, rows, engine, plan, built
            plan = dict(plan, rebuilt=fallback, skipped=skipped, flightCount=len(set(tracks)-quiet))
            if not plan['error']:
                verify_ranges(plan['segments'], blocked)
                if reused_frames(plan['segments']):
                    raise ValueError('Repeated footage detected. Adjust the markers before exporting.')
                plan['additions'] = review_ranges(plan, engine.windows)
                plan['reviewId'] = hashlib.sha256(key.encode()).hexdigest()
            plan['staticFrames'] = sum(t.static_frames for t in tracks.values())
            first = self.review_base[2] if self.review_base and self.review_base[0]==base else saved and saved['first']
            if first and not legacy and not plan['error'] and not first['error']:
                plan_store.put(self.plans,'long',stored_key,rows=rows,built=built,first=first,plan=plan)
                plan_store.store(self.document,self.plans)
        else:
            plan = Placement(clips, beats, points, anchors, music_end, draw).optimize()
            if not plan['error']:
                try:
                    verify_ranges(plan['segments'], exclusions(initial+rows,self.paths))
                except ValueError:
                    plan['error'] = 'Classic overlaps an exclusion or crash. Adjust In / Out or use Adaptive.'
        plan['mode'] = mode
        self.plan_key, self.last_plan = key, plan
        return plan

    def revive_long(self, entry, clips, rows, data):
        """A stored edit, checked again against every exclusion."""
        first, plan = (plan_store.revive(entry.get(k),clips,self.paths) for k in ('first','plan'))
        done, built = entry.get('rows'), entry.get('built')
        if not first or not plan or not isinstance(done,list) or type(built) is not int or not 0<=built<=len(done):
            return None
        masks = list(done)
        if data.get('excludeCrashes'):
            # Without opening the footage, its length is unknown: mask more.
            for c in clips:
                if any(t.casefold()=='crash' for t in c.get('tags',[])):
                    masks.append([c['name'],*window(c,(round(c['t']*FPS),2**40))])
        try:
            verify_ranges(plan['segments'],exclusions(masks,self.paths))
        except ValueError:
            return None
        return dict(rows=done,built=built,first=first,plan=plan)

    def open_sources(self, names):
        """Read several file headers at once: each one starts FFmpeg."""
        names = sorted(n for n in names if n in self.paths)
        done = 0
        def read(name):
            nonlocal done
            try:
                self.duration(name)
            except (OSError,ValueError):
                pass  # Reported with its context by the caller.
            done += 1
            self.step('Reading the files',done,len(names))
        self.step('Reading the files',0,len(names))
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(read,names))

    def plan_shorts(self, data):
        """The shorts on screen: the drafts, or a round of their review."""
        review = data.get('review') or {}
        verdicts.check_review(review)
        check_options(data.get('shortOptions',{}))
        if review.get('active'):
            return self.review_round(data, review['rounds'][review['active']-1])
        clips = data['clips']
        beats, draw = accent_times(data), data.get('draw',0)
        options = {k:v for k,v in data.get('shortOptions',{}).items()
                   if k not in LOOK}
        paced = PACES[options.get('pace',1)]
        if not clips or not beats and not paced:
            raise ValueError('Mark flight moments and music accents first.')
        names, quiet = self.scope(data if paced else dict(data, allFlights=False))
        music = data['music']
        # What an earlier review judged bad stays out of new drafts.
        avoid = [row for row in review.get('avoid',[]) if row[0] in self.paths]
        blocked = exclusions(rejected_rows(data)+avoid,self.paths)
        check_energy(data.get('energy',{}))
        energy = data.get('energy',{}).get('levels',[])
        digest = plan_store.fingerprint(clips,beats,options,self.stamps(names+[music,self.reference]),blocked,energy,draw,*([sorted(quiet)] if quiet else []))
        if data.get('batchId') and data['batchId'] != digest:
            raise ValueError('The footage or settings changed. Build the shorts again.')
        engine = None
        def shorts():
            nonlocal engine
            if not engine:
                engine = self.shorts_engine(data,blocked)
            return engine
        batch = self.short_batch
        if not batch or batch['id']!=digest:
            batch = self.revive_shorts(plan_store.find(self.plans,'shorts',digest),clips,blocked)
            if not batch:
                batch = shorts().build()
                for plan in batch['plans']:
                    self.verify_short(plan,blocked)
                    plan['key'] = vertical.plan_key(plan)
                plan_store.put(self.plans,'shorts',digest,batch=batch)
                plan_store.store(self.document,self.plans)
            heard = self.listen(music) if paced else None
            batch = dict(batch,id=digest,tempo=heard and heard.tempo)
            self.short_batch, self.short_edits = batch, {}
        # Edits belong to one short and never move the others.
        plans = list(batch['plans'])
        for number,plan in enumerate(plans):
            edit = data.get('compositions',{}).get(plan['key'],{})
            change = {k:edit[k] for k in ('opening','structure','swaps') if edit.get(k)}
            if not change and not edit.get('shifts'):
                continue
            vertical.check_compositions({plan['key']:edit})
            stamp = plan['key']+json.dumps(change,sort_keys=True)
            if change and stamp not in self.short_edits:
                opening = change.get('opening')
                index = opening and next((i for i,c in enumerate(clips) if c['name']==opening['name']
                                          and round(c['t']*FPS)==round(opening['t']*FPS)),-1)
                revised = shorts().revise(batch['plans'],number,index,change.get('structure'),change.get('swaps',()))
                self.verify_short(revised,blocked)
                self.short_edits[stamp] = dict(revised,key=plan['key'])
            plans[number] = self.shifted(self.short_edits.get(stamp,plan),edit.get('shifts',()),blocked)
        return dict(batch,plans=[dict(plan,variant=first) for plan,first in zip(plans,variants(plans))])

    def shifted(self, plan, rows, blocked):
        """A draft with its passages moved by hand, named by where they were."""
        places = {tuple(s):k for k,s in enumerate(plan['segments'])}
        moved = plan
        try:
            for name,start,size,by in rows:
                if (name,start,size) in places:
                    moved = improve.shift(moved,places[name,start,size],by,self.end_of(name))
            if moved is not plan:
                self.verify_short(moved,blocked)
        except ValueError:
            # Another opening or another exclusion took the room.
            return dict(plan,warnings=['The shots you moved by hand no longer fit here and are back in their first place',*plan['warnings']])
        return moved

    def end_of(self, name):
        return math.floor(self.duration(name)*FPS)

    def shift_shot(self, data):
        """One shot a little earlier or later in its flight. Music and cuts stay."""
        batch, index = self.plan_shorts(data), data.get('index')
        if type(index) is not int or not 0 <= index < len(batch['plans']):
            raise ValueError('Choose a short first.')
        old, k, by = batch['plans'][index], data.get('shot'), data.get('by')
        blocked = exclusions(rejected_rows(data),self.paths)
        if type(k) is not int or not 0 <= k < len(old['segments']):
            raise ValueError('Choose a shot of this short.')
        name, start, size = old['segments'][k]
        plan = improve.shift(old,k,by,self.end_of(name))
        try:
            self.verify_short(plan,blocked)
        except ValueError:
            raise ValueError('This shot cannot go any further: what comes next is excluded, or already in this short.')
        if batch.get('round'):
            # A round is kept as it is shown, so its new sequence gets a new name.
            plan['key'] = vertical.plan_key(plan)
            plan['warnings'] = [w for w in plan['warnings'] if w != EXCLUDED]
            plan.pop('variant',None)
            plans = [*batch['plans'][:index],plan,*batch['plans'][index+1:]]
            return dict(plan=plan,id=self.round_id(plans,data['music'],blocked))
        # Rows that no longer fit were left out of the plan on screen.
        kept = data.get('compositions',{}).get(old['key'],{}).get('shifts',[]) if any(moves.shifts(old)) else []
        rows = {tuple(row[:3]):row[3] for row in kept}
        # Both ends of a loop move together: one row is enough for the two.
        first = name, start-moves.shifts(old)[k], size
        rows[first] = rows.get(first,0)+by
        return dict(plan=plan,id=batch['id'],shifts=[[*place,n] for place,n in rows.items() if n])

    def round_id(self, plans, music, blocked):
        names = {name for plan in plans for name,_,_ in plan['segments']}
        return plan_store.fingerprint('round',[plan['key'] for plan in plans],self.stamps([*sorted(names),music]),blocked)

    def stamps(self, names):
        for name in names:
            if name not in self.paths:
                raise ValueError('File missing from the selected folder.')
        return [(name,*filedates.stamp(self.paths[name])) for name in names]

    def shorts_engine(self, data, blocked, strict=True):
        clips, beats, music = data['clips'], accent_times(data), data['music']
        options = {k:v for k,v in data.get('shortOptions',{}).items() if k not in LOOK}
        paced = PACES[options.get('pace',1)]
        marked = {c['name'] for c in clips}
        # Quick cuts need more footage than the marked flights may hold.
        names, quiet = self.scope(data if paced else dict(data, allFlights=False))
        self.stamps([*names,music])
        self.open_sources({*marked,music})
        points = [self.frame(c['name'],c['t'],VIDEO) for c in clips]
        anchors = [self.frame(music,t,AUDIO)[0] for t in beats]
        end = math.floor(self.duration(music)*FPS)
        tracks = {}
        for i,name in enumerate(names):
            self.step('Loading motion analysis',i,len(names))
            try:
                tracks[name] = self.scan_motion(name)
            except (OSError,ValueError):
                if name in marked:
                    raise
        heard = self.listen(music) if paced else None
        self.step('Building the shorts')
        return Shorts(clips,points,self.weigh(data,options.get('follow',True)),anchors,end,tracks,options,blocked,heard,
                      data.get('energy',{}).get('levels',[]),data.get('draw',0),quiet,strict)

    def review_round(self, data, chosen):
        """Shorts kept in the project by a review. No setting can change them."""
        clips, blocked = data['clips'], exclusions(rejected_rows(data),self.paths)
        plans = []
        if chosen['music'] != data['music']:
            raise ValueError(f"This round was cut on {Path(chosen['music']).name}. Choose that track again in 02 Music, or go back to the drafts.")
        for number,kept in enumerate(chosen['before' if data.get('before') else 'plans']):
            plan = improve.recall(kept,clips,self.paths)
            if not plan or kept.get('check',kept['key']) != vertical.plan_key(plan):
                raise ValueError(f'Short {number+1:02d} of this round uses footage that is no longer in this edit. Choose another round.')
            try:
                self.verify_short(plan,blocked)
            except ValueError:
                plan['warnings'] = [EXCLUDED,*plan['warnings']]
            plans.append(plan)
        digest = self.round_id(plans,data['music'],blocked)
        if data.get('batchId') and data['batchId'] != digest:
            raise ValueError('The footage or settings changed. Open Review again.')
        return dict(id=digest,plans=[dict(plan,variant=None) for plan in plans],excluded={},missing=None,
                    tempo=None,round=data['review']['active'])

    def improve_shorts(self, data):
        """The next round of a review: the favourites, with better footage."""
        batch, review = self.plan_shorts(data), data['review']
        liked = [plan for plan in batch['plans'] if plan['key'] in review.get('favourites',[])]
        if not 1 <= len(liked) <= verdicts.FAVOURITES:
            raise ValueError('Choose one or two favourite shorts first.')
        if len(review.get('rounds',[])) >= verdicts.ROUNDS:
            raise ValueError(f'A review has at most {verdicts.ROUNDS} rounds.')
        clips = data['clips']
        judged = [v for v in review.get('verdicts',[]) if v['name'] in self.paths]
        blocked = exclusions(rejected_rows(data),self.paths)
        bad = [list(row) for row in improve.disliked(judged)]
        engine = self.shorts_engine(data,exclusions(rejected_rows(data)+bad,self.paths),strict=False)
        for plan in batch['plans']:
            engine.count_plan(plan)
        work, before, plans = improve.Round(engine,clips,judged,blocked), [], []
        for i,plan in enumerate(liked):
            before.append(improve.keep(plan,clips))
            others = [s for other in [*plans,*liked[i+1:]] for s in moves.sources(other)]
            better = work.improve(before[i],others)
            better['key'] = vertical.plan_key(better)
            # Cuts replaced by hand leave the key of a draft as it was.
            before[i]['check'] = vertical.plan_key(before[i])
            self.verify_short(better,{} if work.missing else blocked)
            plans.append(better)
        if not any(any(plan['fresh']) for plan in plans):
            raise ValueError('No other footage fits the shots that are not super yet. Mark more moments, or allow other flights in 03 Edit.' if work.missing or work.alone else
                             'Nothing to change yet. Every shot you judged is super.')
        for plan in before:
            plan.pop('variant',None)
        return dict(plans=plans,before=before,music=data['music'])

    def restore_shot(self, data):
        """The round on screen, with one of its new shots given back to the earlier one."""
        review = data.get('review') or {}
        if not review.get('active'):
            raise ValueError('Open a round of the review first.')
        now = self.plan_shorts(data)['plans']
        old = self.plan_shorts(dict(data,before=True,batchId=None))['plans']
        index = data.get('index')
        if type(index) is not int or not 0 <= index < len(now):
            raise ValueError('Choose a short of this round.')
        plan = improve.put_back(now[index],old[index],data.get('shot'),data['clips'])
        try:
            self.verify_short(plan,exclusions(rejected_rows(data),self.paths))
        except ValueError:
            raise ValueError('The earlier shot cannot come back: its footage is excluded, or already in another place of this short.')
        plan['key'] = vertical.plan_key(plan)
        plan.pop('variant',None)
        return dict(plan=plan)

    def exported_plans(self, data, plans):
        """Which shorts of a batch to export, by position."""
        vertical.check_compositions(data.get('compositions', {}))
        return [i for i,plan in enumerate(plans)
                if not data.get('compositions', {}).get(plan['key'], {}).get('skip')]

    def episode(self, data, plans, index):
        """Episodes follow each other, without a gap for the shorts left out."""
        return sum(i < index for i in self.exported_plans(data, plans))

    def verify_short(self, plan, blocked):
        used = moves.sources(plan)
        verify_ranges(used,blocked)
        if reused_frames(used):
            raise ValueError('Repeated footage detected. Adjust the markers before exporting.')

    def revive_shorts(self, entry, clips, blocked):
        try:
            batch = entry['batch']
            plans = [plan_store.revive(plan,clips,self.paths) for plan in batch['plans']]
            if not plans or None in plans or not isinstance(batch['excluded'],dict):
                return None
            for plan in plans:
                self.verify_short(plan,blocked)
                if plan['key'] != vertical.plan_key(plan):
                    return None
            missing = batch.get('missing')
            return dict(plans=plans,excluded=batch['excluded'],missing=missing if isinstance(missing,str) else None)
        except (KeyError,TypeError,ValueError):
            return None

    def layouts(self, data, plan):
        check_options(data.get('shortOptions', {}))
        vertical.check_compositions(data.get('compositions', {}))
        return vertical.chosen_layouts(data.get('shortOptions', {}),
                                       data.get('compositions', {}).get(plan['key'], {}))

    def compose(self, data, plan, layout=None, number=0):
        """Resolve the look, picture formats and outer shots of one short of a batch."""
        available = self.layouts(data, plan)
        layout = layout or available[0]
        if layout not in available:
            raise ValueError('Tick this layout first.')
        choice = data.get('compositions', {}).get(plan['key'], {})
        options = data.get('shortOptions', {})
        style = dict(contrast=options.get('contrast', True))
        if options.get('zoom', True):
            style['zoom'] = effects.ZOOMS[options.get('zoomLevel', effects.LEVEL)]
        # Where the action lands: FPV Cut's own passages know it, marks tell the rest.
        cuts = [sum(n for _,_,n in plan['segments'][:k]) for k in range(len(plan['segments']))]
        speeds = plan.get('moves') or [None]*len(cuts)
        marks = {i:self.frame(data['clips'][i]['name'], data['clips'][i]['t'], VIDEO)[0] for i in plan['order'] if i is not None}
        places = [move[0] if move else marks[i]+by-start if i is not None else None
                  for move,i,(_,start,_),by in zip(speeds, plan['order'], plan['segments'], moves.shifts(plan))]
        landings = [cut+at for cut,at in zip(cuts, places) if at is not None]
        if options.get('slow', False):
            energies = [None if i is None else ties.level(data['clips'][i], self.scan_motion(data['clips'][i]['name']))
                        for i in plan['order']]
            rates = [self.video_shape(name)[1] for name,_,_ in plan['segments']]
            style['slow'] = effects.slow(plan, places, energies, rates, options.get('slowLevel', effects.LEVEL))

        def look(passages=()):
            return identity.describe(options, choice, plan, number, landings, passages)
        if layout == 'original':
            width, height = self.output_size()
            return dict(effects=style, layout=layout, width=width, height=height, outer=[], passages=[], pictures={}, look=look())
        names = {name for name,_,_ in plan['segments']}
        outer, passages = [], []
        if layout == 'triptych':
            clips = data['clips']
            beats = [(round(b['t']*FPS)-plan['start'], max(3, b['rating'])) for b in self.weigh(data, options.get('follow', True))]
            passages = vertical.switches(plan, marks, beats, [c.get('rating', 3) for c in clips],
                                         vertical.switching(data.get('shortOptions', {}), choice))
            picks = choice.get('picks', {})
            # A flight marked only for its crashes or its weak moments is no
            # better around the main picture than in the middle.
            marked = {}
            for clip in clips:
                if clip.get('rating', 3) >= 3 and not any(t.casefold()=='crash' for t in clip.get('tags', [])):
                    marked.setdefault(clip['name'], []).append(round(clip['t']*FPS))
            sources = sorted(set(marked) | {p['name'] for p in picks.values() if p and p['name'] in self.paths})
            tracks = {name:self.scan_motion(name) for name in sorted(marked)}
            blocked = exclusions(rejected_rows(data), self.paths)
            # Outer shots stay quiet even in a short that includes crashes.
            for clip in clips:
                if any(t.casefold()=='crash' for t in clip.get('tags', [])):
                    lo, hi = window(clip, self.frame(clip['name'], clip['t'], VIDEO))
                    blocked.setdefault(clip['name'], []).append((lo, hi))
            # Half speed is real slow motion from 50 fps up. Slower sources
            # would stutter, so they play at normal speed.
            rates = {name:.5 if self.video_shape(name)[1] >= 49 else 1 for name in sources}
            lengths = {name:math.floor(self.duration(name)*FPS) for name in sources}
            outer = vertical.outer_shots(plan, passages, tracks, rates, blocked, lengths, picks, marked)
            verify_ranges(vertical.outer_ranges(outer), blocked)
            names |= {s['name'] for s in outer if s['name']}
        formats, names = data.get('framing', {}), sorted(names)
        with ThreadPoolExecutor(3) as pool:
            pictures = dict(zip(names, pool.map(lambda name: self.picture(name, formats.get(name)), names)))
        return dict(effects=style, layout=layout, width=vertical.WIDTH, height=vertical.HEIGHT, outer=outer, passages=passages,
                    pictures=pictures, look=look(passages))

    def compose_short(self, data):
        batch = self.plan_shorts(data)
        index = data['index']
        if type(index) is not int or not 0 <= index < len(batch['plans']):
            raise ValueError('Choose a short first.')
        composition = self.compose(data, batch['plans'][index], data.get('layout'), self.episode(data, batch['plans'], index))
        self.prepare_sources(composition['pictures'])
        # Where the slowed tricks land, for the Effects step.
        segments, slow = batch['plans'][index]['segments'], composition['effects'].get('slow', ())
        return dict(composition, slowed=[sum(n for _,_,n in segments[:k])+s[0] for k,s in enumerate(slow) if s])

    def prepare_sources(self, names):
        """Index transport streams while the user looks at the short."""
        def index(name):
            try:
                self.indexed_source(name, prefetch=True)
            except (OSError, ValueError):
                pass  # The preview or export reports the problem.
        for name in names:
            if name in self.ts_locks:
                threading.Thread(target=index, args=(name,), daemon=True).start()

    def short_preview(self, data):
        batch = self.plan_shorts(data)
        index = data['index']
        if type(index) is not int or not 0 <= index < len(batch['plans']):
            raise ValueError('Choose a short to preview.')
        plan = batch['plans'][index]
        composition = self.compose(data, plan, data.get('layout'), self.episode(data, batch['plans'], index))
        names = {name for name,_,_ in plan['segments']} | {s['name'] for s in composition['outer'] if s['name']}
        copies = {}
        for i,m in enumerate(self.media):
            if m['name'] in names:
                path = self.playable(i)
                if path.is_file():
                    copies[m['name']] = path
        key = hashlib.sha256(json.dumps([batch['id'],plan['segments'],plan['start'],sorted(copies),composition,[self.indexed(name) for name in sorted(names)] if 'slow' in composition['effects'] else None]).encode()).hexdigest()
        dest = self.cache/f'short-preview-{key}.mp4'
        if not dest.exists():
            self.render_plan(data, True, plan, dest, copies, composition, data.get('ahead') is True)
        return dict(file=dest.name,copies=len(copies),sources=len(names))

    def export_shorts(self, data):
        """Render the ticked shorts, into the project folder or else a ZIP.

        Each file is saved as soon as it is ready. Files already saved, and
        still there, are not rendered again.
        """
        batch = self.plan_shorts(data)
        chosen = self.exported_plans(data, batch['plans'])
        blocked = exclusions(rejected_rows(data),self.paths)
        for i in chosen:
            self.verify_short(batch['plans'][i],blocked)
        if not chosen:
            raise ValueError('Tick at least one short to export.')
        films = []
        for episode,i in enumerate(chosen):
            plan = batch['plans'][i]
            layouts = self.layouts(data, plan)
            for layout in layouts:
                composition = self.compose(data, plan, layout, episode)
                cover = data.get('compositions', {}).get(plan['key'], {}).get('cover')
                cover = cover if cover is not None and cover < plan['frames'] else None
                # Name the layout only when a short has several versions.
                name = f'{i+1:02d}'+(f'_{layout}' if len(layouts) > 1 else '')
                used = {n for n,_,_ in plan['segments']} | {s['name'] for s in composition['outer'] if s['name']}
                stamp = json.dumps([name, plan['start'], plan['segments'], plan.get('moves'), plan.get('loop'), composition, cover,
                                    [[n, self.source_id(n)] for n in sorted(used | {data['music']})]])
                films.append(dict(plan=plan, composition=composition, cover=cover, name=name,
                                  stamp=hashlib.sha256(stamp.encode()).hexdigest()))
        saved = self.save_shorts(data, films) if self.document else None
        file = None if saved else self.zip_shorts(data, films)
        identity.remember(data.get('shortOptions', {}), len(chosen))
        if self.document:
            library.safely(library.exported, self.document.path, [film['plan'] for film in films], self.paths)
        return dict(file=file, count=len(films), **(saved or {}))

    def render_short(self, data, film, work):
        """One finished short, and its cover: (file, end of its name)."""
        plan, composition, part = film['plan'], film['composition'], work/'short.mp4'
        self.render_plan(data, False, plan, part, composition=composition)
        yield part, f"{film['name']}.mp4"
        if film['cover'] is not None:
            self.cover(composition, plan, film['cover'], part, work/'cover.jpg')
            yield work/'cover.jpg', f"{film['name']}_cover.jpg"

    def save_shorts(self, data, films):
        def stat(path):
            found = Path(path).stat()
            return found.st_size, found.st_mtime_ns

        def intact(stamp):
            try:
                return stamp in self.exported and all(stat(path) == seen for path, seen in self.exported[stamp])
            except OSError:
                return False
        todo = [film for film in films if not intact(film['stamp'])]
        self.begin_export(data, [film['plan'] for film in todo])
        ends = [end for film in todo for end in (f"{film['name']}.mp4", f"{film['name']}_cover.jpg")]
        base = self.document.unused('Shorts', [f'_{end}' for end in ends])
        try:
            for i,film in enumerate(todo):
                self.progress = dict(self.progress, index=i+1)
                with tempfile.TemporaryDirectory(dir=self.cache) as scratch:
                    paths = [self.document.place(part, 'Shorts', f'{base}_{end}')
                             for part, end in self.render_short(data, film, Path(scratch))]
                self.exported[film['stamp']] = [(path, stat(path)) for path in paths]
        except (OSError, ValueError) as err:
            if not i:
                raise
            raise ValueError(f'{err} The first {i} of {len(todo)} files are saved in the Shorts folder. '
                             'Export again to make the others.')
        return dict(saved=[path for film in films for path, _ in self.exported[film['stamp']]],
                    kept=len(films)-len(todo))

    def zip_shorts(self, data, films):
        self.begin_export(data, [film['plan'] for film in films])
        key = hashlib.sha256(json.dumps([film['stamp'] for film in films]).encode()).hexdigest()
        archive = self.cache/f'shorts-{key}.zip'
        if not archive.exists():
            with tempfile.TemporaryDirectory(dir=self.cache) as scratch:
                work = Path(scratch)
                with zipfile.ZipFile(work/'shorts.zip', 'w') as bundle:
                    for i,film in enumerate(films):
                        self.progress = dict(self.progress, index=i+1)
                        for part, end in self.render_short(data, film, work):
                            bundle.write(part, f'fpv-short-{end}')
                os.replace(work/'shorts.zip', archive)
        return archive.name

    def render(self, data, preview):
        plan = self.plan(data)
        if plan['error']:
            raise ValueError(plan['error'])
        if data.get('reviewId') and data['reviewId'] != plan.get('reviewId'):
            raise ValueError('The source or selection changed. Reopen Edit and check the new cuts.')
        out = self.cache/('preview.mp4' if preview else 'fpv-edit.mp4')
        if not preview:
            self.begin_export(data, [plan])
        return self.render_plan(data,preview,plan,out)

    def cut_input(self, name, offset, copies=None):
        """Where to read a cut: file, first second decoded, seek flags, copy used."""
        # Sample the frame displayed on each 30 fps tick. Seek to a
        # preceding whole second so a one-frame window at 24 fps can
        # use the image already on screen at In. Discard all pre-roll
        # before scaling or encoding and start every segment at zero.
        playback = (copies or {}).get(name)
        seek = max(0, (offset - 1) // FPS)
        try:
            return playback or self.indexed_source(name), seek, ['-ss', seek], bool(playback)
        except ValueError:
            if name not in self.ts_locks:
                raise
            # A stream may decode even when it cannot be remuxed.
            # In this case only, decode linearly from the first frame.
            return self.readable(name), 0, [], False

    def indexed(self, name):
        """Can a cut read the original right now?"""
        if name not in self.ts_locks:
            return True
        with self.disk:
            return any(source == name and dest.is_file() for dest,(_, source) in self.copied.items())

    def main_chain(self, name, offset, frames, begin, size, move, copies, slow=None):
        """Read part of a shot at its own speed. Input arguments, then filters."""
        chosen, first, last = moves.picker(size, move, begin, frames, slow)
        first += 2*offset
        if slow and self.indexed(name):
            copies = None   # A playback copy has too few pictures for slow motion.
        source, seek, start_at, playback = self.cut_input(name, first//2, copies)
        skip = first-seek*FPS*2
        vf = '' if start_at else 'setpts=PTS-STARTPTS,'
        vf += (f"fps={2*FPS}:start_time=0:round=up,trim=start_frame={skip}:end_frame={skip+last},"
               f"setpts=N/({2*FPS}*TB),select='{chosen}',setpts=N/({FPS}*TB),fps={FPS}")
        if playback:
            vf += ',tpad=stop_mode=clone:stop_duration=1'
        return [*start_at, '-i', source], vf

    def slip_input(self, look, cursor, frames, size):
        """FFmpeg input that moves the lines and colours of a glitch, if any."""
        if not identity.active(look, cursor, frames):
            return []
        raw = identity.slips(look, cursor, frames, min(size)/1080)
        # The name follows the content, so preview cuts stay reusable.
        path = self.cache/f'slips-{hashlib.sha256(raw).hexdigest()}.rgb'
        if not path.exists():
            with tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as part:
                part.write(raw)
            os.replace(part.name, path)
        columns, rows = identity.GRID
        return ['-f', 'rawvideo', '-pixel_format', 'rgb24', '-video_size', f'{columns}x{rows}', '-framerate', FPS, '-i', path]

    def cover(self, composition, plan, frame, film, dest):
        """Save one picture of a finished short, with its opening text."""
        look, size = composition.get('look'), (composition['width'], composition['height'])
        texts = identity.opening(look, *size) if 'hook' in look and frame >= look['until'] else []
        self.run(['-i', film, '-vf', ','.join([f"select='eq(n,{frame})'", *texts]),
                  '-frames:v', 1, '-q:v', 2, '-f', 'image2', '-update', 1, dest])

    def vertical_cut(self, plan, shots, composition, i, cursor, size, copies, preview):
        """FFmpeg inputs and filter graph for one main shot and its outer bands."""
        inputs = []

        def chain(name, offset, frames, rate=1, elapsed=0):
            # At half speed read 60 pictures per second, two per tick.
            density = 1 if rate == 1 else 2
            first = offset+int(elapsed*rate)
            source, seek, start_at, playback = self.cut_input(name, first, copies)
            inputs.extend([*start_at, '-i', source])
            skip = (offset-seek*FPS)*density+elapsed
            vf = '' if start_at else 'setpts=PTS-STARTPTS,'
            vf += (f'fps={FPS*density}:start_time=0:round=up,trim=start_frame={skip}:end_frame={skip+frames},'
                   f'setpts=N/({FPS}*TB),fps={FPS}')
            if playback:
                vf += ',tpad=stop_mode=clone:stop_duration=1'
            return vf, composition['pictures'][name], self.video_shape(name)[2]
        name, offset, frames, inside, k, begin = shots[i]
        move, total = plan.get('moves', {k: None})[k], plan['segments'][k][2]
        effects = composition['effects']
        slow = effects['slow'][k] if 'slow' in effects else None
        if slow or move and max(move[1:]) > 1:
            source, vf = self.main_chain(name, offset-begin, frames, begin, total, move, copies, slow)
            inputs.extend(source)
            main = vf, composition['pictures'][name], self.video_shape(name)[2]
        else:
            main = chain(name, offset, frames)
        outer = []
        for band in ('top', 'bottom') if inside else ():
            shot = next((s for s in composition['outer'] if s['band'] == band and
                         s['start'] <= cursor < s['start']+s['frames']), None)
            outer.append(chain(shot['name'], shot['source'], frames, shot['rate'], cursor-shot['start'])
                         if shot and shot['name'] else None)
        look, dress = composition.get('look'), ''
        if look:
            slipping = self.slip_input(look, cursor, frames, size)
            count = inputs.count('-i')
            inputs.extend(slipping)
            dress = ';'+identity.finish(look, *size, cursor, frames, count if slipping else None)
        return [*inputs, '-filter_complex', vertical.graph('triptych' if inside else 'focus', *size, main, outer or [None, None],
                                                         'bilinear' if preview else 'lanczos',
                                                         moves.zoom(move, begin, not k, moves.strength(plan, k)*effects['zoom'], slow) if 'zoom' in effects else '',
                                                         effects['contrast'], 'look' if look else 'out')+dress,
                '-map', '[out]', '-colorspace', 'bt709', '-color_primaries', 'bt709',
                '-color_trc', 'bt709', '-color_range', 'tv']

    def soundtrack(self, plan, music, first=1):
        """FFmpeg input and options for the music of a finished video, from input number first."""
        start, length = plan['start']/FPS, plan['frames']/FPS
        blend = min(BLEND, start) if 'loop' in plan else 0
        if blend < .01:
            return ['-ss', start, '-i', music], ['-map', f'{first}:a:0']
        # The end melts into what the track plays just before the start, so
        # the sound goes on when the video starts again.
        fade, late = f'd={blend:.6f}:curve=qsin', round((length-blend)*1000)
        return (['-ss', f'{start:.6f}', '-i', music, '-ss', f'{start-blend:.6f}', '-t', 1, '-i', music, '-filter_complex',
                 f'[{first}:a:0]afade=t=out:st={length-blend:.6f}:{fade}[end];'
                 f'[{first+1}:a:0]atrim=0:{blend:.6f},afade=t=in:{fade},adelay={late}|{late},apad[before];'
                 '[end][before]amix=inputs=2:duration=first,volume=2[sound]'], ['-map', '[sound]'])

    def shares(self, plan):
        """Where to divide the shots moved by hand, to render their parts side by side.

        Someone waits for exactly these shots.
        """
        cursor, found = 0, []
        for (_, _, size), by in zip(plan['segments'], moves.shifts(plan)):
            parts = max(1, min(4, os.cpu_count() or 2, size//15)) if by else 1
            found += [cursor+size*n//parts for n in range(1, parts)]
            cursor += size
        return found

    def render_plan(self, data, preview, plan, out, copies=None, composition=None, ahead=False):
        start = plan['start']
        stop = start + plan['frames']
        tall = composition and composition['layout'] != 'original'
        # The layout changes in the middle of a shot, so render it in parts.
        shots = vertical.pieces(plan['segments'], composition['passages'], self.shares(plan) if preview else ()) if tall else vertical.pieces(plan['segments'])
        segments = [shot[:3] for shot in shots]
        w, h = (composition['width'], composition['height']) if tall else self.output_size()
        if preview:
            factor = min(1, 640/max(w,h))
            w, h = (max(2, 2*round(n*factor/2)) for n in (w,h))
        pixel_format = 'yuv444p' if w%2 or h%2 else 'yuv420p'
        unit = 1 if pixel_format == 'yuv444p' else 2
        with tempfile.TemporaryDirectory(dir=self.cache) as scratch:
            work = Path(scratch)
            base, lock, counts = self.progress.get('done', 0), threading.Lock(), {}

            def cut(i):
                if ahead and self.hurry:
                    # Finished cuts are kept, so little is lost.
                    raise ValueError(HURRY)
                cursor, frames = sum(n for _,_,n in segments[:i]), segments[i][2]
                bands = {s['name'] for s in composition['outer'] if s['start'] < cursor+frames and cursor < s['start']+s['frames']} if tall else set()
                with self.keep(({segments[i][0]} | bands)-set(copies or ())):
                    encode(i)

            def encode(i):
                name, offset, frames = segments[i]
                cursor = sum(n for _,_,n in segments[:i])

                def report(count):
                    with lock:
                        counts[i] = min(count, frames)
                        self.progress = dict(self.progress, done=base+sum(counts.values()))
                if tall:
                    args = self.vertical_cut(plan, shots, composition, i, cursor, (w,h), copies, preview)
                else:
                    # Fit each source, including portrait footage, without stretching it.
                    scale = (f"scale='max({unit},{unit}*round(min({w},{h}*dar)/{unit}))':"
                             f"'max({unit},{unit}*round(min({h},{w}/dar)/{unit}))'")
                    move = plan.get('moves', {i: None})[i] if composition else None
                    source, seek, start_at, playback = self.cut_input(name, offset, copies)
                    skip = offset - seek * FPS
                    vf = (f'fps={FPS}:start_time=0:round=up,trim=start_frame={skip}:end_frame={skip+frames},'
                          'setpts=PTS-STARTPTS')
                    slow = composition['effects']['slow'][i] if composition and 'slow' in composition['effects'] else None
                    faster = slow or move and max(move[1:]) > 1
                    if faster:
                        (*start_at, _, source), vf = self.main_chain(name, offset, frames, 0, frames, move, copies, slow)
                    if composition and 'zoom' in composition['effects']:
                        punch = moves.zoom(move, 0, not i, moves.strength(plan, i)*composition['effects']['zoom'], slow)
                        vf += ','+punch if punch else ''
                    vf += (f',{scale},format={pixel_format},setsar=1,'
                           f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2')
                    if composition and composition['effects']['contrast']:
                        vf += ','+vertical.CONTRAST
                    if not start_at and not faster:
                        vf = 'setpts=PTS-STARTPTS,'+vf
                    if plan['mode']=='classic' or playback:
                        vf += ',tpad=stop_mode=clone:stop_duration=1'
                    look = composition and composition.get('look')
                    if look:
                        slipping = self.slip_input(look, cursor, frames, (w,h))
                        dress = identity.finish(look, w, h, cursor, frames, 1 if slipping else None,
                                                self.video_shape(name)[2], pixel_format)
                        args = [*start_at, '-i', source, *slipping, '-filter_complex', f'[0:v:0]{vf}[look];{dress}', '-map', '[out]']
                    else:
                        args = [*start_at, '-i', source, '-map', '0:v:0', '-vf', vf]
                # On DVR footage superfast at 19 keeps slightly more detail than
                # veryfast at 18 and renders faster. Files are larger.
                args += ['-an', '-frames:v', frames, '-c:v', 'libx264', '-preset',
                         'ultrafast' if preview else 'superfast', '-crf', 25 if preview else 19,
                         '-pix_fmt', pixel_format]
                part = work/f'plan_{i}.mp4'
                expected = frames if plan['mode']=='adaptive' else None
                if not preview:
                    self.run([*args, part], expected=expected, report=report)
                    report(frames)
                    return
                # Keep preview cuts, so changing one outer video renders one cut.
                # Copies and indexed streams already have names tied to their content.
                stamp = [self.source_id(n) for n in sorted({name}|{s['name'] for s in outer if s['name']})]
                key = hashlib.sha256(json.dumps([list(map(str, args)), stamp]).encode()).hexdigest()
                kept = self.cache/f'cut-{key}.mp4'
                if not kept.exists():
                    self.run([*args, part], expected=expected, ahead=ahead)
                    os.replace(part, kept)
                shutil.copyfile(kept, part)
            outer = composition['outer'] if tall else []
            # Decoding and scaling barely use a second core, so render several
            # cuts at once. Each one is independent, and concat keeps the order.
            with ThreadPoolExecutor(max(2, min(6 if preview else 4, (os.cpu_count() or 2)//2))) as pool:
                jobs, alone = [pool.submit(cut, i) for i in range(len(segments))], []
                try:
                    for i,job in enumerate(jobs):
                        try:
                            job.result()
                        except NoSpace:
                            alone.append(i)
                except BaseException:
                    for job in jobs:
                        job.cancel()
                    raise
            for i in alone:
                # The copies of the other cuts can go now.
                cut(i)
            files = []
            for i, (_, _, frames) in enumerate(segments):
                # MP4 metadata may round a final frame down. Use the planned
                # length for concat so rounding cannot accumulate across shots.
                files.extend([f"file 'plan_{i}.mp4'", f"duration {frames/FPS:.9f}"])
            listing = work/'plans.txt'
            listing.write_text('\n'.join(files), encoding='utf-8')
            tmp = work/'output.mp4'
            # A short stops in the middle of a track: do not end on a click.
            fade = ['-af', f"afade=t=out:st={max(0, plan['frames']/FPS-.35):.3f}:d=0.35"] if composition and 'loop' not in plan else []
            if preview and composition:
                # The sound does not change with the pictures, so it is made once.
                stamp = [plan['start'], plan['frames'], plan.get('loop'), 'loop' in plan, data['music'], self.source_id(data['music'])]
                sound = self.cache/f'sound-{hashlib.sha256(json.dumps(stamp).encode()).hexdigest()}.m4a'
                if not sound.exists():
                    music, chosen = self.soundtrack(plan, self.paths[data['music']], 0)
                    self.run([*music, *chosen, '-t', (stop-start)/FPS, *fade, '-c:a', 'aac', '-b:a', '192k', work/'sound.m4a'])
                    os.replace(work/'sound.m4a', sound)
                self.run(['-f', 'concat', '-safe', 1, '-i', listing.name, '-i', sound, '-map', '0:v:0', '-map', '1:a:0',
                          '-t', (stop-start)/FPS, '-c', 'copy', '-movflags', '+faststart', tmp.name], cwd=work)
                os.replace(tmp, out)
                return {'file': out.name, 'segments': plan['segments'], 'start': start, 'fps': FPS}
            music, chosen = self.soundtrack(plan, self.paths[data['music']])
            self.run(['-f', 'concat', '-safe', 1, '-i', listing.name, *music, '-map', '0:v:0', *chosen,
                      '-t', (stop-start)/FPS, '-c:v', 'copy', *fade, '-c:a', 'aac', '-b:a', '192k',
                      '-movflags', '+faststart', tmp.name], cwd=work)
            os.replace(tmp, out)
            return {'file': out.name, 'segments': plan['segments'], 'start': start, 'fps': FPS}


class Server(ThreadingHTTPServer):
    # The default backlog of 5 can refuse connections while a page loads.
    request_queue_size = 64
    drawing = threading.Semaphore(3)    # Pictures of the library made at the same time
    desktop = None      # The window of the Windows application. See desktop.py.


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def endpoint(self):
        token, separator, endpoint = urlsplit(self.path).path[1:].partition('/')
        self.project = self.server.projects.get(token)
        known = token == self.server.token or self.project is not None
        if self.headers.get('Host') != self.server.address or not separator or not known:
            raise ValueError('Invalid local address.')
        return endpoint

    def blob(self, data, kind, status=200):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.end_headers()
        self.wfile.write(data)

    def json(self, obj, status=200):
        self.blob(json.dumps(obj).encode(), 'application/json', status)

    def stream(self, path):
        size = path.stat().st_size
        start, end = 0, size-1
        rng = self.headers.get('Range')
        if rng:
            match = re.fullmatch(r'bytes=(\d+)-(\d*)', rng)
            if not match:
                return self.send_error(416)
            start = int(match[1])
            end = min(int(match[2]), end) if match[2] else end
            if start > end:
                return self.send_error(416)
        self.send_response(206 if rng else 200)
        self.send_header('Content-Type', mimetypes.guess_type(str(path))[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-store')
        if rng:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(end-start+1))
        self.end_headers()
        with path.open('rb') as src:
            src.seek(start)
            remaining = end-start+1
            while remaining:
                block = src.read(min(256*1024, remaining))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)

    def do_GET(self):
        try:
            ep = self.endpoint()
            project = self.project
            if not ep:
                page = (WEB/'interface.html').read_bytes()
                return self.blob(page.replace(b'{{VERSION}}', VERSION.encode()), 'text/html; charset=utf-8')
            if ep in ('telemetry.css', 'signal.webp'):
                kind = 'image/webp' if ep == 'signal.webp' else 'text/css; charset=utf-8'
                return self.blob((WEB/ep).read_bytes(), kind)
            if ep in ('features.js', 'review.js', 'layouts.js', 'music.js', 'library.js', 'exports.js', 'judge.js', 'guide.js'):
                return self.blob((WEB/ep).read_bytes(), 'text/javascript; charset=utf-8')
            if ep == 'export-progress' and project:
                return self.json(project.progress)
            if ep == 'plan-progress' and project:
                return self.json(dict(project.planning, scanning=project.scanning))
            if ep == 'workspace':
                desktop = bool(self.server.desktop)
                if not project:
                    return self.json(dict(media=[],opened=False,copies={},recent=recent.projects(),desktop=desktop,tags=vocabulary(),
                                          library=library.safely(library.home)))
                return self.json(dict(media=[dict(m,removed=m['name'] not in project.paths) for m in project.media], opened=True, home=f'/{self.server.token}/', desktop=desktop, copies=project.copies(),
                                      warning=project.review_warning,sorting=project.sorting and session_title(project.root),start=project.start,incoming=project.incoming,picked=project.picked and sorted({n.rpartition('/')[0] for n in project.links if n in project.scan_locks}),tags=vocabulary(),style=identity.remembered(),source=str(project.root), saved=project.saved, moved=project.moved, importName=project.import_name,
                                      parent=str(project.parent or ''),
                                      document=project.document.info() if project.document else None))
            if ep == 'catalogue':
                return self.json(project.media if project else [])
            if ep == 'library' and not project:
                return self.json(library.view())
            if ep == 'library/status' and not project:
                return self.json(dict(library.status, energy=library.energy['left']))
            if ep == 'library/edits' and not project:
                return self.json(library.edits())
            if ep == 'exports' and project:
                return self.json(exports.collect([project.document.path]) if project.document else [])
            if re.fullmatch('exports/(file|picture)/[0-9a-f]{32}', ep):
                _, kind, key = ep.split('/')
                if kind == 'file':
                    return self.stream(exports.path(key))
                with self.server.drawing:
                    return self.stream(exports.picture(find_ffmpeg(), key, library.FOLDER/'posters'))
            if ep.startswith('library/picture/') and not project:
                with self.server.drawing:
                    return self.stream(library.picture(find_ffmpeg(), ep.split('/')[2]))
            if ep.startswith('library/preview/') and not project:
                _, _, moment, before, after = ep.split('/')
                with self.server.drawing:
                    found = library.preview(find_ffmpeg(), moment, *(min(86400, max(0, int(v)))/1000 for v in (before, after)))
                return self.stream(found)
            if not project:
                return self.send_error(404)
            if re.fullmatch(r'source-info/[0-9]+', ep):
                item = project.media[int(ep.split('/')[1])]
                if item['kind'] != 'video':
                    raise ValueError('Select a video.')
                width, height, codec = project.video_info(item['name'])
                return self.json(dict(width=width, height=height, codec=codec))
            if ep == 'format':
                width, height = project.output_size()
                return self.json(dict(name=project.reference, width=width, height=height, fps=FPS))
            if ep.startswith('media/') and ep[6:].isdigit():
                return self.stream(project.indexed_source(project.media[int(ep[6:])]['name']))
            if re.fullmatch(r'short-preview-[0-9a-f]{64}\.mp4',ep):
                return self.stream(project.cache/ep)
            if re.fullmatch(r'shorts-[0-9a-f]{64}\.zip', ep):
                return self.stream(project.cache/ep)
            proxy = re.fullmatch(r'proxy-(\d+)\.(mp4|m4a)',ep)
            if proxy:
                return self.stream(project.playable(int(proxy[1])))
            if ep in ('preview.mp4', 'fpv-edit.mp4'):
                return self.stream(project.cache/ep)
            self.send_error(404)
        except (ConnectionError, BrokenPipeError):
            pass
        except (ValueError, IndexError, OSError) as exc:
            self.json({'error': str(exc)}, 400)

    def do_POST(self):
        try:
            ep = self.endpoint()
            if self.headers.get('Origin') != 'http://' + self.server.address:
                raise ValueError('Local origin required.')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= LIMIT:
                raise ValueError('Invalid request size.')
            data = json.loads(self.rfile.read(length))
            project = self.project
            if ep == 'proxy' and project:
                return self.json({'file': project.playback_copy(data['index'])})
            if ep == 'window' and self.server.desktop:
                self.server.desktop.update(data)
                return self.json({'ok':True})
            # Background scans must not block editing, saving or playback.
            if ep == 'motion' and project:
                name = data['name']
                if data.get('force'):
                    with self.server.lock:
                        track = project.scan_motion(name,force=True)
                else:
                    track = project.scan_flight(name,data.get('copy') is True)
                fingerprint = hashlib.sha256(json.dumps([name,project.motion[name][0]]).encode()).hexdigest()[:20]
                return self.json({'cache':project.scan_status[name],'removed':track.removed/FPS,
                                  'crashes':[dict(hit,id=f"{fingerprint}-{hit['t']}") for hit in track.crashes],
                                  'blackouts':[(a/FPS,b/FPS) for a,b in track.static],
                                  'moving':[(a/FPS,b/FPS) for a,b in track.spans],
                                  'levels':track.levels,'copy':project.copies().get(project.index(name))})
            if ep == 'music' and project:
                return self.json(project.music_view(data['name']))
            if ep == 'framing' and project:
                return self.json(project.picture_check(data))
            if ep.startswith('library-') and ep not in ('library-sort', 'library-send', 'library-duplicate') and not project:
                return self.json(library_action(ep, data))
            if ep == 'shift-shot' and project:
                project.hurry = True        # Previews made ahead give way.
            with self.server.lock:
                if ep == 'shift-shot' and project:
                    project.hurry = False
                if ep == 'folder':
                    folder = known_session(data['session']) if data.get('session') else pick('source')
                    if not folder:
                        return self.json({'url': None})
                    return self.json({'url':register(self.server,folder)})
                if ep == 'library-sort' and not project:
                    return self.json({'url':open_session(self.server,data)})
                if ep == 'sort-save' and project:
                    project.keep_sorted(data)
                    return self.json({'ok':True})
                if ep == 'library-send' and not project:
                    return self.json({'url':send(self.server,data)})
                if ep == 'library-duplicate' and not project:
                    if data['file'] not in (library.safely(library.project_files) or ()):
                        raise ValueError('Unknown project.')
                    file = Document.duplicate(Path(data['file']))
                    library.safely(library.read_project,file)
                    return self.json({'name':file.stem})
                if ep == 'show-export':
                    show(exports.path(data['id']).parent)
                    return self.json({'ok':True})
                if ep == 'received' and project:
                    project.incoming = None
                    return self.json({'ok':True})
                if ep == 'add-track' and project:
                    track = pick('music',project.document.directory if project.document else None)
                    if track:
                        if track.suffix.lower() not in AUDIO:
                            raise ValueError('Choose a music file: MP3, M4A, WAV, FLAC, OGG, AAC or AIFF.')
                        return self.json({'name':project.link(track),'media':project.media})
                    return self.json({'name':None})
                if ep == 'load-project':
                    if data.get('recent'):
                        # Only a project from the lists, never any path.
                        if data['recent'] not in recent.files() and data['recent'] not in (library.safely(library.project_files) or ()):
                            raise ValueError('Unknown project. Use Load Project.')
                        path = Path(data['recent'])
                    else:
                        path = pick('load',project.document.directory if project and project.document else None)
                    if not path:
                        return self.json({'url':None})
                    url = open_document(self.server,path,project.root if project else None)
                    return self.json({'url':url})
                if not project:
                    raise ValueError('Open a media folder first.')
                if ep == 'work-folder':
                    parent = pick('work',project.parent or project.root.parent)
                    if parent:
                        project.parent = parent
                    return self.json({'parent':str(project.parent or '')})
                if ep == 'create-project':
                    if project.document or not project.parent:
                        raise ValueError('Choose a project location first.')
                    with project.proxy_lock:
                        before = {i:project.proxy_path(i) for i,m in enumerate(project.media) if m['name'] in project.paths}
                        project.document = Document.create(project.parent,data['name'],project,data['state'],VERSION)
                        library.safely(library.claim,[c['mark'] for c in data['state']['clips'] if c.get('mark')])
                        project.adopt_copies(before)
                    project.store_scans()
                    project.record(data['state'])
                    recent.remember(project.document.path)
                    return self.json({'document':project.document.info(),'copies':project.copies()})
                if ep == 'save-project':
                    if not project.document:
                        raise ValueError('Set up your project first.')
                    project.document.save(project,data,VERSION)
                    project.moved = False
                    project.record(data)
                    recent.remember(project.document.path)
                    return self.json(project.document.info())
                if ep == 'change-source':
                    return self.json({'url':change_source(self.server,project,data)})
                if ep == 'show-files':
                    if not project.document or data['folder'] not in ('Exports','Shorts'):
                        raise ValueError('Create a project first.')
                    folder = project.document.directory/data['folder']
                    show(folder if folder.is_dir() else project.document.directory)
                    return self.json({'ok':True})
                if ep == 'remove-flight':
                    return self.json(project.remove(data['name']))
                if ep == 'refresh-music':
                    return self.json(project.refresh_music())
                if ep == 'duration':
                    name = data['name']
                    if name not in project.paths:
                        raise ValueError('Unknown source.')
                    return self.json({'seconds':project.duration(name)})
                if ep == 'check-moment':
                    time_limits(data)
                    project.frame(data['name'], data['t'], VIDEO)
                    return self.json({'ok': True})
                if ep == 'remember-tags':
                    remember_tags(data['tags'])
                    return self.json({'tags':vocabulary()})
                if ep in ('plan-shorts','improve-shorts','restore-shot','shift-shot','assignment'):
                    try:
                        return self.json({'assignment':project.plan,'plan-shorts':project.plan_shorts,'improve-shorts':project.improve_shorts,'restore-shot':project.restore_shot,'shift-shot':project.shift_shot}[ep](data))
                    finally:
                        project.planning = {}
                if ep == 'compose-short':
                    return self.json(project.compose_short(data))
                if ep == 'preview-short':
                    return self.json(project.short_preview(data))
                if ep == 'shorts':
                    return self.json(project.export_shorts(data))
                if ep in ('preview', 'export'):
                    result = project.render(data, ep == 'preview')
                    if project.document and ep=='export':
                        result['saved'] = project.document.publish(project.cache/result['file'])
                        library.safely(library.exported, project.document.path, [project.last_plan], project.paths)
                    return self.json(result)
                self.send_error(404)
        except (ValueError, OSError, IndexError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            self.json({'error': str(exc)}, 400)


def known_session(path):
    """A folder of flights that the library shows, never any path."""
    if not any(s['path'] == path for s in library.view()['sessions']):
        raise ValueError('Unknown session.')
    if not Path(path).is_dir():
        raise ValueError('This folder is missing. Find it in the library first.')
    return Path(path)


def session_title(folder):
    return next((s['name'] for s in library.view()['sessions'] if s['path'] == str(folder)), folder.name)


def open_session(server, data):
    """Mark a session without a project or music. Everything goes to the library."""
    url = register(server, known_session(data['session']), sorting=True)
    project = server.projects[url.strip('/')]
    name = data.get('name')
    if name in project.paths:
        project.saved = dict(project.saved, selected=name)
    return url


def send(server, data):
    """Moments chosen in the library go to an open edit, or to a new one."""
    key, filler, flights = (data.get(k, []) for k in ('key', 'filler', 'flights'))
    if not all(isinstance(rows, list) and all(isinstance(v, str) for v in rows) for rows in (key, filler, flights)):
        raise ValueError('Invalid choice.')
    if not (key or filler or flights):
        raise ValueError('Choose at least one moment.')
    if data.get('edit'):
        url = data['edit']
        project = server.projects.get(url.strip('/'))
        if not project or project.sorting:
            raise ValueError('This edit is no longer open.')
        project.receive(key, filler, flights)
        return url
    # Until it has a name and a place, this edit lives in an empty folder.
    project = Project(Path(tempfile.mkdtemp(dir=server.cache)).resolve(), tempfile.mkdtemp(dir=server.cache), data=dict(picked=True))
    project.shared = True
    project.receive(key, filler, flights)
    project.start, project.incoming = project.incoming, None
    last = next(iter(recent.projects()), None)
    if last:
        project.parent = Path(last['folder']).parent
    token = secrets.token_urlsafe(24)
    server.projects[token] = project
    return f'/{token}/'


def library_action(name, data):
    """What the buttons of the library do. None when the choice was cancelled."""
    result = None
    if name == 'library-add':
        folder = pick('library')
        if folder:
            library.add_folder(folder)
            result = dict(added=str(folder))
    elif name == 'library-import':
        folder = pick('projects')
        if folder:
            result = library.find_projects(folder)
    elif name == 'library-locate':
        folder = pick('locate')
        if folder:
            result = library.locate(data['folder'], folder)
    elif name == 'library-remove':
        library.remove_folder(data['folder'])
        result = dict(removed=data['folder'])
    elif name == 'library-change':
        # Answers with the whole library: a place or a date can change every filter.
        failed = []
        if data.get('moments'):
            library.change_moments(data['moments'], data['change'])
            remember_tags(data['change'].get('add', []))
        else:
            failed = library.change_flights(data['flights'], data['change'])
        return dict(library.view(), failed=failed, names=vocabulary())
    elif name == 'library-refresh':
        result = dict(ok=True)
    else:
        raise ValueError('Unknown action.')
    if result:
        library.refresh(find_ffmpeg())
    return result


def show(folder):
    """Open a folder in the file manager."""
    if os.name == 'nt':
        os.startfile(folder)
    else:
        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_document(server, path, previous=None):
    """Open a project with the footage folder it was saved with.

    Only ask for a folder when that one no longer works. 01 Setup changes it.
    """
    data,digest = read_document(path)
    if data.get('format')!=FORMAT:
        root = pick('source',previous)
        return register(server,root,loaded=(path,data,digest)) if root else None
    saved = data.get('sourceFolder')
    if data.get('picked') is True:
        saved = str(Path(path).parent)      # Wherever the project is now.
    if not isinstance(saved,str) or not Path(saved).is_absolute():
        raise ValueError('Invalid source folder.')
    try:
        url = register(server,Path(saved).resolve(),loaded=(path,data,digest))
    except FootageError as exc:
        picked = data.get('picked') is True
        url = None if picked else open_moved(server,path,data,digest)
        if url:
            recent.remember(path)
            return url
        root = pick('moved',f'{exc}\n\n'+('This edit takes its moments from several folders.' if picked else
                            f'This project was saved with the folder:\n{saved}')+
                            '\n\nChoose where its footage and music are now.')
        if not root:
            return None
        library.safely(library.scan,root)
        if data.get('sources'):
            # The missing flight may be one of those that come from elsewhere.
            find_tracks(data,root)
            if not library.safely(library.holds,root):
                library.safely(library.add_folder,root)
            try:
                url = register(server,Path(saved).resolve(),loaded=(path,data,digest),moved=True)
                recent.remember(path)
                return url
            except FootageError:
                if picked:
                    raise
        url = (open_moved(server,path,data,digest,root) or
               register(server,root,loaded=(path,data,digest),moved=True))
    recent.remember(path)
    return url


def find_tracks(data, root):
    """A track has no fingerprint: take the file of the same name in this folder."""
    here = {p.name:p for p in project_media(root) if p.suffix.lower() in AUDIO}
    for source in library.sources_of(data).values():
        old = Path(source['path'])
        if not source.get('flight') and not old.is_file() and old.name in here:
            source['path'] = str(here[old.name])


def open_moved(server, path, data, digest, root=None):
    """Open a project whose flights the library found in another place."""
    found = library.safely(library.follow,path,data,root)
    if found:
        try:
            return register(server,found[0],loaded=(path,found[1],digest),moved=True)
        except FootageError:
            pass    # Some of it is still missing.
    return None


def change_source(server, project, state):
    """Use another footage folder, keeping the edit as it is on screen."""
    if not project.document or project.picked:
        raise ValueError('Create a project first.')
    root = pick('source',project.root)
    if not root or root==project.root:
        return None
    sources = {}
    for name in {a['item']['name'] for a in state.get('cutHistory',[])} & set(project.paths):
        try:
            sources[name] = project.source_id(name)
        except OSError:
            pass    # The old folder may be gone.
    data = dict(state,format=FORMAT,reviewSources=sources,plans=project.plans,sources=project.sources())
    return register(server,root,loaded=(project.document.path,data,project.document.digest),moved=True)


window_picker = None    # Set by the Windows application, which has its own dialogs.


def pick(kind, initial=None):
    if window_picker:
        value = window_picker(kind,str(initial or ''))
        return Path(value).resolve() if value else None
    command = [sys.executable,str(Path(__file__).resolve()),'--pick',kind]
    result = subprocess.run(command,input=json.dumps(str(initial or '')).encode(),capture_output=True)
    if result.returncode:
        raise ValueError('Folder picker unavailable. Install Tkinter or use the command line options in README.')
    value = json.loads(result.stdout)
    return Path(value).resolve() if value else None


def picker(kind):
    from tkinter import Tk, filedialog, messagebox
    tk = Tk()
    tk.withdraw()
    try:
        tk.attributes('-topmost',True)
        initial = json.load(sys.stdin)
        if kind=='music':
            return filedialog.askopenfilename(parent=tk,title='Choose a track',
                                              filetypes=[('Music',' '.join('*'+e for e in sorted(AUDIO)))])
        if kind=='moved':
            if not messagebox.askokcancel('Open project',initial,parent=tk):
                return ''
            initial = ''
        options = dict(parent=tk)
        if initial:
            options['initialdir'] = initial
        if kind=='load':
            return filedialog.askopenfilename(**options,title='Load project or import markers',
                                              filetypes=[('FPV Cut projects','*.fpv *.json'),('FPV Cut','*.fpv'),('Legacy JSON','*.json')])
        title = {'work':'Choose where to create the project folder',
                 'library':'Choose a folder of flights to add to the library',
                 'projects':'Choose the folder that holds your FPV Cut projects',
                 'locate':'Choose where these flights are now'}.get(kind,'Select your footage and music folder')
        return filedialog.askdirectory(**options,title=title,mustexist=True)
    finally:
        tk.destroy()


def register(server, folder, *, loaded=None, create=None, moved=False, sorting=False):
    token = secrets.token_urlsafe(24)
    if not folder.is_dir():
        raise FootageError('Source folder not found.')
    data = loaded[1] if loaded and loaded[1].get('format')==FORMAT else None
    project = Project(folder,tempfile.mkdtemp(dir=server.cache),sorting,data)
    if not project.reference:
        raise FootageError('No supported videos here. Choose a folder with your footage and music.')
    project.moved = moved
    if sorting:
        project.known = project.saved = project.library_state()
    elif not (loaded or create or DEMOS in (folder,*folder.parents)):
        # A new edit starts with what is already sorted, and with the copies already made.
        project.shared = library.safely(library.holds,folder) or False
        state = library.safely(project.library_state)
        if state and (state['clips'] or state['reviews'] or state['framing'] or state['cutHistory']):
            uses = {m['mark']:len(m['projects']) for m in library.view()['moments']}
            project.start = dict(state,clips=[dict(c,uses=uses.get(c['mark'],0)) for c in state['clips']])
    if loaded:
        path,data,digest = loaded
        if data.get('format')==FORMAT:
            data = trash.without(data,path.parent/'.fpv-cut',project.media)
        project.saved = validate(data,project.media)
        sources = data.get('reviewSources',{})
        actions = project.saved.get('cutHistory',[])
        if actions:
            valid = {n for n in project.scan_locks if sources.get(n)==project.source_id(n)}
            project.saved['cutHistory'] = [a for a in actions if a['item']['name'] in valid]
            lost = len(actions)-len(project.saved['cutHistory'])
            if lost:
                project.review_warning = f'{lost} review decision(s) reset for missing or changed footage. Check your edit.'
        if data.get('format')==FORMAT:
            project.document = Document(path,digest)
            subfolder(path.parent,'.fpv-cut')
            project.plans = plan_store.load(project.document,data.get('plans'))
            project.share_copies()
            project.record(data)
        else:
            project.import_name = path.stem
    if create:
        parent,name = create
        state = project.saved or dict(mode='adaptive',music='',clips=[],beats=[],reviews={})
        project.document = Document.create(parent,name,project,state,VERSION)
        project.record(state)
    server.projects[token] = project
    return f'/{token}/'


def clean_leftovers():
    """Remove the temporary copies of a session that was cut short.

    They can weigh as much as the footage. Windows does not delete a file that
    is open, which tells the sessions still running from the others.
    """
    if os.name != 'nt':
        return
    for mark in Path(tempfile.gettempdir()).glob('fpv-cut-*/in-use'):
        try:
            mark.unlink()
        except OSError:
            continue
        remove_cache(mark.parent)


def remove_cache(folder):
    shutil.rmtree(folder,ignore_errors=True)
    if os.path.isdir(folder):
        # A file was still open. The next start tries again.
        (Path(folder)/'in-use').touch()


@contextmanager
def serving():
    clean_leftovers()
    cache = tempfile.mkdtemp(prefix='fpv-cut-')
    try:
        with open(Path(cache)/'in-use','w'), Server(('127.0.0.1', 0), Handler) as server:
            server.cache, server.projects, server.lock = cache, {}, threading.Lock()
            server.token = secrets.token_urlsafe(24)
            server.address = f'127.0.0.1:{server.server_port}'
            try:
                library.refresh(find_ffmpeg())
            except ValueError:
                pass    # Without FFmpeg, opening a folder explains what to do.
            yield server
    finally:
        remove_cache(cache)


def main():
    parser = argparse.ArgumentParser(description='Local FPV video editor')
    parser.add_argument('folder', nargs='?')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--sans-navigateur', dest='no_browser', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--pick',choices=('source','work','load','moved','library','projects','locate','music'),help=argparse.SUPPRESS)
    parser.add_argument('--work-dir',help='Parent directory for a new project')
    parser.add_argument('--name',help='New project name')
    parser.add_argument('--open-fpv',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--load',help='Open an existing project or legacy JSON')
    args = parser.parse_args()
    if args.pick:
        print(json.dumps(picker(args.pick)))
        return
    root = Path(args.folder).resolve() if args.folder else None
    loaded = create = None
    if args.load:
        path = Path(args.load).resolve()
        data,digest = read_document(path)
        loaded = path,data,digest
        if data.get('format')==FORMAT:
            root = root or Path(data['sourceFolder']).resolve()
        if not root:
            parser.error('Specify your footage folder to import legacy markers.')
    if args.work_dir or args.name:
        if not (root and args.work_dir and args.name) or (loaded and loaded[1].get('format')==FORMAT):
            parser.error('Specify the footage folder, --work-dir and --name for a new project.')
        create = Path(args.work_dir).resolve(),args.name
    if root and not root.is_dir() and not args.open_fpv:
        raise SystemExit('Folder not found.')
    with serving() as server:
        if args.open_fpv and args.load:
            path = open_document(server,Path(args.load).resolve())
            if not path:
                return
        else:
            path = register(server,root,loaded=loaded,create=create) if root else f'/{server.token}/'
        project = server.projects.get(path.strip('/'))
        if project and project.document:
            recent.remember(project.document.path)
        url = f'http://{server.address}{path}'
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
