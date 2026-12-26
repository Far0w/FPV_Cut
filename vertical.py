"""1080 x 1920 compositions: Focus and Triptych. Source times are 30 fps ticks.

The planned sequence of a short never changes with its layout. Triptych adds
slow, calm footage above and below. Every outer cut falls on a main cut.
"""
import hashlib
import json
import math
import re
from collections import defaultdict

from framing import cover, even
from motion import STEP
from planner import FPS, subtract

WIDTH, HEIGHT = 1080, 1920
LAYOUTS = ('focus', 'triptych', 'original')
BANDS = {'focus': (480, 960, 480), 'triptych': (640, 640, 640)}
HOLD = 3*FPS            # Shortest time an outer shot stays on screen
SAFETY = 3*FPS          # Keep clear of signal loss
ENDING = 8*FPS         # Landing, disarming and handling
CALM = 3.4, 5.0         # Average and peak change on screen, at playback speed
LINE = 4


def check_layouts(value):
    if (not isinstance(value, list) or not value or len(set(map(str, value))) != len(value)
            or any(v not in LAYOUTS for v in value)):
        raise ValueError('Tick at least one layout: Focus, Triptych or the first video frame.')


def chosen_layouts(options, choice):
    """Every version to export. A short can differ from the batch."""
    # Early 0.15 test projects saved a single layout.
    picked = next((d['layouts'] if 'layouts' in d else [d['layout']]
                   for d in (choice, options) if 'layouts' in d or 'layout' in d), ['focus'])
    check_layouts(picked)
    return [v for v in LAYOUTS if v in picked]


def plan_key(plan):
    """Name a sequence, so saved layout choices never apply to another one."""
    raw = json.dumps([plan['start'], plan['segments']])
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def check_compositions(items):
    if not isinstance(items, dict) or len(items) > 1000:
        raise ValueError('Invalid short layouts.')
    for key, item in items.items():
        if (not re.fullmatch('[0-9a-f]{16}', key) or not isinstance(item, dict)
                or not isinstance(item.get('picks', {}), dict)):
            raise ValueError('Invalid short layout.')
        chosen_layouts({}, item)
        for slot, pick in item.get('picks', {}).items():
            if not re.fullmatch(r'(top|bottom)-\d{1,3}', slot):
                raise ValueError('Invalid outer shot.')
            if pick is not None and not (
                    isinstance(pick, dict) and isinstance(pick.get('name'), str)
                    and type(pick.get('start')) is int and 0 <= pick['start'] < 2**40):
                raise ValueError('Invalid outer shot.')


def groups(plan):
    """Merge short main shots, so the outer pictures do not flicker."""
    result, start, size, cursor = [], 0, 0, 0
    for _, _, n in plan['segments']:
        size += n
        cursor += n
        if size >= HOLD:
            result.append((start, size))
            start, size = cursor, 0
    if size:
        if result and size < HOLD*2//3:
            start, before = result.pop()
            size += before
        result.append((start, size))
    return result


