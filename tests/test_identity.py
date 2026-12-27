"""The glitch, the series texts and the cover of a short."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import identity
from app import Project, VERSION
from project_files import Document, check_options, read_document, validate
from vertical import check_compositions

FLIGHT = Path(__file__).resolve().parent.parent/'demos'/'shorts-demo'


def plan(sizes, **more):
    return dict(frames=sum(sizes), segments=[('A.mp4', 100*k, n) for k, n in enumerate(sizes)], key='ab', **more)


class Bursts(unittest.TestCase):
    def test_at_most_three_a_second_and_never_on_a_landing(self):
        sizes = [12, 14, 9, 40, 11, 60, 8, 8, 8, 30]
        landings = [7, 20, 50, 100, 190]
        for level in identity.LEVELS:
            with self.subTest(level=level):
                self.check_bursts(sizes, landings, level)

    def check_bursts(self, sizes, landings, level):
        found = identity.bursts(plan(sizes, drops=[60, 63]), landings, [(80, 20)], level)
        starts = [at for at, _ in found]
        self.assertEqual(starts[0], 0)
        self.assertTrue(all(b-a >= 10 for a, b in zip(starts, starts[1:])))
        for second in range(sum(sizes)):
            self.assertLessEqual(sum(second <= at < second+30 for at in starts), 3)
        look = dict(bursts=found)
        frames = identity.active(look, 0, sum(sizes))
        self.assertTrue(all(0 < power <= 1 for power in frames.values()))
        for landing in landings:
            self.assertFalse(set(range(landing-1, landing+7)) & set(frames))

    def test_a_loop_starts_and_ends_without_a_glitch(self):
        for level in identity.LEVELS:
            found = identity.bursts(plan([40, 40, 40], loop=48), [], [], level)
            self.assertEqual([at for at, _ in found], [40, 80])

    def test_parts_of_a_shot_share_the_glitch_of_the_short(self):
        look = dict(bursts=identity.bursts(plan([40, 40]), []), seed='ab', level=2)
        size = 3*identity.GRID[0]*identity.GRID[1]
        whole = identity.slips(look, 0, 80, 1)
        self.assertEqual(len(whole), 80*size)
        self.assertEqual(whole[38*size:44*size], identity.slips(look, 38, 6, 1))
        self.assertEqual(whole[20*size:21*size], bytes([128])*size)
        self.assertNotEqual(whole[40*size:41*size], bytes([128])*size)

    def test_a_higher_level_moves_more_and_fits_in_a_byte(self):
        moved = []
        for level in identity.LEVELS:
            look = dict(bursts=identity.bursts(plan([40, 40]), [], (), level), seed='ab', level=level)
            moved.append(sum(abs(v-128) for v in identity.slips(look, 0, 80, 1)))
        self.assertEqual(moved, sorted(moved))
        self.assertGreater(moved[4], 5*moved[0])

    def test_texts(self):
        self.assertEqual(identity.lines('ça passe là ?'), ['ça passe là ?'])
        self.assertEqual(identity.lines('un trou de souris à 80 km/h'), ['un trou de', 'souris à 80 km/h'])
        look = identity.describe(dict(series='Whoop session', episode=17), dict(hook='Go'), plan([40, 60, 60]), 2, [])
        self.assertEqual((look['title'], look['hook']), ('WHOOP_SESSION_019', ['GO']))
        self.assertTrue(54 <= look['until'] <= 78)
        self.assertNotIn('bursts', look)
        self.assertNotIn('title', identity.describe(dict(series='Whoop', title=False), {}, plan([40]), 0, []))
        self.assertEqual(identity.describe({}, {}, plan([40]), 0, []), {})
        for bad in (dict(glitch=1), dict(series='x'*25), dict(series='🚁'), dict(series=3), dict(episode=0),
                    dict(episode=1.5), dict(colour='red'), dict(glitchLevel=0), dict(glitchLevel=6), dict(glitchLevel=1.5), dict(title=1),
                    dict(colour='#12345')):
            with self.assertRaises(ValueError):
                check_options(bad)
        for bad in (dict(hook='x'*41), dict(hook='a\nb'), dict(cover=-1), dict(cover=True)):
            with self.assertRaises(ValueError):
                check_compositions({'0'*16: bad})

    def test_the_next_project_continues_the_series(self):
        with tempfile.TemporaryDirectory() as tmp, patch('identity.STORE', Path(tmp)/'a'/'style.json'):
            self.assertEqual(identity.remembered(), {})
            identity.remember(dict(glitch=True), 3)
            self.assertEqual(identity.remembered(), {})
            style = dict(glitch=False, series='Whoop', episode=4, colour='#00ff00')
            identity.remember(dict(style, count=3), 3)
            self.assertEqual(identity.remembered(), dict(style, episode=7))
            # Exporting an older batch again does not go back.
            identity.remember(dict(style, episode=1), 3)
            self.assertEqual(identity.remembered()['episode'], 7)
            identity.STORE.write_text('{"series": 5}')
            self.assertEqual(identity.remembered(), {})


class Rendering(unittest.TestCase):
    def pictures(self, p, path, size='54x96'):
        raw = subprocess.run([p.ffmpeg, '-v', 'error', '-i', str(path), '-vf', f"scale={size.replace('x', ':')}:flags=area,format=gray",
                              '-f', 'rawvideo', 'pipe:1'], capture_output=True, check=True).stdout
        n = eval(size.replace('x', '*'))
        return [raw[i:i+n] for i in range(0, len(raw), n)]

    def test_glitch_leaves_the_edit_and_the_light_alone(self):
        with tempfile.TemporaryDirectory() as tmp, patch('identity.STORE', Path(tmp)/'style.json'):
            p = Project(FLIGHT, tmp)
            data = validate(read_document(FLIGHT/'markers-single-flight.json')[0], p.media)
            for layout in ('focus', 'original'):
                data['shortOptions'] = dict(count=1, duration=8, layouts=[layout], glitch=False)
                plain = p.plan_shorts(data)['plans'][0]
                before = self.pictures(p, p.cache/p.short_preview(dict(data, index=0))['file'])
                data['shortOptions']['glitch'] = True
                self.assertEqual(p.plan_shorts(data)['plans'][0], plain)
                look = p.compose_short(dict(data, index=0))['look']
                after = self.pictures(p, p.cache/p.short_preview(dict(data, index=0))['file'])
                self.assertEqual(len(after), len(before))
                hit = identity.active(look, 0, plain['frames'])
                self.assertTrue(hit)
                for n, (a, b) in enumerate(zip(before, after)):
                    # Pure test colours lose a little in RGB. A flash is 25 or more.
                    self.assertLess(abs(sum(a)-sum(b))/len(a), 8 if n in hit else .6, (layout, n))
                    if n not in hit:
                        self.assertLess(sum(abs(x-y) for x, y in zip(a, b))/len(a), 2, (layout, n))

    def test_series_opening_text_and_cover_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch('identity.STORE', Path(tmp)/'style.json'):
            p = Project(FLIGHT, tmp)
            data = validate(read_document(FLIGHT/'markers-single-flight.json')[0], p.media)
            # Every character that means something to FFmpeg.
            odd = "L'été: 100% [a], \\b; {c}=d"
            data['shortOptions'] = dict(count=1, duration=8, layouts=['focus', 'original'], glitch=True,
                                        series="D'ici: 50%, [x];\\", episode=17)
            key = p.plan_shorts(data)['plans'][0]['key']
            data['compositions'] = {key: dict(hook=odd, cover=150)}
            p.document = Document.create(Path(tmp), 'Series_2', p, data, VERSION)
            result = p.export_shorts(data)
            self.assertEqual(result['count'], 2)
            saved = [Path(f) for f in result['saved']]
            self.assertEqual([f.name for f in saved], ['Series_2_01_focus.mp4', 'Series_2_01_focus_cover.jpg',
                                                       'Series_2_01_original.mp4', 'Series_2_01_original_cover.jpg'])
            self.assertIn(' 1080x1920', p.probe(saved[1]))
            self.assertEqual(identity.remembered()['episode'], 18)
            # The opening text is on the cover, not at that time in the video.
            film = self.pictures(p, saved[0])[150]
            cover = self.pictures(p, saved[1])[0]
            band = slice(54*12, 54*20)
            self.assertGreater(sum(cover[band])-sum(film[band]), 1000)


class Page(unittest.TestCase):
    def test_same_limits_as_the_server(self):
        page = (Path(identity.__file__).parent/'web'/'interface.html').read_text(encoding='utf-8')
        for name, limit in (('series', identity.NAME), ('hookText', identity.HOOK)):
            tag = re.search(f'<input id="{name}"[^>]*>', page)[0]
            self.assertIn(f'maxlength="{limit}"', tag)
            self.assertIn(f'pattern="{identity.TEXT}"', tag)


if __name__ == '__main__':
    unittest.main()
