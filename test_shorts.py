"""Run locally with python -m unittest -v, using Python and FFmpeg only."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from app import Project, VERSION
from motion import Motion, crash_candidates
from planner import FPS, reused_frames, window
from project_files import Document, validate, read_document
from shorts import Shorts
import tags

HERE = Path(__file__).resolve().parent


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
        self.assertEqual(a['start'],b['start'])
        for p in plans:
            self.assert_valid(p,marks)
            self.assertTrue(all(pair['rating']==5 for pair in p['pairs']))
            self.assertLessEqual(abs(p['frames']/FPS-20),3)

    def test_one_star_for_a_new_tag(self):
        marks = clips(6)
        marks[0]['tags']=['Powerloop','DIVE']
        marks[1]['tags']=['  dive ']
        marks[5]['rating']=4
        order = simulate(marks)[0]['order']
        self.assertIn(5,order)
        self.assertNotIn(1,order)
        self.assertIn(1,simulate(marks,diversity=False)[0]['order'])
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
        for opts in ({'count':0},{'count':6},{'duration':19},{'duration':61},{'includeCrashes':1}):
            with self.assertRaises(ValueError):
                simulate(clips(),**opts)
        for marks in ([],[dict(name='V',t=3,rating=2)],[dict(name='V',t=3,sync=False)]):
            with self.assertRaises(ValueError):
                simulate(marks)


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
            master = Path(tmp)/export['file']
            with zipfile.ZipFile(master) as bundle:
                self.assertEqual(bundle.namelist(),['Trial_01.mp4','Trial_02.mp4'])
            self.assertFalse((Path(tmp)/'fpv-edit.mp4').exists())
            for f in doc.publish(master,shorts=True):
                self.assertGreater(Path(f).stat().st_size,1000)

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
