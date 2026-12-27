"""The visual identity of the shorts: a digital glitch and a series title.

The glitch punctuates the edit. A short burst marks each cut, change of layout
and drop: colours split by a few pixels, a few lines slip and the grain rises.
The picture stays clean when a trick lands. Nothing here moves a cut, a trick
or the music, and the overall brightness never changes, so nothing flashes.

Bursts are drawn from the short itself: the preview and every export show the
same ones. Times are in frames of the short.
"""
import hashlib
import json
import os
import random
import re
from pathlib import Path

import moves

FONT = Path(__file__).resolve().parent.parent/'assets'/'fonts'/'VT323-Regular.ttf'
STORE = Path.home()/'.fpv-cut'/'style.json'
KEYS = 'glitch', 'glitchLevel', 'title', 'series', 'episode', 'colour'
COLOUR = '#ffffff'
NAME, HOOK = 24, 40     # Longest series name and opening text
TEXT = r'[ -~\u00a0-\u017e\u2013\u2014\u2018\u2019\u201c\u201d\u2026\u20ac]*'

# From 1, light, to 5, extreme: how far the picture moves, how many parts of it,
# how thick they are, the grain of a burst and the strength of each of its frames.
LEVELS = {1: (1, 1, 1, (12, 6), (1, .8, .55, .35, .2)),
          2: (2.5, 2, 1, (18, 10), (1, .9, .7, .5, .25)),
          3: (4.5, 3, 2, (24, 14), (1, .95, .8, .6, .4, .2)),
          4: (6.5, 4.5, 2, (30, 18), (1, 1, .9, .75, .55, .35, .2)),
          5: (9, 6.5, 3, (38, 24), (1, 1, 1, .9, .75, .55, .35, .2))}
LEVEL = 2
APART = 10              # At most three bursts a second, whatever the level
CLEAN = 1, 7            # Frames kept clean before and from a landing
GRID = 27, 240          # Columns and rows that can slip on their own
SPLIT = 3               # Colours, in pixels of a 1080 wide picture
SLIP = 4, 16            # Lines
JUMP = 24, 60           # Blocks
FURTHEST = 100          # One byte holds a move and its colour split
GRAIN = 3

ADVANCE = .4            # Width of any character, for a height of 1
READ = 54, 78           # The opening text leaves with a burst between these


def check(options):
    if type(options.get('glitch', False)) is not bool:
        raise ValueError('Invalid short option.')
    level = options.get('glitchLevel', LEVEL)
    if type(level) is not int or level not in LEVELS:
        raise ValueError(f'The glitch must be a whole number from 1 to {max(LEVELS)}.')
    if type(options.get('title', True)) is not bool:
        raise ValueError('Invalid short option.')
    text(options.get('series', ''), NAME, 'The series name')
    episode = options.get('episode', 1)
    if type(episode) is not int or not 1 <= episode <= 9999:
        raise ValueError('The first episode must be a whole number from 1 to 9999.')
    if not isinstance(options.get('colour', COLOUR), str) or not re.fullmatch('#[0-9a-fA-F]{6}', options.get('colour', COLOUR)):
        raise ValueError('Invalid series colour.')


def text(value, limit, what):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'{what} can hold {limit} characters.')
    if not re.fullmatch(TEXT, value):
        raise ValueError(f'{what} can hold letters, digits and punctuation, without emoji.')
    return ' '.join(value.split())


def remembered():
    """The style of the last series exported on this computer."""
    try:
        saved = json.loads(STORE.read_text(encoding='utf-8'))
        style = {k: saved[k] for k in KEYS if k in saved}
        check(style)
        return style
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def remember(options, count):
    """Offer this style, and the next free episode, to the next projects."""
    style = {k: options[k] for k in KEYS if k in options}
    if not style.get('series'):
        return
    before = remembered()
    style['episode'] = min(9999, style.get('episode', 1)+count)
    if before.get('series') == style['series']:
        style['episode'] = max(style['episode'], before.get('episode', 1))
    if style == before:
        return
    try:
        STORE.parent.mkdir(exist_ok=True)
        part = STORE.with_suffix('.tmp')
        part.write_text(json.dumps(style, ensure_ascii=False), encoding='utf-8')
        os.replace(part, STORE)
    except OSError:
        pass  # A convenience only: never lose an export over it.


