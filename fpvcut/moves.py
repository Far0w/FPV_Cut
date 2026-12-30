"""Speed changes inside a shot, and the zoom on impact.

A move is [landing, first speed, last speed]. The landing is the frame of the
shot, counted from its cut, where the action meets the music. The shot starts
fast, slows down to normal speed on the landing and speeds up again to the next
cut. Planning never goes below normal speed. An effect may slow the landing down
to half speed, in flights with 60 pictures per second: still no picture twice.
"""
import math
from planner import FPS

NORMAL = 1, 1
FASTEST = 3
HIT, HIT_FADE = .12, .12*FPS        # Extra size on the landing, frames to fade
SLOWEST, EASE = .5, 5               # Speed of the slow motion, frames to reach it
CUT, CUT_FADE = .05, .08*FPS        # The same on a cut, smaller and shorter


def offset(n, size, move):
    """Source frames between the cut and output frame n."""
    if not move:
        return n
    at, first, last = move
    if n <= at:
        return first*n+(1-first)*n*n/(2*at) if at else 0
    extra = n-at
    return at*(first+1)/2+extra+(last-1)*extra*extra/(2*(size-at))


def slowed(size, move, slow):
    """Source frames between the cut and each output frame, with a slow motion.

    slow is [landing, frames before, frames after]. The landing still shows the
    same picture. A side without slow motion does not change at all.
    """
    at, before, after = slow
    _, first, last = move or [at, *NORMAL]

    def speed(n):
        away = at-before-n if n < at else n-at-after
        share = 0 if not (before if n < at else after) else min(1, max(0, 1-away/EASE))
        usual = first+(1-first)*n/at if n < at else 1+(last-1)*(n-at)/(size-at)
        return usual+(SLOWEST-usual)*share
    places = [0]*(size+1)
    places[at] = offset(at, size, move)
    for n in range(at, size):
        places[n+1] = places[n]+speed(n+.5)
    for n in range(at-1, -1, -1):
        places[n] = places[n+1]-speed(n+.5)
    if not before:
        places[:at] = [offset(n, size, move) for n in range(at)]
    return places


def span(size, move):
    """Source frames that a shot uses."""
    return math.ceil(round(offset(size, size, move), 6))


def landing(move):
    """Source frames between the cut and the landing."""
    return round(offset(move[0], move[0]+1, move))


def sources(plan):
    """What a plan takes from each flight: name, first frame, frames."""
    moves = plan.get('moves') or [None]*len(plan['segments'])
    return [(name, start, span(size, move)) for (name, start, size), move in zip(plan['segments'], moves)]


def shifts(plan):
    """Frames by which the pilot moved each passage in its flight. Mostly 0."""
    return plan.get('shifts') or [0]*len(plan['segments'])


def valid(moves, segments):
    def number(v):
        return type(v) in (int, float) and 1 <= v <= FASTEST
    return isinstance(moves, list) and len(moves) == len(segments) and all(
        move is None or isinstance(move, list) and len(move) == 3 and type(move[0]) is int
        and 0 <= move[0] < size and number(move[1]) and number(move[2])
        for move, (_, _, size) in zip(moves, segments))


def picker(size, move, begin, frames, slow=None):
    """Which pictures of a 60 per second stream to show, as an FFmpeg expression.

    The stream starts at the picture of frame begin. Returns its length too.
    """
    if slow:
        places = slowed(size, move, slow)
        shown = [math.floor(2*places[n]+.5) for n in range(begin, begin+frames)]
    else:
        shown = [round(2*offset(n, size, move)) for n in range(begin, begin+frames)]
    first = shown[0]
    ticks = [n-first for n in shown]
    parts, i = [], 0
    while i < len(ticks):
        # At normal speed every second picture is shown: write one range.
        j = i
        while j+1 < len(ticks) and ticks[j+1]-ticks[j] == 2:
            j += 1
        parts += ([f'between(n,{ticks[i]},{ticks[j]})*not(mod(n-{ticks[i]},2))'] if j > i+1
                  else [f'eq(n,{t})' for t in ticks[i:j+1]])
        i = j+1
    return total(parts), first, ticks[-1]+1


def total(parts):
    """A sum in groups of 50: FFmpeg 9 refuses one of more than 100 terms."""
    while len(parts) > 50:
        parts = [f"({'+'.join(parts[i:i+50])})" for i in range(0, len(parts), 50)]
    return '+'.join(parts)


def push(energy):
    """Share of the zoom kept: all of it on energetic music, a third on a calm one."""
    return round(max(.35, min(1, .35+.65*(energy-.1)/.45)), 2)


def strength(plan, k):
    """Zoom of shot k. Plans made without listening keep the full one."""
    return push(plan['energy'][k]) if plan.get('energy') else 1


def zoom(move, begin, opening, strength=1, slow=None):
    """FFmpeg filter that pushes the picture towards the viewer, then lets go."""
    fade = HIT_FADE*(2.5 if slow and slow[2] else 1)     # It follows a slow motion.
    n = f'(on-1+{begin})'
    size = '1'
    if not opening:
        size += f'+{CUT*strength:g}*exp(-{n}/{CUT_FADE:g})'
    if move:
        size += f'+gte({n},{move[0]})*{HIT*strength:g}*exp(-max(0,{n}-{move[0]})/{fade:g})'
    if size == '1':
        return ''
    # Keep the middle in place: move each corner by the same share.
    edge = f'(1-1/({size}))/2'
    near, far = (lambda side: f'{side}*{edge}'), (lambda side: f'{side}*(1-{edge})')
    corners = dict(x0=near('W'), y0=near('H'), x1=far('W'), y1=near('H'),
                   x2=near('W'), y2=far('H'), x3=far('W'), y3=far('H'))
    return "perspective="+':'.join(f"{k}='{v}'" for k, v in corners.items())+':interpolation=cubic:eval=frame'
