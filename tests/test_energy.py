"""Quality and energy decide which moments are used, never their place in the list."""
import json
import random
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
import effects
import moves
import ties
import trash
from app import Project, Turns, VERSION
from motion import LEVELS, Motion
from music import LEVELS as LOUD, level_of
from planner import FPS
from project_files import Document, check_options, read_document, validate
from tests.test_shorts import HERE, clips, simulate

HZ = 2*FPS      # Source pictures per second


class Choice(unittest.TestCase):
    def test_the_order_of_the_list_never_counts(self):
        marks = clips(20)
        def shown(marks, **options):
            return [[marks[i]['t'] if i is not None else None for i in plan['order']]
                    for plan in simulate(marks, count=3, **options)]
        first = shown(marks)
        for seed in range(4):
            mixed = marks[:]
            random.Random(seed).shuffle(mixed)
            self.assertEqual(shown(mixed), first)

    def test_ties(self):
        marks = [dict(name='V', t=t, rating=5) for t in (5, 25, 45, 65)]
        lively = Motion([5]*200+[12]*100+[5]*1200, 150*FPS)
        self.assertEqual(ties.ranks(marks, {'V':lively})[1], 0)
        self.assertEqual(sorted(ties.ranks(marks, {'V':lively}, 9)), [0, 1, 2, 3])
        self.assertGreater(len({tuple(ties.ranks(marks, None, n)) for n in range(1, 12)}), 4)

    def test_suggested_energy_and_correction(self):
        for level, strength in enumerate((LEVELS[0]-2, *(edge+.2 for edge in LEVELS)), 1):
            track = Motion([strength]*300, 30*FPS)
            self.assertEqual(ties.level(dict(t=10), track), level)
            self.assertEqual(ties.level(dict(t=10, energy=2), track), 2)
        self.assertEqual(ties.level(dict(t=10)), 3)

    def test_quality_before_energy(self):
        """A good clip of the nearest energy beats a weak one of the right energy."""
        from shorts import Shorts
        marks = [dict(name='V', t=5+12*i, rating=r, energy=e, tags=[f'T{i}'])
                 for i, (r, e) in enumerate(((5, 4), (4, 5), (5, 1), (3, 5)))]
        engine = Shorts(marks, [(round(c['t']*FPS), 150*FPS) for c in marks], [dict(t=9, rating=3)], [9*FPS], 90*FPS,
                        {'V':Motion([8]*1500, 150*FPS)}, dict(duration=20, count=1))
        def order(level):
            return [s.index for s in engine.select(4, 'free', None, [level]*4)]
        self.assertEqual(order(5)[0], 0)        # 5★ High before 4★ Peak on a peak
        self.assertEqual(order(1)[0], 2)        # 5★ Calm on a calm part
        self.assertEqual(order(5)[-1], 3)       # 3★ last, though its energy is right
        self.assertEqual(order(1)[-1], 3)

    def test_levels_match_the_music(self):
        self.assertEqual([level_of(LOUD[n]) for n in range(1, 6)], [1, 2, 3, 4, 5])


