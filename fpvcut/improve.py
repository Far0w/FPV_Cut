"""The review of the shorts, and the next round it leads to.

A favourite keeps its music, its cuts and its landings. Shots judged bad are
replaced first. Then every shot that is only good meets a challenger: a super
passage of another short, or footage nobody saw yet that looks like the super
ones. A shot judged super never moves. Times are in frames.

Rounds are kept in the project with their full sequence, so neither another
setting nor another version of FPV Cut can change a short already approved.
"""
from collections import Counter, defaultdict

import moves
import plan_store
import rhythm
from music import level_of
from planner import FPS, PACES
from shorts import UNLIKE
from verdicts import BAD, GOOD, SUPER

FURTHEST = 5*FPS        # A passage moved further by hand is another passage

def place(clip):
    return clip['name'], round(clip['t']*FPS)


def keep(plan, clips):
    """Name the moments by flight and time: their number changes with the list."""
    return dict(plan, marks=[None if i is None else [*place(clips[i])] for i in plan['order']])


def recall(plan, clips, sources):
    """A kept plan, for the moments of today. One that was removed plays on as a passage."""
    try:
        known = {place(c): i for i, c in enumerate(clips)}
        order = [None if m is None else known.get(tuple(m)) for m in plan['marks']]
        now = {old: new for old, new in zip(plan['order'], order) if old is not None and new is not None}
        plan = dict(plan, order=order, opening=now.get(plan.get('opening')), shared=[],
                    pairs=[dict(p, clip=now[p['clip']]) for p in plan['pairs'] if p['clip'] in now])
    except (KeyError, TypeError, AttributeError):
        return None
    return plan_store.revive(plan, clips, sources)


def hits(passage, ranges):
    name, start, size = passage
    return any(n == name and start < b and start+size > a for n, a, b in ranges)


def disliked(verdicts):
    """Passages that must not come into any short again."""
    return [(v['name'], v['start'], v['start']+v['used']) for v in verdicts if v['v'] == BAD]


