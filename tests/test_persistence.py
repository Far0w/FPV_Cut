"""Integration checks for .fpv projects, masks, local repair and motion reuse."""
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app import Project, VERSION, register
from project_files import Document, read_document, validate
from review_cuts import verify_ranges, exclusions, rejected_rows
from planner import reused_frames
import analysis_cache
import plan_store

DEMO = Path(__file__).resolve().parent.parent/'demos'/'shorts-demo'


def demo():
    return dict(mode='adaptive',music='timing.m4a',allFlights=True,
                clips=[dict(name='motion.mp4',t=t,rating=5) for t in (3,16,29,42)],
                beats=[dict(t=t) for t in (2,8,14,20)],
                energy=dict(splits=[],levels=[[0,11,5],[11,40,2]]),
                cutHistory=[],excludeCrashes=True,reviewTolerance=0.2)


class Persistence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root/'DVR'
        shutil.copytree(DEMO,self.folder)
        self.p = Project(self.folder,self.root)
        self.data = demo()
        self.doc = self.p.document = Document.create(self.root,'Café flight',self.p,self.data,VERSION)

    def reopen(self):
        server = SimpleNamespace(cache=self.root,projects={})
        src = self.doc.path
        register(server,self.folder,loaded=(src,*read_document(src)))
        return next(iter(server.projects.values()))

    def test_roundtrip_masks_and_undo(self):
        p, d = self.p,self.data
        self.assertEqual(self.doc.path.suffix,'.fpv')
        before = p.plan(d)
        kept, target = before['additions'][0], before['additions'][2]
        d['cutHistory'] = [dict(item=kept,exclude=False),dict(item=target,exclude=True)]
        after = p.plan(d)
        self.assertIn(kept,after['additions'])
        self.assertEqual(before['pairs'],after['pairs'])
        self.assertEqual(after['frames'],before['frames'])
        self.assertEqual(after['reused'],0)
        self.assertFalse(after['rebuilt'])
        self.doc.save(p,d,VERSION)
        opened = self.reopen()
        self.assertEqual(opened.saved,d)
        with patch('app.scan',side_effect=AssertionError('unexpected rescan')):
            self.assertEqual(opened.plan(opened.saved)['segments'],after['segments'])
        opened.saved['cutHistory'].pop()
        self.assertEqual(opened.plan(opened.saved)['segments'],before['segments'])

    def test_unmarked_flight_and_repeated_local_replacement(self):
        # Different relative filenames can share a basename.
        other = self.folder/'extra'/'motion.mp4'
        other.parent.mkdir()
        shutil.copyfile(self.folder/'motion.mp4',other)
        p = Project(self.folder,self.root)
        d = self.data
        original = p.plan(d)
        self.assertTrue(any(a['name']=='extra/motion.mp4' for a in original['additions']))
        self.assertEqual(original['flightCount'],2)
        restricted = p.plan(dict(d,allFlights=False))
        self.assertEqual(restricted['flightCount'],1)
        self.assertFalse(any(f==other.relative_to(self.folder).as_posix() for f,_,_ in restricted['segments']))
        plan = original
        for _ in range(5):
            item = next(a for a in plan['additions'] if a['kind']=='Auto cut')
            d['cutHistory'].append(dict(item=item,exclude=True))
            nxt = p.plan(d)
            diff = [i for i,(a,b) in enumerate(zip(plan['segments'],nxt['segments'])) if a!=b]
            self.assertEqual(diff,[item['shot']-1])
            self.assertEqual(plan['pairs'],nxt['pairs'])
            self.assertFalse(reused_frames(nxt['segments']))
            verify_ranges(nxt['segments'],exclusions(rejected_rows(d),p.paths))
            plan = nxt
        self.doc.save(p,d,VERSION)
        opened = self.reopen()
        self.assertEqual(opened.plan(opened.saved)['segments'],plan['segments'])

    def test_cache_freshness_and_recovery(self):
        name='motion.mp4'
        track=self.p.scan_motion(name)
        path=analysis_cache.location(self.doc,name)
        self.assertTrue(path.is_file())
        # The copy of the project alone. The library has its own.
        with patch('app.scan',return_value=track) as scan, patch('library.load_analysis',return_value=None):
            p=self.reopen()
            self.assertEqual(p.scan_motion(name).spans,track.spans)
            scan.assert_not_called()
            p.scan_motion(name,force=True)
            self.assertEqual(scan.call_count,1)
            path.write_bytes(b'broken')
            self.reopen().scan_motion(name)
            self.assertEqual(scan.call_count,2)
            with patch('analysis_cache.SCHEMA','new'):
                self.reopen().scan_motion(name)
            self.assertEqual(scan.call_count,3)
            self.data['cutHistory']=[dict(item=dict(name=name,start=2,end=4),exclude=True)]
            self.doc.save(p,self.data,VERSION)
            (self.folder/name).touch()
            changed=self.reopen()
            self.assertTrue(changed.review_warning)
            self.assertEqual(changed.saved['cutHistory'],[])
            changed.scan_motion(name)
            self.assertEqual(scan.call_count,4)

    def test_computed_edits_are_kept(self):
        p, d = self.p, self.data
        d['shortOptions'] = dict(count=2,duration=7,structure='impact')
        first = p.plan(d)
        d['cutHistory'] = [dict(item=a,exclude=True) for a in first['additions'][:2]]
        plan, batch = p.plan(d), p.plan_shorts(d)
        self.doc.save(p,d,VERSION)
        sidecar = plan_store.location(self.doc)
        self.assertTrue(sidecar.is_file())
        same = lambda a,b: self.assertEqual(json.loads(json.dumps(a)),json.loads(json.dumps(b)))
        def none(*args,**kwargs):
            raise AssertionError('Planned again')
        # From the cache, then from the .fpv file alone. No file is even opened.
        for clear in (False,True):
            if clear:
                sidecar.unlink()
            opened = self.reopen()
            with patch('app.Adaptive',none), patch('app.Shorts',none), patch.object(opened,'probe',none):
                same(opened.plan(opened.saved),plan)
                same(opened.plan_shorts(opened.saved),batch)
            # One more exclusion continues from there, exactly like the original.
            more = dict(d,cutHistory=d['cutHistory']+[dict(item=plan['additions'][-1],exclude=True)])
            fresh = Project(self.folder,self.root)
            same(opened.plan(more),fresh.plan(more))
            same(self.reopen().plan(dict(d,cutHistory=[])),first)
        # Any change that matters plans again.
        for change in (dict(clips=d['clips'][:-1]),dict(beats=d['beats'][:-1]),dict(allFlights=False)):
            with patch('app.Adaptive',side_effect=ZeroDivisionError), self.assertRaises(ZeroDivisionError):
                self.reopen().plan(dict(d,**change))
        with patch('app.Shorts',side_effect=ZeroDivisionError), self.assertRaises(ZeroDivisionError):
            self.reopen().plan_shorts(dict(d,shortOptions=dict(d['shortOptions'],duration=8)))
        (self.folder/'motion.mp4').touch()
        with patch('app.Adaptive',side_effect=ZeroDivisionError), self.assertRaises(ZeroDivisionError):
            self.reopen().plan(d)

    def test_damaged_or_unsafe_stored_edits_are_ignored(self):
        p, d = self.p, self.data
        plan = p.plan(d)
        self.doc.save(p,d,VERSION)
        plan_store.location(self.doc).unlink()
        good = read_document(self.doc.path)[0]
        def attempt(change):
            bad = json.loads(json.dumps(good))
            change(bad['plans'])
            self.doc.path.write_text(json.dumps(bad),encoding='utf-8')
            self.assertEqual(self.reopen().plan(d)['segments'],plan['segments'])
        def segment(value):
            return lambda plans: plans['long'][0]['plan']['segments'].__setitem__(0,value)
        for change in (lambda plans: plans.clear(), segment(['../other.mp4',0,30]), segment(['motion.mp4',-5,30]),
                       segment('x'), segment(['motion.mp4',0,10**9]),
                       lambda plans: plans['long'][0].update(rows=3), lambda plans: plans['long'][0].update(built=9),
                       lambda plans: plans.update(long='x'), lambda plans: plans.update(long=[None,{}])):
            attempt(change)
            plan_store.location(self.doc).unlink(missing_ok=True)

    def test_unreadable_flight_is_not_scanned_twice(self):
        (self.folder/'broken.mp4').write_bytes(b'not a video')
        p = Project(self.folder,self.root)
        with patch('app.Project.video_info',return_value=(320,180,'h264')), \
                patch('app.Project.duration',return_value=60.0), \
                patch('app.scan',side_effect=ValueError('Damaged')) as scan:
            for _ in range(3):
                with self.assertRaisesRegex(ValueError,'Damaged'):
                    p.scan_motion('broken.mp4')
            self.assertEqual(scan.call_count,1)
            with self.assertRaises(ValueError):
                p.scan_motion('broken.mp4',force=True)
            self.assertEqual(scan.call_count,2)

    def test_legacy_json_preserved(self):
        old = self.doc.path.with_suffix('.json')
        raw = self.doc.path.read_bytes()
        self.doc.path.rename(old)
        self.doc = Document(old,read_document(old)[1])
        self.doc.save(self.p,self.data,VERSION)
        self.assertEqual(old.read_bytes(),raw)
        self.assertEqual(self.doc.path.suffix,'.fpv')
        with self.assertRaises(ValueError):
            Document(old,read_document(old)[1]).save(self.p,self.data,VERSION)
        self.assertEqual(validate(read_document(self.doc.path)[0],self.p.media),self.data)

    def test_classic_short_and_crash_masks(self):
        d,p=self.data,self.p
        d['clips'][0]['tags']=['Crash']
        self.assertNotIn(0,p.plan(d)['order'])
        d['excludeCrashes']=False
        self.assertIn(0,p.plan(d)['order'])
        d['cutHistory']=[dict(item=dict(name='motion.mp4',start=0,end=150,reason='OSD'),exclude=True)]
        d['shortOptions']=dict(includeCrashes=True,count=1,duration=20)
        shorts=p.plan_shorts(d)
        for plan in shorts['plans']:
            self.assertTrue(all(a>=150 for _,a,_ in plan['segments']))
        classic=dict(d,mode='classic',clips=d['clips'][:1],beats=d['beats'][:1])
        self.assertIn('overlaps',p.plan(classic)['error'])
        with self.assertRaises(ValueError):
            p.render(classic,True)

    def test_corrupt_review(self):
        for end in (-1,0,True,1.5):
            bad=dict(item=dict(name='motion.mp4',start=0,end=end),exclude=True)
            with self.assertRaises(ValueError):
                validate(dict(self.data,cutHistory=[bad]),self.p.media)


class WindowsRegistration(unittest.TestCase):
    def test_icon_and_open_command(self):
        import sys
        import windows_files as win
        from unittest.mock import MagicMock
        registry = MagicMock()
        registry.QueryValueEx.return_value = ('OtherHandler', 1)
        registry.CreateKey.side_effect = lambda root, key: MagicMock(
            __enter__=lambda self: key)
        with patch.dict(sys.modules, winreg=registry), patch.object(
                win.ctypes, 'windll', create=True), patch('builtins.print'), patch(
                'builtins.input', side_effect=['n','y']):
            win.register()
            registry.CreateKey.assert_not_called()
            win.register()
        values = {args[0]: args[-1] for args, _ in registry.SetValueEx.call_args_list}
        base = Path(win.__file__).resolve().parent.parent
        self.assertEqual(values[win.ROOT+'.fpv'], win.CLASS)
        self.assertEqual(values[win.ROOT+win.CLASS+r'\DefaultIcon'], f'"{base/"assets"/"FPV-Cut.ico"}",0')
        self.assertEqual(values[win.ROOT+win.CLASS+r'\shell\open\command'],
                         f'"{sys.executable}" "{base/"app.py"}" --open-fpv --load "%1"')
