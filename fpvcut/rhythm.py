"""Cut a short on the hits of the music, then give every shot some action.

The cuts and the landings come first, from the track alone. Marked tricks then
take the landings that count most. Moving passages fill the other shots, placed
so that their liveliest instant falls on the beat. Times are in frames.
"""
import math
from bisect import bisect_left
from collections import Counter, defaultdict
from itertools import accumulate

from motion import STEP
from moves import NORMAL, landing, sources, span
from planner import FPS, PACES, subtract

# A long shot, a medium one, a quick one: even cuts soon feel mechanical.
SHAPE = 1.5, 1, .5
SHORTEST = 10           # A shot
EDGE = 5                # From a cut to the landing, and from there to the next cut
LEAD = 21               # The opening trick lands within a second
LEAVE = 1.5             # Speed reached at the next cut
GROUNDED = 3            # Below this change on screen, the drone hardly flies
ENDING = 8*FPS          # Landing, disarming and handling


def thin(points, gap):
    """Keep the strongest of points that are too close to tell apart."""
    kept = []
    for at, value, stars in sorted(points, key=lambda p: (-p[2], -p[1], p[0])):
        if all(abs(at-other[0]) >= gap for other in kept):
            kept.append((at, value, stars))
    return sorted(kept)


class Beat:
    """Where a short may cut: hits of the track and accents marked by hand."""
    def __init__(self, music, accents, end):
        self.end = end
        hits = [(round(t*FPS), strength, 0) for t, strength in music.hits if strength >= .3]
        marked = [(t, .4+.12*stars, stars) for t, stars in accents]
        self.points = [p for p in thin(hits+marked, 4) if 0 <= p[0] < end]
        self.times = [t for t, _, _ in self.points]
        self.drops = [min(self.times, key=lambda t: abs(t-round(d*FPS))) for d in music.drops] if self.times else []
        self.total = [0, *accumulate(value+(.5*stars if stars > 2 else 0) for _, value, stars in self.points)]

    def range(self, a, b):
        return self.points[bisect_left(self.times, a):bisect_left(self.times, b)]

    def passages(self, length, structure, lead, taken):
        """Starts worth trying, best first. Shorts avoid each other's music."""
        rows = []
        for at, value, stars in self.points:
            start = at-lead
            if start < 0 or start+length > self.end or not (stars >= 3 or value >= .6 or at in self.drops):
                continue
            a, b = bisect_left(self.times, start), bisect_left(self.times, start+length)
            score = (self.total[b]-self.total[a])/length*FPS+.3*value+.1*stars
            places = [(drop-start)/length for drop in self.drops if start <= drop < start+length]
            wanted = (.5, .85) if structure == 'build' else (0, .4)
            score += max((1.5 if wanted[0] <= place <= wanted[1] else .6 for place in places), default=0)
            shared = sum(max(0, min(start+length, d)-max(start, c)) for c, d in taken)/length
            rows.append((score-8*shared, start, at))
        rows.sort(key=lambda row: (-row[0], row[1]))
        # Starts a few frames apart give the same short: try different ones.
        chosen = []
        for row in rows:
            if all(abs(row[1]-other[1]) >= FPS for other in chosen):
                chosen.append(row)
                if len(chosen) == 4:
                    break
        return chosen

    def cut(self, start, length, slack, seconds, first=None):
        """The best sequence of (cut, landing, value, stars), and its end.

        Every cut and every landing is on a hit. first is the landing of the
        opening trick.
        """
        points = [(start, .5, 0)]+[p for p in self.range(start+1, min(self.end, start+length+slack)+1)
                                   if p[0] >= start+EDGE]
        if self.end <= start+length+slack and points[-1][0] < self.end:
            points.append((self.end, .5, 0))
        mean = seconds*FPS/(sum(SHAPE)/len(SHAPE))
        best = {(0, 0): (0, None, None)}
        for j in range(1, len(points)):
            stop = points[j][0]
            for i in range(j-1, -1, -1):
                size = stop-points[i][0]
                if size < SHORTEST:
                    continue
                if size > 3*SHAPE[0]*mean:
                    break
                place = self.landing(points, i, j, first if not i else None)
                if not place:
                    continue
                for phase, share in enumerate(SHAPE):
                    if (i, phase) not in best:
                        continue
                    cost = best[i, phase][0]+3*math.log2(size/(mean*share))**2-points[j][1]-place[0]
                    key = j, (phase+1) % len(SHAPE)
                    if key not in best or cost < best[key][0]:
                        best[key] = cost, (i, phase), place[1]
        ends = []
        for (j, phase), (cost, _, _) in best.items():
            off = abs(points[j][0]-start-length)
            if j and off <= slack:
                # Compare sequences of different lengths fairly. End on a long shot.
                ends.append((cost/(points[j][0]-start)*mean+off/slack*.3-.3*(phase == 1), j, phase))
        if not ends:
            return None
        _, j, phase = min(ends)
        end, shots = points[j][0], []
        state = j, phase
        while state[0]:
            _, before, place = best[state]
            shots.append((points[before[0]][0], *place))
            state = before
        return shots[::-1], end

    def landing(self, points, i, j, first=None):
        a, b = points[i][0], points[j][0]
        found = None
        for k in range(i+1, j):
            at, value, stars = points[k]
            if at-a < EDGE or b-at < EDGE:
                continue
            if first is not None and at != first:
                continue
            gain = value+.25*stars+(2 if at in self.drops else 0)-abs((at-a)/(b-a)-.65)
            if not found or gain > found[0]:
                found = gain, (at, value, stars)
        if not found and first is None and b-a < FPS:
            # Nothing to hit inside a quick shot. The next cut is the event.
            return -.6, (round(a+(b-a)*.6), 0, 0)
        return found


