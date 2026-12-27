"""Run locally with python -m unittest discover -v, using Python and FFmpeg only."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import Project, VERSION
from motion import Motion, crash_candidates
from planner import FPS, reused_frames, window
from project_files import Document, validate, read_document
from shorts import Shorts
import tags

HERE = Path(__file__).resolve().parent.parent/'demos'


def clips(n=12):
    return [dict(name='V',t=3+6*i,rating=5, tags=['Move '+str(i)]) for i in range(n)]


def simulate(markers, beats=None, track=None, **options):
    end = 150*FPS
    if beats is None:
        beats = [(t,5 if 23<t<44 else 2) for t in range(2,90,4)]
    if track is None:
        track = Motion([8]*1500,end)
    engine = Shorts(markers,[(round(c['t']*FPS),end) for c in markers],
                    [dict(t=t,rating=r) for t,r in beats],
                    [round(t*FPS) for t,_ in beats],90*FPS,{'V':track},
                    {'duration':20,'count':1,**options})
    return engine.build()['plans']


class Planning(unittest.TestCase):
    def assert_valid(self, plan, markers):
        self.assertEqual(len(plan['order']),len(plan['segments']))
        self.assertEqual(reused_frames(plan['segments']),0)
        pairs = {p['clip']:round(p['beat']*FPS) for p in plan['pairs']}
        self.assertTrue(pairs)
        cursor = plan['start']
        seen = set()
        for i,(name,a,n) in zip(plan['order'],plan['segments']):
            self.assertGreater(n,0)
            self.assertGreaterEqual(a,0)
            self.assertLessEqual(a+n,150*FPS)
            if i is not None:
                self.assertNotIn(i,seen)
                seen.add(i)
                c = markers[i]
                mark = round(c['t']*FPS)
                self.assertTrue(a<=mark<a+n)
                if i in pairs:
                    self.assertTrue(c.get('sync',True))
                    self.assertEqual(cursor+mark-a,pairs[i])
                if c.get('locked'):
                    lo,hi = window(c,(mark,150*FPS))
                    self.assertTrue(lo<=a<a+n<=hi)
            cursor += n
        self.assertEqual(cursor,plan['start']+plan['frames'])
        self.assertTrue(0<=plan['start']<cursor<=90*FPS)

    def test_energy_freshness_and_sync(self):
        marks = clips()
        plans = simulate(marks,count=2)
        self.assertEqual(plans,simulate(marks,count=2))
        a,b = plans
        self.assertFalse((set(a['order'])&set(b['order']))-{None})
        # The first short takes the strongest accents.
        self.assertTrue(all(pair['rating']==5 for pair in a['pairs']))
        # Each short plays its own part of the track.
        self.assertTrue(a['start']+a['frames']<=b['start'] or b['start']+b['frames']<=a['start'])
        for p in plans:
            self.assert_valid(p,marks)
            self.assertLessEqual(abs(p['frames']/FPS-20),3)

    def test_one_star_for_a_new_tag(self):
        marks = clips(6)
        marks[0]['tags']=['Powerloop','DIVE']
        marks[1]['tags']=['  dive ']
        marks[5]['rating']=4
        order = simulate(marks)[0]['order']
        self.assertIn(5,order)
        # Two moments with the same tag and stars: only one of them, whichever.
        self.assertEqual(len({0,1}&set(order)),1)
        self.assertLessEqual({0,1},set(simulate(marks,diversity=False)[0]['order']))
        marks[5]['rating']=3
        self.assertNotIn(5,simulate(marks)[0]['order'])

    def test_untagged_and_reuse(self):
        marks = clips(4)
        for c in marks:
            del c['tags']
        marks[2]['rating']=3
        marks[3]['rating']=2
        plans = simulate(marks,count=5)
        self.assertEqual(len(plans),5)
        for p in plans:
            self.assert_valid(p,marks)
            self.assertNotIn(3,p['order'])
            self.assertTrue(p['warnings'])
        self.assertTrue(all(p['shared'] for p in plans[1:]))

    def test_crash_mask_also_guards_inserts_and_overlapping_moments(self):
        marks = clips(4)
        marks[1].update(tags=['Split S',' crAsh '],before=3,after=7)
        plan = simulate(marks)[0]
        self.assert_valid(plan,marks)
        self.assertNotIn(1,plan['order'])
        self.assertNotIn(2,plan['order'])
        self.assertIn(None,plan['order'])
        for _,a,n in plan['segments']:
            self.assertTrue(a+n<=6*FPS or a>=16*FPS)
        self.assertIn(1,simulate(marks,includeCrashes=True)[0]['order'])

    def test_stopped_impact_can_be_included(self):
        marks = [dict(name='V',t=9,rating=5,tags=['Crash'])]
        track = Motion([9]*90+[0]*1410,150*FPS)
        with self.assertRaises(ValueError):
            simulate(marks,track=track)
        p = simulate(marks,track=track,includeCrashes=True)[0]
        self.assert_valid(p,marks)
        self.assertIn(0,p['order'])

    def test_static_free_shots_locks_and_sparse_accents(self):
        marks = clips(5)
        marks[0].update(sync=False)
        marks[1].update(locked=True,before=.3,after=.55)
        flags = bytearray(150*FPS)
        flags[14*FPS:16*FPS]=bytes([1])*(2*FPS)
        track = Motion([9]*1500,150*FPS,flags)
        p = simulate(marks,[(22,5)],track)[0]
        self.assert_valid(p,marks)
        self.assertNotIn(0,[pair['clip'] for pair in p['pairs']])
        self.assertNotIn(2,p['order'])
        for _,a,n in p['segments']:
            self.assertTrue(a+n<=14*FPS-3 or a>=16*FPS+3)

    def test_dense_and_uneven(self):
        marks = [dict(name='V',t=2+2*k,rating=4) for k in range(50)]
        plan = simulate(marks,[(t,4) for t in range(2,88,3)],duration=40)[0]
        self.assert_valid(plan,marks)
        self.assertLessEqual(abs(plan['frames']/FPS-40),3)

    def test_bad_options_and_ineligible_footage(self):
        for opts in ({'count':0},{'count':21},{'loop':1},{'duration':4},{'structure':'loop'},{'duration':61},{'includeCrashes':1}):
            with self.assertRaises(ValueError):
                simulate(clips(),**opts)
        for marks in ([],[dict(name='V',t=3,rating=2)],[dict(name='V',t=3,sync=False)]):
            with self.assertRaises(ValueError):
                simulate(marks)


class Hooks(Planning):
    """Structures and edits of one short. Also runs every check of Planning."""
    def test_impact_opens_on_the_trick(self):
        marks = clips()
        marks[7]['tags'].append('hook')
        for duration in (5,7,12,20,40):
            plans = simulate(marks,duration=duration,structure='impact',count=3)
            self.assertEqual(plans[0]['order'][0],7)
            self.assertEqual(len({p['order'][0] for p in plans}),3)
            for p in plans:
                self.assert_valid(p,marks)
                first = p['order'][0]
                self.assertEqual(p['opening'],first)
                lead = round(marks[first]['t']*FPS)-p['segments'][0][1]
                self.assertLessEqual(lead,FPS)
                # The opening lands on an accent, exactly.
                self.assertEqual(p['pairs'][0]['clip'],first)
                self.assertLessEqual(abs(p['frames']/FPS-duration),max(1,.15*duration))

    def test_build_up_ends_on_the_best(self):
        marks = clips(8)
        for i,c in enumerate(marks):
            c['rating'] = 3+(i%3)
        for duration in (12,24):
            p = simulate(marks,duration=duration,structure='build')[0]
            self.assert_valid(p,marks)
            stars = [marks[i]['rating'] for i in p['order'] if i is not None]
            self.assertEqual(stars,sorted(stars))
            self.assertEqual(stars[-1],5)

    def test_one_edited_short_leaves_the_others_alone(self):
        marks = clips()
        engine = Shorts(marks,[(round(c['t']*FPS),150*FPS) for c in marks],
                        [dict(t=t,rating=4) for t in range(2,90,4)],[t*FPS for t in range(2,90,4)],
                        90*FPS,{'V':Motion([8]*1500,150*FPS)},dict(duration=20,count=3,structure='impact'))
        plans = engine.build()['plans']
        copy = json.loads(json.dumps(plans))
        p = engine.revise(plans,1,opening=9)
        self.assert_valid(p,marks)
        self.assertEqual((p['order'][0],p['opening']),(9,9))
        self.assertEqual(json.loads(json.dumps(plans)),copy)
        self.assertEqual(p,engine.revise(plans,1,opening=9))
        # The first short has no earlier one to share moments with.
        self.assertEqual(engine.revise(plans,0,structure='build')['shared'],[])
        gone = engine.revise(plans,1,opening=-1)
        self.assertIn('not usable',gone['warnings'][0])

    def test_replace_an_automatic_cut(self):
        marks = clips(4)
        track = Motion([8]*1500,150*FPS)
        engine = Shorts(marks,[(round(c['t']*FPS),150*FPS) for c in marks],[dict(t=t,rating=5) for t in (5,30)],
                        [150,900],90*FPS,{'V':track},dict(duration=40,count=1))
        plan = engine.build()['plans'][0]
        k = plan['order'].index(None)
        old = plan['segments'][k]
        new = engine.revise([plan],0,swaps=[list(old)])
        self.assert_valid(new,marks)
        self.assertEqual((new['replaced'],new['frames'],new['pairs']),(1,plan['frames'],plan['pairs']))
        self.assertEqual(new['segments'][k][2],old[2])
        self.assertTrue(new['segments'][k][1]>=old[1]+old[2] or new['segments'][k][1]+old[2]<=old[1])
        # Refused passages never come back.
        third = engine.revise([plan],0,swaps=[list(old),list(new['segments'][k])])['segments'][k]
        self.assertNotIn(third,(old,new['segments'][k]))
        # An outdated request changes nothing.
        self.assertEqual(engine.revise([plan],0,swaps=[['V',1,2]])['segments'],plan['segments'])


class CrashReview(unittest.TestCase):
    def test_motion_spike_and_stop(self):
        result = crash_candidates([5]*29+[24]+[.4]*23)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['t'],3)
        self.assertEqual(result[0]['confidence'],'High')

    def test_ignore_flash_landing_and_dropout(self):
        for head in ([0]*20+[25],[6]*20+[4,3,2,1.8],[10]*20+[None]*20):
            self.assertEqual(crash_candidates(head+[0]*30),[])
        self.assertFalse(crash_candidates([8]*30+[0]*12+[8]*10))

    def test_tag_store(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(tags,'STORE',Path(tmp)/'tags.json'):
            tags.remember_tags(['  DOUBLE   DIVE  ','double dive','CRASH'])
            self.assertEqual(tags.vocabulary(),tags.PRESETS+['DOUBLE DIVE'])


class Integration(unittest.TestCase):
    def test_demo_roundtrip_and_export(self):
        root = HERE/'shorts-demo'
        with tempfile.TemporaryDirectory() as tmp:
            p = Project(root,tmp)
            data,_ = read_document(root/'markers-single-flight.json')
            data['crashReviews']={'sample':'ignored'}
            doc = p.document = Document.create(Path(tmp),'Trial',p,data,VERSION)
            restored = validate(read_document(doc.path)[0],p.media)
            self.assertEqual(data,restored)
            self.assertTrue(p.scan_motion('motion.mp4').crashes)
            batch = p.plan_shorts(data)
            self.assertEqual(len(batch['plans']),2)
            for plan in batch['plans']:
                self.assertLessEqual(abs(plan['frames']/FPS-20),3)
            with self.assertRaises(ValueError):
                p.short_preview(dict(data,index=0,batchId='stale'))
            p.playback_copy(next(i for i,m in enumerate(p.media) if m['kind']=='video'))
            prev = p.short_preview(dict(data,index=0,batchId=batch['id']))
            self.assertEqual(prev['copies'],1)
            export = p.export_shorts(data)
            self.assertFalse((Path(tmp)/'fpv-edit.mp4').exists())
            self.assertEqual([Path(f).name for f in export['saved']],['Trial_01.mp4','Trial_02.mp4'])
            for f in export['saved']:
                self.assertGreater(Path(f).stat().st_size,1000)
            # Only what changed, or is gone, is rendered again.
            Path(export['saved'][1]).unlink()
            again = p.export_shorts(data)
            self.assertEqual((again['kept'],again['saved'][0]),(1,export['saved'][0]))
            self.assertEqual(Path(again['saved'][1]).name,'Trial_02.mp4')
            # A short left out gives its episode to the next one.
            data['compositions'] = {batch['plans'][0]['key']:dict(skip=True)}
            self.assertEqual(p.episode(data,batch['plans'],1),0)
            self.assertEqual(p.export_shorts(data)['saved'],again['saved'][1:])
            data['compositions'][batch['plans'][1]['key']] = dict(skip=True)
            with self.assertRaisesRegex(ValueError,'at least one'):
                p.export_shorts(data)

    def test_legacy_long_edit_ignores_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = HERE/'example'
            p = Project(root,tmp)
            data = validate(read_document(root/'markers-single-flight.json')[0],p.media)
            before = p.plan(data)
            data['clips'][0]['tags']=['Crash']
            self.assertEqual(before,p.plan(data))
            result = p.render(data,False)
            self.assertTrue((Path(tmp)/result['file']).is_file())


if __name__ == '__main__':
    unittest.main()
