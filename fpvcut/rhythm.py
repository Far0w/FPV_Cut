"""Cut a short on the hits of the music, then give every shot some action.

The cuts and the landings come first, from the track alone. Marked tricks then
take the landings that count most. Moving passages fill the other shots, placed
so that their liveliest instant falls on the beat. Times are in frames.

The energy of the music sets the length of the shots around it: the pace chosen
by the user on the strongest parts, up to four times longer on calm ones.

A short that loops is cut inside one continuous shot. It opens on the second
half and ends on the first, so its last picture comes right before its first.
Where the track has a steady beat, it also lasts a whole number of bars.
"""
import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from copy import copy
from itertools import accumulate
from statistics import median

from motion import STEP
from music import PASSAGE, corrected, level_of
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
FULL = .72              # Energy from which the chosen pace applies as it is
SLOWER = 2.6            # Doublings of the shot length from there down to energy 0
LONGEST = 4             # Times the chosen pace, however calm the music
TURN = .15              # A step in energy worth marking with a cut or a trick
UNLIKE = .8             # Cost of each level between the energy of a trick and of the music
REST = 12               # Frames without a zoom before the video starts again
CLOSING = 18            # Shortest shot that ends on the first picture
SAME = .06              # Seconds, at most, between a hit and its place some bars later
AROUND = 2              # Seconds of hits compared on each side of the start


def stretch(energy):
    """How much longer than the chosen pace a shot is at this energy."""
    return max(.9, min(LONGEST, 2**(SLOWER*(1-energy/FULL))))


def thin(points, gap):
    """Keep the strongest of points that are too close to tell apart."""
    kept = []
    for at, value, stars in sorted(points, key=lambda p: (-p[2], -p[1], p[0])):
        if all(abs(at-other[0]) >= gap for other in kept):
            kept.append((at, value, stars))
    return sorted(kept)


