"""Frame-exact review decisions for one Adaptive long edit."""
from copy import copy

from planner import subtract


def review_ranges(plan, windows):
    """Report additions in edit order. All times are half-open 30 fps ticks."""
    items = []
    cursor = 0
    for shot, (index, (name, start, size)) in enumerate(zip(plan['order'], plan['segments'])):
        stop = start + size
        if index is None:
            extra = [('Auto cut', start, stop)]
        else:
            lo, hi = windows[index]
            extra = [('Extended in', start, min(lo, stop)),
                     ('Extended out', max(hi, start), stop)]
        for kind, a, b in extra:
            if a < b:
                items.append(dict(kind=kind, name=name, start=a, end=b,
                                  position=cursor+a-start, shot=shot+1))
        cursor += size
    return items


def exclusions(rows, sources):
    """Keep decisions in source coordinates even when the sequence changes."""
    if not isinstance(rows, list):
        raise ValueError('Invalid review exclusions.')
    groups = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError('Expected source, first frame and end frame.')
        name, start, stop = row
        if (not isinstance(name, str) or name not in sources or type(start) is not int
                or type(stop) is not int or not 0 <= start < stop):
            raise ValueError('Invalid review range.')
        groups.setdefault(name, []).append((start, stop))
    return groups


def filtered_track(track, ranges):
    # Share the expensive signal analysis, never mutate the original or the
    # tracks used by Shorts. Both ordinary handles and rescue inserts use masks.
    if not ranges:
        return track
    filtered = copy(track)
    filtered.spans = list(subtract(track.spans, ranges))
    filtered.fast = list(subtract(track.fast, ranges))
    return filtered


def verify_ranges(segments, blocked):
    for name, start, size in segments:
        if any(start < b and start + size > a for a, b in blocked.get(name, ())):
            raise ValueError('A reviewed range overlaps this edit. Rebuild the edit before exporting.')


def rejected_rows(data):
    return [[h['item'][k] for k in ('name','start','end')]
            for h in data.get('cutHistory', []) if h['exclude']]


def replace_local(plan, engine, row, blocked):
    """Repair one hole. Never move a frame elsewhere in the edit.

    On project load these operations replay from the same deterministic plan.
    The browser never supplies a render list. Return None if a marked window
    needs editing or there's no single clean replacement of the right size.
    """
    name, lo, hi = row
    if not plan.get('segments'):
        return None
    overlaps = [(i, max(lo,a), min(hi,a+n)) for i,(src,a,n) in enumerate(plan['segments'])
                if src==name and a<hi and a+n>lo]
    if not overlaps:
        return plan
    if len(overlaps)!=1:
        return None
    i, left, right = overlaps[0]
    _, start, length = plan['segments'][i]
    end = start+length
    clip = plan['order'][i]
    if clip is not None:
        first,last = engine.windows[clip]
        if left < last and right > first:
            return None
    need = right-left
    used = {s[0] for s in plan['segments']}
    choices = []
    for compact in (False, True):
        for src,a,b in engine.connector_pool(plan['segments'], compact):
            for x,y in subtract([(a,b)], blocked.get(src, ())):
                if y-x < need:
                    continue
                # Prefer unused flights and move away from the rejected scene.
                for k in range(5):
                    t = x+(y-x-need)*k//4
                    distance = min(300,max(t-right,left-t-need)) if src==name else 300
                    quality = (src not in used, distance, src != name,
                               engine.tracks[src].strength(t,t+need))
                    choices.append((quality,src,t))
        if choices:
            break
    if not choices:
        return None
    _,src,t = max(choices)
    pieces = []
    if start < left:
        pieces.append((clip if clip is not None and left>=last else None,(name,start,left-start)))
    pieces.append((None,(src,t,need)))
    if right < end:
        pieces.append((clip if clip is not None and right<=first else None,(name,right,end-right)))
    order = plan['order'][:i]+[c for c,_ in pieces]+plan['order'][i+1:]
    segments = plan['segments'][:i]+[s for _,s in pieces]+plan['segments'][i+1:]
    out = dict(plan, order=order, segments=segments, automatic=order.count(None))
    out['extended'] = [j for j,(_,a,n) in zip(order,segments) if j is not None and
                       (a<engine.windows[j][0] or a+n>engine.windows[j][1])]
    return out