class Projects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def copy(self, *names):
        folder = self.root/'DVR'
        folder.mkdir()
        demo = HERE/'shorts-demo'
        (folder/'timing.m4a').write_bytes((demo/'timing.m4a').read_bytes())
        for name in names:
            (folder/name).write_bytes((demo/'motion.mp4').read_bytes())
        return folder

    def state(self, *names, **extra):
        return dict(mode='adaptive', music='timing.m4a', beats=[dict(t=t) for t in (2, 8, 14)],
                    clips=[dict(name=n, t=t, rating=5) for n in names for t in (3, 20)], **extra)

    def test_old_stars_on_accents_change_nothing(self):
        p = Project(self.copy('a.mp4'), self.root)
        new = self.state('a.mp4', shortOptions=dict(count=1, duration=8, pace=4))
        old = json.loads(json.dumps(new))
        for beat, stars in zip(old['beats'], (5, 1, 3)):
            beat['rating'] = stars
        validate(old, p.media)
        self.assertEqual(p.plan_shorts(old)['plans'], p.plan_shorts(new)['plans'])
        self.assertEqual(p.plan(old)['segments'], p.plan(new)['segments'])

    def test_checks(self):
        p = Project(self.copy('a.mp4'), self.root)
        validate(self.state('a.mp4', draw=5), p.media)
        for change in (dict(draw=-1), dict(draw=True), dict(draw='1')):
            with self.assertRaises(ValueError):
                validate(self.state('a.mp4', **change), p.media)
        for energy in (0, 6, 2.5, True):
            data = self.state('a.mp4')
            data['clips'][0]['energy'] = energy
            with self.assertRaises(ValueError):
                validate(data, p.media)
        check_options(dict(slow=True, slowLevel=3, zoomLevel=1))
        for options in (dict(slow=1), dict(slowLevel=4), dict(zoomLevel=0), dict(zoomLevel=True)):
            with self.assertRaises(ValueError):
                check_options(options)

    def test_scan_and_copy_together(self):
        p = Project(self.copy('a.mp4', 'b.mp4'), self.root)
        alone = Project(p.root, self.root/'other')
        (self.root/'other').mkdir()
        track = p.scan_flight('a.mp4', True)
        self.assertEqual(track.levels, alone.scan_motion('a.mp4').levels)
        index = p.index('a.mp4')
        self.assertTrue(p.has_copy('a.mp4'))
        with patch('app.scan', side_effect=AssertionError('scanned twice')):
            self.assertEqual(p.playback_copy(index), f'proxy-{index}.mp4')
        copy = Project(p.proxy_path(index).parent, self.root/'other')
        name = p.proxy_path(index).name
        self.assertAlmostEqual(copy.duration(name), p.duration('a.mp4'), delta=.1)
        self.assertLessEqual(copy.video_info(name)[1], 540)
        # A flight scanned earlier still gets its copy, without another scan.
        p.scan_flight('b.mp4', False)
        self.assertFalse(p.has_copy('b.mp4'))
        with patch('app.scan', side_effect=AssertionError('scanned twice')):
            p.scan_flight('b.mp4', True)
        self.assertTrue(p.has_copy('b.mp4'))

    def test_copies_follow_into_the_project(self):
        p = Project(self.copy('a.mp4'), self.root)
        p.playback_copy(p.index('a.mp4'))
        before = {i:p.proxy_path(i) for i in range(len(p.media))}
        p.document = Document.create(self.root, 'Essai', p, self.state('a.mp4'), VERSION)
        p.adopt_copies(before)
        self.assertEqual(p.copies(), {p.index('a.mp4'):f"proxy-{p.index('a.mp4')}.mp4"})
        # A small copy of an earlier version plays until a better one is made.
        index = p.index('a.mp4')
        p.proxy_path(index).rename(p.proxy_path(index, 1))
        self.assertTrue(p.copies()[index].endswith('?old'))
        p.playback_copy(index)
        self.assertFalse(p.copies()[index].endswith('?old'))
        self.assertFalse(p.proxy_path(index, 1).exists())

    def test_remove_a_flight(self):
        folder = self.copy('a.mp4', 'b.mp4')
        p = Project(folder, self.root)
        state = self.state('a.mp4', 'b.mp4')
        p.document = Document.create(self.root, 'Essai', p, state, VERSION)
        index = p.index('b.mp4')
        gone = []
        with patch('trash.recycle', side_effect=lambda path: (gone.append(path.name), path.unlink())):
            p.remove('a.mp4')
            with self.assertRaisesRegex(ValueError, 'only flight'):
                p.remove('b.mp4')
            with self.assertRaises(ValueError):
                p.remove('timing.m4a')
        self.assertEqual(gone, ['a.mp4'])
        self.assertEqual(p.index('b.mp4'), index)
        self.assertEqual(p.reference, 'b.mp4')
        self.assertTrue(p.plan(self.state('b.mp4'))['frames'])
        # Closed without saving: the project opens without the moments of that flight.
        server = SimpleNamespace(cache=self.root, projects={})
        app.register(server, folder, loaded=(p.document.path, *read_document(p.document.path)))
        opened = next(iter(server.projects.values()))
        self.assertEqual({c['name'] for c in opened.saved['clips']}, {'b.mp4'})
        self.assertEqual(len(opened.saved['clips']), 2)

    def test_a_file_that_cannot_be_moved_stays(self):
        p = Project(self.copy('a.mp4', 'b.mp4'), self.root)
        with patch('trash.recycle', side_effect=OSError('in use')), patch('app.time.sleep'):
            with self.assertRaises(OSError):
                p.remove('a.mp4')
        self.assertIn('a.mp4', p.paths)