def calm_windows(track, spans, need, rate):
    """Continuous passages slow enough for an outer band, calmest first."""
    ticks = [b-a for a, b in zip(track.energy, track.energy[1:])]
    found = []
    for a, b in spans:
        for start in range(a, b-need+1, FPS//2):
            values = ticks[start//STEP:math.ceil((start+need)/STEP)]
            if not values:
                continue
            mean = sum(values)/len(values)*rate
            # Ignore the single most extreme sample, often a compression pulse.
            peak = (sorted(values)[-2] if len(values) > 5 else max(values))*rate
            if mean <= CALM[0] and peak <= CALM[1]:
                found.append((round(mean+peak/2, 3), start))
    return sorted(found)


def outer_shots(plan, tracks, rates, blocked, lengths, picks=None):
    """Fill the outer bands, without reusing a frame anywhere in this short.

    A slot holds None as a name when no calm footage is left. It then shows
    the blurred main picture. Manual picks only have to respect exclusions.
    """
    picks = picks or {}
    slots = [dict(slot=f'{band}-{k}', band=band, start=start, frames=frames)
             for k, (start, frames) in enumerate(groups(plan)) for band in ('top', 'bottom')]
    used = defaultdict(list)
    for name, start, size in plan['segments']:
        used[name].append((start, start+size))

    def need(slot, name):
        return math.ceil(slot['frames']*rates[name])

    def allowed(name, start, size):
        return start+size <= lengths[name] and all(
            b <= start or a >= start+size for a, b in blocked.get(name, ()))

    for slot in slots:
        pick = picks.get(slot['slot'], False)
        slot.update(name=None, source=0, rate=1, manual=pick is not False)
        if pick:
            name = pick['name']
            if name in rates and allowed(name, pick['start'], need(slot, name)):
                slot.update(name=name, source=pick['start'], rate=rates[name])
                used[name].append((pick['start'], pick['start']+need(slot, name)))
            else:
                slot.update(manual=False, refused=True)
    spans = {}
    for name, track in tracks.items():
        # A crash suggestion is enough to rule out an automatic outer shot. The
        # drone is then often carried by hand, and the flight controller shows
        # its statistics after the last landing.
        masks = list(blocked.get(name, ()))
        hits = sorted(round(hit['t']*FPS) for hit in track.crashes)
        masks += [(t-FPS, t+6*FPS) for t in hits]
        masks.append((0, 3*FPS))
        ending = min([lengths[name]-ENDING]+[t-FPS for t in hits[-1:]])
        masks.append((max(0, ending), lengths[name]))
        masks += [(a-SAFETY, b+SAFETY) for a, b in track.static]
        spans[name] = [(a+FPS//2, b-FPS//2) for a, b in subtract(track.spans, masks) if b-a > FPS]
    cache = {}

    def choices(slot):
        rows = []
        for name, track in tracks.items():
            size = need(slot, name)
            if (name, size) not in cache:
                cache[name, size] = calm_windows(track, spans[name], size, rates[name])
            rows.extend((score, name, start) for score, start in cache[name, size]
                        if all(b+FPS//2 <= start or a >= start+size+FPS//2 for a, b in used[name]))
        return sorted(rows)
    # Long passages are the hardest to fill, so they choose first.
    for slot in sorted(slots, key=lambda slot: -slot['frames']):
        if slot['manual']:
            continue
        rows = choices(slot)
        if rows:
            _, name, start = rows[0]
            slot.update(name=name, source=start, rate=rates[name])
            used[name].append((start, start+need(slot, name)))
    for slot in slots:
        # Offer separate passages, not the same one shifted by half a second.
        options = []
        for _, name, start in choices(slot):
            if all(n != name or abs(start-s) >= need(slot, name) for n, s in options):
                options.append((name, start))
                if len(options) == 6:
                    break
        slot['options'] = [dict(name=n, start=s) for n, s in options]
    return slots


def outer_ranges(slots):
    return [(s['name'], s['source'], math.ceil(s['frames']*s['rate'])) for s in slots if s['name']]


def shade(light, colour):
    return f"lutyuv=y='16+(val-16)*{light}':u='128+(val-128)*{colour}':v='128+(val-128)*{colour}'"


def graph(layout, width, height, main, outer, flags='lanczos'):
    """Join the three bands. Inputs are filter chains that end on 30 fps frames.

    main and each outer item are (chain, picture, matrix). An outer item is
    None to extend the main picture, dark and blurred.
    """
    heights = [even(h*height/HEIGHT) for h in BANDS[layout]]
    heights[1] = height-heights[0]-heights[2]
    chain, pic, matrix = main
    blurred = sum(item is None for item in outer)
    steps = [f"[0:v:0]{chain},split={1+bool(blurred)}[main]"+('[back]' if blurred else ''),
             f"[main]{cover(pic, width, heights[1], matrix, flags)}[middle]"]
    names = ['', '[middle]', '']
    if blurred:
        # A wide blur loses nothing at quarter size and renders much faster.
        small = even(width/4), even(height/4)
        steps.append(f"[back]{cover(pic, *small, matrix, 'fast_bilinear')},gblur=sigma={small[0]/34:.2f},"
                     f"{shade(.42, .8)},split={blurred}"
                     + ''.join(f'[back{i}]' for i, item in enumerate(outer) if item is None))
    source = 1
    for i, item in enumerate(outer):
        place = 2*i
        names[place] = f'[outer{i}]'
        if item is None:
            # Enlarge only the visible band.
            band = even(heights[place]/4)
            steps.append(f'[back{i}]crop=iw:{band}:0:{0 if not i else small[1]-band},'
                         f'scale={width}:{heights[place]}:flags=bicubic,setsar=1[outer{i}]')
        else:
            chain, other, tint = item
            steps.append(f'[{source}:v:0]{chain},{cover(other, width, heights[place], tint, flags)},'
                         f'{shade(.5, .75)}[outer{i}]')
            source += 1
    line = max(2, even(LINE*width/WIDTH))
    bars = ','.join(f'drawbox=0:{y-line//2}:{width}:{line}:black:fill'
                    for y in (heights[0], height-heights[2]))
    steps.append(''.join(names)+f'vstack=3,{bars},setsar=1[out]')
    return ';'.join(steps)