def bursts(plan, landings, passages=(), level=1):
    """Where the picture glitches, as (frame, strength of each frame)."""
    fade = LEVELS[level][4]
    # A loop hides where the video starts again: leave that place alone.
    loop = 'loop' in plan
    total, at, wanted = plan['frames'], 0, [] if loop else [(0, 1)]
    for k, (_, _, size) in enumerate(plan['segments']):
        if k:
            wanted.append((at, .55+.4*moves.strength(plan, k)))
        at += size
    wanted += [(t, 1) for t in plan.get('drops', ())]
    wanted += [(t, .8) for start, frames in passages for t in (start, start+frames)]
    # The last frames answer the first ones when the video starts again.
    ending = total-len(fade)
    found = [(ending, [round(.9*v, 3) for v in fade[::-1]])] if ending >= APART and not loop else []
    for at, power in sorted(set(wanted), key=lambda b: (-b[1], b[0])):
        if 0 <= at < (ending if loop else total) and all(abs(at-other) >= APART for other, _ in found):
            found.append((at, [round(power*v, 3) for v in fade]))
    clean = {n for t in landings for n in range(t-CLEAN[0], t+CLEAN[1])}
    result = []
    for at, powers in sorted(found):
        powers = [0 if at+n in clean or at+n >= total else p for n, p in enumerate(powers)]
        if any(powers):
            result.append((at, powers))
    return result


def lines(value):
    """Break the opening text into one or two balanced lines."""
    if len(value) <= HOOK//2 or ' ' not in value:
        return [value]
    space = min((i for i, c in enumerate(value) if c == ' '), key=lambda i: abs(i-len(value)/2))
    return [value[:space], value[space+1:]]


def describe(options, choice, plan, number, landings, passages=()):
    """Everything that identifies one short. Empty without glitch and texts."""
    look = {}
    level = options.get('glitchLevel', LEVEL)
    found = bursts(plan, landings, passages, level)
    if options.get('glitch', False):
        look.update(bursts=found, level=level, seed=plan.get('key', ''))
    series = text(options.get('series', ''), NAME, 'The series name')
    if series and options.get('title', True):
        # One word, like the stamp of a surveillance camera.
        look.update(title=f"{series.upper().replace(' ', '_')}_{options.get('episode', 1)+number:03d}",
                    colour=options.get('colour', COLOUR))
    hook = text(choice.get('hook', ''), HOOK, 'The opening text')
    if hook:
        ends = [at for at, _ in found if READ[0] <= at <= READ[1]]
        look.update(hook=lines(hook.upper()), until=min(ends, default=READ[1]))
    return look


def active(look, first, frames):
    """Strength of the glitch on each frame that has one, from a frame on."""
    return {at+n-first: power for at, powers in look.get('bursts', ()) for n, power in enumerate(powers)
            if power and first <= at+n < first+frames}


def slips(look, first, frames, scale):
    """Sideways moves of every part of the picture, as raw RGB frames.

    128 stands still. Each colour has its own move, which splits them.
    """
    powers, still = active(look, first, frames), bytes([128])*(3*GRID[0]*GRID[1])
    columns, rows = GRID
    reach, amount, thick = LEVELS[look['level']][:3]

    def frame(n):
        power, rng = powers[n], random.Random(f"{look['seed']}:{first+n}")
        cells = [[0]*columns for _ in range(rows)]

        def shift(low, high):
            return round(rng.choice((-1, 1))*min(FURTHEST, reach*rng.uniform(low, high))*scale)
        for _ in range(round((1+4*power)*amount)):
            top, size, move = rng.randrange(rows), thick*rng.choice((1, 1, 2, 3, 6)), shift(SLIP[0]*power, SLIP[1]*power)
            for row in cells[top:top+size]:
                row[:] = [move]*columns
        for _ in range(round(2*power*amount)):
            top, left, move = rng.randrange(rows-5), rng.randrange(columns-3), shift(*JUMP)
            width = rng.choice((2, 3))
            for row in cells[top:top+thick*rng.choice((3, 4, 5))]:
                row[left:left+width] = [move]*width
        split = max(1, round(SPLIT*reach*power*scale))
        return bytes(v for row in cells for move in row for v in (128+move+split, 128+move, 128+move-split))
    return b''.join(frame(n) if n in powers else still for n in range(frames))


