"""1080 x 1920 compositions: Focus and Triptych. Source times are 30 fps ticks.

The planned sequence of a short never changes with its layout. Triptych is an
accent: the short stays in Focus, and one action gets slow, calm footage above
and below. The trick and the music do not move by a single frame.
"""
import hashlib
import json
import math
import re
from collections import defaultdict

from framing import cover, even
from motion import STEP
from planner import FPS, STRUCTURES, subtract

WIDTH, HEIGHT = 1080, 1920
LAYOUTS = ('focus', 'triptych', 'original')
BANDS = {'focus': (480, 960, 480), 'triptych': (640, 640, 640)}
ACCENT = 2              # Seconds of Triptych from the trick on
SLIVER = 10             # Never flash back to Focus for a few frames
SAFETY = 3*FPS          # Keep clear of signal loss
ENDING = 8*FPS         # Landing, disarming and handling
CALM = 3.4, 5.0         # Average and peak change on screen, at playback speed
GROUNDED = 3           # Below this change at normal speed, the drone hardly flies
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
        accent = item.get('accent', {})
        if (not isinstance(accent, dict) or accent.get('seconds', ACCENT) not in (0, 1, 1.5, 2, 3, 4)
                or not all(moment(m) for m in (accent.get('clip'), item.get('opening')))
                or item.get('structure', 'free') not in STRUCTURES):
            raise ValueError('Invalid short opening or accent.')
        swaps = item.get('swaps', [])
        if not isinstance(swaps, list) or len(swaps) > 500 or not all(
                isinstance(s, list) and len(s) == 3 and isinstance(s[0], str)
                and all(type(n) is int and 0 <= n < 2**40 for n in s[1:]) for s in swaps):
            raise ValueError('Invalid replaced cut.')


def moment(value):
    """Clips have no identity of their own: name them by flight and time."""
    return value is None or (isinstance(value, dict) and isinstance(value.get('name'), str)
                             and type(value.get('t')) in (int, float) and 0 <= value['t'] < 1e9)


def accent_range(plan, marks, stars, clip=None, seconds=None):
    """The passage of one short shown as a Triptych: clip, first frame, length.

    It begins on the trick, so the layout changes on the beat. By default it
    underlines the best trick after the opening, which stays large, and leaves
    room to come back to Focus before the end when another trick allows it.
    None when the short only holds automatic cuts.
    """
    seconds = ACCENT if seconds is None else seconds
    ratings = {p['clip']: p['rating'] for p in plan['pairs']}
    shots, cursor = {}, 0
    for index, (_, start, size) in zip(plan['order'], plan['segments']):
        if index is not None:
            shots[index] = cursor, size, marks[index]-start
        cursor += size
    if not shots:
        return None
    if clip not in shots:
        def order(i):
            first, size, lead = shots[i]
            opening = len(shots) > 1 and not first
            ending = first+size == cursor and size-lead < seconds*FPS+SLIVER
            return opening, ending, -stars[i], -ratings.get(i, 0), first
        clip = min(shots, key=order)
    first, size, lead = shots[clip]
    if not seconds:
        return clip, first, size
    length = min(size, round(seconds*FPS))
    # A trick close to the end of its shot starts the accent a little earlier.
    begin = min(lead, max(0, size-min(length, FPS)))
    end = min(size, begin+length)
    if begin < SLIVER:
        begin = 0
    if size-end < SLIVER:
        end = size
    return clip, first+begin, end-begin


def pieces(segments, accent=None):
    """Split the shots where the layout changes: name, source, length, inside."""
    result, cursor = [], 0
    begin, end = (accent['start'], accent['start']+accent['frames']) if accent else (0, 0)
    for name, start, size in segments:
        cuts = sorted({0, size} | {t-cursor for t in (begin, end) if 0 < t-cursor < size})
        for a, b in zip(cuts, cuts[1:]):
            result.append((name, start+a, b-a, begin <= cursor+a < end))
        cursor += size
    return result


def calm_windows(track, spans, need, rate):
    """Continuous passages slow enough for an outer band, calmest first.

    A drone waiting on the ground is calmer than any flight, so passages that
    hardly move come last.
    """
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
                still = 10 if mean < GROUNDED*rate else 0
                found.append((round(mean+peak/2+still, 3), start))
    return sorted(found)


def outer_shots(plan, passages, tracks, rates, blocked, lengths, picks=None):
    """Fill the outer bands of each passage, a (first frame, length) pair.

    No frame may appear twice anywhere in this short.

    A slot holds None as a name when no calm footage is left. It then shows
    the blurred main picture. Manual picks only have to respect exclusions.
    """
    picks = picks or {}
    slots = [dict(slot=f'{band}-{k}', band=band, start=start, frames=frames)
             for k, (start, frames) in enumerate(passages) for band in ('top', 'bottom')]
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
