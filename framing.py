"""Real picture shape of each source, and crops that never distort it.

A file's dimensions can hide the camera format: goggles often record a 4:3
camera stretched across a 16:9 frame, sometimes with black borders.
"""
import math
import re

SAMPLES = 12
BLACK = 16
LIMIT = 0.25
STANDARD = {(720, 480), (720, 576), (704, 480), (704, 576)}


def ratio(value):
    """Read a W:H camera format such as 4:3."""
    match = re.fullmatch(r'(\d{1,4}(?:\.\d{1,3})?):(\d{1,4}(?:\.\d{1,3})?)', value)
    if match and float(match[2]):
        number = float(match[1])/float(match[2])
        if 0.4 <= number <= 4:
            return number
    raise ValueError('Enter a camera format such as 4:3, from 0.4 to 4 times as wide as high.')


def check_setting(setting):
    if not isinstance(setting, dict) or set(setting)-{'camera', 'trim'}:
        raise ValueError('Invalid picture format.')
    camera = setting.get('camera', 'auto')
    if not isinstance(camera, str) or type(setting.get('trim', True)) is not bool:
        raise ValueError('Invalid picture format.')
    if camera not in ('auto', 'source'):
        ratio(camera)
    return setting


def border_filter(width, height):
    # Two profiles in one frame: 16 averages per column, then 16 per row.
    # The second is transposed, so both read from left to right.
    size = max(width, height)
    return (f'scale={width}:{height}:out_range=pc,format=gray,split[a][b];'
            f'[a]scale={width}:16:flags=area,pad={size}:16[c];'
            f'[b]scale=16:{height}:flags=area,transpose=0,pad={size}:16[r];[c][r]vstack')


def find_borders(profiles, width, height):
    """Black borders in pixels (left, top, right, bottom) from sampled frames.

    A line must be black across its whole length in most frames, and the
    picture must start abruptly. A dark sky or a night flight is not a border.
    """
    size = max(width, height)
    columns, rows = [], []
    for data in profiles:
        lines = [data[i*size:(i+1)*size] for i in range(32)]
        if max(map(max, lines)) <= 2*BLACK:
            continue  # A black frame says nothing about its borders.
        columns.append([max(line[x] for line in lines[:16]) for x in range(width)])
        rows.append([max(line[y] for line in lines[16:]) for y in range(height)])
    if len(columns) < 3:
        return 0, 0, 0, 0

    def edge(frames, length, backward):
        # The 80th percentile tolerates a menu or a no-signal screen.
        def level(i):
            values = sorted(f[length-1-i if backward else i] for f in frames)
            return values[(len(values)*4)//5]
        n = 0
        while n < length*LIMIT and level(n) <= BLACK:
            n += 1
        if not n or n >= length*LIMIT:
            return 0
        inside = level(min(length-1, n+max(2, length//100)))
        return n if inside-level(n-1) >= 12 else 0
    left, right = (edge(columns, width, side) for side in (False, True))
    top, bottom = (edge(rows, height, side) for side in (False, True))
    return left, top, right, bottom


def picture(width, height, display, borders, setting=None):
    """Describe the usable picture. crop holds fractions, so it fits copies too."""
    setting = check_setting(setting or {})
    left, top, right, bottom = borders if setting.get('trim', True) else (0, 0, 0, 0)
    w, h = width-left-right, height-top-bottom
    recorded = w/h*display/(width/height)
    camera = setting.get('camera', 'auto')
    guess = camera == 'auto'
    if guess:
        # Neither 4:3 nor 16:9 between side borders: a stretched 4:3 camera.
        # SD captures without a pixel shape have the same origin.
        stretched = left and right and 1.42 < recorded < 1.70
        sd = (width, height) in STANDARD and abs(display-width/height) < .01
        camera = '4:3' if stretched or sd else 'source'
    actual = recorded if camera == 'source' else ratio(camera)
    # Cut slightly inside the picture. Borders have a soft edge, and analog
    # recorders often blank a few lines in some frames only.
    inset = (math.ceil(w*.005), math.ceil(h*.012)) if setting.get('trim', True) else (0, 0)
    inner = w-2*inset[0], h-2*inset[1]
    return dict(crop=[round(v, 6) for v in ((left+inset[0])/width, (top+inset[1])/height,
                                            inner[0]/width, inner[1]/height)],
                ratio=round(actual*(inner[0]/w)/(inner[1]/h), 6), actual=round(actual, 4),
                recorded=round(recorded, 4), camera=camera, guess=guess,
                width=w, height=h, borders=[left, top, right, bottom])


def even(n):
    return max(2, 2*round(n/2))


def cover(pic, w, h, matrix='bt709', flags='lanczos'):
    """Fill w x h with the centre of the picture. No bars and no stretching."""
    x, y, cw, ch = pic['crop']
    shape = pic['ratio']
    if shape >= w/h:
        sw, sh = max(w, even(h*shape)), h
    else:
        sw, sh = w, max(h, even(w/shape))
    return (f'crop=iw*{cw}:ih*{ch}:iw*{x}:ih*{y},'
            f'scale={sw}:{sh}:flags={flags}:in_color_matrix={matrix}:out_color_matrix=bt709:out_range=tv,'
            f'crop={w}:{h},setsar=1,format=yuv420p')
