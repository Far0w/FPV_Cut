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
import processes
import recent
from places import ROOT
import plan_store
import transport
from shorts import Shorts, variants
from tags import vocabulary, remember_tags
from motion import scan
import framing
import identity
import moves
import vertical
from rhythm import stretch
from music import LEVELS, Music, check_energy, levels
from adaptive import Adaptive
from review_cuts import exclusions, filtered_track, review_ranges, verify_ranges, rejected_rows, replace_local
from project_files import (Document, FootageError, FORMAT, LIMIT, check_options, project_media, read_document,
                           validate, subfolder)

VERSION = '0.21.0'
WEB = ROOT/'fpvcut'/'web'
DEMOS = ROOT/'demos'
VIDEO = {'.mp4', '.mov', '.mkv', '.avi', '.m4v', '.mts', '.ts', '.webm'}
SPARE = 2*1024**3        # Disk space left to everything else
BLEND = .08              # Seconds of music shared by both ends of a loop
AUDIO = {'.wav', '.mp3', '.m4a', '.flac', '.ogg', '.aac', '.aif', '.aiff'}


def transport_stream(path):
    # The .ts extension also belongs to TypeScript. Look for MPEG packet
    # boundaries before indexing a directory that may contain source code.
    try:
        with path.open('rb') as f:
            data = f.read(16384)
    except OSError:
        return False
    for stride in (188,192,204):
        i = data.find(b'\x47')
        while 0 <= i < len(data)-3*stride:
            if data[i+stride]==data[i+2*stride]==data[i+3*stride]==0x47:
                return True
            i = data.find(b'\x47',i+1)
    return False


class NoSpace(OSError):
    """The disk is full, or about to be."""


