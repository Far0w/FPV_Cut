"""Rounds of a review: what stays, what goes, and what a project keeps."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import improve
import moves
import verdicts
import vertical
from app import Project
from planner import FPS
from plan_store import joined
from project_files import Document, read_document, validate
from tests.test_rhythm import write_track

DEMO = Path(__file__).resolve().parent.parent/'demos'/'shorts-demo'/'motion.mp4'
OPTIONS = dict(count=3, duration=8, pace=4, loop=False, structure='impact')


def landing(plan, k):
    name, start, size = plan['segments'][k]
    return start+(moves.landing(plan['moves'][k]) if plan['moves'][k] else size//2)


def verdict(plan, k, v, clips, label='Short 01'):
    name, start, size = plan['segments'][k]
    index = plan['order'][k]
    return dict(short=plan['key'], at=sum(n for _, _, n in plan['segments'][:k]), name=name, start=start, size=size,
                used=plan['sources'][k][2], landing=landing(plan, k), v=v, label=label,
                clip=None if index is None else round(clips[index]['t']*FPS))


class Reviewing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name).resolve()
        footage, cache = cls.folder/'footage', cls.folder/'cache'
        footage.mkdir()
        cache.mkdir()
        shutil.copyfile(DEMO, footage/'motion.mp4')
        write_track(footage/'beat.wav', 128, 40, 'khshkhshkhshkhsh', quiet=8)
        write_track(footage/'other.wav', 90, 12, 'k-h-s-h-')
        cls.project = Project(footage, cache)

    def state(self, **options):
        times = (3, 9, 16, 22, 29, 35, 42, 48)
        return dict(mode='adaptive', music='beat.wav', beats=[],
                    clips=[dict(name='motion.mp4', t=t, rating=5-i % 2, before=2, after=2) for i, t in enumerate(times)],
                    shortOptions=dict(OPTIONS, **options), review=dict(active=0, rounds=[], verdicts=[], favourites=[]))

    def improve(self, state, plan, rows):
        state['review'].update(favourites=[plan['key']], verdicts=rows)
        found = self.project.improve_shorts(state)
        state['review']['rounds'].append(found)
        state['review']['active'] = len(state['review']['rounds'])
        return found['plans'][0]

    def assert_same_music(self, old, new):
        self.assertEqual([n for _, _, n in old['segments']], [n for _, _, n in new['segments']])
        self.assertEqual((old['start'], old['frames']), (new['start'], new['frames']))
        for k, (a, b) in enumerate(zip(old['moves'], new['moves'])):
            if a and b:
                self.assertEqual(a[0], b[0], f'landing of shot {k}')

    def test_bad_goes_and_super_stays(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        last = len(plan['segments'])-1
        rows = [verdict(plan, 0, 3, state['clips']), verdict(plan, 1, 1, state['clips']), verdict(plan, last, 3, state['clips'])]
        better = self.improve(state, plan, rows)
        self.assert_same_music(plan, better)
        self.assertEqual(better['segments'][0], plan['segments'][0])
        self.assertEqual(better['segments'][last], plan['segments'][last])
        self.assertTrue(better['fresh'][1])
        self.assertEqual([bool(f) for f in better['fresh']].count(True), 1)
        banned = improve.disliked(rows)
        self.assertFalse(any(improve.hits(s, banned) for s in better['sources']))
        # The page gets the round back as it was made, whatever the settings are now.
        state['shortOptions'].update(count=7, pace=2)
        shown = self.project.plan_shorts(state)
        self.assertEqual([tuple(s) for s in better['segments']], shown['plans'][0]['segments'])
        self.assertEqual(shown['round'], 1)

    def test_super_of_another_short_comes_in(self):
        state = self.state()
        plans = self.project.plan_shorts(state)['plans']
        mine = {s for s in map(tuple, plans[0]['sources'])}
        k = next(k for k, s in enumerate(plans[1]['sources']) if k and not any(
            improve.hits(tuple(s), [(n, a, a+size)]) for n, a, size in mine))
        star = verdict(plans[1], k, 3, state['clips'], 'Short 02')
        bad = verdict(plans[0], len(plans[0]['segments'])-1, 1, state['clips'])
        better = self.improve(state, plans[0], [star, bad])
        self.assert_same_music(plans[0], better)
        places = [j for j, f in enumerate(better['fresh']) if f and f == [3, 'Short 02']]
        self.assertEqual(len(places), 1)
        self.assertEqual(landing(better, places[0]), star['landing'])

    def test_a_good_shot_meets_something_new(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        count = len(plan['segments'])
        rows = [verdict(plan, k, 3 if k == 0 else 2, state['clips']) for k in range(count)]
        better = self.improve(state, plan, rows)
        self.assert_same_music(plan, better)
        self.assertEqual(better['segments'][0], plan['segments'][0])
        new = [k for k in range(count) if better['fresh'][k]]
        self.assertTrue(new)
        judged = [(r['name'], r['start'], r['start']+r['used']) for r in rows]
        for k in new:
            self.assertFalse(improve.hits(tuple(better['sources'][k]), judged))
        # The earlier shot comes back at once, and the others stay.
        k = new[0]
        back = self.project.restore_shot(dict(state, index=0, shot=k))['plan']
        self.assertEqual(tuple(back['segments'][k]), tuple(plan['segments'][k]))
        self.assertEqual([j for j in range(count) if back['fresh'][j]], new[1:])
        state['review']['rounds'][0]['plans'][0] = json.loads(json.dumps(back))
        self.assertEqual(self.project.plan_shorts(state)['plans'][0]['key'], back['key'])
        with self.assertRaisesRegex(ValueError, 'new shot'):
            self.project.restore_shot(dict(state, index=0, shot=0))

    def test_tricks_like_the_super_ones_come_first(self):
        state = self.state()
        for i, clip in enumerate(state['clips']):
            clip['tags'] = ['Dive'] if i % 2 else ['Roll']
        plans = self.project.plan_shorts(state)['plans']
        k = next(k for k, i in enumerate(plans[1]['order']) if i is not None)
        wanted = state['clips'][plans[1]['order'][k]]['tags'][0].casefold()
        work = improve.Round(self.project.shorts_engine(state, {}, strict=False), state['clips'], [verdict(plans[1], k, 3, state['clips'])], {})
        taste = {s.tags: work.taste(s) for s in work.engine.shots.values()}
        self.assertEqual(max(taste, key=taste.get), frozenset([wanted]))

    def test_both_ends_of_a_loop_change_together(self):
        state = self.state(loop=True)
        plan = next((p for p in self.project.plan_shorts(state)['plans'] if 'loop' in p), None)
        self.assertIsNotNone(plan)
        better = self.improve(state, plan, [verdict(plan, 0, 1, state['clips'])])
        self.assert_same_music(plan, better)
        self.assertNotEqual(better['segments'][0], plan['segments'][0])
        if 'loop' in better:
            self.assertTrue(joined(better))
            self.assertTrue(better['fresh'][-1])
        else:
            self.assertIn('Does not loop', better['warnings'])

    def test_long_shots_without_the_beat(self):
        state = self.state(pace=1)
        state['beats'] = [2, 5, 8, 11, 14, 17, 20]
        plan = self.project.plan_shorts(state)['plans'][0]
        better = self.improve(state, plan, [verdict(plan, 1, 1, state['clips'])])
        self.assert_same_music(plan, better)
        self.assertNotEqual(better['segments'][1], plan['segments'][1])

    def test_nothing_to_change(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        with self.assertRaisesRegex(ValueError, 'favourite'):
            self.project.improve_shorts(state)
        with self.assertRaisesRegex(ValueError, 'Nothing to change'):
            self.improve(state, plan, [verdict(plan, 0, 3, state['clips'])])

    def test_a_round_survives_other_moments_and_a_saved_project(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        better = self.improve(state, plan, [verdict(plan, 1, 1, state['clips'])])
        marked = [i for i in better['order'] if i is not None]
        gone = state['clips'].pop(marked[0])
        state['clips'].insert(0, dict(name='motion.mp4', t=12.5, rating=3, before=1, after=1))
        doc = Document.create(self.folder, 'Review', self.project, state, 'test')
        saved = validate(read_document(doc.path)[0], self.project.media)
        shown = self.project.plan_shorts(saved)['plans'][0]
        self.assertEqual([list(s) for s in shown['segments']], [list(s) for s in better['segments']])
        for (name, start, _), index, used in zip(shown['segments'], shown['order'], shown['sources']):
            if index is not None:
                self.assertTrue(start <= round(saved['clips'][index]['t']*FPS) <= start+used[2])
                self.assertNotEqual(saved['clips'][index]['t'], gone['t'])
        self.assertTrue(self.project.compose(saved, shown)['pictures'])
        # The version before stays there to compare.
        before = self.project.plan_shorts(dict(saved, before=True))['plans'][0]
        self.assertEqual(before['key'], plan['key'])
        # A later exclusion is announced, and never exported.
        name, start, size = better['segments'][0]
        saved['cutHistory'] = [dict(exclude=True, item=dict(name=name, start=start, end=start+5))]
        self.assertIn('excluded', self.project.plan_shorts(saved)['plans'][0]['warnings'][0])
        with self.assertRaises(ValueError):
            self.project.export_shorts(saved)
        saved['music'] = 'other.wav'
        with self.assertRaisesRegex(ValueError, 'beat.wav'):
            self.project.plan_shorts(saved)

    def test_new_drafts_avoid_what_was_bad(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        name, start, size = plan['sources'][1]
        state['review']['avoid'] = [[name, start, start+size]]
        for other in self.project.plan_shorts(state)['plans']:
            self.assertFalse(any(improve.hits(tuple(s), [(name, start, start+size)]) for s in other['sources']))

    def test_a_draft_changed_by_hand_can_be_a_favourite(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        k = next(k for k, index in enumerate(plan['order']) if index is None)
        state['compositions'] = {plan['key']: dict(swaps=[list(plan['segments'][k])])}
        changed = self.project.plan_shorts(state)['plans'][0]
        self.assertNotEqual(changed['segments'][k], plan['segments'][k])
        self.improve(state, changed, [verdict(changed, 1, 1, state['clips'])])
        before = self.project.plan_shorts(dict(state, before=True))['plans'][0]
        self.assertEqual([tuple(s) for s in before['segments']], [tuple(s) for s in changed['segments']])

    def test_a_draft_shot_moves_in_its_flight_only(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        k = 1
        for by in (3, 3, -9):
            found = self.project.shift_shot(dict(state, index=0, shot=k, by=by))
            state['compositions'] = {plan['key']: dict(shifts=json.loads(json.dumps(found['shifts'])))}
            shown = self.project.plan_shorts(state)['plans'][0]
            self.assertEqual(shown['segments'], found['plan']['segments'])
        name, start, size = plan['segments'][k]
        self.assertEqual(shown['segments'][k], (name, start-3, size))
        self.assertEqual(shown['shifts'][k], -3)
        self.assert_same_music(plan, shown)
        self.assertEqual([s for j, s in enumerate(shown['segments']) if j != k], [s for j, s in enumerate(plan['segments']) if j != k])
        self.assertEqual((shown['moves'], shown['pairs'], shown['key']), (plan['moves'], plan['pairs'], plan['key']))
        # Back where it was: nothing is left in the project.
        self.assertEqual(self.project.shift_shot(dict(state, index=0, shot=k, by=3))['shifts'], [])

    def test_a_shift_stops_at_the_flight_and_at_other_footage(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        name, start, _ = plan['segments'][1]
        used = plan['sources'][1][2]
        for by, text in ((-start-1, 'starts'), (self.project.end_of(name)-start-used+1, 'ends'), (improve.FURTHEST+1, 'seconds at most|ends')):
            with self.subTest(by=by), self.assertRaisesRegex(ValueError, text):
                self.project.shift_shot(dict(state, index=0, shot=1, by=by))
        for bad in (dict(shot=99, by=3), dict(shot=1, by=.5), dict(shot=None, by=3), dict(shot=1, by=3, index=9)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.project.shift_shot(dict(state, index=0) | bad)
        # An excluded passage right after the shot.
        better = self.improve(state, plan, [verdict(plan, 1, 1, state['clips'])])
        name, start, used = better['sources'][1]
        state['cutHistory'] = [dict(exclude=True, item=dict(name=name, start=start+used+2, end=start+used+9))]
        with self.assertRaisesRegex(ValueError, 'excluded'):
            self.project.shift_shot(dict(state, index=0, shot=1, by=3))

    def test_a_shifted_shot_of_a_round_is_locked_by_super(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        better = self.improve(state, plan, [verdict(plan, 1, 1, state['clips'])])
        k = next(k for k, i in enumerate(better['order']) if i is not None and not better['fresh'][k])
        found = self.project.shift_shot(dict(state, index=0, shot=k, by=-3))
        moved = json.loads(json.dumps(found['plan']))
        self.assertNotEqual(moved['key'], better['key'])
        state['review']['rounds'][0]['plans'][0] = moved
        verdicts.check_review(state['review'])
        batch = self.project.plan_shorts(dict(state, batchId=found['id']))
        shown = batch['plans'][0]
        self.assertEqual((shown['key'], shown['shifts'][k]), (moved['key'], -3))
        # The trick still counts as landing on the music.
        self.assertTrue(self.project.compose(state, shown)['pictures'])
        rows = [dict(verdict(shown, j, 3 if j == k else 1, state['clips']), shift=shown['shifts'][j]) for j in range(len(shown['segments']))]
        after = self.improve(state, shown, rows)
        self.assertEqual(after['segments'][k], shown['segments'][k])
        self.assertEqual(after['shifts'][k], -3)
        self.assertTrue(all(n == 0 for j, n in enumerate(after['shifts']) if after['fresh'][j]))
        self.assert_same_music(shown, after)

    def test_a_super_shot_keeps_its_shift_in_another_short(self):
        state = self.state()
        plans = self.project.plan_shorts(state)['plans']
        mine = {i for i in plans[0]['order'] if i is not None}
        k = next(k for k, i in enumerate(plans[1]['order']) if i is not None and i not in mine)
        found = self.project.shift_shot(dict(state, index=1, shot=k, by=3))
        state['compositions'] = {plans[1]['key']: dict(shifts=found['shifts'])}
        star = dict(verdict(found['plan'], k, 3, state['clips'], 'Short 02'), shift=3)
        rows = [star]+[verdict(plans[0], j, 1, state['clips']) for j in range(len(plans[0]['segments']))]
        better = self.improve(state, plans[0], rows)
        j = better['order'].index(plans[1]['order'][k])
        self.assertEqual(better['shifts'][j], 3)
        self.assertEqual(landing(better, j), landing(plans[1], k)+3)

    def test_both_ends_of_a_loop_shift_together(self):
        state = self.state(loop=True)
        number, plan = next((i, p) for i, p in enumerate(self.project.plan_shorts(state)['plans']) if 'loop' in p)
        for by in (3, -3):
            try:
                found = self.project.shift_shot(dict(state, index=number, shot=0, by=by))
                break
            except ValueError:
                continue
        self.assertTrue(joined(found['plan']))
        self.assertEqual([found['plan']['shifts'][j] for j in (0, -1)], [by, by])
        state['compositions'] = {plan['key']: dict(shifts=found['shifts'])}
        self.assertEqual(self.project.plan_shorts(state)['plans'][number]['segments'], found['plan']['segments'])

    def test_a_shift_that_no_longer_fits_is_announced(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        state['compositions'] = {plan['key']: dict(shifts=[[*plan['segments'][1], -2**19]])}
        shown = self.project.plan_shorts(state)['plans'][0]
        self.assertEqual(shown['segments'], plan['segments'])
        self.assertIn('no longer fit', shown['warnings'][0])
        for bad in ([['x', 1, 2]], [['x', 1, 2, .5]], 3):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                vertical.check_compositions({plan['key']: dict(shifts=bad)})

    def test_damaged_reviews(self):
        state = self.state()
        plan = self.project.plan_shorts(state)['plans'][0]
        self.improve(state, plan, [verdict(plan, 1, 1, state['clips'])])
        good = state['review']
        verdicts.check_review({})
        verdicts.check_review(good)
        for change in (dict(active=9), dict(active=-1), dict(favourites=['x']), dict(rounds=[{}]), dict(avoid=[['a', 5, 2]]),
                       dict(verdicts=[dict(good['verdicts'][0], v=4)]), dict(verdicts=[dict(good['verdicts'][0], used=0)]), dict(verdicts=3)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verdicts.check_review(dict(copy.deepcopy(good), **change))
        odd = json.loads(json.dumps(state))
        odd['review']['rounds'][0]['plans'][0]['segments'][0][1] += 1
        with self.assertRaises(ValueError):
            self.project.plan_shorts(odd)
        self.assertEqual(vertical.plan_key(self.project.plan_shorts(state)['plans'][0]), good['rounds'][0]['plans'][0]['key'])


if __name__ == '__main__':
    unittest.main()
