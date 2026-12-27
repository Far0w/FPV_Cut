"""End-to-end DVR checks. Uses only the bundled examples and FFmpeg."""
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from unittest.mock import Mock, patch
import zipfile

import transport
from app import FPS, Handler, NoSpace, Project, SPARE, VERSION, VIDEO
from project_files import Document, read_document, validate

BASE = Path(__file__).resolve().parent.parent/'demos'
SAMPLE = BASE/'shorts-demo'


class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.root = cls.work/'footage'
        cls.root.mkdir()
        (cls.root/'DVR').mkdir()
        cls.name = 'DVR/Flight 001.TS'
        cls.source = cls.root/cls.name
        cls.cache = cls.work/'cache'
        cls.cache.mkdir()
        writer = Project(SAMPLE,cls.cache)
        cls.ffmpeg = writer.ffmpeg
        # A non-zero TS clock, separate audio packets and long keyframe
        # intervals reproduce the seeking problem of an unindexed recording.
        writer.run(['-i',SAMPLE/'motion.mp4','-i',SAMPLE/'timing.m4a',
                    '-map','0:v:0','-map','1:a:0','-c','copy',
                    '-output_ts_offset',121,'-f','mpegts',cls.source])
        shutil.copyfile(SAMPLE/'timing.m4a',cls.root/'music.m4a')
        (cls.root/'001.ts').write_text('const demo = true;',encoding='utf-8')
        cls.project = Project(cls.root,cls.cache)

    def test_import_mixed_and_ts_only(self):
        p = self.project
        self.assertEqual(p.reference,self.name)
        self.assertNotIn('001.ts',p.paths)
        self.assertEqual(p.output_size(),(320,180))
        self.assertEqual(p.frame(self.name,6,VIDEO)[0],180)
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            shutil.copyfile(self.source,folder/'other.ts')
            shutil.copyfile(BASE/'example'/'vol-unique.MOV',folder/'sample.mov')
            other = Project(folder,self.cache)
            self.assertEqual(set(other.paths),{'other.ts','sample.mov'})
            self.assertEqual(other.indexed_source('sample.mov'),folder/'sample.mov')

    def test_recording_cut_short(self):
        """An empty tail must not hide the duration, nor be searched for minutes."""
        name = 'cut.ts'
        folder = self.work/'cut'
        folder.mkdir()
        data = self.source.read_bytes()
        (folder/name).write_bytes(data[:len(data)//188*188-90]+bytes(6*1024*1024))
        shutil.copyfile(SAMPLE/'timing.m4a',folder/'music.m4a')
        used = transport.used_bytes(folder/name)
        self.assertTrue(len(data)-3*188 < used <= len(data))
        p = Project(folder,self.cache)
        with patch.object(p,'indexed_source',side_effect=AssertionError('Copied to read a duration')):
            self.assertAlmostEqual(p.duration(name),self.project.duration(self.name),delta=.1)
        self.assertTrue(p.readable(name).startswith('subfile,'))
        self.assertLess(p.indexed_source(name).stat().st_size,len(data)*1.2)
        self.assertGreater(len(p.scan_motion(name).samples[2]),30*FPS)
        # Complete recordings and other formats are opened as they are.
        self.assertEqual(self.project.readable(self.name),str(self.source))

    def test_copies_make_room_for_each_other(self):
        folder = self.work/'room'
        folder.mkdir()
        for name in 'abc':
            shutil.copyfile(self.source, folder/f'{name}.ts')
        shutil.copyfile(SAMPLE/'timing.m4a', folder/'music.m4a')
        p = Project(folder, tempfile.mkdtemp(dir=self.work))
        size = self.source.stat().st_size

        def usage(path):
            return Mock(free=SPARE+(2.5-len(list(p.cache.glob('dvr-*'))))*size)
        with patch('app.shutil.disk_usage', side_effect=usage):
            a, b = p.indexed_source('a.ts'), p.indexed_source('b.ts')
            with self.assertRaises(NoSpace):
                p.indexed_source('c.ts', prefetch=True)
            self.assertTrue(a.is_file() and b.is_file())
            p.indexed_source('a.ts')  # Used last, so b goes first.
            c = p.indexed_source('c.ts')
            self.assertEqual([f.is_file() for f in (a, b, c)], [True, False, True])
            with p.keep(['a.ts', 'c.ts']):
                b = p.indexed_source('b.ts')  # Tight, but nothing in use is removed.
            self.assertTrue(a.is_file() and c.is_file())
        with patch('app.shutil.disk_usage', return_value=Mock(free=size//2)), p.keep(['a.ts', 'b.ts', 'c.ts']):
            b.unlink()
            with self.assertRaisesRegex(NoSpace, 'Not enough disk space. Free about 3 GB'):
                p.indexed_source('b.ts')
        self.assertFalse(p.copying)

    def test_seek_and_source_unchanged(self):
        p = self.project
        original = self.source.read_bytes()
        with ThreadPoolExecutor(max_workers=3) as pool:
            paths = list(pool.map(p.indexed_source,[self.name]*3))
        self.assertEqual(len(set(paths)),1)
        indexed = paths[0]
        self.assertEqual(indexed.suffix,'.mp4')
        self.assertIn('Video: h264',p.probe(indexed))
        self.assertEqual(original,self.source.read_bytes())
        # Decode a second from the raw stream linearly and compare it with
        # a random-access request well inside the GOP, frame for frame.
        def decode(file, seek, skip):
            vf = ('setpts=PTS-STARTPTS,fps=30:start_time=0:round=up,'
                  f'trim=start_frame={skip}:end_frame={skip+30},setpts=PTS-STARTPTS')
            return subprocess.check_output([self.ffmpeg,'-nostdin','-v','error',
                *seek,'-i',str(file),'-map','0:v:0','-an','-vf',vf,'-fps_mode','passthrough','-f','rawvideo','pipe:1'])
        expected = decode(self.source,[],180)
        self.assertEqual(len(expected),320*180*3//2*30)
        self.assertTrue(expected==decode(indexed,['-ss','6'],0))

    def test_http_range_playback(self):
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
            server.address = f'127.0.0.1:{server.server_port}'
            server.token = 'sample'
            server.projects = {'sample':self.project}
            t = threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            try:
                base = 'http://'+server.address+'/sample/'
                with urlopen(Request(base+'media/0',headers={'Range':'bytes=0-31'}),timeout=15) as res:
                    self.assertEqual(res.status,206)
                    self.assertEqual(res.headers['Content-Type'],'video/mp4')
                    self.assertEqual(res.read()[4:8],b'ftyp')
                with urlopen(base+'source-info/0',timeout=10) as res:
                    self.assertEqual(json.load(res)['codec'],'h264')
            finally:
                server.shutdown()
                t.join()

    def test_mark_review_save_render(self):
        p = self.project
        data = dict(mode='adaptive',music='music.m4a',
                    clips=[dict(name=self.name,t=i,rating=5) for i in [3,8,13,18,23]],
                    beats=[dict(t=i,rating=5) for i in [2,6,10,14,18]],
                    shortOptions=dict(count=1,duration=20))
        doc = Document.create(self.work,'TS project',p,data,VERSION)
        saved = validate(read_document(doc.path)[0],p.media)
        self.assertEqual(saved,data)
        self.assertTrue(p.scan_motion(self.name).crashes)
        self.assertTrue((p.cache/p.playback_copy(0)).is_file())
        plan = p.plan(data)
        self.assertFalse(plan['error'])
        self.assertTrue((p.cache/p.render(data,False)['file']).is_file())
        self.assertEqual(p.progress['done'],plan['frames'])
        self.assertEqual(p.progress['total'],plan['frames'])
        self.assertEqual(p.short_preview(dict(data,index=0))['copies'],1)
        with zipfile.ZipFile(p.cache/p.export_shorts(data)['file']) as bundle:
            self.assertEqual(len(bundle.namelist()),1)
            self.assertIsNone(bundle.testzip())
        self.assertEqual(p.progress['done'],p.progress['total'])
        self.assertGreater(p.progress['done'],0)


if __name__ == '__main__':
    unittest.main()
