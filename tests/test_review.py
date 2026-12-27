"""Regression cases for Adaptive review, using the included synthetic flights."""
from pathlib import Path
import tempfile
import unittest

from app import Project
from motion import Motion
from review_cuts import exclusions, filtered_track, review_ranges, verify_ranges


class ReviewRanges(unittest.TestCase):
    def test_both_edges_and_output_offsets(self):
        plan = dict(order=[0, None, 1], segments=[('a', 8, 24), ('b', 60, 9), ('a', 40, 4)])
        rows = review_ranges(plan, [(10, 30), (40, 50)])
        self.assertEqual([(r['kind'], r['start'], r['end'], r['position']) for r in rows],
                         [('Extended in', 8, 10, 0), ('Extended out', 30, 32, 22),
                          ('Auto cut', 60, 69, 24)])
        self.assertEqual(review_ranges(dict(order=[0], segments=[('a', 12, 4)]), [(10, 20)]), [])

    def test_mask_is_non_destructive_and_half_open(self):
        tr = Motion([8]*100, 300)
        original = list(tr.spans)
        mask = exclusions([['a', 30, 60], ['a', 42, 75], ['a', 75, 76]], ['a'])
        edited = filtered_track(tr, mask['a'])
        for fast in (True, False):
            self.assertTrue(edited.at(29, fast))
            self.assertFalse(edited.at(30, fast))
            self.assertFalse(edited.at(75, fast))
            self.assertTrue(edited.at(76, fast))
        self.assertEqual(tr.spans, original)
        verify_ranges([('a', 0, 30), ('a', 76, 15), ('b', 31, 5)], mask)
        with self.assertRaises(ValueError):
            verify_ranges([('a', 25, 6)], mask)

    def test_invalid_decisions(self):
        for rows in [None, {}, [None], [['a', 2]], [['a', 1, 1]], [['b', 0, 2]],
                     [['a', -1, 2]], [['a', 1.5, 2]], [['a', False, 2]]]:
            with self.assertRaises(ValueError):
                exclusions(rows, ['a'])


class ReviewIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.project = Project(Path(__file__).resolve().parent.parent/'demos'/'shorts-demo', temp.name)

    def sample(self, score=5):
        # This draw takes the three equal moments in the order of the flight.
        return dict(mode='adaptive', music='timing.m4a', draw=7,
                    clips=[dict(name='motion.mp4', t=t, rating=5, before=2, after=2)
                           for t in (3, 20, 37)],
                    beats=[dict(t=t) for t in (2, 8, 14)],
                    energy=dict(splits=[], levels=[[0, 20, score]]))

    def test_inserts_rebuild_undo_and_render(self):
        p = self.project
        data = self.sample()
        initial = p.plan(data)
        rows = initial['additions']
        self.assertEqual([x['end']-x['start'] for x in rows], [45]*4)
        self.assertEqual(initial['frames'], 480)
        actions = []
        plan = initial
        for _ in range(2):
            target = plan['additions'][0]
            actions.append([target['name'], target['start'], target['end']])
            payload = dict(data, reviewExclusions=actions, reviewPairs=initial['pairs'])
            plan = p.plan(payload)
            self.assertEqual(initial['pairs'], plan['pairs'])
            for name, a, b in actions:
                for f, start, size in plan['segments']:
                    self.assertTrue(f != name or start+size <= a or b <= start)
        with self.assertRaisesRegex(ValueError, 'selection changed'):
            p.render(dict(payload, reviewId=initial['reviewId']), True)
        # Discard the cached plan between preview and final render.
        for preview in (True, False):
            self.assertEqual(p.plan(data), initial)
            result = p.render(dict(payload, reviewId=plan['reviewId']), preview)
            self.assertTrue((p.cache/result['file']).stat().st_size)
            for k in ('segments', 'fps', 'start'):
                self.assertEqual(result[k], plan[k])

    def test_extensions_do_not_mask_the_marker(self):
        data = self.sample(2)
        p = self.project
        initial = p.plan(data)
        self.assertEqual(initial['automatic'], 0)
        self.assertEqual([(x['start'], x['end']) for x in initial['additions']],
                         [(150, 210), (660, 720)])
        payload = dict(data, reviewExclusions=[['motion.mp4', 150, 210]],
                       reviewPairs=initial['pairs'])
        updated = p.plan(payload)
        self.assertEqual(updated['pairs'], initial['pairs'])
        self.assertNotEqual(updated['segments'], initial['segments'])
        self.assertTrue(any(a <= 90 < a+n for _, a, n in updated['segments']))
        self.assertEqual(p.plan(data), initial)

    def test_shorter_edit_and_no_replacement(self):
        p = self.project
        data = self.sample()
        for clip in data['clips']:
            clip['locked'] = True
        initial = p.plan(data)
        mask = [['motion.mp4', 0, 30], ['motion.mp4', 150, 540],
                ['motion.mp4', 660, 1050], ['motion.mp4', 1170, 2000]]
        shorter = p.plan(dict(data, reviewExclusions=mask, reviewPairs=initial['pairs']))
        self.assertLess(shorter['frames'], initial['frames'])
        self.assertTrue(all(pair in initial['pairs'] for pair in shorter['pairs']))
        self.assertEqual(shorter['additions'], [])
        none = dict(data, reviewExclusions=[['motion.mp4', 0, 2000]])
        self.assertTrue(p.plan(none)['error'])
        with self.assertRaises(ValueError):
            p.render(none, False)
        self.assertEqual(p.plan(data), initial)

    def test_classic_and_shorts_are_independent(self):
        p = self.project
        data = self.sample()
        blocked = dict(data, reviewExclusions=[['motion.mp4', 0, 2000]])
        p.plan(blocked)
        self.assertEqual(p.plan(dict(data, mode='classic')), p.plan(dict(blocked, mode='classic')))
        self.assertEqual(p.plan_shorts(data)['plans'], p.plan_shorts(blocked)['plans'])


if __name__ == '__main__':
    unittest.main()