class Project:
    def __init__(self, root, cache):
        self.root = root
        self.cache = Path(cache)
        self.progress = {}
        self.paths = {}
        self.media = []
        self.document = self.saved = self.parent = None
        self.import_name = ''
        self.demo = False
        self.moved = False      # Another footage folder than in the saved file.
        for path in project_media(root):
            ext = path.suffix.lower()
            if ext not in VIDEO | AUDIO or not path.is_file() or root not in path.resolve().parents:
                continue
            if ext=='.ts' and not transport_stream(path):
                continue
            name = path.relative_to(root).as_posix()
            self.paths[name] = path
            self.media.append({'name': name, 'kind': 'video' if ext in VIDEO else 'audio', 'size': path.stat().st_size})
        self.media.sort(key=lambda m: (Path(m['name']).name.casefold(), m['name'].casefold(), m['name']))
        self.reference = next((m['name'] for m in self.media if m['kind']=='video'), None)
        self.proxy_lock = threading.Lock()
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
        self.short_batch = None
        self.short_edits = {}
        self.plans = plan_store.empty()
        self.planning = {}
        self.unreadable = {}
        self.borders = {}
        self.tracks = {}
        self.music_lock = threading.Lock()
        self.border_locks = {name:threading.Lock() for name in self.scan_locks}
        # The Windows application always uses the FFmpeg it was tested with.
        self.ffmpeg = None if getattr(sys,'frozen',False) else shutil.which('ffmpeg')
        if not self.ffmpeg:
            try:
                import imageio_ffmpeg
                self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except (ImportError, RuntimeError):
                raise ValueError("Install FFmpeg or run python -m pip install imageio-ffmpeg")
        self.plan_key = self.last_plan = None

    def refresh_music(self):
        # Keep existing media indexes stable for players and active copies.
        for path in project_media(self.root):
            if path.suffix.lower() not in AUDIO or not path.is_file():
                continue
            name = path.relative_to(self.root).as_posix()
            if name not in self.paths and self.root in path.resolve().parents:
                self.paths[name] = path
                self.media.append({'name':name,'kind':'audio'})
        return self.media

    def run(self, args, *, cwd=None, expected=None, report=None):
        command = [self.ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y']
        if expected or report:
            command.extend(['-progress', 'pipe:1', '-nostats'])
        command.extend(map(str, args))
        frames = None
        # Drain progress continuously, with stderr separate to avoid pipe deadlocks.
        with tempfile.TemporaryFile() as errors, processes.start(
                command, stdout=subprocess.PIPE, stderr=errors, cwd=cwd) as proc:
            for line in proc.stdout:
                if line.startswith(b'frame='):
                    frames = int(line.split(b'=')[1])
                    if report:
                        report(frames)
            if proc.wait():
                errors.seek(0)
                raise ValueError(errors.read().decode(errors='replace')[-1500:] or 'FFmpeg failed.')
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

    def proxy_path(self, index):
        item = self.media[index]
        suffix = '.m4a' if item['kind']=='audio' else '.mp4'
        if self.document:
            dest = self.document.proxy(self.paths[item['name']],suffix)
            if dest.is_symlink():
                raise ValueError('Unexpected playback copy link.')
            return dest
        return self.cache/f'proxy-{index}{suffix}'

    def copies(self):
        return {i:f'proxy-{i}'+('.m4a' if m['kind']=='audio' else '.mp4')
                for i,m in enumerate(self.media) if self.proxy_path(i).is_file()}

    def playback_copy(self, index):
        if type(index) is not int or not 0 <= index < len(self.media):
            raise ValueError('Unknown media file.')
        item = self.media[index]
        name = item['name']
        audio = item['kind'] == 'audio'
        dest = self.proxy_path(index)
        url = f'proxy-{index}{dest.suffix}'
        with self.proxy_lock:
            if dest.exists():
                return url
            stage = dest.with_name(secrets.token_hex(12) + dest.suffix)
            source = self.readable(name)
            decoder = []
            if audio:
                options = ['-vn', '-c:a', 'aac']
            else:
                width, height, codec = self.video_info(name)
                if codec == 'mjpeg' and max(width, height) >= 640:
                    decoder = ['-lowres:v', '2']
                # Reduce temporal resolution before scaling and encoding. The
                # input time base stays intact for placing markers on originals.
                vf = ("fps=15:round=up,"
                      "scale='max(2,2*trunc(min(320,min(iw,180*dar))/2))':"
                      "'max(2,2*trunc(min(180,min(iw/dar,320/dar))/2))':flags=fast_bilinear,setsar=1")
                if name in self.ts_locks:
                    vf = 'setpts=PTS-STARTPTS,'+vf
                options = ['-filter_threads', '1', '-map', '0:v:0', '-an', '-vf', vf, '-c:v', 'libx264',
                           '-pix_fmt', 'yuv420p', '-preset', 'ultrafast', '-crf', '31', '-threads', '2', '-g', '15']
            try:
                args = ['-i', source, *options, stage]
                try:
                    self.run([*decoder, *args])
                except ValueError:
                    if not decoder:
                        raise
                    self.run(args)
                if not stage.stat().st_size:
                    raise ValueError(f'No playback frames for {name}.')
                os.replace(stage, dest)
            finally:
                stage.unlink(missing_ok=True)
        return url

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
        stat = self.paths[name].stat()
        return f'{stat.st_size}-{stat.st_mtime_ns}'

    def scan_motion(self, name, force=False):
        if name not in self.scan_locks:
            raise ValueError('Choose a video from this folder.')
        path = self.paths[name]
        with self.scan_locks[name]:
            stat = path.stat()
            stamp = stat.st_size, stat.st_mtime_ns
            if not force and name in self.motion and self.motion[name][0] == stamp:
                return self.motion[name][1]
            # A damaged file can take minutes to fail. Try again on demand only.
            if not force and self.unreadable.get(name, (None,))[0] == stamp:
                raise ValueError(self.unreadable[name][1])
            track = None if force else analysis_cache.load(self.document, name, stamp)
            status = 'Loaded from disk'
            if track is None:
                w, _, codec = self.video_info(name)
                end = math.floor(self.duration(name) * FPS)
                try:
                    track = scan(self.ffmpeg, self.readable(name), end, w>=640 and codec=='mjpeg',
                                 lambda frames: self.scanning.update({name:min(1, frames/max(1, end))}))
                except ValueError as err:
                    self.unreadable[name] = stamp, str(err)
                    raise
                finally:
                    self.scanning.pop(name, None)
                status = 'Saved to disk' if analysis_cache.store(self.document,name,stamp,track) else 'In memory'
            self.scan_status[name] = status
            self.motion[name] = stamp, track
            self.unreadable.pop(name, None)
            self.plan_key = self.review_base = self.review_prefix = self.short_batch = None
            if force:
                self.plans = plan_store.empty()
            return track

    def store_scans(self):
        for name in list(self.motion):
            with self.scan_locks[name]:
                stamp, track = self.motion[name]
                if analysis_cache.store(self.document,name,stamp,track):
                    self.scan_status[name] = 'Saved to disk'

    def plan(self, data):
        clips = data['clips']
        beats = [dict(t=b) if isinstance(b, (int, float)) else b for b in data['beats']]
        mode = data.get('mode','adaptive')
        if mode not in ('adaptive','classic'):
            raise ValueError('Unknown editing mode.')
        marked = {c['name'] for c in clips}
        names = sorted(self.scan_locks if mode=='adaptive' and data.get('allFlights',True) else marked)
        stamps = []
        for name in names+[data['music']]:
            if name not in self.paths:
                raise ValueError('File missing from the selected folder.')
            stamps.append((name,self.source_id(name)))
        rows = rejected_rows(data)
        # 0.13 API clients can still submit a direct list of blocked ranges.
        legacy = data.get('reviewExclusions', []) if mode=='adaptive' else []
        fixed = data.get('reviewPairs') if legacy else None
        base = json.dumps([mode,clips,beats,data['music'],stamps,legacy,fixed,data.get('excludeCrashes',False)],sort_keys=True)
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
                engine = Adaptive(clips,beats,points,anchors,music_end,filtered)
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
            plan = dict(plan, rebuilt=fallback, skipped=skipped, flightCount=len(tracks))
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
            plan = Placement(clips, beats, points, anchors, music_end).optimize()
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
        clips = data['clips']
        beats = [b if isinstance(b,dict) else {'t':b} for b in data['beats']]
        check_options(data.get('shortOptions',{}))
        # These only change the rendering, never the planned sequence.
        options = {k:v for k,v in data.get('shortOptions',{}).items()
                   if k not in ('layout','layouts','switching','zoom','contrast',*identity.KEYS)}
        paced = PACES[options.get('pace',1)]
        if not clips or not beats and not paced:
            raise ValueError('Mark flight moments and music accents first.')
        marked = {c['name'] for c in clips}
        # Quick cuts need more footage than the marked flights may hold.
        names = sorted(self.scan_locks if paced and data.get('allFlights',True) else marked)
        music = data['music']
        stamps = []
        for name in names+[music,self.reference]:
            if name not in self.paths:
                raise ValueError('File missing from the selected folder.')
            stat = self.paths[name].stat()
            stamps.append((name,stat.st_size,stat.st_mtime_ns))
        blocked = exclusions(rejected_rows(data),self.paths)
        check_energy(data.get('energy',{}))
        energy = data.get('energy',{}).get('levels',[]) if paced else []
        digest = plan_store.fingerprint(clips,beats,options,stamps,blocked,energy)
        if data.get('batchId') and data['batchId'] != digest:
            raise ValueError('The footage or settings changed. Build the shorts again.')
        engine = None
        def shorts():
            nonlocal engine
            if not engine:
                self.open_sources({*marked,music})
                points = [self.frame(c['name'],c['t'],VIDEO) for c in clips]
                anchors = [self.frame(music,b['t'],AUDIO)[0] for b in beats]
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
                engine = Shorts(clips,points,beats,anchors,end,tracks,options,blocked,heard,energy)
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
            if not change:
                continue
            vertical.check_compositions({plan['key']:edit})
            stamp = plan['key']+json.dumps(change,sort_keys=True)
            if stamp not in self.short_edits:
                opening = change.get('opening')
                index = opening and next((i for i,c in enumerate(clips) if c['name']==opening['name']
                                          and round(c['t']*FPS)==round(opening['t']*FPS)),-1)
                revised = shorts().revise(batch['plans'],number,index,change.get('structure'),change.get('swaps',()))
                self.verify_short(revised,blocked)
                self.short_edits[stamp] = dict(revised,key=plan['key'])
            plans[number] = self.short_edits[stamp]
        return dict(batch,plans=[dict(plan,variant=first) for plan,first in zip(plans,variants(plans))])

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
        effects = {k:options.get(k, True) for k in ('zoom', 'contrast')}
        # Where the action lands: FPV Cut's own passages know it, marks tell the rest.
        cuts = [sum(n for _,_,n in plan['segments'][:k]) for k in range(len(plan['segments']))]
        speeds = plan.get('moves') or [None]*len(cuts)
        marks = {i:self.frame(data['clips'][i]['name'], data['clips'][i]['t'], VIDEO)[0] for i in plan['order'] if i is not None}
        landings = [cut+(move[0] if move else marks[i]-start) for cut,move,i,(_,start,_) in
                    zip(cuts, speeds, plan['order'], plan['segments']) if move or i is not None]

        def look(passages=()):
            return identity.describe(options, choice, plan, number, landings, passages)
        if layout == 'original':
            width, height = self.output_size()
            return dict(effects=effects, layout=layout, width=width, height=height, outer=[], passages=[], pictures={}, look=look())
        names = {name for name,_,_ in plan['segments']}
        outer, passages = [], []
        if layout == 'triptych':
            clips = data['clips']
            beats = [b if isinstance(b, dict) else dict(t=b) for b in data.get('beats', [])]
            beats = [(round(b['t']*FPS)-plan['start'], b.get('rating', 3)) for b in beats]
            passages = vertical.switches(plan, marks, beats, [c.get('rating', 3) for c in clips],
                                         vertical.switching(data.get('shortOptions', {}), choice))
            picks = choice.get('picks', {})
            # A flight marked only for its crashes or its weak moments is no
            # better around the main picture than in the middle.
            marked = {}
            for clip in clips:
                if clip.get('rating', 3) >= 3 and not any(t.casefold()=='crash' for t in clip.get('tags', [])):
                    marked.setdefault(clip['name'], []).append(round(clip['t']*FPS))
            sources = sorted(set(marked) | {p['name'] for p in picks.values() if p and p['name'] in self.scan_locks})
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
        return dict(effects=effects, layout=layout, width=vertical.WIDTH, height=vertical.HEIGHT, outer=outer, passages=passages,
                    pictures=pictures, look=look(passages))

    def compose_short(self, data):
        batch = self.plan_shorts(data)
        index = data['index']
        if type(index) is not int or not 0 <= index < len(batch['plans']):
            raise ValueError('Choose a short first.')
        composition = self.compose(data, batch['plans'][index], data.get('layout'), self.episode(data, batch['plans'], index))
        self.prepare_sources(composition['pictures'])
        return composition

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
                path = self.proxy_path(i)
                if path.is_file():
                    copies[m['name']] = path
        key = hashlib.sha256(json.dumps([batch['id'],plan['segments'],plan['start'],sorted(copies),composition]).encode()).hexdigest()
        dest = self.cache/f'short-preview-{key}.mp4'
        if not dest.exists():
            self.render_plan(data, True, plan, dest, copies, composition)
        return dict(file=dest.name,copies=len(copies),sources=len(names))

    def export_shorts(self, data):
        """Render the ticked shorts, into the project folder or else a ZIP.

        Each file is saved as soon as it is ready. Files already saved, and
        still there, are not rendered again.
        """
        batch = self.plan_shorts(data)
        chosen = self.exported_plans(data, batch['plans'])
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
        if not self.demo:
            identity.remember(data.get('shortOptions', {}), len(chosen))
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

    def main_chain(self, name, offset, frames, begin, size, move, copies):
        """Read part of a shot at its own speed. Input arguments, then filters."""
        chosen, first, last = moves.picker(size, move, begin, frames)
        first += 2*offset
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
        if move and max(move[1:]) > 1:
            source, vf = self.main_chain(name, offset-begin, frames, begin, total, move, copies)
            inputs.extend(source)
            main = vf, composition['pictures'][name], self.video_shape(name)[2]
        else:
            main = chain(name, offset, frames)
        effects = composition['effects']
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
                                                         moves.zoom(move, begin, not k, moves.strength(plan, k)) if effects['zoom'] else '',
                                                         effects['contrast'], 'look' if look else 'out')+dress,
                '-map', '[out]', '-colorspace', 'bt709', '-color_primaries', 'bt709',
                '-color_trc', 'bt709', '-color_range', 'tv']

    def soundtrack(self, plan, music):
        """FFmpeg input and options for the music of a finished video."""
        start, length = plan['start']/FPS, plan['frames']/FPS
        blend = min(BLEND, start) if 'loop' in plan else 0
        if blend < .01:
            return ['-ss', start, '-i', music], ['-map', '1:a:0']
        # The end melts into what the track plays just before the start, so
        # the sound goes on when the video starts again.
        fade, late = f'd={blend:.6f}:curve=qsin', round((length-blend)*1000)
        return (['-ss', f'{start:.6f}', '-i', music, '-ss', f'{start-blend:.6f}', '-t', 1, '-i', music, '-filter_complex',
                 f'[1:a:0]afade=t=out:st={length-blend:.6f}:{fade}[end];'
                 f'[2:a:0]atrim=0:{blend:.6f},afade=t=in:{fade},adelay={late}|{late},apad[before];'
                 '[end][before]amix=inputs=2:duration=first,volume=2[sound]'], ['-map', '[sound]'])

    def render_plan(self, data, preview, plan, out, copies=None, composition=None):
        start = plan['start']
        stop = start + plan['frames']
        tall = composition and composition['layout'] != 'original'
        # The layout changes in the middle of a shot, so render it in parts.
        shots = vertical.pieces(plan['segments'], composition['passages'] if tall else ())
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
                    faster = move and max(move[1:]) > 1
                    if faster:
                        (*start_at, _, source), vf = self.main_chain(name, offset, frames, 0, frames, move, copies)
                    if composition and composition['effects']['zoom']:
                        punch = moves.zoom(move, 0, not i, moves.strength(plan, i))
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
                    self.run([*args, part], expected=expected)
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
            music, chosen = self.soundtrack(plan, self.paths[data['music']])
            self.run(['-f', 'concat', '-safe', 1, '-i', listing.name, *music, '-map', '0:v:0', *chosen,
                      '-t', (stop-start)/FPS, '-c:v', 'copy', *fade, '-c:a', 'aac', '-b:a', '192k',
                      '-movflags', '+faststart', tmp.name], cwd=work)
            os.replace(tmp, out)
            return {'file': out.name, 'segments': plan['segments'], 'start': start, 'fps': FPS}


