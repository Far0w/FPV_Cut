"""Motion-aware placement with a bounded search over clips and musical accents."""
from bisect import bisect_left
from heapq import nsmallest
from itertools import groupby

import ties
from planner import FPS, Placement, distribute, rating, reused_frames, subtract


def pace(a, b):
    # Strength of the track at both accents, from 1 to 5. See Music.weight.
    if min(a,b) >= 4:
        return 'high'
    if max(a,b) <= 2:
        return 'low'
    return 'mid'


def moving_bridge(tracks, pool, need, speed, previous, following):
    """Pack fresh moving footage. Never fill a gap with frozen frames."""
    result = []
    target = {'low':180, 'mid':105, 'high':54}[speed]
    while need:
        if not pool:
            return None
        # Reserve enough capacity for the rest. Prefer a different flight
        # and select the most active of several possible subranges.
        want = max(1, round(need/max(1,round(need/target))))
        def quality(k):
            name,a,b = pool[k]
            length = b-a
            strength = tracks[name].strength(a,b)
            return (length>=want, length if length<want else 0,
                    (name!=previous)+(name!=following)*.35,
                    strength if speed=='high' else min(strength,6), length)
        k = max(range(len(pool)),key=quality)
        name, a, b = pool.pop(k)
        size = min(want,b-a)
        if 0 < need-size < 18 and need<=b-a:
            size = need
        elif 0 < need-size < 18 and need>=24:
            size = need-min(18,need//2)
        if size < 12:
            return None
        start = a
        if b-a-size>=36:
            positions = [a+(b-a-size)*j//6 for j in range(7)]
            start = max(positions,key=lambda p:tracks[name].strength(p,p+size))
        result.append((name,start,size))
        if start-a >= 21:
            pool.append((name,a,start-3))
        if b-start-size >= 21:
            pool.append((name,start+size+3,b))
        need -= size
        previous = name
    return result

class Adaptive(Placement):
    def __init__(self, clips, beats, points, anchors, music_end, tracks, draw=0, quiet=()):
        super().__init__(clips, beats, points, anchors, music_end, draw, tracks)
        self.tracks = tracks
        self.names = [c['name'] for c in clips]
        self.stars = list(map(rating, clips))
        # Filler never takes the place of a key moment, whatever its stars.
        self.filler = {i for i,c in enumerate(clips) if c.get('role')=='filler'}
        self.worth = [n-5*(i in self.filler) for i,n in enumerate(self.stars)]
        self.quiet = quiet      # Flights that only give their marked moments
        self.energy = list(map(rating, beats))
        self.mark = [p for p, _ in points]
        self.excluded = {}
        self.base = {}
        self.bounds = {}
        self.hot = {}
        self.guard = {name: [] for name in tracks}
        self.tight_guard = {name: [] for name in tracks}
        self.trials = 0
        self.available = sum(b-a for tr in tracks.values() for a,b in tr.spans)
        # Give neighboring tricks disjoint source regions. Honor existing
        # non-overlapping handles even when the two windows are asymmetric.
        by_file = sorted(range(len(clips)), key=lambda i:(self.names[i],self.mark[i],-self.stars[i],self.ranks[i]))
        for name, group in groupby(by_file, key=self.names.__getitem__):
            track = tracks[name]
            indices = []
            for i in group:
                t = self.mark[i]
                lo, hi = self.windows[i]
                if clips[i].get('locked'):
                    self.guard[name].append((lo-3*FPS,hi+3*FPS))
                    self.tight_guard[name].append((lo-3*FPS,hi+3*FPS))
                else:
                    self.guard[name].append((t-10,t+11))
                    self.tight_guard[name].append((t-2,t+3))
                if track.static_at(t):
                    self.excluded[i] = 'Analog static near marker'
                elif not track.at(t):
                    self.excluded[i] = 'Low motion at marker'
                elif indices and t == self.mark[indices[-1]]:
                    self.excluded[i] = 'Duplicate marker'
                else:
                    indices.append(i)
            borders = [0]
            for i,j in zip(indices, indices[1:]):
                mid = (self.mark[i]+self.mark[j]+1)//2
                low, high = sorted((self.windows[i][1],self.windows[j][0]))
                border = max(low,min(mid,high))
                borders.append(max(self.mark[i]+1,min(border,self.mark[j])))
            borders.append(track.end)
            for k, i in enumerate(indices):
                t = self.mark[i]
                a, b = track.at(t)
                a, b = max(a,borders[k]), min(b,borders[k+1])
                lo, hi = self.windows[i]
                self.base[i] = max(lo,a), min(hi,b)
                if clips[i].get('locked'):
                    a,b = self.base[i]
                # A zero handle is an explicit request to cut on the marker.
                self.bounds[i] = (t if lo==t else a, t+1 if hi==t+1 else b)
                self.hot[i] = track.at(t,True) or self.base[i]
        self.candidates = sorted((i for i in self.base if clips[i].get('sync',True)),
                                 key=lambda i:(-self.worth[i],self.ranks[i]))
        self.free = [i for i in sorted(self.base) if not clips[i].get('sync',True)]
        self.beats_by_rating = sorted(range(len(beats)),key=lambda b:(-self.energy[b],anchors[b]))
        self.chrono = sorted(range(len(beats)),key=anchors.__getitem__)

    def handles(self, i, speed, rescue=False):
        a,b = self.bounds[i]
        lo,hi = self.base[i]
        m = self.mark[i]
        extra = (10 if rescue else {'low':7, 'mid':3, 'high':1}[speed])*FPS
        if speed=='high':
            a,b = max(a,self.hot[i][0]),min(b,self.hot[i][1])
        return m-max(a,lo-extra), min(b,hi+extra)-m

    def selections(self, n):
        """Try ranked beats, substitutions and alternative spans in the music."""
        ranked = self.beats_by_rating
        options = [ranked[:n]]
        if n<len(ranked):
            for d in range(min(n,4)):
                for j in range(n,min(len(ranked), n+3)):
                    alt = ranked[:n]
                    alt[n-1-d] = ranked[j]
                    options.append(alt)
            starts = range(len(ranked)-n+1)
            prefix = [0]
            for j in self.chrono:
                prefix.append(prefix[-1]+self.energy[j])
            def quality(i):
                duration = self.anchors[self.chrono[i+n-1]]-self.anchors[self.chrono[i]]
                return -(prefix[i+n]-prefix[i]), duration
            for i in nsmallest(4, starts, key=quality):
                options.append(self.chrono[i:i+n])
        return list(dict.fromkeys(tuple(sorted(s,key=self.anchors.__getitem__)) for s in options))

    def orders(self, beats, width):
        # Start with the original ranking, then keep several promising partial
        # assignments. This allows coordinated changes across multiple gaps,
        # including lower-ranked substitutes when a top pick cannot fit.
        n = len(beats)
        # The best moments, each on the accent whose energy suits it.
        baseline = [None]*n
        best = sorted(self.candidates[:n],key=lambda i:-self.levels[i])
        for i, k in zip(best,sorted(range(n),key=lambda k:-self.energy[beats[k]])):
            baseline[k] = i
        yield tuple(baseline)
        if n==1:
            for i in self.candidates[1:width]:
                yield (i,)
            return
        beam = [(0, (), (), 0)]
        pool = self.candidates[:max(n+12,40)]
        for k,b in enumerate(beats):
            e = self.energy[b]
            candidates = []
            gap = self.anchors[b]-self.anchors[beats[k-1]] if k else 0
            speed = pace(e,self.energy[beats[k-1]])
            edge = {i:self.handles(i,speed) for i in pool}
            for cost, ranked, path, used in beam:
                for i in pool:
                    if used & (1<<i):
                        continue
                    self.trials += 1
                    score = cost+9*(5-self.worth[i]) + (self.levels[i]-e)**2
                    if k:
                        j = path[-1]
                        cap = edge[j][1]+edge[i][0]
                        preferred = self.base[j][1]-self.mark[j]+self.mark[i]-self.base[i][0]
                        score += min(12,max(0,gap-cap)/FPS)*1.5
                        score += min(6,abs(preferred-gap)/FPS)*.25
                        score += .3*(self.names[i]==self.names[j])
                    candidates.append((score, ranked+(self.ranks[i],), path+(i,), used | (1<<i)))
            beam = nsmallest(width, candidates)
        for _,_,path,_ in beam:
            if path!=tuple(baseline):
                yield path

    def free_slots(self, order, times):
        """Keep free shots in their chosen slots unless that slot is full."""
        chosen = sorted(order)
        slots = [[] for _ in range(len(order)+1)]
        room = [times[0]]+[b-a-1 for a,b in zip(times,times[1:])]+[self.music_end-times[-1]-1]
        for i in self.free:
            k = bisect_left(chosen,i)
            minimum = min(12, self.base[i][1]-self.base[i][0])
            if room[k]<minimum:
                k = max(range(len(room)),key=room.__getitem__)
            if room[k]>=minimum:
                slots[k].append(i)
                room[k] -= minimum
        # Chosen filler goes before any passage that nobody looked at: where the
        # two tricks around a gap leave the most time.
        spare = [i for i in self.base if i in self.filler and i not in order and self.clips[i].get('sync',True)]
        if spare:
            left = [0]*len(slots)
            for k,(i,j) in enumerate(zip(order,order[1:]),1):
                left[k] = (times[k]-times[k-1]-(self.base[i][1]-self.mark[i])-(self.mark[j]-self.base[j][0])
                           -sum(self.base[h][1]-self.base[h][0] for h in slots[k]))
            for i in sorted(spare,key=lambda i:(-self.stars[i],self.ranks[i])):
                k = max(range(len(left)),key=left.__getitem__)
                if left[k]<min(20,self.base[i][1]-self.base[i][0]):
                    break
                slots[k].append(i)
                left[k] -= self.base[i][1]-self.base[i][0]
        return slots

    def connector_pool(self, reserved, compact):
        # Recover space between dense unused markers in the final pass.
        # Locked buffers apply in every pass.
        guard = self.tight_guard if compact else self.guard
        protected = {name:list(spans) for name,spans in guard.items()}
        border = 1 if compact else 5
        for name,a,n in reserved:
            protected[name].append((a-border,a+n+border))
        pool = []
        for name, track in self.tracks.items():
            if name in self.quiet:
                continue
            runs = [(a+6,b-6) for a,b in track.fast if b-a>=30]
            for a,b in subtract(runs,protected[name]):
                if b-a>=18:
                    pool.append((name,a,b))
        return pool

    def assemble(self, order, beats, rescue):
        compact = rescue==2
        times = [self.anchors[b] for b in beats]
        slots = self.free_slots(order,times)
        pieces, gaps = [], []
        lead = 0
        def free(i,size):
            a,b = self.base[i]
            offset = max(a,min(b-size,self.mark[i]-size//2))
            pieces.append((i,(self.names[i],offset,size)))
        first = order[0]
        caps = [self.base[i][1]-self.base[i][0] for i in slots[0]]+[self.mark[first]-self.base[first][0]]
        if compact:
            caps[-1] = min(caps[-1], 9)
        intro = min(sum(caps),times[0])
        sizes = distribute(intro,[1]*len(slots[0])+[0],caps)
        for i,n in zip(slots[0],sizes):
            free(i,n)
        lead = sizes[-1]
        for k,i in enumerate(order):
            tail = self.base[i][1]-self.mark[i]
            extras = slots[k+1]
            lengths = [self.base[j][1]-self.base[j][0] for j in extras]
            more = k+1<len(order)
            need = 0
            if more:
                j = order[k+1]
                gap = times[k+1]-times[k]
                speed = pace(self.energy[beats[k]],self.energy[beats[k+1]])
                left = self.handles(i,speed,rescue)[1]
                right = self.handles(j,speed,rescue)[0]
                before = self.mark[j]-self.base[j][0]
                limits = [left]+lengths+[right]
                pref = [min(left,tail)]+lengths+[min(right,before)]
                direct = min(gap,sum(limits))
                # Strong pairs favor ~1.8 s inserts. Low pairs use continuous
                # moving handles first, even for long musical phrases.
                if not rescue and speed=='high' and gap>=135 and gap>sum(lengths)+108:
                    direct = min(direct, 90+sum(lengths))
                if direct<gap:
                    direct = min(direct, max(len(extras)+1, gap-24))
                minimum = [min(12,n) for n in limits[:-1]]+[min(9,right)]
                if sum(minimum)>direct:
                    minimum = [1]*(1+len(extras))+[0]
                if direct<=sum(pref):
                    sizes = distribute(direct,[min(a,b) for a,b in zip(minimum,pref)],pref)
                else:
                    # Use extra After first to avoid reintroducing pre-trick footage.
                    sizes = pref[:]
                    extra = min(direct-sum(pref),left-pref[0])
                    sizes[0] += extra
                    sizes[-1] += direct-sum(sizes)
                need = gap-sum(sizes)
            else:
                limits = [min(10,tail) if compact else tail]+lengths
                sizes = distribute(self.music_end-times[k],[1]*len(limits),limits)
            pieces.append((i,(self.names[i],self.mark[i]-lead,lead+sizes[0])))
            for idx,n in zip(extras,sizes[1:]):
                free(idx,n)
            if need:
                gaps.append((len(pieces),need,speed))
            lead = sizes[-1]
        if gaps:
            pool = self.connector_pool([s for _,s in pieces],compact)
            if sum(b-a for _,a,b in pool) < sum(n for _,n,_ in gaps):
                return None
            inserts = {}
            for pos,need,speed in sorted(gaps,key=lambda g:(g[2]!='high',-g[1])):
                added = moving_bridge(self.tracks,pool,need,speed,pieces[pos-1][1][0],pieces[pos][1][0])
                if not added:
                    return None
                inserts[pos] = [(None,s) for s in added]
            for pos in sorted(inserts,reverse=True):
                pieces[pos:pos] = inserts[pos]
        indices = [i for i,_ in pieces]
        segments = [s for _,s in pieces]
        total = sum(n for _,_,n in segments)
        extended = []
        overflow = 0
        for i,(_,a,n) in pieces:
            if i is not None:
                lo,hi = self.windows[i]
                excess = max(0,lo-a)+max(0,a+n-hi)
                if excess:
                    extended.append(i)
                    overflow += excess
        pairs = [dict(clip=i,beat=self.beats[b]['t']) for i,b in zip(order,beats)]
        result = dict(pairs=pairs,segments=segments,order=indices,start=times[0]-intro,
                      frames=total,reused=reused_frames(segments),fps=FPS,error=None,
                      extended=extended,automatic=indices.count(None),gap=None,shortfall=0)
        # Feasibility comes first. Ratings still dominate cosmetic tradeoffs.
        score = sum(12*(5-self.energy[b])+10*(5-self.worth[i])+(self.levels[i]-self.energy[b])**2
                    for i,b in zip(order,beats))
        score += 12*(len(self.free)-sum(i not in self.filler or not self.clips[i].get('sync',True) for s in slots for i in s))+overflow/FPS*.2+result['reused']/FPS*2
        for k,(i,j) in enumerate(zip(order,order[1:])):
            preferred = self.base[i][1]-self.mark[i]+self.mark[j]-self.base[j][0]
            preferred += sum(self.base[h][1]-self.base[h][0] for h in slots[k+1])
            score += .15*min(5,abs(preferred-(times[k+1]-times[k]))/FPS)
        score += 4*rescue + sum(max(0,12-s[2]) for _,s in pieces)/12
        return score,result

    def optimize(self, fixed=None):
        # A review rebuild must not move a trick to a different beat. Try all
        # three passes on the original pairs before considering a shorter cut.
        assignment = {}
        if fixed:
            by_time = {beat['t']: i for i, beat in enumerate(self.beats)}
            for pair in fixed:
                clip, beat = pair['clip'], by_time[pair['beat']]
                if clip in self.candidates:
                    assignment[beat] = clip
            if len(set(assignment.values())) != len(assignment):
                raise ValueError('Duplicate reviewed moment.')
            if not assignment:
                raise ValueError('No reviewed match remains. Undo the exclusion or change the markers.')
            self.candidates = list(assignment.values())
            self.beats_by_rating = [i for i in self.beats_by_rating if i in assignment]
            self.chrono = [i for i in self.chrono if i in assignment]
        count = min(len(self.candidates),len(self.beats))
        if not count:
            raise ValueError('No moving synced moment found. Mark an active passage and a music accent, or switch to Classic.')
        best = None
        # Probe smaller sets only after exhausting the longer candidates.
        # A span longer than all moving footage combined cannot fit without
        # reusing footage. Avoid searching those permutations.
        n = count
        upper = count+1
        while n:
            trial_best = None
            width = max(3,min(32,20000//max(1,n*len(self.candidates))))
            for choice,beats in enumerate(self.selections(n)):
                if self.anchors[beats[-1]]-self.anchors[beats[0]] >= self.available:
                    continue
                if choice and trial_best and n>30:
                    break
                orders = ([tuple(assignment[b] for b in beats)] if assignment else
                          self.orders(beats,width if not choice else min(width,5)))
                for rank,order in enumerate(orders):
                    if rank>8 and n>12:
                        break
                    for rescue in (0,1,2):
                        self.trials += 1
                        trial = self.assemble(order,beats,rescue)
                        if trial:
                            if trial_best is None or trial[0]<trial_best[0]:
                                trial_best = trial
                            break
            if trial_best:
                best = trial_best
                if upper-n<=1:
                    break
                n = (n+upper)//2
            else:
                upper = n
                if best:
                    lower = len(best[1]['pairs'])
                    if n-lower<=1:
                        break
                    n = (n+lower)//2
                elif n>1:
                    n = max(1,n-max(1,n//6))
                else:
                    break
        if not best:
            raise ValueError('No moving footage fits. Try another flight marker or switch to Classic.')
        plan = best[1]
        plan.update(excluded=self.excluded, dropped=count-len(plan["pairs"]), trials=self.trials,
                    avoided=sum(t.removed-t.static_frames for t in self.tracks.values()))
        return plan