def quote(value):
    """A value that FFmpeg reads as it is, inside a filter graph."""
    value = re.sub(r"([\\':])", r'\\\1', str(value))
    return re.sub(r"([\\'\[\],;])", r'\\\1', value)


def write(value, size, x, y, colour, scale, extra=''):
    return (f'drawtext=fontfile={quote(FONT.as_posix())}:expansion=none:text={quote(value)}:fontsize={size}:'
            f'fontcolor={colour}:borderw={max(1, round(3*scale))}:bordercolor=0x000000@0.55:x={x}:y={y}{extra}')


def opening(look, width, height, extra=''):
    """The opening text, above the middle picture and below the app's tabs."""
    scale = min(width, height)/1080
    size = round(min(124*scale, .87*width/(ADVANCE*max(map(len, look['hook'])))))
    middle = 336*scale if height > width else 260*scale
    top = middle-size*.9*len(look['hook'])/2
    return [write(line, size, '(w-text_w)/2', round(top+size*.9*k), 'white', scale, extra)
            for k, line in enumerate(look['hook'])]


def finish(look, width, height, first, frames, slipping=None, matrix='bt709', pixels='yuv420p'):
    """Filters that dress a finished picture, from [look] to [out].

    slipping is the number of the input that holds slips().
    """
    scale, texts, grain = min(width, height)/1080, [], []
    powers = active(look, first, frames)
    on = '+'.join(f'eq(n,{n})' for n in sorted(powers))
    if 'bursts' in look:
        # Smaller previews average less grain away, so they need less of it.
        soft = scale**.5
        seed = int(hashlib.sha256(f"{look['seed']}:{first}".encode()).hexdigest()[:6], 16)
        grain.append(f'noise=all_seed={seed}:c0s={max(1, round(GRAIN*soft))}:allf=t')
        if powers:
            luma, colour = (round(v*soft) for v in LEVELS[look['level']][3])
            grain.append(f"noise=enable='{on}':all_seed={seed+1}:c0s={luma}:c1s={colour}:c2s={colour}:allf=t")
    if 'title' in look:
        size = round(62*scale)
        # Top right, below the app's tabs: no layout or camera format moves it.
        y = round((140 if height > width else 40)*scale)
        texts.append(write(look['title'], size, f'w-text_w-{round(60*scale)}', y, '0x'+look['colour'][1:], scale))
    if 'hook' in look and first < look['until']:
        texts += opening(look, width, height, f":enable='lt(n,{look['until']-first})'")
    if slipping is None:
        return f"[look]{','.join(texts+grain) or 'null'}[out]"
    # The texts glitch with the picture. RGB loses the strongest colours of an
    # analog picture, so only the frames of a burst go through it.
    return (f"[look]{','.join([*texts, 'split'])}[calm][source];"
            f'[source]scale=in_color_matrix={matrix},format=gbrp[colours];'
            f'[{slipping}:v]scale={width}:{height}:flags=neighbor,format=gbrp,split[across][still];'
            '[still]lutrgb=128:128:128[down];'
            f'[colours][across][down]displace=edge=mirror,scale=out_color_matrix={matrix},format={pixels}[slipped];'
            f"[calm][slipped]overlay=format={pixels[:-1]}:enable='{on}',{','.join(grain)}[out]")
