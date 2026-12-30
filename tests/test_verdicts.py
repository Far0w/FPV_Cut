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
