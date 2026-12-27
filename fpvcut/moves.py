"""Speed changes inside a shot, and the zoom on impact.

A move is [landing, first speed, last speed]. The landing is the frame of the
shot, counted from its cut, where the action meets the music. The shot starts
fast, slows down to normal speed on the landing and speeds up again to the next
cut. It never runs below normal speed, so no picture is ever shown twice.
"""
import math
from planner import FPS

NORMAL = 1, 1
FASTEST = 3
HIT, HIT_FADE = .12, .12*FPS        # Extra size on the landing, frames to fade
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


def valid(moves, segments):
    def number(v):
        return type(v) in (int, float) and 1 <= v <= FASTEST
    return isinstance(moves, list) and len(moves) == len(segments) and all(
        move is None or isinstance(move, list) and len(move) == 3 and type(move[0]) is int
        and 0 <= move[0] < size and number(move[1]) and number(move[2])
        for move, (_, _, size) in zip(moves, segments))


def picker(size, move, begin, frames):
    """Which pictures of a 60 per second stream to show, as an FFmpeg expression.

    The stream starts at the picture of frame begin. Returns its length too.
    """
    first = round(2*offset(begin, size, move))
    ticks = [round(2*offset(n, size, move))-first for n in range(begin, begin+frames)]
    parts, i = [], 0
    while i < len(ticks):
        # At normal speed every second picture is shown: write one range.
        j = i
        while j+1 < len(ticks) and ticks[j+1]-ticks[j] == 2:
            j += 1
        parts.append(f'between(n,{ticks[i]},{ticks[j]})*not(mod(n-{ticks[i]},2))' if j > i+1
                     else '+'.join(f'eq(n,{t})' for t in ticks[i:j+1]))
        i = j+1
    return '+'.join(parts), first, ticks[-1]+1


def push(energy):
    """Share of the zoom kept: all of it on energetic music, a third on a calm one."""
    return round(max(.35, min(1, .35+.65*(energy-.1)/.45)), 2)


def strength(plan, k):
    """Zoom of shot k. Plans made without listening keep the full one."""
    return push(plan['energy'][k]) if plan.get('energy') else 1


def zoom(move, begin, opening, strength=1):
    """FFmpeg filter that pushes the picture towards the viewer, then lets go."""
    n = f'(on-1+{begin})'
    size = '1'
    if not opening:
        size += f'+{CUT*strength:g}*exp(-{n}/{CUT_FADE:g})'
    if move:
        size += f'+gte({n},{move[0]})*{HIT*strength:g}*exp(-max(0,{n}-{move[0]})/{HIT_FADE:g})'
    if size == '1':
        return ''
    # Keep the middle in place: move each corner by the same share.
    edge = f'(1-1/({size}))/2'
    near, far = (lambda side: f'{side}*{edge}'), (lambda side: f'{side}*(1-{edge})')
    corners = dict(x0=near('W'), y0=near('H'), x1=far('W'), y1=near('H'),
                   x2=near('W'), y2=far('H'), x3=far('W'), y3=far('H'))
    return "perspective="+':'.join(f"{k}='{v}'" for k, v in corners.items())+':interpolation=cubic:eval=frame'
