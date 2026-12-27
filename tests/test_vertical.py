"""Vertical layouts, checked on rendered pixels."""
import math
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
import zipfile
from unittest.mock import patch

import vertical
from app import Project, VERSION
from motion import Motion
from planner import FPS
from project_files import Document, read_document, validate


class OuterShots(unittest.TestCase):
    plan = dict(start=0, segments=[('A', 300, 60), ('B', 300, 120), ('A', 600, 200), ('B', 900, 30)])

    passages = [(0, 180), (180, 230)]

    def shots(self, speed=4, blocked=None, picks=None, rate=.5):
        # Flight A alternates ten fast and ten calm seconds. B is always fast.
        scores = [16 if (i//100) % 2 == 0 else speed for i in range(1200)]
        tracks = {'A': Motion(scores, 120*FPS), 'B': Motion([16]*1200, 120*FPS)}
        return vertical.outer_shots(self.plan, self.passages, tracks, dict(A=rate, B=rate), blocked or {},
                                    dict(A=120*FPS, B=120*FPS), picks)

    def test_calm_and_unique(self):
        shots = self.shots()
        self.assertEqual([(s['start'], s['frames']) for s in shots], [(0, 180)]*2+[(180, 230)]*2)
        taken = [(a, a+n) for name, a, n in self.plan['segments'] if name == 'A']
        for s in shots:
            size = math.ceil(s['frames']*s['rate'])
            self.assertEqual((s['name'], s['rate']), ('A', .5))
            self.assertEqual((s['source']//300) % 2, 1)
            self.assertEqual(((s['source']+size)//300) % 2, 1)
            for a, b in taken:
                self.assertTrue(s['source']+size <= a or s['source'] >= b)
            taken.append((s['source'], s['source']+size))
            self.assertTrue(s['options'])

    def test_blur_when_nothing_is_calm(self):
        self.assertEqual({s['name'] for s in self.shots(speed=12)}, {None})
        # The same footage is too fast without slow motion.
        self.assertEqual({s['name'] for s in self.shots(speed=5.5)}, {'A'})
        self.assertEqual({s['name'] for s in self.shots(speed=5.5, rate=1)}, {None})

    def test_exclusions_and_picks(self):
        blocked = {'A': [(0, 2000)]}
        for s in self.shots(blocked=blocked):
            self.assertTrue(s['name'] is None or s['source'] >= 2000)
        picks = {'top-0': dict(name='B', start=2400), 'bottom-0': None,
                 'top-1': dict(name='A', start=1950), 'bottom-1': dict(name='A', start=3590)}
        top, bottom, refused, late = self.shots(blocked=blocked, picks=picks)
        self.assertEqual((top['name'], top['source'], top['manual']), ('B', 2400, True))
        self.assertEqual((bottom['name'], bottom['manual']), (None, True))
        for s in (refused, late):
            self.assertTrue(s['refused'])
            self.assertNotEqual(s['source'], 1950)

    def test_flying_before_waiting_on_the_ground(self):
        # Ten calm seconds in the air, then on the ground, between fast ones.
        track = Motion([16]*200+[4.2]*100+[16]*200+[1]*100+[16]*600, 120*FPS)
        plan = dict(segments=[('A', 0, 60)])
        top, bottom = vertical.outer_shots(plan, [(0, 60)], {'A': track}, dict(A=.5), {}, dict(A=120*FPS))
        for slot in (top, bottom):
            self.assertTrue(20*FPS <= slot['source'] < 30*FPS)

    def test_distance_from_exclusions(self):
        # What surrounds an excluded passage usually shows the same scene.
        blocked = {'A': [(400, 420), (1500, 1520)]}
        for s in self.shots(blocked=blocked):
            for slot in ([s['source']] if s['name'] else [])+[o['start'] for o in s['options']]:
                self.assertTrue(all(slot >= b+5*FPS or slot+math.ceil(s['frames']/2) <= a-5*FPS
                                    for a, b in blocked['A']), slot)
        # A pick only has to avoid the passage itself.
        pick = self.shots(blocked=blocked, picks={'top-0': dict(name='A', start=1525)})[0]
        self.assertEqual((pick['source'], pick['manual']), (1525, True))

    def test_near_a_good_moment(self):
        track = Motion([4]*1200, 120*FPS)
        for mark in (20*FPS, 100*FPS):
            top, bottom = vertical.outer_shots(dict(segments=[('A', 1800, 30)]), [(0, 60)], {'A': track}, dict(A=.5), {},
                                               dict(A=120*FPS), None, {'A': [mark]})
            for slot in (top, bottom):
                self.assertLessEqual(abs(slot['source']-mark), 30*FPS)

    def test_nothing_after_the_last_crash(self):
        track = Motion([4]*600+[25]+[.4]*30+[4]*569, 120*FPS)
        self.assertTrue(track.crashes)
        shots = vertical.outer_shots(self.plan, self.passages, {'A': track, 'B': track}, dict(A=.5, B=.5), {},
                                     dict(A=120*FPS, B=120*FPS))
        self.assertTrue(all(s['name'] and s['source'] < 60*FPS for s in shots))


class Switching(unittest.TestCase):
    # Shots of 3, 5, 2, 4 and 4 s. The third is an automatic cut.
    plan = dict(order=[4, 0, None, 2, 1], segments=[('A', 60, 90), ('A', 300, 150), ('B', 0, 60), ('A', 600, 120),
                                                    ('B', 300, 120)])
    marks = {4: 90, 0: 390, 2: 660, 1: 390}
    tricks = [30, 180, 360, 510]
    beats = [(30, 5), (180, 4), (360, 5), (510, 3), (600, 4)]
    stars = [4, 5, 3, 0, 5]

    def find(self, rate):
        return vertical.switches(self.plan, self.marks, self.beats, self.stars, rate)

    def test_every_trick_lands_in_focus(self):
        cuts = {90, 240, 300, 420}
        counts = []
        for rate in vertical.PACE:
            passages = self.find(rate)
            least = vertical.PACE[rate][2]
            end = 0
            for start, frames in passages:
                self.assertGreaterEqual(start-end, least)
                self.assertGreaterEqual(frames, least)
                self.assertFalse(any(start <= t < start+frames for t in self.tricks))
                end = start+frames
                if rate <= 3:
                    self.assertIn(start, cuts)
                    self.assertIn(end, self.tricks)
            self.assertLess(end, 540)
            counts.append(len(passages))
        self.assertEqual(counts, sorted(counts))
        self.assertLess(counts[0], counts[2])
        self.assertLess(counts[2], counts[4])
        # In the middle, a passage leads up to each trick after the opening.
        self.assertEqual([a+n for a, n in self.find(3)], self.tricks[1:])

    def test_nothing_to_follow(self):
        for rate in vertical.PACE:
            self.assertEqual(vertical.switches(dict(order=[None], segments=[('A', 0, 150)]), {}, [], [], rate), [])
            self.assertEqual(vertical.switches(dict(order=[0], segments=[('A', 0, 150)]), {0: 20}, [(20, 5)], [5], rate), [])

    def test_split_keeps_every_frame_in_place(self):
        parts = vertical.pieces(self.plan['segments'], [(135, 60), (240, 90)])
        self.assertEqual([p[:4] for p in parts], [('A', 60, 90, False), ('A', 300, 45, False), ('A', 345, 60, True),
                                 ('A', 405, 45, False), ('B', 0, 60, True), ('A', 600, 30, True),
                                 ('A', 630, 90, False), ('B', 300, 120, False)])
        # Each part knows its shot and where it starts in it.
        self.assertEqual([p[4:] for p in parts][:4], [(0, 0), (1, 0), (1, 45), (1, 105)])
        self.assertEqual([p[:3] for p in vertical.pieces(self.plan['segments'])], self.plan['segments'])


class Rendering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        folder = cls.root/'DVR'
        folder.mkdir()
        ffmpeg = Project(Path(__file__).resolve().parent.parent/'demos'/'example', cls.root).ffmpeg

        def make(name, width, height, after, rate):
            # A white square, 120 px wide, at the centre of a grey camera picture.
            subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
                f'color=0x707070:s={width}x{height}:r={rate}:d=12,drawbox={(width-120)//2}:{(height-120)//2}:120:120:white:fill',
                '-vf', after, '-pix_fmt', 'yuv420p', '-c:v', 'libx264', '-preset', 'ultrafast', str(folder/name)], check=True)
        make('stretched.ts', 480, 360, 'scale=600:360,pad=640:360:20:0,setsar=1', 60)
        make('native.mov', 480, 360, 'null', 30)
        make('wide.mp4', 640, 360, 'null', 60)
        make('portrait.mp4', 360, 640, 'null', 30)
        subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'sine=440:d=12', str(folder/'music.m4a')], check=True)
        cls.names = ['stretched.ts', 'native.mov', 'wide.mp4', 'portrait.mp4']
        cls.p = Project(folder, cls.root)
        cls.plan = dict(start=30, frames=60, mode='adaptive', order=[None]*4, pairs=[], key='0'*16,
                        segments=[(n, 45, 15) for n in cls.names])

    def render(self, layout, outer=(), preview=False, passages=(), **data):
        data = dict(music='music.m4a', clips=[], shortOptions=dict(layout=layout), **data)
        composition = self.p.compose(data, self.plan)
        composition.update(outer=list(outer), passages=passages)
        out = self.root/'out.mp4'
        self.p.render_plan(data, preview, self.plan, out, composition=composition)
        info = self.p.probe(out)
        w, h = (360, 640) if preview else (1080, 1920)
        self.assertIn(f' {w}x{h}', info)
        self.assertIn('Audio: aac', info)
        raw = subprocess.check_output([self.p.ffmpeg, '-v', 'error', '-i', str(out), '-pix_fmt', 'gray',
                                       '-f', 'rawvideo', 'pipe:1'])
        frames = [raw[i:i+w*h] for i in range(0, len(raw), w*h)]
        self.assertEqual(len(frames), 60)
        return w, h, frames

    def check(self, size, top, bottom):
        w, h, frames = size
        for i, name in enumerate(self.names):
            frame = frames[i*15+7]
            row = frame[h//2*w:(h//2+1)*w]
            column = frame[w//2::w][top:bottom]
            across, down = (sum(v > 180 for v in line) for line in (row, column))
            self.assertAlmostEqual(across/down, 1, delta=.03, msg=name)
            # The picture reaches all four edges of its band.
            self.assertGreater(min(min(row), min(column[8:-8])), 70, name)

    def test_mixed_formats_keep_their_proportions(self):
        self.assertEqual(self.p.find_borders('stretched.ts'), (20, 0, 20, 0))
        self.check(self.render('focus'), 480, 1440)
        self.check(self.render('focus', preview=True), 160, 480)
        # Without the camera format the square is visibly stretched.
        with self.assertRaises(AssertionError):
            self.check(self.render('focus', framing={'stretched.ts': dict(camera='source')}), 480, 1440)

    def test_triptych_with_slow_motion(self):
        outer = [dict(band=b, start=0, frames=60, name=n, source=60, rate=r)
                 for b, n, r in (('top', 'wide.mp4', .5), ('bottom', 'native.mov', 1))]
        for shot in outer:
            shot['slot'] = shot['band']+'-0'
        size = self.render('triptych', outer, passages=[(0, 60)])
        self.check(size, 640, 1280)
        w, h, frames = size
        for y in (320, 1600):
            row = frames[30][y*w:(y+1)*w]
            self.assertTrue(20 < min(row[20:80]) < 80)
            self.assertGreater(max(row), 90)

    def test_layout_changes_inside_a_shot(self):
        outer = [dict(slot=b+'-0', band=b, start=20, frames=20, name='wide.mp4', source=s, rate=1)
                 for b, s in (('top', 60), ('bottom', 200))]
        w, h, frames = self.render('triptych', outer, passages=[(20, 20)])
        def line(frame, y):
            return min(frame[y*w+w//4:y*w+3*w//4])
        for i, frame in enumerate(frames):
            # Black separators: at 640 and 1280 in Triptych, 480 and 1440 in Focus.
            inside = 20 <= i < 40
            self.assertEqual([line(frame, y) < 40 for y in (640, 1280, 480, 1440)],
                             [inside, inside, not inside, not inside], i)
            self.assertGreater(frame[h//2*w+w//2], 180)

    def test_half_speed_shows_every_source_picture(self):
        # testsrc2 changes on each picture. Half speed must never repeat one.
        clip = self.p.root/'count.mp4'
        subprocess.run([self.p.ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=60:d=6',
                        '-pix_fmt', 'yuv420p', str(clip)], check=True)
        p = Project(self.p.root, self.root)
        plan = dict(self.plan, segments=[('wide.mp4', 45, 25), ('wide.mp4', 100, 35)])
        data = dict(music='music.m4a', clips=[], shortOptions=dict(layout='focus'))
        composition = p.compose(data, plan)
        composition.update(layout='triptych', passages=[(0, 60)], outer=[dict(slot='top-0', band='top', start=0, frames=60,
                                                          name='count.mp4', source=65, rate=.5)])
        composition['pictures']['count.mp4'] = p.picture('count.mp4')
        out = self.root/'slow.mp4'
        p.render_plan(data, False, plan, out, composition=composition)
        result = subprocess.run([p.ffmpeg, '-i', str(out), '-vf', 'crop=1080:600:0:0,mpdecimate=hi=1:lo=1:frac=0',
                                 '-f', 'null', '-'], capture_output=True, text=True)
        self.assertRegex(result.stderr, r'frame=\s*60 ')
        clip.unlink()

    def test_save_and_reopen(self):
        data = dict(clips=[], beats=[], music='', framing={'wide.mp4': dict(camera='4:3', trim=False)},
                    compositions={'a'*16: dict(layouts=['triptych', 'focus'], picks={
                        'top-0': None, 'bottom-2': dict(name='wide.mp4', start=30)},
                        switching=5, structure='build',
                        opening=dict(name='wide.mp4', t=4), swaps=[['wide.mp4', 30, 20]])},
                    shortOptions=dict(count=2, duration=5, structure='impact', switching=1, layouts=['focus', 'triptych']))
        doc = Document.create(self.root, 'Formats', self.p, data, VERSION)
        self.assertEqual(validate(read_document(doc.path)[0], self.p.media), data)
        for bad in (dict(framing={'wide.mp4': dict(camera='wide')}), dict(framing=[]),
                    dict(shortOptions=dict(layouts=['fullscreen'])), dict(shortOptions=dict(layouts=[])),
                    dict(shortOptions=dict(structure='loop')), dict(shortOptions=dict(duration=4)),
                    dict(compositions={'a'*16: dict(switching=9)}), dict(shortOptions=dict(switching=0)),
                    dict(compositions={'a'*16: dict(opening=dict(name='wide.mp4', t=-1))}),
                    dict(compositions={'a'*16: dict(swaps=[['wide.mp4', 30]])}),
                    dict(compositions={'x': {}}), dict(compositions={'a'*16: dict(layouts=['focus', 'focus'])}),
                    dict(compositions={'a'*16: dict(picks={'middle-0': None})}),
                    dict(compositions={'a'*16: dict(picks={'top-0': dict(name='wide.mp4', start=-1)})})):
            with self.assertRaises(ValueError):
                validate(dict(data, **bad), self.p.media)

    def test_borders_are_measured_once_per_file(self):
        doc = Document.create(self.root, 'Borders', self.p, dict(clips=[], beats=[], music=''), VERSION)
        first, second = (Project(self.p.root, self.root) for _ in range(2))
        first.document = second.document = doc
        self.assertEqual(first.find_borders('stretched.ts'), (20, 0, 20, 0))
        with patch('app.subprocess.run', side_effect=AssertionError('Measured again')):
            self.assertEqual(second.find_borders('stretched.ts'), (20, 0, 20, 0))

    def test_streams_are_indexed_ahead_of_the_preview(self):
        p = Project(self.p.root, self.root)
        with patch.object(p, 'indexed_source', side_effect=ValueError) as index:
            before = set(threading.enumerate())
            p.prepare_sources(self.names)
            for thread in set(threading.enumerate())-before:
                thread.join(10)
        index.assert_called_once_with('stretched.ts')


class Layouts(unittest.TestCase):
    def test_choice_per_batch_and_per_short(self):
        chosen = vertical.chosen_layouts
        self.assertEqual(chosen({}, {}), ['focus'])
        self.assertEqual(chosen(dict(layouts=['triptych', 'focus']), {}), ['focus', 'triptych'])
        self.assertEqual(chosen(dict(layouts=['focus']), dict(layouts=['original'])), ['original'])
        # The first 0.15 test builds saved one layout.
        self.assertEqual(chosen(dict(layout='triptych'), dict(picks={})), ['triptych'])


class Batch(unittest.TestCase):
    def test_versions_and_kept_preview_cuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(__file__).resolve().parent.parent/'demos'/'shorts-demo'
            p = Project(root, tmp)
            data = validate(read_document(root/'markers-single-flight.json')[0], p.media)
            data['shortOptions'] = dict(count=2, duration=20, layouts=['focus', 'triptych'])
            plans = p.plan_shorts(data)['plans']
            data['compositions'] = {plans[1]['key']: dict(layouts=['focus'])}
            with self.assertRaisesRegex(ValueError, 'Tick this layout'):
                p.compose_short(dict(data, index=1, layout='triptych'))
            p.document = Document.create(Path(tmp), 'Versions', p, data, VERSION)
            view = dict(data, index=0, layout='triptych')
            p.short_preview(view)
            cuts = len(list(p.cache.glob('cut-*.mp4')))
            composition = p.compose_short(view)
            parts = vertical.pieces(plans[0]['segments'], composition['passages'])
            self.assertTrue(composition['passages'])
            self.assertEqual(cuts, len(parts))
            # The Focus version shares every cut outside the Triptych passages.
            p.short_preview(dict(view, layout='focus'))
            shared = len(list(p.cache.glob('cut-*.mp4')))
            self.assertLess(shared-cuts, len(parts))
            # Changing one outer video only renders its passage again.
            shot = composition['outer'][0]
            data['compositions'][plans[0]['key']] = dict(picks={shot['slot']: dict(name='motion.mp4', start=310)})
            p.short_preview(dict(data, index=0, layout='triptych'))
            self.assertEqual(len(list(p.cache.glob('cut-*.mp4'))), shared+1)
            result = p.export_shorts(data)
            self.assertEqual((result['count'], p.progress['index'], p.progress['count']), (3, 3, 3))
            self.assertEqual(p.progress['done'], p.progress['total'])
            saved = [Path(f).name for f in p.document.publish(p.cache/result['file'], shorts=True)]
            self.assertEqual(saved, ['Versions_01_focus.mp4', 'Versions_01_triptych.mp4', 'Versions_02.mp4'])

    def test_outer_videos_only_from_good_flights(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(__file__).resolve().parent.parent/'demos'/'shorts-demo'
            p = Project(root, tmp)
            data = validate(read_document(root/'markers-single-flight.json')[0], p.media)
            data['shortOptions'] = dict(count=1, duration=20, layout='triptych')
            plan = p.plan_shorts(data)['plans'][0]
            changes = [({}, ['motion.mp4']), (dict(rating=2), []), (dict(tags=['Crash']), [])]
            for change, flights in changes:
                view = dict(data, clips=[dict(c, **change) for c in data['clips']])
                with patch('app.vertical.outer_shots', return_value=[]) as choose:
                    p.compose(view, plan)
                self.assertEqual(list(choose.call_args[0][2]), flights)

    def test_exclusions_hold_in_every_band(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(__file__).resolve().parent.parent/'demos'/'shorts-demo'
            p = Project(root, tmp)
            data = validate(read_document(root/'markers-single-flight.json')[0], p.media)
            data['shortOptions'] = dict(count=2, duration=20, layout='triptych')
            data['cutHistory'] = [dict(item=dict(name='motion.mp4', start=300, end=420), exclude=True)]
            plans = p.plan_shorts(data)['plans']
            data['compositions'] = {plans[0]['key']: dict(picks={'top-0': dict(name='motion.mp4', start=310)}),
                                    plans[1]['key']: dict(layout='focus')}
            # Layout and picks never disturb the planned sequence.
            self.assertEqual(p.plan_shorts(data)['plans'], plans)
            first, second = (p.compose_short(dict(data, index=i)) for i in (0, 1))
            self.assertTrue(first['outer'][0]['refused'])
            self.assertEqual((first['layout'], second['layout']), ('triptych', 'focus'))
            for name, a, n in vertical.outer_ranges(first['outer']):
                self.assertTrue(a+n <= 300 or a >= 420)
            with zipfile.ZipFile(p.cache/p.export_shorts(data)['file']) as bundle:
                for entry in bundle.namelist():
                    bundle.extract(entry, tmp)
                    self.assertIn(' 1080x1920', p.probe(Path(tmp)/entry))


if __name__ == '__main__':
    unittest.main()
