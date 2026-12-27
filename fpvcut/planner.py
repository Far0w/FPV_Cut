"""Frame-based placement and source-overlap accounting for FPV Cut."""
import math
from itertools import islice

FPS = 30
DEFAULT_SECONDS = 4
STRUCTURES = ('impact', 'build', 'free')
# Pace of a short: average seconds per shot and highest speed. 1 keeps the long
# shots of 0.16 and only follows the accents marked by hand.
PACES = {1: None, 2: (2.6, 1.4), 3: (2, 1.8), 4: (1.4, 2.15), 5: (.75, 2.4)}


def subtract(spans, blocked):
    """Subtract a union of half-open intervals in source time."""
    blocks = sorted(blocked)
    pos = 0
    for start, end in spans:
        while pos < len(blocks) and blocks[pos][1] <= start:
            pos += 1
        while pos < len(blocks) and blocks[pos][0] < end:
            a, b = blocks[pos]
            if start < a:
                yield start, a
            start = max(start, b)
            if b >= end:
                break
            pos += 1
        if start < end:
            yield start, end


def time_limits(clip):
    """Legacy durations become two equal handles around the sync point."""
    if 'before' in clip or 'after' in clip:
        before, after = clip.get('before'), clip.get('after')
    else:
        seconds = clip.get('duration', DEFAULT_SECONDS)
        if type(seconds) not in (int, float) or not 0 < seconds <= 86400:
            raise ValueError('Enter a positive duration up to 24 hours.')
        before = after = seconds / 2
    if not all(type(v) in (float, int) and 0 <= v <= 86400 for v in (before, after)):
        raise ValueError('Enter a non-negative number of seconds for both Before and After.')
    if before + after <= 0:
        raise ValueError('Give the moment some time before or after the marker.')
    return before, after


def window(clip, point):
    """Return a half-open interval of allowed source frames containing the marker."""
    marker, end = point
    before, after = time_limits(clip)
    # Quantize the edges independently of the marker, so moving the trick
    # inside a fixed window does not move In or Out. Keep the sync frame
    # even if one of the handles is shorter than a single output frame.
    t = clip['t']
    first = max(0, min(marker, math.ceil((t - before) * FPS - 1e-7)))
    stop = min(end, max(marker + 1, math.floor((t + after) * FPS + 1e-7)))
    return first, stop


def timestamp(frame):
    minutes, rest = divmod(frame, 60 * FPS)
    return f'{minutes}:{rest / FPS:05.2f}'


def rating(marker):
    score = marker.get('rating', 3)
    if type(score) is not int or not 1 <= score <= 5:
        raise ValueError('Choose a rating from 1 to 5 stars.')
    return score


def reused_frames(segments):
    """Total displayed frames minus the union of source-frame intervals per file."""
    repeated = 0
    last_file, last_end = None, 0
    for name, start, size in sorted(segments):
        if name != last_file:
            last_file, last_end = name, 0
        repeated += min(size, max(0, last_end - start))
        last_end = max(last_end, start + size)
    return repeated


def distribute(total, minimum, maximum):
    """Share time between adjacent shots, respecting each hard limit."""
    total = max(sum(minimum), min(total, sum(maximum)))
    left = total - sum(minimum)
    capacity = [b-a for a, b in zip(minimum, maximum)]
    a, b = 0, max(capacity)
    while a < b:
        mid = (a + b + 1) // 2
        if sum(min(mid, cap) for cap in capacity) <= left:
            a = mid
        else:
            b = mid - 1
    sizes = [low + min(a, cap) for low, cap in zip(minimum, capacity)]
    extra = total - sum(sizes)
    for i in range(len(sizes)):
        if extra and sizes[i] < maximum[i]:
            sizes[i] += 1
            extra -= 1
    return sizes


