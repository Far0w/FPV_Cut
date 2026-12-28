"""What decides between moments, besides their quality.

Every moment has a quality, its stars, and an energy from 1 to 5 on the scale
of the music. Quality says which moments deserve to be shown. Energy says where
they belong in the track. The place of a moment in the list never counts.
"""
import hashlib

from planner import FPS

AROUND = FPS        # Frames read on each side of a moment


def frame(clip):
    return round(clip['t']*FPS)


def level(clip, track=None):
    """Energy set by hand, or else read from the movement on screen."""
    return clip.get('energy') or (track.level(frame(clip)) if track else 3)


def ranks(clips, tracks=None, draw=0):
    """Rank of each moment among those of equal quality and energy.

    The one seen in the fewest projects when it came into this edit, then the
    liveliest, then a draw. A new draw, asked with the shuffle button, replaces
    the liveliest. The draw depends on the footage, not on the order of the list.
    """
    def key(i):
        clip = clips[i]
        track = (tracks or {}).get(clip['name'])
        at = frame(clip)
        lively = 0 if draw or not track else -round(track.strength(at-AROUND, at+AROUND), 1)
        seed = hashlib.sha256(f"{draw}:{clip['name']}:{at}".encode()).hexdigest()
        return clip.get('uses', 0), lively, seed, clip.get('label', ''), i
    found = [0]*len(clips)
    for rank, i in enumerate(sorted(range(len(clips)), key=key)):
        found[i] = rank
    return found
