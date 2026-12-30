"""1080 x 1920 compositions: Focus and Triptych. Source times are 30 fps ticks.

The planned sequence of a short never changes with its layout. The Triptych
version alternates: slow, calm footage above and below on the way to a trick,
Focus on the trick. Tricks and music do not move by a single frame.
"""
import hashlib
import json
import math
import re
from collections import defaultdict

import identity
from framing import cover, even
from motion import STEP
from moves import shifts, sources
from planner import FPS, STRUCTURES, subtract

WIDTH, HEIGHT = 1080, 1920
LAYOUTS = ('focus', 'triptych', 'original')
BANDS = {'focus': (480, 960, 480), 'triptych': (640, 640, 640)}
# How often the layout changes: seconds between two returns to Focus, share of
# Triptych in between, fewest frames either layout stays on screen, and shortest
# even part, in seconds, of the time between two music accents. With 0, only
# tricks and strong accents bring Focus back. None also skips some of them.
PACE = {1: (10, .3, 30, None), 2: (7, .4, 30, None), 3: (4.5, .45, 30, 0), 4: (2.7, .5, 22, 1), 5: (1.7, .55, 18, .6)}
SWITCHING = 3
SAFETY = 3*FPS          # Keep clear of signal loss
AROUND = 5*FPS          # An excluded passage is rarely the only bad one of its scene
NEAR = 30*FPS           # Footage this close to a good moment is as good
ENDING = 8*FPS         # Landing, disarming and handling
CALM = 3.4, 5.0         # Average and peak change on screen, at playback speed
GROUNDED = 3           # Below this change at normal speed, the drone hardly flies
LINE = 4
CONTRAST = 'eq=contrast=1.18:saturation=1.25:gamma=0.95'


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


def switching(options, choice):
    """How often one short changes layout. A short can differ from the batch."""
    rate = choice.get('switching', options.get('switching', SWITCHING))
    if type(rate) is not int or rate not in PACE:
        raise ValueError(f'Layout changes must be a whole number from 1 to {max(PACE)}.')
    return rate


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
        if type(item.get('skip', False)) is not bool:
            raise ValueError('Invalid short selection.')
        identity.text(item.get('hook', ''), identity.HOOK, 'The opening text')
        if 'cover' in item and not (type(item['cover']) is int and 0 <= item['cover'] < 2**20):
            raise ValueError('Invalid cover.')
        if not moment(item.get('opening')) or item.get('structure', 'free') not in STRUCTURES:
            raise ValueError('Invalid short opening or structure.')
        switching({}, item)
        swaps = item.get('swaps', [])
        if not isinstance(swaps, list) or len(swaps) > 500 or not all(
                isinstance(s, list) and len(s) == 3 and isinstance(s[0], str)
                and all(type(n) is int and 0 <= n < 2**40 for n in s[1:]) for s in swaps):
            raise ValueError('Invalid replaced cut.')
        moved = item.get('shifts', [])
        if not isinstance(moved, list) or len(moved) > 500 or not all(
                isinstance(s, list) and len(s) == 4 and isinstance(s[0], str) and type(s[3]) is int and abs(s[3]) < 2**20
                and all(type(n) is int and 0 <= n < 2**40 for n in s[1:3]) for s in moved):
            raise ValueError('Invalid shifted shot.')


def moment(value):
    """Clips have no identity of their own: name them by flight and time."""
    return value is None or (isinstance(value, dict) and isinstance(value.get('name'), str)
                             and type(value.get('t')) in (int, float) and 0 <= value['t'] < 1e9)