class Beat:
    """Where a short may cut: hits of the track and accents marked by hand."""
    def __init__(self, music, accents, end, pace, follow=True, levels=()):
        self.end, self.seconds = end, pace[0]
        parts = corrected(music.sections, levels) if follow else []
        self.parts = [(round(a*FPS), e) for a, _, e in parts] or [(0, FULL)]
        self.follow = bool(parts)
        # Where the music gains or loses energy, and by how much.
        turns = [(b[0], b[1]-a[1]) for a, b in zip(self.parts, self.parts[1:])]
        self.falls = [t for t, step in turns if step <= -TURN]
        rises = [t for t, step in turns if step >= TURN]
        bass = dict(zip((t for t, _ in music.hits), music.bass))
        hits = []
        for i, (t, strength) in enumerate(music.hits):
            at = round(t*FPS)
            # A soft passage has its own rhythm: keep its best hits too.
            near = max(v for _, v in music.hits[max(0, i-4):i+5])
            if strength >= .3 or strength >= .8*near:
                strength += .25*bass[t] if self.follow else 0
                strength += .5*any(abs(at-turn) <= 2 for turn in rises+self.falls)
                hits.append((at, strength, 0))
        marked = [(t, .4+.12*stars, stars) for t, stars in accents]
        self.points = [p for p in thin(hits+marked, 4) if 0 <= p[0] < end]
        self.times = [t for t, _, _ in self.points]
        self.exact = [t for t, _ in music.hits]
        self.bars = getattr(music, 'bars', ())
        # The bass coming back is no climax where the energy falls.
        drops = [round(d*FPS) for d in music.drops]
        drops = [d for d in drops if not any(abs(d-t) < FPS for t in self.falls)]
        drops += [t for t in rises if all(abs(t-d) >= FPS for d in drops)]
        self.drops = [min(self.times, key=lambda t: abs(t-d)) for d in drops] if self.times else []
        self.total = [0, *accumulate(value+(.5*stars if stars > 2 else 0) for _, value, stars in self.points)]

    def energy(self, at):
        return self.parts[max(0, bisect_right(self.parts, (at, 2))-1)][1]

    def mean(self, at):
        """Frames in a medium shot at this point of the track."""
        return self.seconds*FPS/(sum(SHAPE)/len(SHAPE))*(stretch(self.energy(at)) if self.follow else 1)

    def quicker(self, share):
        """The same music, asking for shorter shots."""
        other = copy(self)
        other.seconds *= share
        return other

    def shots(self, a, b):
        """How many shots the music asks for between two points."""
        edges = [a, *(t for t, _ in self.parts if a < t < b), b]
        return sum((d-c)/self.mean(c) for c, d in zip(edges, edges[1:]))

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
            if self.follow:
                early, late = (self.average(start+k*length//2, start+(k+1)*length//2) for k in (0, 1))
                score += early+late+(3*(late-early) if structure == 'build' else 0)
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

    def average(self, a, b):
        edges = [a, *(t for t, _ in self.parts if a < t < b), b]
        return sum((d-c)*self.energy(c) for c, d in zip(edges, edges[1:]))/max(1, b-a)

    def repeats(self, start, at, length, slack):
        """Where the music can jump back to start, as {end: beats}.

        at is a frame near the start. The jump is not heard when the hits
        around it come back a whole number of bars later. Half bars, then beats,
        only serve when no bar ends within the slack.
        """
        # A passage read half in the short, or more, tells its tempo.
        inside = [bar for begin, bar in self.bars if start/FPS < begin+PASSAGE/2 < (start+length)/FPS]
        if not inside or max(inside)-min(inside) > .01*min(inside):
            return {}  # No steady beat, or a change of tempo on the way.
        bar = sum(inside)/len(inside)
        # Measured between the hits around the start and the same ones later.
        # Several of them, because each is only known to a hundredth of a second.
        near = [t for t in self.exact if abs(t-at/FPS) <= AROUND]
        for beats in (4, 2, 1):
            found, step = {}, bar*beats/4
            for n in range(max(1, math.ceil((length-slack)/FPS/step)), int((length+slack)/FPS/step)+1):
                goal, gaps = n*step, []
                for t in near:
                    i = bisect_left(self.exact, t+goal)
                    gaps += [min((other-t for other in self.exact[max(0, i-1):i+1]), key=lambda gap: abs(gap-goal))]
                gaps = [gap for gap in gaps if abs(gap-goal) <= SAME]
                # The estimate serves where the track leaves these hits out.
                end = start+round((median(gaps) if len(gaps) > 2 else goal)*FPS)
                if abs(end-start-length) <= slack and end <= self.end:
                    found[end] = n*beats
            if found:
                return found
        return {}

    def cut(self, start, length, slack, first=None, tail=None, closing=None, room=None):
        """The best sequence of (cut, landing, value, stars), and its end.

        Every cut and every landing is on a hit. first is the landing of the
        opening trick, and tail the footage of the first shot after that, or
        after its cut without first. closing holds the only frames where a short
        that loops may stop, with the beats played, and room the footage of its last shot.
        """
        points = [(start, .5, 0)]+[p for p in self.range(start+1, min(self.end, start+length+slack)+1)
                                   if p[0] >= start+EDGE]
        if self.end <= start+length+slack and points[-1][0] < self.end:
            points.append((self.end, .5, 0))
        # The video starts again in the middle of a shot, so between two hits.
        extra = set(closing or ())-{p[0] for p in points}
        points = sorted(points+[(t, 0, 0) for t in extra])
        slowest = max(self.mean(t) for t, _ in self.parts)
        best = {(0, 0): (0, None, None)}
        for j in range(1, len(points)):
            stop = points[j][0]
            for i in range(j-1, -1, -1):
                size = stop-points[i][0]
                if size < SHORTEST or points[i][0] in extra:
                    continue
                last = closing is not None and stop in closing
                if last and (size < CLOSING or room is not None and size > room):
                    continue
                if size > 3*SHAPE[0]*slowest:
                    break
                if not i and tail is not None and stop > (start if first is None else first)+tail:
                    continue
                mean = size/self.shots(points[i][0], stop)
                place = self.landing(points, i, j, first if not i else None, extra, REST if last else EDGE)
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
            if j and off <= slack and (closing is None or points[j][0] in closing):
                # Compare sequences of different lengths fairly. End on a long shot.
                # Music is written in groups of four bars: prefer to jump back after one.
                beats = closing and closing[points[j][0]]
                phrase = .3*(not beats % 16)+.15*(not beats % 8) if beats else 0
                ends.append((cost/self.shots(start, points[j][0])+off/slack*.3-.3*(phase == 1)-phrase, j, phase))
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

    def landing(self, points, i, j, first=None, extra=(), rest=EDGE):
        a, b = points[i][0], points[j][0]
        found = None
        for k in range(i+1, j):
            at, value, stars = points[k]
            if at-a < EDGE or b-at < rest or at in extra:
                continue
            if first is not None and at != first:
                continue
            gain = value+.25*stars+(2 if at in self.drops else 0)-abs((at-a)/(b-a)-.65)
            if not found or gain > found[0]:
                found = gain, (at, value, stars)
        if not found and first is None and (b-a < FPS or self.follow and j == i+1):
            # Nothing to hit inside this shot. The next cut is the event.
            return -.6, (min(round(a+(b-a)*.6), b-rest), 0, 0)
        return found


class Footage:
    """Instants of strong movement outside the marked tricks."""
    def __init__(self, engine, marked):
        self.actions = []
        self.open, self.marks = {}, defaultdict(list)
        for shot in engine.shots.values():
            self.marks[shot.name].append(shot.mark)
        for name, track in engine.tracks.items():
            masks = list(engine.masks.get(name, engine.blocked.get(name, ())))
            # A crash suggestion is reason enough to stay away: the drone is
            # then often carried by hand, and the screen shows statistics.
            hits = [round(hit['t']*FPS) for hit in track.crashes]
            masks += [(t-FPS//2, t+6*FPS) for t in hits]
            ending = min([track.end-ENDING]+[t-FPS for t in hits[-1:]])
            self.open[name] = list(subtract(track.spans, masks+engine.locked[name]+[(0, 3*FPS), (max(0, track.end-ENDING), track.end)]))
            masks += [(0, 3*FPS), (max(0, ending), track.end)]
            # Keep the other tricks for the shorts that will show them.
            masks += [(s.mark-FPS, s.mark+FPS) for s in engine.shots.values() if s.name == name]
            liked = [(s.mark-s.before-2*FPS, s.mark+s.after+2*FPS) for s in engine.shots.values()
                     if s.name == name and s.stars >= 4]
            for a, b in subtract(track.fast, masks) if name not in engine.quiet else ():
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

    def reach(self, name, frame, back, own=None):
        """Clean footage before a frame, or after it, up to the next trick.

        own is the trick shown there, if any. Its locked limits still hold.
        """
        if own and own.locked:
            return max(0, frame-own.mark+own.lead if back else own.mark+own.tail-frame)
        k = bisect_right(self.open[name], (frame-back, float('inf')))-1
        if k < 0 or frame-back >= self.open[name][k][1]:
            return 0
        a, b = self.open[name][k]
        for mark in self.marks[name]:
            if not own or mark != own.mark:
                a, b = (max(a, mark+FPS), b) if mark < frame else (a, min(b, mark-FPS))
        return max(0, frame-a if back else b-frame)


class Cutter:
    """Give footage to every shot of a sequence."""
    def __init__(self, engine, top):
        self.engine, self.top = engine, top
        self.used = defaultdict(list)
        self.ease = 1

    def follow(self, energy):
        """Speed up less where the music is calm."""
        self.ease = max(.4, min(1, .4+.6*energy/FULL)) if self.engine.beat.follow else 1

    def free(self, name, a, b, margin=3):
        return all(b+margin <= c or a >= d+margin for c, d in self.used[name])

    def move(self, name, mark, pre, post, before, after, enter=None, leave=None):
        """Speeds that fit in the footage. None when it is too short.

        enter and leave impose the speed at one end, to join another shot.
        """
        if before < pre or after < post:
            return None
        if self.top == 1:
            return [pre, *NORMAL]
        strength = self.engine.tracks[name].strength(mark-round(1.5*pre), mark)
        # A calm approach needs speed. A wild one is hard to read any faster.
        calm = 1-max(0, min(.6, (strength-4)/8))
        first = 1+(self.top-1)*self.ease*calm*min(1, pre/12)
        last = LEAVE if post >= 8 else 1
        first, last = enter or first, leave or last
        # Whole frames on both sides of the landing. A fraction would round up to
        # one frame more than the footage has, inside an excluded passage.
        early = max(pre, min(before, math.floor(pre*(first+1)/2)))
        late = max(post, min(after, math.floor(post*(last+1)/2)))
        return [pre, round(2*early/pre-1, 9), round(2*late/post-1, 9)]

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

    def join(self, segment, move, slot, back, own=None):
        """The shot that continues another one across the loop.

        back asks for what comes right before the segment, not right after.
        """
        name, start, size = segment
        pre, post = slot
        edge = start if back else start+span(size, move)
        room = self.engine.footage.reach(name, edge, back, own)
        if room < pre+post:
            return None
        if back:
            late = max(post, min(room-pre, math.floor(post*(move[1]+1)/2)))
            other = self.move(name, edge-late, pre, post, room-late, late, leave=move[1])
        else:
            early = max(pre, min(room-post, math.floor(pre*(move[2]+1)/2)))
            other = self.move(name, edge+early, pre, post, early, room-early, enter=move[2])
        used = span(pre+post, other)
        at = edge-used if back else edge
        return ((name, at, pre+post), other) if self.free(name, at, at+used, 0) else None

    def action(self, slot, near, flights, spent, energy=1):
        """The best automatic passage for one shot."""
        pre, post = slot
        # A calm part of the music calls for a flowing shot, not a wild one.
        calm = max(0, .5-energy)
        best = None
        for score, name, at, a, b in self.engine.footage.actions:
            if best and score <= best[0]:
                break  # Sorted, and nothing below adds to a score.
            score -= .8*(name in near)+.25*flights[name]
            if calm:
                score -= 2*calm*max(0, score)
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
    # Leave as many new tricks to each of the shorts to come.
    fresh = sum(not engine.usage[i] for i in engine.shots)
    size = max(1, math.ceil(fresh/max(1, engine.count-number)))
    size = min(size, len(engine.shots), max(1, round(target/seconds/FPS)))
    tricks = first = engine.select(size, structure, opening)
    leads = opening is not None or structure == 'impact'
    lead = min(LEAD, tricks[0].lead) if leads else 0
    if leads and lead < EDGE:
        return None  # The trick has no approach to show.
    passages = beat.passages(target, structure, lead, engine.passages)
    top = top if engine.speed else 1
    back = leads or structure != 'build'
    # Try hard to loop, and give it up last.
    for loop in (True, False) if engine.loop else (False,):
        tail, room = tricks[0].tail if leads else None, None
        if loop and leads:
            room, limit = engine.loops(tricks[0], True)
        elif loop and not back:
            tail, limit = engine.loops(tricks[0], False)
        else:
            limit = top
        if loop and any(v is not None and v < CLOSING for v in (room, tail)):
            continue
        # Calm music asks for long shots. Rather than give up when the flights
        # have none left, shorten them a little.
        for share in (1, .75, .55) if beat.follow else (1,):
            asked, results = beat.quicker(share), []
            for score, start, at in passages:
                ends = beat.repeats(start, at, target, engine.tolerance) if loop else None
                if loop and not ends:
                    # Without a steady beat only the picture loops.
                    ends = {t: 0 for t in beat.times if abs(t-start-target) <= engine.tolerance}
                sequence = asked.cut(start, target, engine.tolerance, at if leads else None, tail, ends, room)
                count = max(1, round(asked.shots(start, start+target)))
                if sequence and beat.follow:
                    # The same opening, then the tricks that suit this passage.
                    cuts = [shot[0] for shot in sequence[0]]+[sequence[1]]
                    wanted = [level_of(beat.average(a, b)) for a, b in zip(cuts, cuts[1:])]
                    tricks = engine.select(size, structure, first[0], wanted)
                plan = sequence and fill(engine, *sequence, tricks[:count], structure, leads, top, ends, min(top, limit))
                if plan:
                    tricky = sum(i is not None for i in plan['order'])
                    results.append((score+.3*tricky-plan.pop('unlike'), -start, plan))
            if results:
                return max(results, key=lambda row: row[:2])[2]
    return None


def fill(engine, shots, end, tricks, structure, leads, top, loop=None, limit=1):
    """Footage for every shot.

    loop holds the beats played at each possible end, and limit the highest
    speed that leaves enough footage to both ends of the loop.
    """
    cutter = Cutter(engine, top)
    count = len(shots)
    cuts = [shot[0] for shot in shots]+[end]
    slots = [(at-cut, cuts[k+1]-at) for k, (cut, at, _, _) in enumerate(shots)]
    energy = [round(engine.beat.average(a, b), 3) for a, b in zip(cuts, cuts[1:])]
    chosen = [None]*count
    # The two ends of a loop are one shot. The closing one is found first in a
    # build-up, whose best trick comes last. The opening one is otherwise.
    back = leads or structure != 'build'
    anchor, other = (0, count-1) if back else (count-1, 0)
    if loop and count < 2:
        return None

    def near(k):
        return {chosen[j][0][0] for j in (k-1, k+1) if 0 <= j < count and chosen[j]}

    def close():
        segment, move, trick = chosen[anchor]
        cutter.follow(energy[other])
        found = cutter.join(segment, move, slots[other], back, trick)
        if found:
            chosen[other] = *found, None
            cutter.take(*found)
        return found
    for n, trick in enumerate(tricks):
        opens = not n and (leads or loop and not back)
        best = None
        for k in (anchor if loop else 0,) if opens else range(leads, count):
            if chosen[k] or loop and k == other:
                continue
            pre, post = slots[k]
            cutter.follow(energy[k])
            cutter.top = limit if loop and opens else top
            found = cutter.place(trick.name, trick.mark, pre, post, trick.lead, trick.tail)
            if not found:
                continue
            _, _, value, stars = shots[k]
            # Free shots leave the music accents to the synced tricks.
            score = (value+.4*stars)*(1 if trick.sync else -.5)
            # A calm trick belongs to a calm part, a wild one to a strong part.
            if engine.beat.follow:
                score -= UNLIKE*abs(trick.level-level_of(energy[k]))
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
        cutter.top = top
        if opens and (not best or loop and not close()):
            return None
    if not any(c and c[2] and c[2].sync for c in chosen):
        return None
    if loop and chosen[anchor] and not chosen[other] and not close():
        return None
    flights = Counter(c[0][0] for c in chosen if c)
    # Long shots are the hardest to fill, so they choose first. A loop needs its
    # anchor before anything else.
    for k in sorted((k for k in range(count) if not chosen[k]),
                    key=lambda k: (not loop or k != anchor, -sum(slots[k]))):
        if chosen[k]:
            continue
        cutter.follow(energy[k])
        found = cutter.action(slots[k], near(k), flights, engine.spent, energy[k])
        if not found:
            return None
        chosen[k] = *found, None
        cutter.take(*found)
        flights[found[0][0]] += 1
        if loop and k == anchor and not close():
            return None
    pairs = [dict(clip=trick.index, beat=shots[k][1]/FPS, rating=shots[k][3])
             for k, (_, _, trick) in enumerate(chosen) if trick and trick.sync]
    unlike = [abs(c[2].level-level_of(energy[k])) for k, c in enumerate(chosen) if c[2]]
    heard = dict(energy=energy, falls=[t-cuts[0] for t in engine.beat.falls if cuts[0] <= t < end]) if engine.beat.follow else {}
    if loop:
        heard['loop'] = loop[end]
    return dict(heard, unlike=UNLIKE*sum(unlike)/len(unlike) if engine.beat.follow else 0, start=cuts[0], frames=end-cuts[0], fps=FPS, mode='adaptive', pairs=pairs,
                segments=[c[0] for c in chosen], moves=[c[1] for c in chosen],
                order=[c[2].index if c[2] else None for c in chosen],
                hits=[t-cuts[0] for t, value, _ in engine.beat.range(cuts[0]+1, end) if value >= .5],
                drops=[t-cuts[0] for t in engine.beat.drops if cuts[0] <= t < end])


def swap(engine, plan, k, refused):
    """Another automatic passage for shot k of a plan, with the same timing."""
    if 'loop' in plan and k in (0, len(plan['segments'])-1):
        return None  # Both ends are one shot.
    cutter = Cutter(engine, PACES[engine.pace][1] if engine.speed else 1)
    for j, (name, start, size) in enumerate(sources(plan)):
        if j != k:
            cutter.used[name].append((start, start+size))
    for name, start, size in refused:
        cutter.used[name].append((start, start+size))
    near = {plan['segments'][j][0] for j in (k-1, k+1) if 0 <= j < len(plan['segments'])}
    pre = plan['moves'][k][0]
    energy = plan['energy'][k] if 'energy' in plan else 1
    cutter.follow(energy)
    return cutter.action((pre, plan['segments'][k][2]-pre), near, Counter(), engine.spent, energy)
