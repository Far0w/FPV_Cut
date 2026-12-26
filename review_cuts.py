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
