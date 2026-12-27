"""Small, local motion index for FPV footage. No external Python packages."""
import subprocess
from bisect import bisect_right
from collections import deque
from functools import cached_property
from itertools import accumulate
from pathlib import Path

import processes
from planner import FPS, subtract

RATE = 10
STEP = FPS // RATE
PIXELS = 36 * 24

# The upper 72 x 48 plane holds point samples from the center of the
# unblurred picture. The lower 72 x 24 plane is the padded motion image.
WIDTH, HEIGHT, PAD = 72, 48, 24
Y_SIZE = WIDTH * (HEIGHT + PAD)
C_SIZE = Y_SIZE // 4
FRAME_SIZE = Y_SIZE + 2*C_SIZE
CHROMA = WIDTH * HEIGHT // 4
# Average change on screen where the next energy level begins: Easy, Medium, High,
# Peak. Set on real flights: a cinematic pass is Easy, a flip or a swoop Peak.
LEVELS = 6.5, 9, 11, 13.5
AROUND = 24             # Frames read on each side of a moment
GRID = 15               # One level every half second
NEUTRAL = bytes(int(abs(x-128) <= 10) for x in range(256))
FULL = bytes(max(0,min(255,round((x-16)*255/219))) for x in range(256))
# Sample 16 neighborhoods in each of 54 tiles. Use the same coordinates
# for every frame so a frozen burst is detectable too.
TILES = tuple(tuple((y+j)*WIDTH+x+i for i in (0,2,4,5) for j in (0,2,4,6))
              for y in range(0,HEIGHT,8) for x in range(0,WIDTH,8))


