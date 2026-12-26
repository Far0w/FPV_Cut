"""Plan independent, reproducible shorts. Times and intervals are in frames."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import nsmallest
from statistics import median

from adaptive import moving_bridge
from planner import FPS, distribute, rating, subtract, window, reused_frames
from project_files import check_options
from tags import clean_tags


@dataclass
class Shot:
    index: int
    name: str
    mark: int
    stars: int
    tags: frozenset
    sync: bool
    before: int
    after: int
    lead: int
    tail: int


def containing(ranges, frame):
    k = bisect_right(ranges, (frame, float('inf'))) - 1
    return ranges[k] if k >= 0 and frame < ranges[k][1] else None


class Shorts:
    def __init__(self, clips, points, beats, anchors, music_end, tracks, options, blocked=None):
        check_options(options)
        self.count = options.get('count', 3)
        self.target = options.get('duration', 40)*FPS
        self.diversity = options.get('diversity', True)
        self.avoid_reuse = options.get('avoidReuse', True)
        self.tracks = tracks
        self.music_end = music_end
        self.accents = sorted((t, rating(b)) for t,b in zip(anchors,beats))
        self.times = [t for t,_ in self.accents]
        if not self.times:
            raise ValueError('Mark at least one music accent for your shorts.')
        if len(set(self.times)) != len(self.times):
            raise ValueError('Two accents fall on the same frame.')
        self.shots = {}
        self.pool = defaultdict(list)
        self.usage = Counter()
        self.previous = []
        self.excluded = Counter()
        self.blocked = blocked or {}
        self.prepare(clips, points, options.get('includeCrashes',False))
        if not any(s.sync for s in self.shots.values()):
            raise ValueError('No eligible synced moment. Mark a moving shot at 3★ or higher, '
                             'outside crash windows and signal loss, and select On accent. ' +
                             ', '.join(f'{v} {k}' for k,v in self.excluded.items()))

    def prepare(self, clips, points, include):
        # Mask the WHOLE window of excluded crashes, including for adjacent
        # unlocked shots and auto cuts. Never change the shared motion index.
        groups = defaultdict(list)
        for i,c in enumerate(clips):
            groups[c['name']].append(i)
        for name, indices in groups.items():
            track = self.tracks[name]
            masks, guard, choices = list(self.blocked.get(name, ())), [], {}
            for i in indices:
                c = clips[i]
                mark = points[i][0]
                a,b = window(c,points[i])
                tags = frozenset(t.casefold() for t in clean_tags(c.get('tags', [])))
                pad = 3*FPS if c.get('locked') else 0
                guard.append((a-pad,b+pad))
                if 'crash' in tags and not include:
                    masks.append((a,b))
                    self.excluded['crash'] += 1
                elif rating(c) < 3:
                    self.excluded['below 3★'] += 1
                    masks.append((mark,mark+1))
                elif mark not in choices or rating(c)>choices[mark][0]:
                    choices[mark] = (rating(c),i,a,b,tags)
            moving = list(subtract(track.spans,masks))
            clean = list(subtract([(0,track.end)],track.static + masks))
            marks = sorted(choices)
            usable = False
            for k,m in enumerate(marks):
                stars,i,a,b,tags = choices[m]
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
                self.shots[i] = Shot(i,name,m,stars,tags,c.get('sync',True),before,after,lead,tail)
                usable = True
            if usable:
                for a,b in subtract(track.fast,guard + masks):
                    if b-a >= FPS:
                        self.pool[name].append((a,b))

    def select(self, size):
        remaining = list(self.shots.values())
        selected, tags, flights = [], Counter(), Counter()
        while remaining and len(selected)<size:
            require_sync = not selected
            def rank(s):
                seen = max((tags[t] for t in s.tags), default=0) if self.diversity else 0
                # One star may be traded for a new trick. Three stars are
                # reserved for shortages, even when their tags are unique.
                penalty = min(1.7,1.2 + .2*(seen-1)) if seen else 0
                used = self.usage[s.index]
                return (require_sync and not s.sync, self.avoid_reuse and used>0,
                        s.stars==3, used if self.avoid_reuse else 0,
                        penalty-s.stars, flights[s.name], used, s.index)
            pick = min(remaining,key=rank)
            selected.append(pick)
            remaining.remove(pick)
            tags.update(pick.tags)
            flights[pick.name] += 1
        return selected

    def windows(self, duration):
        # Candidate offsets put an accent near either edge or the middle.
        # Rank with prefix sums, so long music tracks stay inexpensive.
        limit = self.music_end-duration
        margin = min(2*FPS,duration//5)
        starts = set()
        prefix = [0]
        for t,e in self.accents:
            prefix.append(prefix[-1]+[0,1,2,4,15,23][e])
            for shift in (margin,duration//2,duration-margin):
                starts.add(max(0,min(limit,t-shift)))
        def value(a):
            p = bisect_left(self.times,a)
            q = bisect_left(self.times,a+duration)
            return prefix[q]-prefix[p]
        return nsmallest(10,starts,key=lambda start:(-value(start),start))

    def slots(self, start, duration, shots, number):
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
            grid = (t-start)/step-.5
            return -e, round(abs(grid-round(grid)),6), t
        slots = []
        for t,e in sorted(beats,key=musical_fit):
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
            k = max(range(len(weights)),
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
        for k in sorted(range(len(slots)),key=lambda k:(-slots[k][1],k)):
            t,e = slots[k]
            left = t-(slots[k-1][0] if k else start)
            right = (slots[k+1][0] if k+1<len(slots) else stop)-t
            def fit(s):
                short = max(0,left/(2 if k else 1)-s.lead)+max(0,right/(2 if k+1<len(slots) else 1)-s.tail)
                repeat = sum(order[j] is not None and order[j].name==s.name
                             for j in (k-1,k+1) if 0<=j<len(order))
                return (-s.stars if e else 0,short,repeat,(positions[s.index]-number)%len(shots))
            choice = min((s for s in remaining if not e or s.sync),key=fit)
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

    def continuous(self, shots, target, number):
        """A continuous cut for tightly packed or locked source windows.

        Keep at least one exact sync even when the gaps between consecutive
        accents cannot be filled. Try different placements of the strongest
        synced shot, favoring other marker/beat coincidences and high energy.
        """
        sizes = distribute(target,[1]*len(shots),[s.lead+s.tail for s in shots])
        halves = {}
        for s,n in zip(shots,sizes):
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
        beats = dict(self.accents)
        positions = [0,len(rest)//2,len(rest)]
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
        marked = sum(i is not None for i in plan['order'])
        filler = sum(n for i,(_,_,n) in zip(plan['order'],plan['segments']) if i is None)
        tiny = sum(max(0,18-n) for _,_,n in plan['segments'])
        # Different shorts may use exactly the same music. Prefer a new
        # visual arrangement when it is impossible to use all-new moments.
        distinct = plan['segments'] not in self.previous
        return (diff<=3, -max(0,diff-3), any(p['rating']>=4 for p in plan['pairs']), distinct,
                strength+4*marked-diff*3-filler/FPS-.6*tiny)

    def make_one(self, number):
        available = self.music_end
        target = min(self.target,available)
        size = min(len(self.shots),max(1,round(target/(4*FPS))))
        # Dense markers and short locks can leave less than the usual
        # four seconds per trick. Increase the number of cuts in that case.
        typical = median(min(s.lead+s.tail,4*FPS) for s in self.shots.values())
        size = min(len(self.shots),max(size,round(target/max(FPS,typical))))
        best = None
        # Start with the requested duration, then shorten when footage runs
        # out. Re-try with fewer clips if hard limits make a layout impossible.
        while size:
            shots = self.select(size)
            for plan in self.continuous(shots,target,number):
                score = self.grade(plan,target)
                if not best or score>best[0]:
                    best = score,plan
            capacity = sum(s.lead+s.tail for s in shots)+sum(b-a for runs in self.pool.values() for a,b in runs)
            top = min(target,capacity)
            lengths = [top,min(available,capacity,target+2*FPS),top-2*FPS,top-3*FPS]
            lengths.extend(round(top*f) for f in (.85,.7,.5,.3,.15))
            for duration in dict.fromkeys(lengths):
                if duration<max(1,size*3):
                    continue
                for a in self.windows(duration):
                    slots = self.slots(a,duration,shots,number)
                    if not slots:
                        continue
                    plan = self.layout(a,duration,slots)
                    if not plan:
                        continue
                    score = self.grade(plan,target)
                    if not best or score>best[0]:
                        best = score,plan
                if best and best[0][0] and duration<=target-3*FPS:
                    break
            if best and (best[0][0] or best[1]['frames']>=top*.90):
                break
            size -= max(1,size//5)
        if not best:
            raise ValueError('No feasible short. Extend a moving moment or add more accents.')
        return best[1]

    def build(self):
        plans = []
        for number in range(self.count):
            plan = self.make_one(number)
            indices = [i for i in plan['order'] if i is not None]
            reused = [i for i in indices if self.usage[i]]
            ratings = [self.shots[i].stars for i in indices]
            warns = []
            if len(plan['pairs']) < sum(self.shots[i].sync for i in indices):
                warns.append('Extra moments between accents')
            if min(ratings)<4:
                warns.append(f'{ratings.count(3)} supporting 3★ moment(s)')
            if len(indices)<3 or len(plan['segments'])<4:
                warns.append('Few distinct shots')
            if not any(p['rating']>=4 for p in plan['pairs']):
                warns.append('No 4–5★ music accent')
            if abs(plan['frames']-self.target)>3*FPS:
                warns.append('Outside target ±3 s')
            if reused:
                warns.append(f'{len(reused)} moment(s) shared with earlier shorts')
            if plan['segments'] in self.previous:
                warns.append('Same footage as an earlier short')
            if sum(n for i,(_,_,n) in zip(plan['order'],plan['segments']) if i is None)>plan['frames']*.5:
                warns.append('More than half automatic inserts')
            self.previous.append(plan['segments'])
            self.usage.update(indices)
            plan.update(warnings=warns,shared=reused,average=round(sum(ratings)/len(ratings),2))
            plans.append(plan)
        return dict(plans=plans,excluded=dict(self.excluded))
