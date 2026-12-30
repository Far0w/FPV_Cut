"""Plan independent, reproducible shorts. Times and intervals are in frames."""
import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import nsmallest
from statistics import median

import moves
import rhythm
import ties
from adaptive import moving_bridge
from planner import FPS, PACES, distribute, rating, subtract, window, reused_frames
from project_files import check_options
from tags import HOOK, clean_tags

WEIGHT = [0, 1, 2, 4, 15, 23]   # Value of a music accent by the energy there, from 1 to 5
UNLIKE = .3                     # Stars lost for each level away from the energy of the music
OPENING = FPS                   # The first trick lands within a second


@dataclass
class Shot:
    index: int
    name: str
    mark: int
    stars: int
    tags: frozenset
    sync: bool
    hook: bool
    before: int
    after: int
    lead: int
    tail: int
    rank: int = 0           # Among equals. Never the place in the list
    level: int = 3          # Energy, from 1 to 5
    locked: bool = False
    filler: bool = False    # Never before a key moment


def containing(ranges, frame):
    k = bisect_right(ranges, (frame, float('inf'))) - 1
    return ranges[k] if k >= 0 and frame < ranges[k][1] else None


class Shorts:
    def __init__(self, clips, points, beats, anchors, music_end, tracks, options, blocked=None, music=None, energy=(), draw=0, quiet=(), strict=True):
        check_options(options)
        self.count = options.get('count', 3)
        self.target = options.get('duration', 40)*FPS
        # Three seconds from 20 s up, then less: 7 s must not become 10 s.
        self.tolerance = min(3*FPS, round(.15*self.target))
        self.structure = options.get('structure', 'free')
        self.diversity = options.get('diversity', True)
        self.avoid_reuse = options.get('avoidReuse', True)
        self.tracks = tracks
        self.music_end = music_end
        self.ranks = ties.ranks(clips,tracks,draw)
        # An accent is a wish: even on a calm part it counts more than a plain hit.
        self.moods = {t:rating(b) for t,b in zip(anchors,beats)}
        self.accents = sorted((t, max(3,rating(b))) for t,b in zip(anchors,beats))
        self.times = [t for t,_ in self.accents]
        # Without a pace, or a track to listen to, only marked accents count.
        self.pace = options.get('pace', 1)
        self.speed = options.get('speed', True)
        self.loop = options.get('loop', False)
        self.left = 0           # Shorts still to build after this one
        self.beat = None
        if music and PACES[self.pace]:
            self.beat = rhythm.Beat(music, self.accents, music_end, PACES[self.pace], options.get('follow', True), energy)
        if not self.times and not (self.beat and self.beat.points):
            raise ValueError('Mark at least one music accent for your shorts.')
        if len(set(self.times)) != len(self.times):
            raise ValueError('Two accents fall on the same frame.')
        self.shots = {}
        self.pool = defaultdict(list)
        self.usage = Counter()
        self.opened = Counter()
        self.previous = []
        self.excluded = Counter()
        self.blocked = blocked or {}
        self.masks = {}
        self.quiet = quiet      # Flights that only give their marked moments
        self.locked = defaultdict(list)
        self.passages, self.spent = [], defaultdict(list)
        self.prepare(clips, points, options.get('includeCrashes',False))
        if self.beat:
            self.footage = rhythm.Footage(self, {c['name'] for c in clips})
        if strict and not any(s.sync for s in self.shots.values()):
            raise ValueError('No eligible synced moment. Mark a moving shot at 3★ or higher, '
                             'outside crash windows and signal loss, and select On accent. ' +
                             ', '.join(f'{v} {k}' for k,v in self.excluded.items()))

    def prepare(self, clips, points, include):
        # Mask the WHOLE window of excluded crashes, including for adjacent
        # unlocked shots and auto cuts. Never change the shared motion index.
        groups = defaultdict(list)
        for i,c in enumerate(clips):
            groups[c['name']].append(i)
        for name, indices in sorted(groups.items()):
            track = self.tracks[name]
            masks, guard, choices = list(self.blocked.get(name, ())), [], {}
            for i in indices:
                c = clips[i]
                mark = points[i][0]
                a,b = window(c,points[i])
                tags = frozenset(t.casefold() for t in clean_tags(c.get('tags', [])))
                # Hook says how to use a moment. It is not a trick.
                hook = HOOK.casefold() in tags
                tags -= {HOOK.casefold()}
                pad = 3*FPS if c.get('locked') else 0
                guard.append((a-pad,b+pad))
                if pad:
                    self.locked[c['name']].append((a-pad,b+pad))
                if 'crash' in tags and not include:
                    masks.append((a,b))
                    self.excluded['crash'] += 1
                elif rating(c) < 3 and c.get('role') != 'filler':
                    self.excluded['below 3★'] += 1
                    masks.append((mark,mark+1))
                elif mark not in choices or (rating(c),-self.ranks[i])>(choices[mark][0],-self.ranks[choices[mark][1]]):
                    choices[mark] = (rating(c),i,a,b,tags,hook)
            self.masks[name] = masks
            moving = list(subtract(track.spans,masks))
            clean = list(subtract([(0,track.end)],track.static + masks))
            marks = sorted(choices)
            usable = False
            for k,m in enumerate(marks):
                stars,i,a,b,tags,hook = choices[m]
                c = clips[i]
                span = containing(moving,m)
                # A confirmed impact often lies just past the last moving
                # tick. Keep the impact and a short tail, never analog snow.
                if include and 'crash' in tags:
                    valid = containing(clean,m)
                    if valid and not span:
                        j = bisect_right(moving,(m,float('inf')))-1
                        if j>=0 and 0 <= m-moving[j][1] <= FPS and valid[0]<moving[j][1]:
                            span = max(valid[0],moving[j][0]),min(valid[1],m+FPS//2)
                if not span:
                    self.excluded['stopped, masked or noisy'] += 1
                    continue
                left,right = span
                if k:
                    left = max(left,(marks[k-1]+m+1)//2)
                if k+1<len(marks):
                    right = min(right,(marks[k+1]+m+1)//2)
                before,after = m-max(a,left),min(b,right)-m
                extra = 0 if c.get('locked') else 2*FPS
                lead = min(m-left,before+extra) if a<m else 0
                tail = min(right-m,after+extra) if b>m+1 else 1
                self.shots[i] = Shot(i,name,m,stars,tags,c.get('sync',True),hook,before,after,lead,tail,self.ranks[i],ties.level(c,track),bool(c.get('locked')),c.get('role')=='filler')
                usable = True
            if usable and name not in self.quiet:
                for a,b in subtract(track.fast,guard + masks):
                    if b-a >= FPS:
                        self.pool[name].append((a,b))

    def select(self, size, structure, opening=None, wanted=()):
        """The moments of one short. Quality decides, then the energy.

        wanted holds the energy levels of the music, one for each shot. A good
        moment of the nearest level is better than a weak one of the right level.
        """
        remaining, wanted = list(self.shots.values()), list(wanted)
        selected, tags, flights = [], Counter(), Counter()
        # Every short to come needs a strong trick of its own to open or to end on.
        strongest = sorted((s for s in remaining if s.sync and not self.usage[s.index] and s is not opening),
                           key=lambda s: (s.filler, structure=='impact' and not s.hook, -s.stars, s.rank))
        while remaining and len(selected)<size:
            require_sync = not selected
            kept = {s.index for s in [s for s in strongest if s not in selected][:self.left]} if selected else ()
            opens = require_sync and structure=='impact'
            def rank(s):
                seen = max((tags[t] for t in s.tags), default=0) if self.diversity else 0
                # One star may be traded for a new trick. Three stars are
                # reserved for shortages, even when their tags are unique.
                penalty = min(1.7,1.2 + .2*(seen-1)) if seen else 0
                used = self.usage[s.index]
                # A marked hook opens a short. Do not waste it in the middle
                # of an earlier one.
                later = structure=='impact' and s.hook and not self.opened[s.index] or s.index in kept
                return (require_sync and not s.sync, opens and self.opened[s.index],
                        self.avoid_reuse and used>0, (s.filler, not s.hook) if opens else (later, s.filler),
                        s.stars<=3, used if self.avoid_reuse else 0,
                        opens and self.loop and not self.loops(s,True)[0],
                        round(penalty-s.stars+UNLIKE*min((abs(s.level-level) for level in wanted),default=0),3),
                        flights[s.name], used, s.rank)
            pick = opening if require_sync and opening else min(remaining,key=rank)
            selected.append(pick)
            remaining.remove(pick)
            if wanted:
                wanted.remove(min(wanted,key=lambda level:abs(level-pick.level)))
            tags.update(pick.tags)
            flights[pick.name] += 1
        return selected

    def loops(self, shot, back):
        """Footage left to join this shot across the loop, and its top speed."""
        if not self.beat:
            return 0, 1
        whole = self.footage.reach(shot.name,shot.mark,back,shot)
        lead = min(rhythm.LEAD,shot.lead) if back else FPS//2
        # A slower trick leaves more footage to the shot that joins it.
        for top in (PACES[self.pace][1],1):
            room = whole-math.ceil(lead*(top+1)/2)
            if room>=rhythm.CLOSING:
                return room, top
        return 0, 1

    def shared(self, start, duration):
        """Share of a music passage that earlier shorts already use."""
        return min(1,sum(max(0,min(start+duration,b)-max(start,a)) for a,b in self.passages)/duration)

    def windows(self, duration, structure, lead=None):
        # Candidate offsets put an accent near either edge or the middle.
        # Rank with prefix sums, so long music tracks stay inexpensive.
        limit = self.music_end-duration
        margin = min(2*FPS,duration//5)
        starts = set()
        prefix = [0]
        for t,e in self.accents:
            prefix.append(prefix[-1]+WEIGHT[e])
            if lead is not None:
                # The opening trick lands exactly on this accent.
                if 0<=t-lead<=limit:
                    starts.add(t-lead)
                continue
            for shift in (margin,duration//2,duration-margin):
                starts.add(max(0,min(limit,t-shift)))
        def value(a):
            fresh = 1-self.shared(a,duration)
            p = bisect_left(self.times,a)
            q = bisect_left(self.times,a+duration)
            total = prefix[q]-prefix[p]
            if lead is not None:
                total += 2*WEIGHT[self.accents[p + (self.times[p]<a+lead)][1]] if p<len(self.times) else 0
            if structure=='build':
                late = bisect_left(self.times,a+round(.6*duration))
                total += 2*max((WEIGHT[e] for _,e in self.accents[late:q]),default=0)
            return total*fresh
        return nsmallest(10,starts,key=lambda start:(-value(start),start))

    def slots(self, start, duration, shots, number, structure, lead=None):
        # Pick strong, separated beats. Extra moments can occupy the space
        # between sparse accents. A free shot never consumes a music accent.
        stop = start+duration
        beats = self.accents[bisect_left(self.times,start):bisect_left(self.times,stop)]
        if not beats:
            return []
        sync = sum(s.sync for s in shots)
        step = duration/len(shots)
        spacing = max(5,round(.65*step))
        def musical_fit(beat):
            t,e = beat
            grid = (t-start)/step-.5 if lead is None else (t-start-lead)/step
            return -e, round(abs(grid-round(grid)),6), t
        slots = []
        if lead is not None:
            slots = [b for b in beats if b[0]==start+lead]
            beats = [b for b in beats if b[0]>start+lead]
        for t,e in sorted(beats if len(slots)<sync else [],key=musical_fit):
            if all(abs(t-other)>=spacing for other,_ in slots):
                slots.append((t,e))
                if len(slots)==sync:
                    break
        # Share spare moments across the gaps. A half-shot at each
        # edge keeps the intro and outro roughly half a beat long.
        slots.sort()
        edges = [start]+[t for t,_ in slots]+[stop]
        weights = [0.5]+[1]*(len(slots)-1)+[0.5]
        extras = [0]*len(weights)
        for _ in range(len(shots)-len(slots)):
            # Nothing may delay an opening trick.
            k = max(range(lead is not None,len(weights)),
                    key=lambda j:(edges[j+1]-edges[j])/(weights[j]+extras[j]))
            extras[k] += 1
        for k,n in enumerate(extras):
            gap = (edges[k+1]-edges[k])/(weights[k]+n)
            for j in range(n):
                t = round(edges[k]+(j+(1 if k else .5))*gap)
                if edges[k]<t<edges[k+1]:
                    slots.append((t,0))
        slots.sort()
        positions = {s.index:k for k,s in enumerate(shots)}
        order = [None]*len(slots)
        remaining = list(shots)
        if lead is not None:
            order[0] = remaining.pop(0)
        todo = [k for k in range(len(slots)) if order[k] is None]
        # A build-up keeps its best tricks for the end. Otherwise each accent,
        # from the strongest, takes the trick whose energy is nearest.
        todo.sort(key=lambda k:-k if structure=='build' else (-slots[k][1],k))
        accents = sum(slots[k][1]>0 for k in todo)
        for k in todo:
            t,e = slots[k]
            left = t-(slots[k-1][0] if k else start)
            right = (slots[k+1][0] if k+1<len(slots) else stop)-t
            def fit(s):
                short = max(0,left/(2 if k else 1)-s.lead)+max(0,right/(2 if k+1<len(slots) else 1)-s.tail)
                repeat = sum(order[j] is not None and order[j].name==s.name
                             for j in (k-1,k+1) if 0<=j<len(order))
                return (-s.stars if structure=='build' else abs(s.level-self.moods[t]) if e else 0,-s.stars if e else 0,short,repeat,(positions[s.index]-number)%len(shots))
            reserved = sum(s.sync for s in remaining)<=accents
            choice = min((s for s in remaining if (s.sync if e else not (reserved and s.sync))),key=fit)
            accents -= e>0
            remaining.remove(choice)
            order[k] = choice
        return [(s,t,e) for s,(t,e) in zip(order,slots)]

    def layout(self, start, duration, slots):
        # Split each inter-marker interval into two handles and, if needed,
        # a moving insert. No source frame may occur twice inside a short.
        leads = [0]*len(slots)
        tails = [1]*len(slots)
        gaps = []
        for k in range(len(slots)+1):
            prev,lo,e = slots[k-1] if k else (None,start,0)
            nxt,hi,f = slots[k] if k<len(slots) else (None,start+duration,0)
            length = hi-lo
            preferred = [prev.after if prev else 0,nxt.before if nxt else 0]
            maximum = [prev.tail if prev else 0,nxt.lead if nxt else 0]
            direct = min(length,sum(maximum))
            if direct<length and length-direct<18:
                direct = max(int(prev is not None),length-18)
            if direct<=sum(preferred):
                tail,lead = distribute(direct,[int(prev is not None),0],preferred)
            else:
                tail,lead = distribute(direct,preferred,maximum)
            if prev:
                tails[k-1] = tail
            if nxt:
                leads[k] = lead
            if length>tail+lead:
                gaps.append((k,length-tail-lead,'high' if max(e,f)>=4 else 'mid'))
        pieces = [(s.name,s.mark-leads[k],leads[k]+tails[k]) for k,(s,_,_) in enumerate(slots)]
        inserts = {}
        if gaps:
            taken = defaultdict(list)
            for name,a,n in pieces:
                taken[name].append((a,a+n))
            pool = []
            for name,runs in self.pool.items():
                pool.extend((name,a,b) for a,b in subtract(runs,taken[name]) if b-a>=18)
            for k,need,speed in sorted(gaps,key=lambda g:(0<g[0]<len(slots),g[1]), reverse=True):
                # If only a few frames are missing at an edge, cut on the
                # shot boundary instead of showing a flash of unrelated film.
                edge = k==0 or k==len(slots)
                bridge = None
                if need>=12:
                    trial = pool.copy()
                    bridge = moving_bridge(self.tracks,trial,need,speed,
                                             pieces[k-1][0] if k else None,
                                             pieces[k][0] if k<len(pieces) else None)
                    if bridge:
                        pool = trial
                if bridge:
                    inserts[k] = bridge
                elif not edge:
                    return None
                elif k==0:
                    start += need
        order, segments, pairs = [], [], []
        for k in range(len(slots)+1):
            for segment in inserts.get(k,[]):
                order.append(None)
                segments.append(segment)
            if k<len(slots):
                s,t,e = slots[k]
                order.append(s.index)
                segments.append(pieces[k])
                if e:
                    pairs.append(dict(clip=s.index,beat=t/FPS,rating=e))
        total = sum(n for _,_,n in segments)
        if not total or reused_frames(segments):
            return None
        return dict(start=start,frames=total,segments=segments,order=order,pairs=pairs,fps=FPS,mode='adaptive')

    def continuous(self, shots, target, number, structure, opening=None):
        """A continuous cut for tightly packed or locked source windows.

        Keep at least one exact sync even when the gaps between consecutive
        accents cannot be filled. Try different placements of the strongest
        synced shot, favoring other marker/beat coincidences and high energy.
        """
        sizes = distribute(target,[1]*len(shots),
                           [(s.lead if opening is None or k else opening)+s.tail for k,s in enumerate(shots)])
        halves = {}
        for k,(s,n) in enumerate(zip(shots,sizes)):
            if opening is not None and not k:
                halves[s.index] = (min(opening,n-1),n)
                continue
            left = max(n-s.tail,min(n-1,s.lead,round(n*s.before/(s.before+s.after))))
            halves[s.index] = (left,n)
        length = sum(sizes)
        if length>target:
            return
        pivot = shots[0]  # select() always begins with a synced moment
        rest = shots[1:]
        if rest:
            shift = number%len(rest)
            rest = rest[shift:]+rest[:shift]
        if structure=='build':
            rest.sort(key=lambda s:s.stars)
        beats = dict(self.accents)
        positions = [0] if opening is not None else [len(rest)] if structure=='build' else [0,len(rest)//2,len(rest)]
        for k in dict.fromkeys(positions):
            order = rest[:k]+[pivot]+rest[k:]
            offsets,segments = [],[]
            cursor = 0
            for shot in order:
                lead,size = halves[shot.index]
                offsets.append(cursor+lead)
                segments.append((shot.name,shot.mark-lead,size))
                cursor += size
            times = self.accents[bisect_left(self.times,offsets[k]):
                                 bisect_right(self.times,self.music_end-length+offsets[k])]
            for t,_ in nsmallest(20,times,key=lambda b:-b[1]):
                start = t-offsets[k]
                pairs = [dict(clip=s.index,beat=(start+offset)/FPS,rating=beats[start+offset])
                         for s,offset in zip(order,offsets) if s.sync and start+offset in beats]
                yield dict(start=start,frames=length,segments=segments,order=[s.index for s in order],
                           pairs=pairs,fps=FPS,mode='adaptive')

    def grade(self, plan, target):
        diff = abs(plan['frames']-target)/FPS
        strength = sum([0,1,2,4,14,22][p['rating']] for p in plan['pairs'])
        if plan.get('opening') is not None:
            strength += plan['pairs'][0]['rating']*4
        marked = sum(i is not None for i in plan['order'])
        filler = sum(n for i,(_,_,n) in zip(plan['order'],plan['segments']) if i is None)
        tiny = sum(max(0,18-n) for _,_,n in plan['segments'])
        # Different shorts may use exactly the same music. Prefer a new
        # visual arrangement when it is impossible to use all-new moments.
        distinct = plan['segments'] not in self.previous
        limit = self.tolerance/FPS
        return (diff<=limit, -max(0,diff-limit), -round(self.shared(plan['start'],plan['frames']),1), any(p['rating']>=4 for p in plan['pairs']), distinct,
                strength+4*marked-diff*3-filler/FPS-.6*tiny)

    def make_one(self, number, structure, opening=None):
        if self.beat:
            plan = rhythm.make(self,number,structure,opening)
            if plan:
                leads = opening or structure=='impact'
                return dict(plan,structure=structure,opening=plan['order'][0] if leads else None)
            if not self.times:
                raise ValueError('Not enough moving footage for this pace. Lower Pace or the target, or mark more moments.')
        plan = self.make_long(number,structure,opening)
        # Zoom on the tricks that land on an accent.
        synced = {pair['clip'] for pair in plan['pairs']}
        plan['moves'] = [[self.shots[i].mark-a,*moves.NORMAL] if i in synced else None
                         for i,(_,a,_) in zip(plan['order'],plan['segments'])]
        return dict(plan,slower=bool(self.beat))

    def make_long(self, number, structure, opening=None):
        available = self.music_end
        target = min(self.target,available)
        # Very short videos need quicker cuts: 2.5 s per trick at 5 s,
        # the usual 4 s from 20 s up.
        pace = min(4,2+target/FPS/10)
        size = min(len(self.shots),max(1,round(target/(pace*FPS))))
        # Dense markers and short locks can leave less than the usual
        # time per trick. Increase the number of cuts in that case.
        typical = median(min(s.lead+s.tail,4*FPS) for s in self.shots.values())
        size = min(len(self.shots),max(size,round(target/max(FPS,typical))))
        slack = self.tolerance
        best = None
        # Start with the requested duration, then shorten when footage runs
        # out. Re-try with fewer clips if hard limits make a layout impossible.
        while size:
            shots = self.select(size,structure,opening)
            lead = None
            if opening or structure=='impact':
                lead = min(shots[0].before or shots[0].lead,shots[0].lead,OPENING)
            def note(plan):
                nonlocal best
                plan.update(structure=structure,opening=None if lead is None else shots[0].index)
                score = self.grade(plan,target)
                if not best or score>best[0]:
                    best = score,plan
            for plan in self.continuous(shots,target,number,structure,lead):
                note(plan)
            capacity = sum(s.lead+s.tail for s in shots)+sum(b-a for runs in self.pool.values() for a,b in runs)
            top = min(target,capacity)
            lengths = [top,min(available,capacity,target+slack*2//3),top-slack*2//3,top-slack]
            lengths.extend(round(top*f) for f in (.85,.7,.5,.3,.15))
            for duration in dict.fromkeys(lengths):
                if duration<max(1,size*3,(lead or 0)+2):
                    continue
                for a in self.windows(duration,structure,lead):
                    slots = self.slots(a,duration,shots,number,structure,lead)
                    if not slots:
                        continue
                    plan = self.layout(a,duration,slots)
                    if plan:
                        note(plan)
                if best and best[0][0] and duration<=target-slack:
                    break
            if best and (best[0][0] or best[1]['frames']>=top*.90):
                break
            size -= max(1,size//5)
        if not best:
            raise ValueError('No feasible short. Extend a moving moment or add more accents.')
        return best[1]

    def finish(self, plan):
        """Describe a plan and count its moments for the next shorts."""
        indices = [i for i in plan['order'] if i is not None]
        reused = [i for i in indices if self.usage[i]]
        ratings = [self.shots[i].stars for i in indices]
        target = self.target/FPS
        warns = []
        rhythmic = 'hits' in plan
        if plan.get('slower'):
            warns.append('Not enough moving footage for this pace, so shots are longer')
        if len(plan['pairs']) < sum(self.shots[i].sync for i in indices):
            warns.append('Extra moments between accents')
        # One strong trick carries a short cut on the beat.
        if (max(ratings) if rhythmic else min(ratings))<4:
            warns.append(f'{ratings.count(3)} supporting 3★ moment(s)')
        # On the beat, lively passages count as much as marked moments. A large
        # batch only leaves two or three of these to each short.
        few = len(plan['segments'])<3 if rhythmic else len(indices)<3 or len(plan['segments'])<4
        if target>=15 and few or 8<=target<15 and not rhythmic and len(indices)<2:
            warns.append('Few distinct shots')
        if abs(plan['frames']-self.target)>self.tolerance:
            warns.append(f'Outside target ±{self.tolerance/FPS:.2g} s')
        if reused:
            warns.append(f'{len(reused)} moment(s) shared with earlier shorts')
        if self.loop and self.beat and 'loop' not in plan:
            warns.append('Does not loop: not enough clean footage around its first or last trick')
        if plan['segments'] in self.previous:
            warns.append('Same footage as an earlier short')
        if sum(n for i,(_,_,n) in zip(plan['order'],plan['segments']) if i is None)>plan['frames']*(.92 if rhythmic else .5):
            warns.append('Mostly automatic cuts' if rhythmic else 'More than half automatic inserts')
        self.count_plan(plan)
        plan.update(sources=moves.sources(plan),warnings=warns,shared=reused,average=round(sum(ratings)/len(ratings),2))
        return plan

    def count_plan(self, plan):
        self.previous.append(plan['segments'])
        self.passages.append((plan['start'],plan['start']+plan['frames']))
        for name,a,n in moves.sources(plan):
            self.spent[name].append((a,a+n))
        self.usage.update(i for i in plan['order'] if i is not None)
        if plan['opening'] is not None:
            self.opened[plan['opening']] += 1

    def build(self):
        plans, missing = [], None
        for number in range(self.count):
            self.left = self.count-number-1
            try:
                plans.append(self.finish(self.make_one(number,self.structure)))
            except ValueError as err:
                # Keep the shorts already found.
                if not plans:
                    raise
                missing = str(err)
                break
        self.left = 0
        return dict(plans=plans,excluded=dict(self.excluded),missing=missing)

    def revise(self, plans, number, opening=None, structure=None, swaps=()):
        """Rework one short of a batch. The others keep their sequence."""
        def count(others):
            self.usage, self.opened, self.previous = Counter(), Counter(), []
            self.passages, self.spent = [], defaultdict(list)
            for other in others:
                self.count_plan(other)
        count(plans[:number]+plans[number+1:])
        structure = structure or self.structure
        first = self.shots.get(opening)
        missing = opening is not None and not (first and first.sync)
        if opening is None and structure==plans[number]['structure']:
            plan = {k:v for k,v in plans[number].items()}
        else:
            plan = self.make_one(number,structure,None if missing else first)
        plan['replaced'] = 0
        refused = []
        for swap in map(tuple,swaps):
            refused.append(swap)
            other = self.swap(plan,swap,refused)
            if other:
                plan = other
        # Warnings compare a short with the earlier ones, as in the batch.
        count(plans[:number])
        self.finish(plan)
        if missing:
            plan['warnings'].insert(0,'The chosen opening is not usable: stopped, excluded or a free shot')
        return plan

    def swap(self, plan, old, refused):
        """Replace one automatic cut by another passage of the same length."""
        found = [k for k,(i,s) in enumerate(zip(plan['order'],plan['segments'])) if i is None and tuple(s)==old]
        if not found:
            return None
        k, size = found[0], old[2]
        if 'hits' in plan and self.beat:
            other = rhythm.swap(self,plan,k,refused)
            if not other:
                plan['exhausted'] = True
                return None
            segments, speeds = list(plan['segments']), list(plan['moves'])
            segments[k], speeds[k] = other
            return dict(plan,segments=segments,moves=speeds,replaced=plan['replaced']+1)
        taken = defaultdict(list)
        for name,a,n in [s for j,s in enumerate(plan['segments']) if j!=k]+refused:
            taken[name].append((a,a+n))
        near = {plan['segments'][j][0] for j in (k-1,k+1) if 0<=j<len(plan['segments'])}
        choices = []
        for name,runs in self.pool.items():
            for a,b in subtract(runs,taken[name]):
                for start in {a+(b-a-size)*j//6 for j in range(7)} if b-a>=size else ():
                    choices.append((name not in near,min(self.tracks[name].strength(start,start+size),9),name,start))
        if not choices:
            plan['exhausted'] = True
            return None
        _,_,name,start = max(choices)
        segments = list(plan['segments'])
        segments[k] = (name,start,size)
        return dict(plan,segments=segments,replaced=plan['replaced']+1)


def variants(plans):
    """For each short, the first one with the same main moment, or None.

    Shorts with the same opening, or the same best trick, are versions of one
    idea: posting them side by side looks like posting twice.
    """
    seen, found = {}, []
    for number,plan in enumerate(plans):
        ranks = {p['clip']:p['rating'] for p in plan['pairs']}
        marked = [i for i in plan['order'] if i is not None]
        main = plan.get('opening')
        if main is None and marked:
            # A build-up saves its best trick for last.
            main = marked[-1] if plan.get('structure')=='build' else max(marked,key=lambda i:ranks.get(i,-1))
        found.append(seen.get(main))
        seen.setdefault(main,number)
    return found