def analog_static(frame):
    """Distinguish widespread monochrome snow from a desaturated scene."""
    u = frame[Y_SIZE:Y_SIZE+CHROMA]
    v = frame[Y_SIZE+C_SIZE:Y_SIZE+C_SIZE+CHROMA]
    # Permit slight tint, compression errors and a small colored overlay.
    if (u+v).translate(NEUTRAL).count(1) < 0.87 * (2*CHROMA):
        return False

    means, texture = [], []
    weak = 0
    for tile in TILES:
        level = across = down = two_apart = 0
        for p in tile:
            x = frame[p]
            level += x
            across += abs(x-frame[p+1])
            down += abs(x-frame[p+WIDTH])
            two_apart += abs(x-frame[p+2])
        # Random snow has strong changes in both directions. Reject flat
        # regions and regular single-pixel patterns like a checkerboard.
        detail = min(across,down)
        if detail < 10*len(tile) or two_apart < across*0.55:
            weak += 1
            if weak > len(TILES)*0.25:
                return False
        means.append(level)
        texture.append(detail)
    means.sort()
    texture.sort()
    # Natural scenes retain large-scale structure after local averaging.
    # A snow field has much more local contrast than variation across tiles.
    grain = texture[len(texture)//2]
    spread = means[-9]-means[8]
    return grain >= 12*len(TILES[0]) and spread < 0.85*grain


def static_intervals(flags, end):
    """Merge spatial detections with 100 ms of protection on each edge."""
    intervals = []
    margin = FPS // 10
    for i, bad in enumerate(flags):
        if not bad or i >= end:
            continue
        a, b = max(0,i-margin), min(end,i+1+margin)
        if intervals and a <= intervals[-1][1]:
            intervals[-1] = (intervals[-1][0],b)
        else:
            intervals.append((a,b))
    return intervals


def difference(a, b):
    # Ignore uniform exposure changes. Downsampling, the central crop and a
    # cap on individual differences reduce the influence of analog noise/OSD.
    shift = round((sum(a) - sum(b)) / PIXELS)
    total = changed = 0
    for x, y in zip(a, b):
        delta = abs(x-y-shift)
        total += delta if delta < 32 else 32
        changed += delta >= 7
    return total / PIXELS if changed >= 0.055 * PIXELS else 0


def moving_ranges(scores, end, samples):
    # scores[i] compares frames i and i+1. A single flash or dropped frame
    # inside a stationary interval should not turn it into usable footage.
    quiet = [v is not None and v < 1.7 for v in scores]
    for i in range(2, len(scores)-3):
        if quiet[i-2] and quiet[i-1] and quiet[i+2] and quiet[i+3]:
            quiet[i] = quiet[i+1] = True
    spans = []
    first = start = 0
    for i in range(len(quiet)+1):
        if i < len(quiet) and quiet[i]:
            continue
        if i-start+1 >= samples:
            # Include a sampling tick on either side of a stop.
            stop = max(0, (start-1)*STEP)
            if stop-first >= STEP*3:
                spans.append((first, stop))
            first = (i+2)*STEP
        start = i+1
    if end-first >= STEP*3:
        spans.append((first, end))
    return spans


class Motion:
    def __init__(self, scores, end, static_flags=None):
        self.samples = (scores, end, static_flags) if static_flags is not None else None
        scanned = len(static_flags) if static_flags is not None else (len(scores)+1)*STEP
        self.end = min(end, scanned)
        self.static = static_intervals(static_flags or (),self.end)
        self.static_frames = sum(b-a for a,b in self.static)
        # Both regular shots and inserts must obey the same safety mask,
        # including fallback searches and unlocked extensions.
        self.spans = list(subtract(moving_ranges(scores,self.end,8), self.static))
        self.fast = list(subtract(moving_ranges(scores,self.end,5), self.static))
        self.energy = [0, *accumulate(v or 0 for v in scores)]
        self.crashes = crash_candidates(scores)
        self.removed = end - sum(b-a for a,b in self.spans)

    def static_at(self, marker):
        idx = bisect_right(self.static,(marker,self.end+1))-1
        return idx>=0 and marker < self.static[idx][1]

    def at(self, marker, fast=False):
        ranges = self.fast if fast else self.spans
        idx = bisect_right(ranges, (marker, self.end+1))-1
        return ranges[idx] if idx >= 0 and marker < ranges[idx][1] else None

    @cached_property
    def levels(self):
        """Energy of the flying every half second, from 1 to 5 like the music."""
        return [1+sum(self.strength(t-AROUND, t+AROUND) >= edge for edge in LEVELS)
                for t in range(0, self.end+GRID, GRID)]

    def level(self, frame):
        return self.levels[min(len(self.levels)-1, (frame+GRID//2)//GRID)]

    def strength(self, a, b):
        i, j = max(0, a//STEP), min(len(self.energy)-1, b//STEP)
        return (self.energy[j]-self.energy[i])/(j-i) if j>i else 0


def scan(ffmpeg, path, end, lowres=False, report=None, copy=(), background=False):
    """Measure the movement of a flight.

    copy holds the FFmpeg options of a second output, the playback copy. Reading
    a flight is nearly all of the work, so making both at once costs little more.
    """
    # Decode once. The top part of each YUV frame retains fine grain at
    # every output tick. Select a smaller area-averaged view for movement
    # every third tick. Stacking the two views keeps them synchronized.
    vf = (f"fps={FPS}:start_time=0:round=up,split=2[hi][lo];"
          "[hi]scale=96:64:flags=neighbor,format=yuv420p,crop=72:48:12:8,setsar=1[detail];"
          f"[lo]select='not(mod(n,{STEP}))',scale=48:32:flags=area,format=yuv420p,"
          "crop=36:24:6:4,pad=72:24:0:0,setsar=1[small];"
          "[detail][small]vstack=inputs=2")
    if str(path).lower().endswith('.ts'):
        vf = 'setpts=PTS-STARTPTS,'+vf
    args = [ffmpeg, '-v', 'error', '-nostdin', '-filter_threads', '1']
    if lowres:
        args += ['-lowres:v', '1']
    args += ['-i', str(path), '-map', '0:v:0', '-an', '-vf', vf, '-fps_mode', 'passthrough',
             '-pix_fmt', 'yuv420p', '-f', 'rawvideo', 'pipe:1', *map(str, copy)]
    scores, flags = [], bytearray()
    history = deque(maxlen=4)
    with processes.start(args, background=background, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        while True:
            frame = proc.stdout.read(FRAME_SIZE)
            if len(frame) != FRAME_SIZE:
                break
            flags.append(analog_static(frame))
            if report and len(flags) % FPS == 0:
                report(len(flags))
            if (len(flags)-1) % STEP:
                continue
            sample = b''.join(frame[y:y+36] for y in range(WIDTH*HEIGHT,Y_SIZE,WIDTH)).translate(FULL)
            if len(flags)>1:
                if any(flags[-STEP-1:]):
                    # A lost signal must never boost a nearby shot's score.
                    score = None
                    history.clear()
                else:
                    score = difference(history[-1], sample)
                    if 0 < score < 1.7 and len(history)==4:
                        score = max(score,difference(history[0],sample)*0.7)
                scores.append(score)
            history.append(sample)
        code = proc.wait()
    if code or not flags:
        if copy:
            Path(copy[-1]).unlink(missing_ok=True)
        if lowres or copy:
            return scan(ffmpeg, path, end, report=report, background=background)
        raise ValueError(f'Could not scan motion in {Path(path).name}. Check the file or use Classic.')
    return Motion(scores, end, flags)


def crash_candidates(scores):
    """Suggest, never mark. Scores are differences at 10 Hz, None means snow.
    Look for flying, a sharp change and a sustained stop. A single flash in
    stationary footage or a long dropout is not evidence of an impact.
    """
    hits = []
    i = 0
    while i < len(scores):
        if scores[i] is None or scores[i] >= 1.7:
            i += 1
            continue
        start = i
        while i < len(scores) and scores[i] is not None and scores[i] < 1.7:
            i += 1
        if i-start < 2*RATE:
            continue
        # A burst of rolling interference may immediately precede the stop.
        end = start
        while end and scores[end-1] is None:
            end -= 1
        if start-end > RATE or end < RATE:
            continue
        recent = scores[max(0,end-6):end]
        flight = [s for s in scores[max(0,end-22):end-4] if s is not None]
        if len(flight) < 6 or sum(s >= 2.5 for s in flight) < max(5, len(flight)*0.55):
            continue
        baseline = sorted(flight)[len(flight)//2]
        peak = max(s or 0 for s in recent)
        final = max(s or 0 for s in recent[-2:])
        spike = peak >= max(9, baseline*1.35)
        abrupt = final >= max(6, baseline*0.68)
        if not (abrupt or (spike and final >= 2.5) or (start > end and peak >= 7)):
            continue
        # The peak may precede the final stop by several tenths (bounces).
        pos = len(recent)-1-recent[::-1].index(peak)
        impact = (end-len(recent)+pos+1) if spike else end
        hits.append(dict(t=impact/RATE, stopped=round((i-start)/RATE,1),
                         confidence='High' if spike and (abrupt or start>end) else 'Medium'))
    return hits