class Footage:
    """Instants of strong movement outside the marked tricks."""
    def __init__(self, engine, marked):
        self.actions = []
        for name, track in engine.tracks.items():
            masks = list(engine.masks.get(name, engine.blocked.get(name, ())))
            # A crash suggestion is reason enough to stay away: the drone is
            # then often carried by hand, and the screen shows statistics.
            hits = [round(hit['t']*FPS) for hit in track.crashes]
            masks += [(t-FPS//2, t+6*FPS) for t in hits]
            ending = min([track.end-ENDING]+[t-FPS for t in hits[-1:]])
            masks += [(0, 3*FPS), (max(0, ending), track.end)]
            # Keep the other tricks for the shorts that will show them.
            masks += [(s.mark-FPS, s.mark+FPS) for s in engine.shots.values() if s.name == name]
            liked = [(s.mark-s.before-2*FPS, s.mark+s.after+2*FPS) for s in engine.shots.values()
                     if s.name == name and s.stars >= 4]
            for a, b in subtract(track.fast, masks):
                values = [track.strength(t-6, t+6) for t in range(a, b, STEP)]
                for k in range(2, len(values)-2):
                    if values[k] < GROUNDED or values[k] < max(values[max(0, k-4):k+5]):
                        continue
                    at = a+k*STEP
                    # Extreme changes are interference more often than flying.
                    score = (min(9, values[k])-max(0, values[k]-13))/3+(name in marked)*.5
                    score += any(c <= at < d for c, d in liked)
                    self.actions.append((round(score, 4), name, at, a, b))
        self.actions.sort(reverse=True)


class Cutter:
    """Give footage to every shot of a sequence."""
    def __init__(self, engine, top):
        self.engine, self.top = engine, top
        self.used = defaultdict(list)

    def free(self, name, a, b, margin=3):
        return all(b+margin <= c or a >= d+margin for c, d in self.used[name])

    def move(self, name, mark, pre, post, before, after):
        """Speeds that fit in the footage. None when it is too short."""
        if before < pre or after < post:
            return None
        if self.top == 1:
            return [pre, *NORMAL]
        strength = self.engine.tracks[name].strength(mark-round(1.5*pre), mark)
        # A calm approach needs speed. A wild one is hard to read any faster.
        calm = 1-max(0, min(.6, (strength-4)/8))
        first = 1+(self.top-1)*calm*min(1, pre/12)
        last = LEAVE if post >= 8 else 1
        return [pre, round(max(1, min(first, 2*before/pre-1)), 3),
                round(max(1, min(last, 2*after/post-1)), 3)]

    def place(self, name, mark, pre, post, before, after):
        """Segment and move of one shot, if its footage is still free."""
        move = self.move(name, mark, pre, post, before, after)
        if not move:
            return None
        start = mark-landing(move)
        size = pre+post
        if start < 0 or mark-start > before or not self.free(name, start, start+span(size, move)):
            return None
        return (name, start, size), move

    def take(self, segment, move):
        name, start, size = segment
        self.used[name].append((start, start+span(size, move)))

    def action(self, slot, near, flights, spent):
        """The best automatic passage for one shot."""
        pre, post = slot
        best = None
        for score, name, at, a, b in self.engine.footage.actions:
            if best and score <= best[0]:
                break  # Sorted, and nothing below adds to a score.
            score -= .8*(name in near)+.25*flights[name]
            if any(at-2*FPS < d and at+2*FPS > c for c, d in self.used[name]):
                score -= 1.5  # The same place seconds later looks like a repeat.
            if any(at-FPS < d and at+FPS > c for c, d in spent.get(name, ())):
                score -= 4
            if best and score <= best[0]:
                continue
            found = self.place(name, at, pre, post, at-a, b-at)
            if found:
                best = score, *found
        return best and best[1:]


def make(engine, number, structure, opening=None):
    """One short on the beat, or None when the footage cannot follow."""
    seconds, top = PACES[engine.pace]
    beat, target = engine.beat, min(engine.target, engine.music_end)
    first = opening
    size = 1
    fresh = sum(not engine.usage[i] for i in engine.shots)
    left = max(1, engine.count-number)
    if fresh:
        # Leave as many new tricks to each of the shorts to come.
        size = max(3, math.ceil(fresh/left))
    size = min(size, len(engine.shots), max(1, round(target/seconds/FPS)))
    tricks = engine.select(size, structure, first)
    leads = opening is not None or structure == 'impact'
    lead = min(LEAD, tricks[0].lead) if leads else 0
    results = []
    for score, start, at in beat.passages(target, structure, lead, engine.passages):
        if leads and lead < EDGE:
            break  # The trick has no approach to show.
        sequence = beat.cut(start, target, engine.tolerance, seconds, at if leads else None)
        plan = sequence and fill(engine, *sequence, tricks, structure, leads, top if engine.speed else 1)
        if plan:
            tricky = sum(i is not None for i in plan['order'])
            results.append((score+.3*tricky, -start, plan))
    return max(results, key=lambda row: row[:2])[2] if results else None


def fill(engine, shots, end, tricks, structure, leads, top):
    cutter = Cutter(engine, top)
    count = len(shots)
    cuts = [shot[0] for shot in shots]+[end]
    slots = [(at-cut, cuts[k+1]-at) for k, (cut, at, _, _) in enumerate(shots)]
    chosen = [None]*count

    def near(k):
        return {chosen[j][0][0] for j in (k-1, k+1) if 0 <= j < count and chosen[j]}
    for n, trick in enumerate(tricks):
        opens = leads and not n
        best = None
        for k in (0,) if opens else range(leads, count):
            if chosen[k]:
                continue
            pre, post = slots[k]
            found = cutter.place(trick.name, trick.mark, pre, post, trick.lead, trick.tail)
            if not found:
                continue
            _, _, value, stars = shots[k]
            # Free shots leave the music accents to the synced tricks.
            score = (value+.4*stars)*(1 if trick.sync else -.5)
            score += min(0, pre+post-24)/8-.6*(trick.name in near(k))
            # Spread the tricks over the whole short.
            score -= .5*sum(chosen[j] is not None for j in (k-1, k+1) if 0 <= j < count)
            if structure == 'build':
                score += 3*k/count*(trick.stars-3)
            elif k == count-1:
                score += .8  # A strong picture to end on.
            if not best or score > best[0]:
                best = score, k, found
        if best:
            chosen[best[1]] = *best[2], trick
            cutter.take(*best[2])
        elif opens:
            return None
    if not any(c and c[2].sync for c in chosen):
        return None
    flights = Counter(c[0][0] for c in chosen if c)
    # Long shots are the hardest to fill, so they choose first.
    for k in sorted((k for k in range(count) if not chosen[k]), key=lambda k: -sum(slots[k])):
        found = cutter.action(slots[k], near(k), flights, engine.spent)
        if not found:
            return None
        chosen[k] = *found, None
        cutter.take(*found)
        flights[found[0][0]] += 1
    pairs = [dict(clip=trick.index, beat=shots[k][1]/FPS, rating=shots[k][3])
             for k, (_, _, trick) in enumerate(chosen) if trick and trick.sync]
    return dict(start=cuts[0], frames=end-cuts[0], fps=FPS, mode='adaptive', pairs=pairs,
                segments=[c[0] for c in chosen], moves=[c[1] for c in chosen],
                order=[c[2].index if c[2] else None for c in chosen],
                hits=[t-cuts[0] for t, value, _ in engine.beat.range(cuts[0]+1, end) if value >= .5],
                drops=[t-cuts[0] for t in engine.beat.drops if cuts[0] <= t < end])


def swap(engine, plan, k, refused):
    """Another automatic passage for shot k of a plan, with the same timing."""
    cutter = Cutter(engine, PACES[engine.pace][1] if engine.speed else 1)
    for j, (name, start, size) in enumerate(sources(plan)):
        if j != k:
            cutter.used[name].append((start, start+size))
    for name, start, size in refused:
        cutter.used[name].append((start, start+size))
    near = {plan['segments'][j][0] for j in (k-1, k+1) if 0 <= j < len(plan['segments'])}
    pre = plan['moves'][k][0]
    return cutter.action((pre, plan['segments'][k][2]-pre), near, Counter(), engine.spent)