class Placement:
    def __init__(self, clips, beats, points, anchors, music_end, draw=0, tracks=None):
        import ties     # It needs this module first.
        self.ranks = ties.ranks(clips, tracks, draw)
        self.levels = [ties.level(c, (tracks or {}).get(c['name'])) for c in clips]
        self.clips, self.beats = clips, beats
        self.points, self.anchors, self.music_end = points, anchors, music_end
        self.windows = [window(c, point) for c, point in zip(clips, points)]
        self.targets = [end - start for start, end in self.windows]

    def layout(self, candidates, accents):
        pairs = sorted(zip(candidates, accents), key=lambda pair: self.anchors[pair[1]])
        chosen = {i for i, _ in pairs}
        chronological = iter(i for i, _ in pairs)
        order = [next(chronological) if i in chosen else i for i,c in enumerate(self.clips)
                 if i in chosen or not c.get('sync', True)]
        anchors = [self.anchors[b] for _, b in pairs]
        locked = [pos for pos,i in enumerate(order) if i in chosen]
        markers = [self.points[i][0] for i in order]
        windows = [self.windows[i] for i in order]
        targets = [self.targets[i] for i in order]
        segments = []
        shortfall = 0
        gap_error = 0
        problem = None

        def check_space(available, sizes, where, edges=None):
            nonlocal shortfall, problem
            missing = available - sum(sizes)
            shortfall += abs(missing)
            if not missing or problem:
                return
            seconds = abs(missing) / FPS
            if missing > 0:
                message = (f'{where} needs {seconds:.2f} s more footage. Extend After on the earlier '
                           'moment, extend Before on the next one, or place a free shot between them.')
            else:
                message = (f'{where} needs {seconds:.2f} s more room. Move a music accent or '
                           'remove a free shot in this interval.')
            problem = (message, edges, missing)

        def free(pos, size):
            first_frame, last_frame = windows[pos]
            offset = max(first_frame, min(last_frame-size, markers[pos]-size//2))
            segments.append((self.clips[order[pos]]['name'], offset, size))

        first = locked[0]
        caps = targets[:first] + [markers[first] - windows[first][0]]
        intro = min(anchors[0], sum(caps))
        sizes = distribute(intro, [1]*first+[0], caps)
        check_space(intro, sizes, f'The lead-in to {timestamp(anchors[0])}')
        for pos, size in enumerate(sizes[:-1]):
            free(pos, size)
        lead = sizes[-1]

        for k, pos in enumerate(locked):
            marker = markers[pos]
            more = k+1 < len(locked)
            following = locked[k+1] if more else len(order)
            caps = [windows[pos][1] - marker] + targets[pos+1:following]
            minimum = [1]*len(caps)
            if more:
                gap = anchors[k+1]-anchors[k]
                caps.append(markers[following] - windows[following][0])
                where = f'The gap from {timestamp(anchors[k])} to {timestamp(anchors[k+1])}'
                minimum.append(0)
                room = max(1, gap-sum(targets[pos+1:following]))
                gap_error += abs(math.log2(targets[pos]/room))
            else:
                gap = min(self.music_end-anchors[k], sum(caps))
                where = f'The ending after {timestamp(anchors[k])}'
            sizes = distribute(gap, minimum, caps)
            check_space(gap, sizes, where, (order[pos], order[following]) if more else None)
            segments.append((self.clips[order[pos]]['name'], marker-lead, lead+sizes[0]))
            for j in range(pos+1,following):
                free(j,sizes[j-pos])
            lead = sizes[-1]
        repeat = reused_frames(segments)
        length_error = sum(abs(n-t)/max(FPS,t) for (_,_,n),t in zip(segments,targets))
        score = (shortfall, 2*repeat/FPS + length_error + gap_error)
        return score, pairs, segments, anchors[0]-intro, problem

    def reduce_overlap(self, pairs, segments):
        """Nudge cuts without moving synced markers on the musical timeline."""
        if not reused_frames(segments):
            return segments
        chosen = {i for i, _ in pairs}
        matched = iter(i for i, _ in pairs)
        order = [next(matched) if i in chosen else i for i, c in enumerate(self.clips)
                 if i in chosen or not c.get('sync', True)]
        segments = segments.copy()
        # Adjust only neighboring shots. Limit the change to a quarter of each
        # action's requested duration so avoiding repeats cannot erase the action.
        for pos in range(len(order)-1):
            left, right = order[pos:pos+2]
            name, start, size = segments[pos]
            other, offset, length = segments[pos+1]
            left_marker = self.points[left][0]
            right_marker, _ = self.points[right]
            limit = min(self.targets[left], self.targets[right]) // 4
            low = max(left_marker+1-start-size, self.windows[right][0]-offset, -limit)
            high = min(self.windows[left][1]-start-size, right_marker-offset, limit)
            if low >= high:
                continue
            best_delta = 0
            def cost(delta):
                segments[pos] = (name, start, size+delta)
                segments[pos+1] = (other, offset+delta, length-delta)
                mismatch = (abs(size+delta-self.targets[left])/self.targets[left] +
                            abs(length-delta-self.targets[right])/self.targets[right])
                return reused_frames(segments), mismatch
            best = cost(0)
            for delta in (low, high, (low+high)//2, low//2, high//2):
                score = cost(delta)
                if score < best:
                    best_delta, best = delta, score
            cost(best_delta)
        return segments

    def gap_details(self, problem):
        """Describe only the first reported gap, using actual matched clip IDs."""
        if not problem or not problem[1] or problem[2] <= 0:
            return None
        _, (left, right), missing = problem
        out_frame = self.windows[left][1]
        in_frame = self.windows[right][0]
        # Prefer adding footage after the earlier trick. Offer the other
        # edge too, and allow a split when either source runs out.
        low = missing if self.clips[right].get('locked') else max(0, missing - in_frame)
        high = 0 if self.clips[left].get('locked') else min(missing, self.points[left][1] - out_frame)
        options = []
        if low <= high:
            for n in dict.fromkeys((high, low, (missing + 1) // 2)):
                if not low <= n <= high:
                    continue
                changes = []
                for i, field, extra, frame in (
                    (left, 'after', n, out_frame+n),
                    (right, 'before', missing-n, in_frame-(missing-n))
                ):
                    if not extra:
                        continue
                    clip = self.clips[i]
                    before, after = time_limits(clip)
                    old = after if field == 'after' else before
                    value = round(abs(frame / FPS - clip['t']), 9)
                    if value > 86400 or value <= old:
                        break
                    changes.append(dict(clip=i, field=field, old=old, value=value))
                else:
                    # Bound both newly used frames and actual handle changes.
                    # Zero-length tails already include the marker frame.
                    limit = max(missing / FPS, sum(c['value']-c['old'] for c in changes))
                    options.append(dict(limit=limit, changes=changes))
        return dict(left=left, right=right, frames=missing, options=options)

    def optimize(self):
        candidates = sorted((i for i,c in enumerate(self.clips) if c.get('sync',True)),
                            key=lambda i:(-rating(self.clips[i]),self.ranks[i]))
        accents = sorted(range(len(self.beats)),key=lambda i:(-rating(self.beats[i]),self.anchors[i]))
        count = min(len(candidates),len(accents))
        if not count:
            raise ValueError('Mark at least one synced moment and one music accent.')
        # The best moments, the liveliest of them on the strongest accents.
        candidates[:count] = sorted(candidates[:count],key=lambda i:-self.levels[i])
        best = self.layout(candidates,accents)

        # Try swaps and substitutions at the selection boundary. Ratings always
        # keep precedence. Bound the search so large marker sets remain usable.
        def moves():
            for distance in range(1,max(len(candidates),len(accents))):
                for i in range(count):
                    j = i + distance
                    if j < len(candidates):
                        same = self.levels.__getitem__ if j < count else lambda k:rating(self.clips[k])
                        tied = same(candidates[i]) == same(candidates[j])
                        equal_beats = j < count and rating(self.beats[accents[i]]) == rating(self.beats[accents[j]])
                        if tied or equal_beats:
                            yield candidates,i,j
                    if count <= j < len(accents) and rating(self.beats[accents[i]]) == rating(self.beats[accents[j]]):
                        yield accents,i,j

        budget = max(40,min(900,12000//len(self.clips)))
        for _ in range(4):
            winner = None
            for array,i,j in islice(moves(),budget):
                array[i],array[j] = array[j],array[i]
                trial = self.layout(candidates,accents)
                array[i],array[j] = array[j],array[i]
                if trial[0] < best[0]:
                    best, winner = trial, (array,i,j)
            if not winner:
                break
            array,i,j = winner
            array[i],array[j] = array[j],array[i]
        score,pairs,segments,start,problem = best
        if not score[0]:
            segments = self.reduce_overlap(pairs, segments)
        total = sum(n for _,_,n in segments)
        return dict(pairs=[dict(clip=i,beat=self.beats[b]['t']) for i,b in pairs],
                    segments=segments,start=start,frames=total,reused=reused_frames(segments),fps=FPS,
                    error=problem[0] if problem else None, gap=self.gap_details(problem),
                    shortfall=score[0])