class Round:
    """Improve the favourites of a review, one after the other."""
    def __init__(self, engine, clips, verdicts, excluded):
        self.engine, self.clips, self.verdicts = engine, clips, verdicts
        self.known = {place(c): i for i, c in enumerate(clips)}
        self.excluded, self.out = excluded, disliked(verdicts)
        self.judged = {(v['short'], v['at'], v['name'], v['start'], v['size']): v['v'] for v in verdicts}
        if not hasattr(engine, 'footage'):
            engine.footage = rhythm.Footage(engine, set(engine.tracks))
        # What was shown and not praised is not new. Look elsewhere first.
        for v in verdicts:
            engine.spent[v['name']].append((v['start'], v['start']+v['used']))
        self.seen = [(v['name'], v['start'], v['start']+v['used']) for v in verdicts]
        self.praised = self.collect()
        self.learn()

    def collect(self):
        """Passages judged good or super, the last verdict on each one first."""
        found, seen = [], []
        for v in reversed(self.verdicts):
            passage = v['name'], v['start'], v['used']
            if v['v'] == 0 or hits(passage, seen):
                continue
            seen.append((v['name'], v['start'], v['start']+v['used']))
            if v['v'] == BAD or hits(passage, self.out) or self.blocked(passage):
                continue
            index = self.known.get((v['name'], v['clip'])) if v.get('clip') is not None else None
            shot = self.engine.shots.get(index)
            level = shot.level if shot else self.engine.tracks[v['name']].level(v['landing']) if v['name'] in self.engine.tracks else 3
            found.append(dict(v, shot=shot, level=level))
        return sorted(found, key=lambda v: -v['v'])

    def learn(self):
        """What the super shots have in common, against the bad ones."""
        self.tags, self.flights = Counter(), Counter()
        for v in self.verdicts:
            weight = (v['v'] == SUPER)-(v['v'] == BAD)
            shot = self.engine.shots.get(self.known.get((v['name'], v.get('clip'))))
            for tag in shot.tags if shot else ():
                self.tags[tag] += weight
            self.flights[v['name']] += weight

    def taste(self, shot):
        """From -1 to 1: how much a trick looks like what was judged super."""
        def side(n):
            return max(-1, min(1, n))
        return .7*side(max((self.tags[t] for t in shot.tags), key=abs, default=0))+.3*side(self.flights[shot.name])

    def improve(self, plan, others):
        """The next version of a favourite. others: what the other favourites show."""
        self.plan, self.others = plan, others
        count = len(plan['segments'])
        self.slots, cursor = [], 0
        self.chosen, self.fresh, self.shifts = [], [None]*count, list(moves.shifts(plan))
        accents = {p['clip']: p for p in plan['pairs']}
        self.levels = [level_of(e) for e in plan['energy']] if plan.get('energy') else [3]*count
        verdicts, used = [], moves.sources(plan)
        for k, (index, segment, move) in enumerate(zip(plan['order'], plan['segments'], plan.get('moves') or [None]*count)):
            name, start, size = segment
            mark = plan['marks'][k]
            at = mark[1]+moves.shifts(plan)[k]-start if mark else -1
            pre = move[0] if move else at if 0 <= at < size else size//2
            self.slots.append(dict(at=cursor, pre=pre, post=size-pre, paired=index in accents if index is not None else False))
            self.chosen.append((segment, move, index))
            v = self.judged.get((plan['key'], cursor, name, start, size))
            verdicts.append(BAD if self.blocked(used[k]) or not v and hits(used[k], self.out) else v)
            cursor += size
        bad = {k for k in range(count) if verdicts[k] == BAD}
        loop = 'loop' in plan and count > 1
        ends = {0, count-1} if loop else set()
        self.missing = set(bad)
        if ends & bad:
            # Both ends of a loop are one shot.
            if self.close(count):
                bad -= ends
            else:
                plan = self.plan = {k: v for k, v in plan.items() if k != 'loop'}
                ends = set()
        # Long shots are the hardest to fill, so they choose first.
        for k in sorted(bad, key=lambda k: (-sum(self.size(k)), k)):
            self.replace(k)
        # Then the super passages of the other shorts, each where it fits best.
        open_to = [k for k in range(count) if k not in ends and not self.fresh[k] and verdicts[k] in (None, 0, GOOD)]
        for v in [v for v in self.praised if v['v'] == SUPER]:
            options = [(self.fit(v, k)-.5*(verdicts[k] == GOOD), -k, found) for k in open_to if abs(v['level']-self.levels[k]) <= 1
                       for found in [self.offer(v, k)] if found]
            if options:
                _, k, found = max(options, key=lambda row: row[:2])
                self.put(-k, found, v)
                open_to.remove(-k)
        # What is not super yet meets something new. A shot nobody judged stays.
        doubt = [k for k in range(count) if not self.fresh[k] and verdicts[k] in (0, GOOD)]
        self.alone = 0
        if ends & set(doubt) and not any(verdicts[k] == SUPER or self.fresh[k] for k in ends):
            self.alone += not self.close(count, self.challengers)
        for k in sorted(set(doubt)-ends, key=lambda k: (-sum(self.size(k)), k)):
            found = next((found for found, _ in self.challengers(k, self.cutter(k)) if found), None)
            if found:
                self.put(k, found, None)
            else:
                self.alone += 1
        return self.finish(plan)

    def blocked(self, passage):
        return any(passage[1] < b and passage[1]+passage[2] > a for a, b in self.excluded.get(passage[0], ()))

    def size(self, k):
        return self.slots[k]['pre'], self.slots[k]['post']

    def cutter(self, *without):
        """Room left by every other shot, at the speed of this short."""
        engine = self.engine
        quick = 'hits' in self.plan and engine.speed and PACES[engine.pace]
        cutter = rhythm.Cutter(engine, PACES[engine.pace][1] if quick else 1)
        for k, (segment, move, _) in enumerate(self.chosen):
            if k not in without:
                cutter.take(segment, move)
        for name, start, size in self.others:
            cutter.used[name].append((start, start+size))
        if len(without) and self.plan.get('energy') and engine.beat:
            cutter.follow(self.plan['energy'][without[0]])
        return cutter

    def shown(self, index):
        return any(i == index for _, _, i in self.chosen) or any(
            name == self.engine.shots[index].name and start <= self.engine.shots[index].mark < start+size
            for name, start, size in self.others)

    def offer(self, v, k, cutter=None):
        """A praised passage in slot k, with its action on the same beat."""
        cutter, shot = cutter or self.cutter(k), v['shot']
        if shot:
            if self.shown(shot.index):
                return None
            # A shift set by hand is part of what was praised.
            by = v.get('shift', 0)
            return self.settle(cutter.place(shot.name, shot.mark+by, *self.size(k), shot.lead+by, shot.tail-by), shot.index, by)
        if v['name'] not in self.engine.tracks:
            return None
        reach = self.engine.footage.reach
        before = max(reach(v['name'], v['landing'], True), v['landing']-v['start'])
        after = max(reach(v['name'], v['landing'], False), v['start']+v['used']-v['landing'])
        return self.settle(cutter.place(v['name'], v['landing'], *self.size(k), before, after), None)

    def settle(self, found, index, by=0):
        """Check a placed shot against what is excluded, or disliked elsewhere."""
        if not found:
            return None
        used = moves.sources(dict(segments=[found[0]], moves=[found[1]]))[0]
        return None if self.blocked(used) or hits(used, self.out) else (*found, index, by)

    def fit(self, v, k):
        near = {self.chosen[j][0][0] for j in (k-1, k+1) if 0 <= j < len(self.chosen)}
        trick = bool(v['shot'] and v['shot'].sync)
        return -UNLIKE*abs(v['level']-self.levels[k])-.6*(v['name'] in near)+.4*(trick == self.slots[k]['paired'])+(
            v['at'] == self.slots[k]['at'] and v['size'] == sum(self.size(k)))      # It was here before.

    def tricks(self, k):
        """Marked moments that no short has shown yet, then the least seen."""
        rows = [s for s in self.engine.shots.values() if s.stars > 3 or not self.engine.usage[s.index]]
        return sorted((s for s in rows if not self.shown(s.index)), key=lambda s: (
            bool(self.engine.usage[s.index]), s.filler, not s.hook if not k and self.plan.get('opening') is not None else False,
            -.4*s.stars+UNLIKE*abs(s.level-self.levels[k]), s.rank))

    def candidates(self, k, cutter):
        """Footage for a slot whose shot must go, best first, with its verdict."""
        for level in (SUPER, GOOD):
            rows = [v for v in self.praised if v['v'] == level]
            for v in sorted(rows, key=lambda v: -self.fit(v, k)):
                yield self.offer(v, k, cutter), v

        def marked():
            for s in self.tricks(k):
                if s.sync or not self.slots[k]['paired']:
                    yield self.settle(cutter.place(s.name, s.mark, *self.size(k), s.lead, s.tail), s.index), None

        def automatic():
            near = {self.chosen[j][0][0] for j in (k-1, k+1) if 0 <= j < len(self.chosen)}
            flights = Counter(segment[0] for segment, _, _ in self.chosen)
            energy = self.plan['energy'][k] if self.plan.get('energy') else 1
            yield self.settle(cutter.action(self.size(k), near, flights, self.engine.spent, energy), None), None
        for source in (marked, automatic) if self.chosen[k][2] is not None else (automatic, marked):
            yield from source()

    def challengers(self, k, cutter):
        """Footage nobody judged yet, for the place of a shot that is not super."""
        if self.loose(k):
            for v in (v for v in self.praised if v['v'] == SUPER):
                if abs(v['level']-self.levels[k]) <= 1:
                    yield self.offer(v, k, cutter), v
        shown = {t for _, _, i in self.chosen if i in self.engine.shots for t in self.engine.shots[i].tags} if self.engine.diversity else set()
        rows = [s for s in self.engine.shots.values() if not self.shown(s.index) and abs(s.level-self.levels[k]) <= 1
                and not hits((s.name, s.mark, 1), self.seen) and (s.sync or not self.slots[k]['paired'])]
        for s in sorted(rows, key=lambda s: (s.filler, UNLIKE*abs(s.level-self.levels[k])-.4*s.stars-self.taste(s)
                                             +.3*bool(s.tags & shown)+.2*bool(self.engine.usage[s.index]), s.rank)):
            yield self.settle(cutter.place(s.name, s.mark, *self.size(k), s.lead, s.tail), s.index), None
        near = {self.chosen[j][0][0] for j in (k-1, k+1) if 0 <= j < len(self.chosen)}
        flights = Counter(segment[0] for segment, _, _ in self.chosen)
        for name, n in self.flights.items():
            flights[name] -= max(-1, min(1, n))
        energy = self.plan['energy'][k] if self.plan.get('energy') else 1
        found = self.settle(cutter.action(self.size(k), near, flights, self.engine.spent, energy), None)
        if found and not hits(moves.sources(dict(segments=[found[0]], moves=[found[1]]))[0], self.seen):
            yield found, None

    def loose(self, k):
        """The ends of a loop did not take part in the draw of the super passages."""
        return 'loop' in self.plan and k in (0, len(self.chosen)-1)

    def replace(self, k):
        cutter = self.cutter(k)
        found, v = next(((found, v) for found, v in self.candidates(k, cutter) if found), (None, None))
        if found:
            self.put(k, found, v)

    def close(self, count, source=None):
        """Another shot for both ends of a loop. None of them when it would not join."""
        back = self.plan.get('opening') is not None or self.plan.get('structure') != 'build'
        anchor, other = (0, count-1) if back else (count-1, 0)
        cutter = self.cutter(anchor, other)
        top = cutter.top
        for limit in dict.fromkeys((top, 1)):
            cutter.top = limit
            for found, v in (source or self.candidates)(anchor, cutter):
                if not found:
                    continue
                segment, move, index, _ = found
                reserved = {name: list(rows) for name, rows in cutter.used.items()}
                cutter.take(segment, move)
                joined = self.settle(cutter.join(segment, move, self.size(other), back, self.engine.shots.get(index)), None)
                if joined:
                    self.put(anchor, found, v)
                    self.put(other, joined, v)
                    return True
                cutter.used = defaultdict(list, reserved)
        return False

    def put(self, k, found, v):
        segment, move, index, self.shifts[k] = found
        if 'hits' not in self.plan and index is None:
            move = None         # Without the beat, only marked tricks get a zoom.
        self.chosen[k] = segment, move, index
        self.fresh[k] = [v['v'], v.get('label', '')] if v else [0, '']
        self.missing.discard(k)

    def finish(self, plan):
        segments, speeds, order = (list(row) for row in zip(*self.chosen))
        before = {p['clip']: p for p in plan['pairs']}
        stars, pairs = dict(self.engine.accents), []
        for k, index in enumerate(order):
            if index in before and not self.fresh[k]:
                pairs.append(before[index])
            elif index is not None and self.fresh[k] and self.engine.shots[index].sync:
                at = plan['start']+self.slots[k]['at']+self.slots[k]['pre']
                pairs.append(dict(clip=index, beat=at/FPS, rating=stars.get(at, 0)))
        ratings = [self.clips[i].get('rating', 3) for i in order if i is not None]
        warnings = []
        if self.missing:
            warnings.append(f'No other footage fits {len(self.missing)} shot(s) you judged bad')
        if self.alone:
            warnings.append(f'No other footage for {self.alone} shot(s) that are not super yet. Mark more moments, or allow other flights in 03 Edit')
        if self.engine.loop and 'hits' in plan and 'loop' not in plan:
            warnings.append('Does not loop')
        plan = {k: v for k, v in plan.items() if k not in ('replaced', 'exhausted', 'variant', 'key')}
        plan.update(segments=segments, moves=speeds, order=order, pairs=pairs, fresh=self.fresh, shifts=self.shifts, shared=[], warnings=warnings,
                    opening=order[0] if plan.get('opening') is not None else None,
                    average=round(sum(ratings)/len(ratings), 2) if ratings else 0)
        return keep(dict(plan, sources=moves.sources(plan)), self.clips)