class Server(ThreadingHTTPServer):
    # The default backlog of 5 can refuse connections while a page loads.
    request_queue_size = 64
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
            if ep in ('features.js', 'review.js', 'layouts.js', 'music.js'):
                return self.blob((WEB/ep).read_bytes(), 'text/javascript; charset=utf-8')
            if ep == 'export-progress' and project:
                return self.json(project.progress)
            if ep == 'plan-progress' and project:
                return self.json(dict(project.planning, scanning=project.scanning))
            if ep == 'workspace':
                sample = None
                desktop = bool(self.server.desktop)
                if not project:
                    return self.json(dict(media=[],opened=False,copies={},recent=recent.projects(),desktop=desktop))
                if project.demo == 'review':
                    sample = dict(mode='adaptive', music='timing.m4a',
                                  clips=[dict(name='motion.mp4', t=t, rating=5, label='Move '+str(i))
                                         for i,t in enumerate((3,16,29,42), 1)],
                                  beats=[dict(t=t, rating=r) for t,r in [(2,5),(8,5),(14,2),(20,2)]])
                elif project.demo:
                    sample = json.loads((project.root/'markers-single-flight.json').read_text(encoding='utf-8'))
                return self.json(dict(media=project.media, opened=True, desktop=desktop, sample=sample, copies=project.copies(),
                                      warning=project.review_warning,tags=vocabulary(),style=identity.remembered(),source=str(project.root), saved=project.saved, moved=project.moved, importName=project.import_name,
                                      parent=str(project.parent or ''),
                                      document=project.document.info() if project.document else None))
            if ep == 'catalogue':
                return self.json(project.media if project else [])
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
                return self.stream(project.proxy_path(int(proxy[1])))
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
                    track = project.scan_motion(name)
                fingerprint = hashlib.sha256(json.dumps([name,project.motion[name][0]]).encode()).hexdigest()[:20]
                return self.json({'cache':project.scan_status[name],'removed':track.removed/FPS,
                                  'crashes':[dict(hit,id=f"{fingerprint}-{hit['t']}") for hit in track.crashes],
                                  'blackouts':[(a/FPS,b/FPS) for a,b in track.static],
                                  'moving':[(a/FPS,b/FPS) for a,b in track.spans]})
            if ep == 'music' and project:
                return self.json(project.music_view(data['name']))
            if ep == 'framing' and project:
                return self.json(project.picture_check(data))
            with self.server.lock:
                if ep == 'review-demo':
                    root = DEMOS/'shorts-demo'
                    return self.json({'url': register(self.server, root, demo='review')})
                if ep in ('example','shorts-demo'):
                    root = DEMOS/ep
                    return self.json({'url': register(self.server, root, demo=True)})
                if ep == 'folder':
                    folder = pick('source')
                    if not folder:
                        return self.json({'url': None})
                    return self.json({'url':register(self.server,folder)})
                if ep == 'load-project':
                    if data.get('recent'):
                        # Only a project from the list, never any path.
                        if data['recent'] not in recent.files():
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
                        project.document = Document.create(project.parent,data['name'],project,data['state'],VERSION)
                        project.demo = False
                    project.store_scans()
                    recent.remember(project.document.path)
                    return self.json({'document':project.document.info(),'copies':project.copies()})
                if ep == 'save-project':
                    if not project.document:
                        raise ValueError('Set up your project first.')
                    project.document.save(project,data,VERSION)
                    project.moved = False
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
                if ep in ('plan-shorts','assignment'):
                    try:
                        return self.json((project.plan if ep=='assignment' else project.plan_shorts)(data))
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
                    return self.json(result)
                self.send_error(404)
        except (ValueError, OSError, IndexError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            self.json({'error': str(exc)}, 400)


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
    if not isinstance(saved,str) or not Path(saved).is_absolute():
        raise ValueError('Invalid source folder.')
    try:
        url = register(server,Path(saved).resolve(),loaded=(path,data,digest))
    except FootageError as exc:
        root = pick('moved',f'{exc}\n\nThis project was saved with the folder:\n{saved}'
                            '\n\nChoose where its footage and music are now.')
        if not root:
            return None
        url = register(server,root,loaded=(path,data,digest),moved=True)
    recent.remember(path)
    return url


def change_source(server, project, state):
    """Use another footage folder, keeping the edit as it is on screen."""
    if not project.document:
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
    data = dict(state,format=FORMAT,reviewSources=sources,plans=project.plans)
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
        title = 'Choose where to create the project folder' if kind=='work' else 'Select your footage and music folder'
        return filedialog.askdirectory(**options,title=title,mustexist=True)
    finally:
        tk.destroy()


def register(server, folder, *, demo=False, loaded=None, create=None, moved=False):
    token = secrets.token_urlsafe(24)
    if not folder.is_dir():
        raise FootageError('Source folder not found.')
    project = Project(folder,tempfile.mkdtemp(dir=server.cache))
    if not project.reference:
        raise FootageError('No supported videos here. Choose a folder with your footage and music.')
    project.demo, project.moved = demo, moved
    if loaded:
        path,data,digest = loaded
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
        else:
            project.import_name = path.stem
    if create:
        parent,name = create
        state = project.saved or dict(mode='adaptive',music='',clips=[],beats=[],reviews={})
        project.document = Document.create(parent,name,project,state,VERSION)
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
            yield server
    finally:
        remove_cache(cache)


def main():
    parser = argparse.ArgumentParser(description='Local FPV video editor')
    parser.add_argument('folder', nargs='?')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--sans-navigateur', dest='no_browser', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--pick',choices=('source','work','load','moved'),help=argparse.SUPPRESS)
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
