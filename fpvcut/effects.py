"""Effects on the tricks of a short: slow motion and the zoom on impact.

They are settled after the edit. Cuts, tricks and music never move: a slowed
shot keeps its length and its landing, and simply shows less of the flight. So
it also stays inside the passage that was planned and checked.
"""
KEYS = 'zoom', 'zoomLevel', 'slow', 'slowLevel'
ZOOMS = {1: .6, 2: 1, 3: 1.6}       # Share of the usual zoom: Light, Medium, Strong
# Frames at half speed before and after the landing: Short, Medium, Long.
SLOWS = {1: (3, 9), 2: (5, 17), 3: (8, 28)}
LEVEL = 2
FAST = 4                # Energy from which a trick is slowed: High and Peak
SMOOTH = 59             # Pictures per second a flight needs: each one is then shown once
EDGE = 5                # Frames left at full speed beside a cut
SHORTEST = 8            # A shorter slow motion looks like a stutter


def check(options):
    for key in ('zoom', 'slow'):
        if type(options.get(key, False)) is not bool:
            raise ValueError('Invalid short option.')
    for key, levels in (('zoomLevel', ZOOMS), ('slowLevel', SLOWS)):
        if type(options.get(key, LEVEL)) is not int or options.get(key, LEVEL) not in levels:
            raise ValueError(f'Effects go from 1 to {max(levels)}.')


def slow(plan, landings, levels, rates, setting):
    """For each shot, [landing, frames before, frames after] or None.

    landings, levels and rates hold one value per shot: the frame where the
    action lands, the energy of the marked trick and the pictures per second of
    its flight. The first two are None for an automatic passage.
    """
    before, after = SLOWS[setting]
    last, found = len(plan['segments'])-1, []
    for k, (_, _, size) in enumerate(plan['segments']):
        at = landings[k]
        if at is None or levels[k] is None or levels[k] < FAST or rates[k] < SMOOTH:
            found.append(None)
            continue
        left, right = max(0, min(before, at-EDGE)), max(0, min(after, size-at-EDGE))
        # Both ends of a loop are one shot: leave the pictures where they join.
        if 'loop' in plan and k == 0:
            left = 0
        if 'loop' in plan and k == last:
            right = 0
        found.append([at, left, right] if left+right >= SHORTEST else None)
    return found
