"""Hear the rhythm of a track: strong hits, tempo and drops. Local, no packages.

Times are in seconds. Cuts follow the hits that are really in the music. The
tempo only helps to choose between them, so a track without a steady beat works.
"""
import math
import subprocess
from array import array
from concurrent.futures import ThreadPoolExecutor
from itertools import accumulate
from operator import mul
from pathlib import Path

RATE = 12000
HOP = 120               # 10 ms
TICK = HOP/RATE
BINS = 32               # Places in a bar of four beats
PASSAGE = 8             # Seconds read together to find the bar
SLOWEST, FASTEST = 1.2, 2.4     # Seconds in a bar: 200 to 100 beats a minute


def envelope(ffmpeg, path, band):
    """Loudness of one frequency band every 10 ms."""
    command = [ffmpeg, '-v', 'error', '-nostdin', '-i', str(path), '-map', '0:a:0', '-vn',
               '-af', f'{band},aresample={RATE}', '-ac', '1', '-f', 's16le', 'pipe:1']
    levels = []
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        while True:
            raw = proc.stdout.read(2*HOP*1000)
            if len(raw) < 2*HOP:
                break
            samples = array('h', raw[:len(raw)//(2*HOP)*2*HOP])
            for i in range(0, len(samples), HOP):
                part = samples[i:i+HOP]
                levels.append(math.sqrt(sum(map(mul, part, part))/HOP)/32768)
    return levels


def attacks(levels):
    """How sharply the level rises at each tick."""
    logs = [math.log(v+.01) for v in levels]
    smooth = [(a+b)/2 for a, b in zip(logs, logs[1:])]
    return [0, 0, *(max(0, b-a) for a, b in zip(smooth, smooth[2:])), 0]


def place(at, bar):
    return int(at/bar % 1*BINS) % BINS


def folded(peaks, bar):
    """Sum of the attacks at each place of a bar."""
    profile = [0]*BINS
    for at, value in peaks:
        profile[place(at, bar)] += value
    return profile


def find_bar(peaks, length):
    """Length of a bar that keeps the attacks in the same places. None if none does."""
    if len(peaks) < 12:
        return None
    total = sum(value for _, value in peaks)
    # A wrong length drifts over the passage: search finely enough for it.
    step = SLOWEST*SLOWEST/length/2/BINS

    def focus(bar):
        # Read neighbouring places together, so a hit on an edge is not split.
        p = folded(peaks, bar)
        beat = [sum(p[i::BINS//4]) for i in range(BINS//4)]
        # The four beats must agree too. Three beats of a slower track do not.
        return (sum((p[i]+p[i-1])**2 for i in range(BINS)) *
                sum((beat[i]+beat[i-1])**2 for i in range(len(beat))))/total**4
    count = int((FASTEST-SLOWEST)/step)
    scores = [(focus(SLOWEST+i*step), SLOWEST+i*step) for i in range(count+1)]
    best, bar = max(scores)
    usual = sorted(score for score, _ in scores)[len(scores)//2]
    return bar if best > 2*usual else None


class Music:
    def __init__(self, low, high):
        kick, snare = attacks(low), attacks(high)
        size = min(len(kick), len(snare))
        self.length = size*TICK
        rise = [kick[i]+snare[i] for i in range(size)]
        # Follow the loudness, so a soft break never looks as strong as a drop.
        loud = [low[i]+high[i] for i in range(size)]
        top = sorted(loud)[int(size*.95)] if size else 0
        peaks = []
        for i in range(2, size-2):
            if rise[i] > .25 and rise[i] == max(rise[max(0, i-6):i+7]):
                peaks.append((i*TICK, rise[i]*min(1, max(loud[i:i+6])/top) if top else 0))
        self.hits, self.tempo = self.rank(peaks)
        self.drops = self.find_drops(low)

    def rank(self, peaks):
        """Hits with a strength from 0 to 1, and the most common tempo.

        A track can change its tempo, so each passage is read on its own.
        """
        if not peaks:
            return [], None
        usual = sorted(v for _, v in peaks)[int(len(peaks)*.9)] or 1
        hits, bars = [], []
        for n in range(math.ceil(self.length/PASSAGE)):
            begin = n*PASSAGE
            # Look around the passage, so its edges have neighbours too.
            near = [(t, v) for t, v in peaks if begin-PASSAGE/2 <= t < begin+1.5*PASSAGE]
            bar = find_bar(near, 2*PASSAGE)
            if bar:
                bars.append(bar)
                p = folded(near, bar)
                p = [p[i]+max(p[i-1], p[(i+1) % BINS]) for i in range(BINS)]
                most = max(p)
            for at, value in peaks:
                if begin <= at < begin+PASSAGE:
                    strength = min(1, value/usual)
                    if bar:
                        # A place that is hit in every bar carries the rhythm.
                        strength = (strength+p[place(at, bar)]/most)/2
                    hits.append((round(at, 2), round(strength, 3)))
        common = max(bars, key=lambda bar: (sum(abs(bar-b) < .01 for b in bars), -bar), default=None)
        alike = [b for b in bars if abs(b-common) < .01] if bars else []
        # One passage in four is enough: many tracks have a long quiet intro.
        steady = len(alike) >= max(2, self.length/PASSAGE/4)
        return hits, round(240/(sum(alike)/len(alike))) if steady else None

    def find_drops(self, low):
        """The bass comes back after a pause or a quieter passage. Strongest first."""
        sums = [0, *accumulate(low)]
        size = len(sums)-1
        usual = sums[-1]/size if size else 0
        second = round(1/TICK)

        def level(a, b):
            return (sums[b]-sums[a])/(b-a)
        found = []
        for at, strength in self.hits:
            i = round(at/TICK)
            if strength < .4 or i < 2*second or i+4*second > size:
                continue
            # Skip the attack itself: its first ticks belong to the pause.
            quiet = min(level(max(0, i-n*second), i-2) for n in (2, 4))
            full = level(i, i+4*second)
            if full > .9*usual and full > 2*quiet:
                found.append((round(math.log((full+.01)/(quiet+.01))*full, 6), at))
        drops = []
        for _, at in sorted(found, key=lambda row: (-row[0], row[1])):
            if all(abs(at-other) > 8 for other in drops):
                drops.append(at)
        return drops[:6]


def levels(ffmpeg, path):
    """Loudness of the bass, then of the drums and cymbals."""
    bands = ('lowpass=f=120,lowpass=f=120', 'highpass=f=1500,lowpass=f=6000')
    with ThreadPoolExecutor(2) as pool:
        low, high = pool.map(lambda band: envelope(ffmpeg, path, band), bands)
    if not low:
        raise ValueError(f'Cannot listen to {Path(path).name}.')
    size = min(len(low), len(high))
    return low[:size], high[:size]