def switches(plan, marks, beats, stars, rate=SWITCHING):
    """Passages of a short shown as a Triptych, as (first frame, length).

    Every trick lands in Focus: a passage leads up to it and ends exactly on
    it, so the picture grows with the action. Other changes fall on cuts and on
    the music. beats holds (frame, rating) pairs, counted from the first frame
    of the short. A higher rate changes more often.
    """
    period, share, least, part = PACE[rate]
    tricks, cuts, total = {}, set(), 0
    moves = plan.get('moves') or [None]*len(plan['order'])
    for index, (_, start, size), move, by in zip(plan['order'], plan['segments'], moves, shifts(plan)):
        cuts.add(total)
        if index is not None:
            # A passage moved by hand keeps its place on the music.
            tricks[total+(move[0] if move else marks[index]+by-start)] = 10+stars[index]
        total += size
    marked = sorted({at for at, _ in beats})
    points = cuts | set(marked) | set(plan.get('hits', ()))
    # When nobody listened to the track, even parts of the time between two
    # accents are the likeliest place for a beat.
    for a, b in zip(marked, marked[1:]) if part and 'hits' not in plan else ():
        count = 2**max(0, int(math.log2(max(1, (b-a)/FPS/part))))
        points |= {round(a+(b-a)*n/count) for n in range(1, count)}
    points = sorted(t for t in points if 0 < t < total and t not in tricks)
    landings = {at: rating for at, rating in beats if rating >= 4 and 0 < at < total} | tricks
    position = min(tricks, default=0)
    period, found = min(period*FPS, total*.6), []

    def passages(begin, end, last):
        """Share the time between two landings into about one passage a period."""
        most = max(1, round((end-begin)/period)) if part else 1
        for count in range(most, 0, -1):
            cycle = (end-begin)/count
            goals = [begin+cycle*(n-late) for n in range(1, count+1) for late in (share, 0)]
            # The trick closes the last passage. After the last trick, end large.
            goals = goals[:-2] if last else goals[:-1]
            paths = {begin: (0, ())}
            for goal in goals:
                paths = {t: min((cost+abs(t-goal), (*path, t)) for at, (cost, path) in paths.items() if at+least <= t)
                         for t in points if min(paths, default=end)+least <= t <= end-least}
            if paths and goals:
                times = [*min(paths.values())[1], *([] if last else [end])]
                return [(a, b-a) for a, b in zip(times[::2], times[1::2])]
        return []
    while True:
        ahead = sorted(t for t in landings if t >= position+2*least and t <= total-least//2)
        if part is None:
            # Fewer changes: keep the strongest landing around each period.
            ahead = [t for t in ahead if t >= position+.6*period]
            near = [t for t in ahead if t <= position+1.6*period]
            ahead = [max(near, key=lambda t: (landings[t], -abs(t-position-period)))] if near else ahead
        stop = ahead[0] if ahead else total
        # Never hide an earlier trick behind a small picture.
        begin = max([position, *(t for t in tricks if t < stop)])
        found.extend(passages(begin, stop, not ahead))
        if not ahead:
            return found
        position = stop


def pieces(segments, passages=(), others=()):
    """Split the shots where the layout changes, and at other frames of the short.

    Name, source, length, inside, then the shot and where the part starts in it.
    """
    result, cursor = [], 0
    changes = {t for start, frames in passages for t in (start, start+frames)} | set(others)
    for k, (name, start, size) in enumerate(segments):
        cuts = sorted({0, size} | {t-cursor for t in changes if 0 < t-cursor < size})
        for a, b in zip(cuts, cuts[1:]):
            inside = any(t <= cursor+a < t+n for t, n in passages)
            result.append((name, start+a, b-a, inside, k, a))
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


def outer_shots(plan, passages, tracks, rates, blocked, lengths, picks=None, liked=None):
    """Fill the outer bands of each passage, a (first frame, length) pair.

    No frame may appear twice anywhere in this short.

    A slot holds None as a name when no calm footage is left. It then shows
    the blurred main picture. Manual picks only have to respect exclusions.
    liked holds the good moments of each flight. Around them the drone flies
    well. Far from them it may wait on the ground or tour the living room.
    """
    picks = picks or {}
    slots = [dict(slot=f'{band}-{k}', band=band, start=start, frames=frames)
             for k, (start, frames) in enumerate(passages) for band in ('top', 'bottom')]
    used = defaultdict(list)
    for name, start, size in sources(plan):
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
        masks = [(a-AROUND, b+AROUND) for a, b in blocked.get(name, ())]
        hits = sorted(round(hit['t']*FPS) for hit in track.crashes)
        masks += [(t-FPS, t+6*FPS) for t in hits]
        masks.append((0, 3*FPS))
        ending = min([lengths[name]-ENDING]+[t-FPS for t in hits[-1:]])
        masks.append((max(0, ending), lengths[name]))
        masks += [(a-SAFETY, b+SAFETY) for a, b in track.static]
        spans[name] = [(a+FPS//2, b-FPS//2) for a, b in subtract(track.spans, masks) if b-a > FPS]
    cache = {}

    def far(name, start):
        away = min((abs(start-t) for t in (liked or {}).get(name, ())), default=0)
        return max(0, away-NEAR)/NEAR

    def choices(slot):
        rows = []
        for name, track in tracks.items():
            size = need(slot, name)
            if (name, size) not in cache:
                cache[name, size] = [(score+far(name, start), start) for score, start in
                                     calm_windows(track, spans[name], size, rates[name])]
            rows.extend((score, name, start) for score, start in cache[name, size]
                        if all(b+FPS//2 <= start or a >= start+size+FPS//2 for a, b in used[name]))
        return sorted(rows)
    # Long passages are the hardest to fill, so they choose first.
    for slot in sorted(slots, key=lambda slot: -slot['frames']):
        if slot['manual']:
            continue
        rows = choices(slot)
        if rows:
            # A little less calm is better than the same flight every time.
            _, name, start = min(rows, key=lambda row: row[0]+len(used[row[1]]))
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


def graph(layout, width, height, main, outer, flags='lanczos', punch='', contrast=False, name='out'):
    """Join the three bands. Inputs are filter chains that end on 30 fps frames.

    main and each outer item are (chain, picture, matrix). An outer item is
    None to extend the main picture, dark and blurred. punch is a filter for
    the main picture alone. The outer bands stay still. name labels the result.
    """
    heights = [even(h*height/HEIGHT) for h in BANDS[layout]]
    heights[1] = height-heights[0]-heights[2]
    chain, pic, matrix = main
    blurred = sum(item is None for item in outer)
    steps = [f"[0:v:0]{chain},split={1+bool(blurred)}[main]"+('[back]' if blurred else ''),
             f"[main]{punch+',' if punch else ''}{cover(pic, width, heights[1], matrix, flags)}"
             f"{','+CONTRAST if contrast else ''}[middle]"]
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
    steps.append(''.join(names)+f'vstack=3,{bars},setsar=1[{name}]')
    return ';'.join(steps)