class Waiting(unittest.TestCase):
    def test_the_latest_request_goes_first(self):
        turns, done = Turns(1), []
        def work(n):
            with turns:
                done.append(n)
        with turns:
            threads = []
            for n in range(3):
                threads.append(threading.Thread(target=work, args=(n,)))
                threads[-1].start()
                while len(turns.waiting) <= n:
                    pass
        for thread in threads:
            thread.join(5)
        self.assertEqual(done, [2, 1, 0])


class SlowMotion(unittest.TestCase):
    cases = [(size, at, move, level) for size in (24, 40, 57, 90) for at in (6, size//2, size-7)
             for move in (None, [at, 1.9, 1.6], [at, 1, 1]) for level in effects.SLOWS]

    def plan(self, size, **extra):
        return dict(segments=[('V', 0, size)]*3, **extra)

    def test_real_pictures_inside_the_planned_passage(self):
        slowest = 0
        for size, at, move, level in self.cases:
            window = effects.slow(self.plan(size), [at]*3, [5]*3, [60]*3, level)[1]
            if not window:
                continue
            slowest += 1
            places = moves.slowed(size, move, window)
            planned = [moves.offset(n, size, move) for n in range(size)]
            shown = [int(2*p+.5) for p in places[:size]]
            self.assertEqual(sorted(set(shown)), shown, (size, at, move, level))
            self.assertAlmostEqual(places[at], planned[at])
            self.assertGreaterEqual(places[0], -1e-9)
            self.assertLessEqual(places[size-1], planned[-1]+1e-9)
            self.assertLess(min(b-a for a, b in zip(places, places[1:])), .56)
        self.assertGreater(slowest, 60)

    def test_only_fast_tricks_of_smooth_flights(self):
        plan = self.plan(60)
        self.assertEqual([bool(s) for s in effects.slow(plan, [30, 30, None], [5, 3, 5], [60]*3, 2)], [True, False, False])
        self.assertEqual(effects.slow(plan, [30]*3, [5, None, 4], [30, 60, 60], 2)[:2], [None, None])

    def test_a_loop_stays_joined(self):
        first, _, last = effects.slow(self.plan(60, loop=16), [30]*3, [5]*3, [60]*3, 3)
        self.assertEqual((first[1], last[2]), (0, 0))
        for move in ([30, 1.8, 1.5], None):
            places = moves.slowed(60, move, first)
            self.assertEqual(places[:30], [moves.offset(n, 60, move) for n in range(30)])
            places = moves.slowed(60, move, last)
            for n in range(30, 60):
                self.assertAlmostEqual(places[n], moves.offset(n, 60, move))

    def test_the_picker_reads_what_is_shown(self):
        window = effects.slow(self.plan(60), [30]*3, [5]*3, [60]*3, 2)[1]
        whole = moves.picker(60, [30, 1.8, 1.5], 0, 60, window)
        self.assertEqual(whole[1], 2*moves.slowed(60, [30, 1.8, 1.5], window)[0]//1)
        for begin in (10, 25, 40):
            part = moves.picker(60, [30, 1.8, 1.5], begin, 12, window)
            self.assertGreaterEqual(part[1], whole[1])
            self.assertLessEqual(part[2], whole[2])


class Bin(unittest.TestCase):
    def test_removed_flights_are_remembered(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            trash.record(folder, 'é.ts')
            trash.record(folder, 'b.ts')
            self.assertEqual(set(trash.removed(folder)), {'é.ts', 'b.ts'})


if __name__ == '__main__':
    unittest.main()
