"""Hear a track: strong hits, tempo, energy and drops. Local, no packages.

Times are in seconds. Cuts follow the hits that are really in the music. The
tempo only helps to choose between them, so a track without a steady beat works.

Energy goes from 0 to 1 and means the same in every track. It counts how much
the sound moves, not how loud the file is: a drum and bass drop scores close to
1 and a slow piece without drums close to 0, even at the same volume.
"""
import math
import subprocess
from array import array
from concurrent.futures import ThreadPoolExecutor
from itertools import accumulate
from operator import mul
from pathlib import Path

import processes

TICK = .01
# Bass and kick, body of the instruments, then drums and cymbals. Low sounds
# need fewer samples per second.
BANDS = (('lowpass=f=120,lowpass=f=120', 12000), ('highpass=f=250,lowpass=f=1500', 4000),
         ('highpass=f=1500,lowpass=f=6000', 12000))
BINS = 32               # Places in a bar of four beats
PASSAGE = 8             # Seconds read together to find the bar
SLOWEST, FASTEST = 1.2, 2.4     # Seconds in a bar: 200 to 100 beats a minute
USUAL = .4              # Every track is brought to this loudness first
BLOCK = 50              # Ticks: energy is read every half second
SECTION = 8             # Blocks in the shortest section
CHANGE = .09            # Smallest step in energy that counts as a change
QUIET, BUSY = 9, 43     # Movement of the sound, per second, at energy 0 and 1
# Middle of the five levels a section can be set to by hand.
LEVELS = {1: .1, 2: .26, 3: .42, 4: .58, 5: .8}