def put_back(plan, before, k, clips):
    """The shot that was in place k before this round. Both ends of a loop go together."""
    count = len(plan['segments'])
    if type(k) is not int or not 0 <= k < count or not plan['fresh'][k] or len(before['segments']) != count:
        raise ValueError('Choose a new shot of this round.')
    places = {k}
    if k in (0, count-1) and ('loop' in plan or 'loop' in before):
        places = {j for j in (0, count-1) if plan['fresh'][j]}
    plan, rows = dict(plan, shifts=moves.shifts(plan)), ('segments', 'moves', 'order', 'shifts', 'fresh')
    before = dict(before, shifts=moves.shifts(before))
    for key in rows:
        plan[key] = list(plan[key])
    for j in places:
        for key in rows[:-1]:
            plan[key][j] = before[key][j]
        plan['fresh'][j] = None
    if 'loop' in before and all(plan['segments'][j] == before['segments'][j] for j in (0, count-1)):
        plan['loop'] = before['loop']
        plan['warnings'] = [w for w in plan['warnings'] if w != 'Does not loop']
    index = {i for i in plan['order'] if i is not None}
    pairs = {p['clip']: p for p in [*before['pairs'], *plan['pairs']]}
    ratings = [clips[i].get('rating', 3) for i in index]
    plan.update(pairs=[pairs[i] for i in plan['order'] if i in pairs], average=round(sum(ratings)/len(ratings), 2) if ratings else 0,
                opening=plan['order'][0] if plan.get('opening') is not None else None)
    return keep(dict(plan, sources=moves.sources(plan)), clips)


def shift(plan, k, by, length):
    """Show shot k by frames earlier or later in its flight, never past its length.

    The cuts, the speeds and the music stay. Both ends of a loop are one shot.
    """
    count = len(plan['segments'])
    if type(k) is not int or not 0 <= k < count or type(by) is not int:
        raise ValueError('Choose a shot of this short.')
    segments, moved = list(plan['segments']), list(moves.shifts(plan))
    for j in {0, count-1} if 'loop' in plan and k in (0, count-1) else {k}:
        name, start, size = segments[j]
        if start+by < 0 or start+by+plan['sources'][j][2] > length:
            raise ValueError('The flight '+('starts' if by < 0 else 'ends')+' here: this shot cannot go any further.')
        segments[j], moved[j] = (name, start+by, size), moved[j]+by
        if abs(moved[j]) > FURTHEST:
            raise ValueError(f'A shot moves by {FURTHEST//FPS} seconds at most. Further away, judge it bad to get another one.')
    plan = dict(plan, segments=segments, shifts=moved)
    return dict(plan, sources=moves.sources(plan))