def envelope(ffmpeg, path, band, rate):
    """Loudness of one frequency band every 10 ms."""
    hop = round(rate*TICK)
    command = [ffmpeg, '-v', 'error', '-nostdin', '-i', str(path), '-map', '0:a:0', '-vn',
               '-af', f'{band},aresample={rate}', '-ac', '1', '-f', 's16le', 'pipe:1']
    levels = []
    with processes.start(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        while True:
            raw = proc.stdout.read(2*hop*1000)
            if len(raw) < 2*hop:
                break
            samples = array('h', raw[:len(raw)//(2*hop)*2*hop])
            for i in range(0, len(samples), hop):
                part = samples[i:i+hop]
                levels.append(math.sqrt(sum(map(mul, part, part))/hop)/32768)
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


def sections(values, shortest=SECTION, penalty=.09):
    """Split values into stretches that stay near their mean: (first, end, mean)."""
    size = len(values)
    if not size:
        return []
    sums, squares = [0, *accumulate(values)], [0, *accumulate(v*v for v in values)]
    best = [(0, 0)]+[(math.inf, 0)]*size
    for b in range(min(shortest, size), size+1):
        for a in range(b-shortest+1) if b > shortest else (0,):
            if best[a][0] == math.inf:
                continue
            total = sums[b]-sums[a]
            cost = best[a][0]+squares[b]-squares[a]-total*total/(b-a)+penalty
            if cost < best[b][0]:
                best[b] = cost, a
    found, b = [], size
    while b:
        a = best[b][1]
        found.append((a, b, (sums[b]-sums[a])/(b-a)))
        b = a
    return found[::-1]


class Music:
    def __init__(self, low, mid, high):
        size = min(len(low), len(mid), len(high))
        self.length = size*TICK
        full = [math.sqrt(a*a+b*b+c*c) for a, b, c in zip(low, mid, high)]
        # The volume of the file says nothing about the music: level it first.
        usual = sorted(full)[int(size*.95)] if size else 0
        gain = USUAL/usual if usual > .001 else 0
        low, mid, high = ([v*gain for v in band[:size]] for band in (low, mid, high))
        kick, body, snare = attacks(low), attacks(mid), attacks(high)
        size = min(size, len(kick))
        rise = [kick[i]+snare[i] for i in range(size)]
        # Follow the loudness, so a soft break never looks as strong as a drop.
        loud = [low[i]+high[i] for i in range(size)]
        top = sorted(loud)[int(size*.95)] if size else 0
        peaks = []
        for i in range(2, size-2):
            if rise[i] > .25 and rise[i] == max(rise[max(0, i-6):i+7]):
                peaks.append((i*TICK, rise[i]*min(1, max(loud[i:i+6])/top) if top else 0))
        self.bars = []          # (start of a passage, seconds in its bar)
        self.hits, self.tempo = self.rank(peaks)
        # Which hits come from the bass or the kick, and how hard they push.
        self.bass = []
        for at, strength in self.hits:
            i = round(at/TICK)
            push = max(kick[max(0, i-2):i+3], default=0)
            self.bass.append(round(min(1, push*max(low[i:i+8], default=0)/USUAL), 3)
                             if push > .25 and push >= .6*max(snare[max(0, i-2):i+3], default=0) else 0)
        self.moments = self.find_moments()
        self.drops = self.find_drops(low)
        self.volume = [v*gain for v in full]
        self.curve = self.find_energy(kick, body, snare)
        self.sections = self.find_sections()

    def weight(self, t, parts):
        """How strong the track is at an accent, from 1 to 5: energy, then bass."""
        energy = next((e for a, b, e in parts if a <= t+.05 < b), parts[-1][2] if parts else .42)
        kick = any(push >= .5 and abs(at-t) <= .07 for (at, _), push in zip(self.hits, self.bass))
        return min(5, level_of(energy)+kick)

    def find_moments(self):
        """The hits where the bass or the kick stands out, a few seconds apart."""
        found = []
        for push, at in sorted(((push, at) for push, (at, _) in zip(self.bass, self.hits) if push >= .5),
                               key=lambda row: (-row[0], row[1])):
            if all(abs(at-other) >= 2.5 for other in found):
                found.append(at)
        return sorted(found)

    def find_energy(self, kick, body, snare):
        """Energy of every half second, smoothed over the beats around it."""
        size = len(kick)
        moves = [0, *accumulate(a+b+c for a, b, c in zip(kick, body, snare))]
        power = [0, *accumulate(v*v for v in self.volume[:size])]
        curve = []
        for at in range(0, size, BLOCK):
            # Two seconds hold at least two beats of a slow track.
            a, b = max(0, at-3*BLOCK//2), min(size, at+5*BLOCK//2)
            moved = (moves[b]-moves[a])/((b-a)*TICK)
            level = math.sqrt((power[b]-power[a])/(b-a))/USUAL
            busy = (moved-QUIET)/(BUSY-QUIET)
            # A quiet passage of a busy track is a breath: it counts for less.
            curve.append(max(0, min(1, busy))*max(.25, min(1, 1+math.log10(level+.001)*1.4)))
        return curve

    def find_sections(self):
        """Parts of the track with one energy each: (start, end, energy)."""
        found = sections(self.curve)
        merged = []
        for a, b, value in found:
            if merged and abs(value-merged[-1][2]) < CHANGE:
                c, _, other = merged.pop()
                a, value = c, (other*(a-c)+value*(b-a))/(b-c)
            merged.append((a, b, value))
        edges = [0]
        for a, _, _ in merged[1:]:
            # Start on the strong hit that opens the section.
            t = a*BLOCK*TICK
            near = [(strength-.35*abs(at-t), at) for at, strength in self.hits if abs(at-t) <= 1.2]
            edges.append(max(near)[1] if near else t)
        edges.append(self.length)
        return [(round(a, 2), round(b, 2), round(value, 3)) for a, b, (_, _, value) in zip(edges, edges[1:], merged)]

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
                self.bars.append((begin, bar))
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


def level_of(energy):
    """The nearest of the five levels, as the Music step names them."""
    return 1+sum(energy >= (LEVELS[n-1]+LEVELS[n])/2 for n in range(2, 6))


def corrected(sections, levels):
    """Sections of a track once the levels set by hand are applied."""
    edges = sorted({t for a, b, _ in sections for t in (a, b)} |
                   {t for a, b, _ in levels for t in (a, b) if sections and 0 < t < sections[-1][1]})
    found = []
    for a, b in zip(edges, edges[1:]):
        middle = (a+b)/2
        value = next(e for c, d, e in sections if c <= middle < d)
        for c, d, level in levels:
            if c <= middle < d:
                value = LEVELS[level]
        if found and found[-1][2] == value:
            a = found.pop()[0]
        found.append((a, b, value))
    return found


def check_energy(energy):
    """Refuse a malformed list of corrections."""
    def number(v):
        return type(v) in (int, float) and 0 <= v <= 86400
    if (not isinstance(energy, dict) or not all(isinstance(energy.get(k, []), list) for k in ('splits', 'levels'))
            or not all(number(t) for t in energy.get('splits', []))
            or not all(isinstance(row, list) and len(row) == 3 and number(row[0]) and number(row[1])
                       and row[0] < row[1] and type(row[2]) is int and row[2] in LEVELS
                       for row in energy.get('levels', []))):
        raise ValueError('Invalid music energy.')


def levels(ffmpeg, path):
    """Loudness of the three bands."""
    with ThreadPoolExecutor(len(BANDS)) as pool:
        found = list(pool.map(lambda band: envelope(ffmpeg, path, *band), BANDS))
    size = min(map(len, found))
    if not size:
        raise ValueError(f'Cannot listen to {Path(path).name}.')
    return tuple(band[:size] for band in found)
