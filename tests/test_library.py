"""The library: finds flights by content, never changes projects or footage."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
import library
import recent
from project_files import Document, read_document

DEMO = app.DEMOS/'shorts-demo'


def clip(name, t, **more):
    return dict(dict(name=name, t=t, rating=4, tags=['Gap'], before=1, after=2), **more)


class Library(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for target, name, value in ((library, 'FOLDER', self.root/'library'), (library, 'BACKUP', self.root/'Documents'/'Backup'),
                                    (recent, 'STORE', self.root/'recent.json')):
            change = patch.object(target, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.server = SimpleNamespace(cache=self.root, projects={})
        self.dvr = self.root/'FPV'
        self.day = self.session('25_12')

    def session(self, name, extra=b'', video='hdz_0016.mp4'):
        """A folder of its own with a flight. extra makes it another recording."""
        folder = self.dvr/name
        folder.mkdir(parents=True)
        (folder/video).write_bytes((DEMO/'motion.mp4').read_bytes()+extra)
        shutil.copyfile(DEMO/'timing.m4a', folder/'timing.m4a')
        return folder

    def edit(self, name, folder, clips, **more):
        url = app.register(self.server, folder)
        project = self.server.projects[url.strip('/')]
        state = dict(dict(mode='adaptive', music='timing.m4a', beats=[dict(t=2)], clips=clips), **more)
        project.document = Document.create(self.root, name, project, state, app.VERSION)
        project.record(state)
        return project

    def open(self, project):
        url = app.open_document(self.server, project.document.path)
        return self.server.projects[url.strip('/')]

    def test_moments_of_all_edits_once(self):
        other = self.session('18_12', b'other')
        first = self.edit('A', self.day, [clip('hdz_0016.mp4', 3), clip('hdz_0016.mp4', 16)])
        self.edit('B', other, [clip('hdz_0016.mp4', 3)])
        seen = library.view()
        self.assertEqual([(s['name'], s['flights'], s['moments']) for s in seen['sessions']], [('A', 1, 2), ('B', 1, 1)])
        library.add_folder(self.dvr)
        self.assertEqual([s['name'] for s in library.view()['sessions']], ['A', 'B'])
        # The same trick in a later edit counts once, with its latest version.
        third = self.edit('C', self.day, [clip('hdz_0016.mp4', 3.2, rating=5)])
        with library.database() as db:
            db.execute('UPDATE projects SET saved=saved+5 WHERE name=?', ('C',))
        found = [m for m in library.view()['moments'] if m['flight'] == library.identify(self.day/'hdz_0016.mp4')]
        self.assertEqual([(m['t'], m['rating'], sorted(e['name'] for e in m['edits'])) for m in found],
                         [(3.2, 5, ['A', 'C']), (16, 4, ['A'])])
        # Deleted in one edit, it stays while another one has it.
        for project, left in ((third, 2), (first, 0)):
            project.record(dict(project.saved, clips=[]))
            self.assertEqual(sum(m['flight'] == found[0]['flight'] for m in library.view()['moments']), left)

    def test_a_session_has_the_name_of_its_project(self):
        names = lambda: [s['name'] for s in library.view()['sessions']]
        videos = self.session('27_12/videos', b'whoop')
        library.add_folder(videos)
        library.scan(videos)
        # Without a project, a folder called "videos" says nothing: the one above does.
        self.assertEqual(names(), ['27_12'])
        self.edit('Whoop park', videos, [clip('hdz_0016.mp4', 3)])
        self.assertEqual(names(), ['Whoop park'])
        # Several edits: the one with the most moments, unless one is named like the folder.
        self.edit('Best', videos, [clip('hdz_0016.mp4', t) for t in (3, 9, 16)])
        self.assertEqual(names(), ['Best'])
        self.edit('27_12', videos, [])
        self.assertEqual(names(), ['27_12'])
        # An edit over several sessions names none of them.
        library.add_folder(self.dvr)
        self.edit('Year', self.dvr, [clip('25_12/hdz_0016.mp4', 3)], music='25_12/timing.m4a')
        self.assertEqual(names(), ['27_12', 'FPV / 25_12'])
        # Two sessions never look the same.
        self.edit('Other', self.day, [])
        with library.database() as db:
            db.execute('UPDATE projects SET name=? WHERE name=?', ('27_12', 'Other'))
        self.assertEqual(names(), ['27_12 · 27_12/videos', '27_12 · FPV/25_12'])

    def test_a_folder_shows_its_sessions_and_new_flights(self):
        library.add_folder(self.dvr)
        library.scan(self.dvr)
        self.assertEqual([s['name'] for s in library.view()['sessions']], ['FPV / 25_12'])
        self.session('26_12', b'new')
        with patch('library.fingerprint', wraps=library.fingerprint) as read:
            library.known.clear()
            library.scan(self.dvr)
            self.assertEqual(read.call_count, 1)
        self.assertEqual(len(library.view()['sessions']), 2)
        # Deleted in the file manager, without any moment: forgotten.
        (self.dvr/'26_12'/'hdz_0016.mp4').unlink()
        library.scan(self.dvr)
        self.assertEqual(len(library.view()['flights']), 1)
        (library.FOLDER/'copies').mkdir()
        old, kept = library.copy_place('0'*64), library.copy_place(library.view()['flights'][0]['id'])
        old.touch()
        kept.touch()
        library.tidy()
        self.assertEqual((old.exists(), kept.exists()), (False, True))
        library.remove_folder(self.dvr)
        self.assertEqual(library.view()['sessions'], [])
        self.assertTrue((self.day/'hdz_0016.mp4').is_file())

    def test_find_moved_and_renamed_flights(self):
        shutil.copyfile(self.day/'hdz_0016.mp4', self.day/'second.mp4')
        with (self.day/'second.mp4').open('ab') as f:
            f.write(b'2')
        shutil.copyfile(self.day/'second.mp4', self.day/'third.mp4')
        with (self.day/'third.mp4').open('ab') as f:
            f.write(b'3')
        self.edit('A', self.day, [clip(n, 3) for n in ('hdz_0016.mp4', 'second.mp4', 'third.mp4')])
        new = self.root/'Other disk'/'flights'
        shutil.copytree(self.day, new)
        shutil.rmtree(self.day)
        (new/'hdz_0016.mp4').rename(new/'garden.mp4')
        (new/'second.mp4').write_bytes((new/'second.mp4').read_bytes()[:-9]+b'something')    # Same name, other content
        (new/'third.mp4').unlink()
        self.assertTrue(all(f['missing'] for f in library.view()['flights']))
        with self.assertRaisesRegex(ValueError, 'None of the missing'):
            library.locate(self.day, self.root/'Documents'/'..'/'library')
        report = library.locate(self.day, new)
        self.assertEqual((report['found'], report['total']), (1, 3))
        self.assertEqual({r['name']: r['state'] for r in report['check']},
                         {'hdz_0016.mp4': 'renamed', 'second.mp4': 'other', 'third.mp4': 'absent'})
        seen = library.view()
        self.assertEqual(len(seen['moments']), 3)
        self.assertEqual([f['path'] for f in seen['folders']], [str(new)])
        self.assertEqual(sorted((f['name'], f['missing'], f['moments']) for f in seen['flights']),
                         [('garden.mp4', False, 1), ('second.mp4', False, 0), ('second.mp4', True, 1), ('third.mp4', True, 1)])

    def test_a_project_opens_where_its_flights_are_now(self):
        name = 'hdz_0016.mp4'
        project = self.edit('A', self.day, [clip(name, 3, label=name)], reviews={name: 'done'},
                            cutHistory=[dict(item=dict(name=name, start=2, end=4), exclude=True)])
        stat = (self.day/name).stat()
        crash = library.crash_prefix(name, stat.st_size, stat.st_mtime_ns)+'-1.5'
        state = dict(project.saved, crashReviews={crash: 'ignored'})
        project.document.save(project, state, app.VERSION)
        project.record(state)
        new = self.root/'Elsewhere'
        shutil.copytree(self.day, new, copy_function=shutil.copyfile)      # Dates change too.
        shutil.rmtree(self.day)
        (new/name).rename(new/'garden.mp4')
        library.locate(self.day, new)
        raw = project.document.path.read_bytes()
        with patch('app.pick') as pick:
            opened = self.open(project)
        pick.assert_not_called()
        self.assertEqual((opened.root, opened.moved), (new, True))
        self.assertEqual((opened.saved['clips'][0]['name'], opened.saved['clips'][0]['label']), ('garden.mp4', name))
        self.assertEqual(opened.saved['reviews'], {'garden.mp4': 'done'})
        self.assertEqual(len(opened.saved['cutHistory']), 1)
        stat = (new/'garden.mp4').stat()
        self.assertEqual(list(opened.saved['crashReviews']), [library.crash_prefix('garden.mp4', stat.st_size, stat.st_mtime_ns)+'-1.5'])
        self.assertEqual(project.document.path.read_bytes(), raw)

    def test_chosen_folder_with_renamed_flights(self):
        project = self.edit('A', self.day, [clip('hdz_0016.mp4', 3)])
        new = self.root/'Elsewhere'
        self.day.rename(new)
        (new/'hdz_0016.mp4').rename(new/'garden.mp4')
        with patch('app.pick', return_value=new) as pick:
            opened = self.open(project)
        pick.assert_called_once()
        self.assertEqual(opened.saved['clips'][0]['name'], 'garden.mp4')

    def test_projects_are_read_never_written(self):
        project = self.edit('A', self.day, [clip('hdz_0016.mp4', 3)])
        away = self.edit('B', self.session('gone', b'gone'), [clip('hdz_0016.mp4', 9)])
        moved = self.root/'kept'
        (self.dvr/'gone').rename(moved)
        (self.root/'broken.fpv').write_text('{}')
        before = {p: p.read_bytes() for p in self.root.rglob('*.fpv')}
        shutil.rmtree(library.FOLDER)
        self.assertEqual(library.find_projects(self.root), dict(done=2, failed=['broken.fpv']))
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*.fpv')})
        seen = library.view()
        self.assertEqual(sorted((f['missing'], f['moments']) for f in seen['flights']), [(False, 1), (True, 1)])
        # Its size is unknown, so only its old place can bring that flight back.
        moved.rename(self.dvr/'gone')
        library.scan(self.dvr/'gone')
        self.assertFalse(any(f['missing'] for f in library.view()['flights']))
        self.assertEqual(len(library.view()['moments']), 2)
        self.assertTrue(project.document.path.is_file() and away.document.path.is_file())

    def test_used_in_an_export(self):
        project = self.edit('A', self.day, [clip('hdz_0016.mp4', 3), clip('hdz_0016.mp4', 30)])
        plan = dict(segments=[('hdz_0016.mp4', 60, 60)])
        library.exported(project.document.path, [plan], project.paths)
        shown = lambda: [([p['name'] for p in m['projects']], [e['name'] for e in m['edits']]) for m in library.view()['moments']]
        self.assertEqual(shown(), [(['A'], []), ([], ['A'])])
        # A project counts once its edit shows the moment, exported or not. Picked is not enough.
        other = self.edit('B', self.day, [clip('hdz_0016.mp4', 3), clip('hdz_0016.mp4', 30.2)])
        self.assertEqual(shown(), [(['A'], ['B']), ([], ['A', 'B'])])
        other.plans = dict(long=[], shorts=[dict(key='k', batch=dict(plans=[dict(segments=[('hdz_0016.mp4', 890, 60)])]))])
        other.record(other.saved)
        self.assertEqual(shown(), [(['A'], ['B']), (['B'], ['A'])])
        # Another version of the edit, without it.
        other.plans = dict(long=[], shorts=[])
        other.record(other.saved)
        self.assertEqual(shown()[1], ([], ['A', 'B']))

    def sort(self, folder=None):
        library.add_folder(self.dvr)
        library.scan(self.dvr)
        url = app.open_session(self.server, dict(session=str(folder or self.day)))
        return self.server.projects[url.strip('/')]

    def marks(self):
        return {m['mark']: m for m in library.view()['moments']}

    def test_sorting_without_a_project(self):
        name = 'hdz_0016.mp4'
        page = self.sort()
        self.assertEqual((page.document, page.saved['clips'], [m['kind'] for m in page.media]), (None, [], ['video']))
        stamp = library.filedates.stamp(self.day/name)
        crash = library.crash_prefix(name, *stamp)+'-48.9'
        cut = dict(exclude=True, item=dict(name=name, start=0, end=60, kind='Manual', reason='OSD'))
        state = dict(page.saved, clips=[clip(name, 3, mark='one'), clip(name, 16, mark='two', energy=5)],
                     reviews={name: 'done'}, framing={name: dict(camera='4:3')}, crashReviews={crash: 'ignored'}, cutHistory=[cut])
        page.keep_sorted(state)
        found = self.marks()
        self.assertEqual({k: (m['t'], m['energy'], m['suggested']) for k, m in found.items()}, {'one': (3, None, True), 'two': (16, 5, False)})
        self.assertEqual(library.view()['sessions'][0]['done'], 1)
        # A new edit starts from there, decisions included.
        edit = self.server.projects[app.register(self.server, self.day).strip('/')]
        start = edit.start
        self.assertEqual([c['mark'] for c in start['clips']], ['one', 'two'])
        self.assertEqual((start['reviews'], start['crashReviews'], start['cutHistory']), ({name: 'done'}, {crash: 'ignored'}, [cut]))
        edit.document = Document.create(self.root, 'A', edit, start, app.VERSION)
        edit.record(start)
        # What the edit changes stays in it, even a new time, and so does what it deletes.
        edit.record(dict(start, clips=[dict(start['clips'][0], t=9, rating=1)]))
        found = self.marks()
        self.assertEqual({k: (m['t'], m['rating'], len(m['edits'])) for k, m in found.items()}, {'one': (3, 4, 1), 'two': (16, 4, 0)})
        # And a correction here never reaches the edit.
        raw = edit.document.path.read_bytes()
        page.keep_sorted(dict(state, clips=[clip(name, 5, mark='one', rating=5)]))
        found = self.marks()
        self.assertEqual({k: (m['t'], m['rating']) for k, m in found.items()}, {'one': (5, 5)})
        self.assertEqual(edit.document.path.read_bytes(), raw)
        for bad in ([clip(name, 3)], [clip(name, 3, mark='a'), clip(name, 9, mark='a')], [clip(name, -1, mark='a')]):
            with self.assertRaises(ValueError):
                page.keep_sorted(dict(state, clips=bad))
        with self.assertRaises(ValueError):
            edit.keep_sorted(state)

    def test_moments_of_edits_can_be_sorted(self):
        name = 'hdz_0016.mp4'
        first = self.edit('A', self.day, [clip(name, 3), clip(name, 16), clip(name, 30)])
        page = self.sort()
        clips = page.saved['clips']
        self.assertEqual([c['t'] for c in clips], [3, 16, 30])
        # Moved, untouched and deleted.
        page.keep_sorted(dict(page.saved, clips=[dict(clips[0], t=4.5), clips[1]]))
        first.record(dict(first.saved, clips=[clip(name, 3, rating=1), clip(name, 16, rating=2), clip(name, 30, rating=3)]))
        self.assertEqual([(m['t'], m['rating'], len(m['edits'])) for m in library.view()['moments']], [(4.5, 4, 1), (16, 2, 1)])

    def test_change_many_moments(self):
        name = 'hdz_0016.mp4'
        self.edit('A', self.day, [clip(name, t) for t in (3, 16, 30)])
        marks = list(self.marks())
        flight = library.view()['flights'][0]['id']
        self.assertEqual(library.change_flights([flight], dict(places=['  Le  parc '])), [])
        library.change_moments(marks[:2], dict(places=['Forêt'], rating=5, energy=1, add=['Dive', 'gap'], remove=['Roll']))
        seen = self.marks()
        self.assertEqual([(m['places'], m['rating'], m['energy'], m['tags']) for m in seen.values()],
                         [(['Forêt'], 5, 1, ['Gap', 'Dive'])]*2+[(['Le parc'], 4, None, ['Gap'])])
        # Back to the place of the video, which it follows again.
        library.change_moments(marks[:1], dict(places=['le parc'], energy=None, label=' Fast '))
        library.change_flights([flight], dict(places=['Quai']))
        seen = self.marks()
        self.assertEqual([seen[m]['places'] for m in marks], [['Quai'], ['Forêt'], ['Quai']])
        self.assertEqual((seen[marks[0]]['label'], seen[marks[0]]['energy']), ('Fast', None))
        library.change_moments(marks[1:], dict(hide=True))
        self.assertEqual(list(self.marks()), marks[:1])
        for ids, change in ((marks[1:], dict(rating=3)), (marks[:1], dict(rating=6)), (marks[:1], dict(energy=True)),
                            (marks[:1], dict(places=['x'*61])), (['x'], dict(rating=3)), ([], dict(rating=3))):
            with self.assertRaises(ValueError):
                library.change_moments(ids, change)
        with self.assertRaises(ValueError):
            library.change_flights(['x'], dict(places=['x']))

    def test_places_are_tags(self):
        name = 'hdz_0016.mp4'
        self.edit('A', self.day, [clip(name, t) for t in (3, 16)])
        one, two = self.marks()
        flight = library.view()['flights'][0]['id']
        library.change_flights([flight], dict(join=['Forêt', 'Copenhague']))
        library.change_moments([one], dict(join=['forêt', 'Lac'], leave=['copenhague']))
        library.change_flights([flight], dict(join=['LAC']))
        seen = self.marks()
        self.assertEqual([seen[m]['places'] for m in (one, two)], [['Forêt', 'Lac'], ['Forêt', 'Copenhague', 'Lac']])
        self.assertEqual([seen[m]['ownPlaces'] for m in (one, two)], [True, False])
        # No place at all is a choice too. The places of the video come back with it.
        library.change_moments([one], dict(places=[]))
        self.assertEqual((self.marks()[one]['places'], self.marks()[one]['ownPlaces']), ([], True))
        library.change_moments([one], dict(places=['lac', 'copenhague', 'forêt']))
        self.assertFalse(self.marks()[one]['ownPlaces'])
        for bad in (dict(places='Quai'), dict(join=['']), dict(places=[str(n) for n in range(21)])):
            with self.assertRaises(ValueError):
                library.change_flights([flight], bad)

    def test_the_place_of_0_24_becomes_a_tag(self):
        self.edit('A', self.day, [clip('hdz_0016.mp4', 3)])
        library.change_moments(list(self.marks()), dict(rating=5))
        with library.database() as db:
            for table, text in (('flights', 'Forêt, Copenhague'), ('marks', 'Quai')):
                db.execute(f'ALTER TABLE {table} DROP COLUMN spots')
                db.execute(f'ALTER TABLE {table} ADD COLUMN place TEXT')
                db.execute(f'UPDATE {table} SET place=?', (text,))
        library.ready.clear()
        seen = library.view()
        self.assertEqual((seen['flights'][0]['places'], seen['moments'][0]['places']), (['Forêt', 'Copenhague'], ['Quai']))

    def test_energy_of_flights_nobody_opened(self):
        library.add_folder(self.dvr)
        library.update(app.find_ffmpeg())
        self.assertEqual(library.view()['flights'][0]['energy'], [])
        library.analyse(app.find_ffmpeg())
        library.analyst.join(60)
        energy = library.view()['flights'][0]['energy']
        self.assertEqual((len(energy), set(energy) <= {1, 2, 3, 4, 5}, library.energy['left']), (40, True, 0))

    def test_a_corrected_date_changes_nothing_else(self):
        name = 'hdz_0016.mp4'
        path = self.day/name
        project = self.edit('A', self.day, [clip(name, 3)], cutHistory=[dict(item=dict(name=name, start=2, end=4), exclude=True)])
        crash = library.crash_prefix(name, *library.filedates.stamp(path))+'-1.5'
        state = dict(project.saved, crashReviews={crash: 'ignored'})
        project.document.save(project, state, app.VERSION)
        stamp, first = project.source_id(name), path.stat()
        flight = library.identify(path)
        with patch('library.fingerprint', side_effect=AssertionError('Read again')):
            self.assertEqual(library.change_flights([flight], dict(day='2026-08-14')), [])
            library.scan(self.day)
        now = datetime.fromtimestamp(path.stat().st_mtime)
        self.assertEqual((now.date().isoformat(), now.time()),
                         ('2026-08-14', datetime.fromtimestamp(first.st_mtime).time()))
        seen = library.view()['flights'][0]
        self.assertTrue(seen['corrected'])
        self.assertEqual(datetime.fromtimestamp(seen['date']).date().isoformat(), '2026-08-14')
        # Twice, then in a program that starts again.
        library.change_flights([flight], dict(day='2026-08-15'))
        library.filedates.corrected.clear()
        library.ready.clear()
        opened = self.open(project)
        self.assertEqual((opened.source_id(name), opened.review_warning), (stamp, ''))
        self.assertEqual(len(opened.saved['cutHistory']), 1)
        self.assertEqual(library.flight_notes(opened.saved, name, *library.filedates.stamp(path))['crashes'], {'-1.5': 'ignored'})
        library.change_flights([flight], dict(day=None))
        self.assertEqual(path.stat().st_mtime_ns, first.st_mtime_ns)
        self.assertFalse(library.view()['flights'][0]['corrected'])
        for bad in ('1970-01-01', 'today', 5):
            with self.assertRaises(ValueError):
                library.change_flights([flight], dict(day=bad))
        path.unlink()
        self.assertEqual(library.change_flights([flight], dict(day='2026-08-14')), [name])

    def test_a_library_of_an_earlier_version(self):
        project = self.edit('A', self.day, [clip('hdz_0016.mp4', 3)])
        project.plans = dict(long=[dict(key='k', plan=dict(segments=[('hdz_0016.mp4', 60, 60)]))], shorts=[])
        project.document.save(project, project.saved, app.VERSION)
        with library.database() as db:
            for table in ('cuts', 'marks', 'dates'):
                db.execute(f'DROP TABLE {table}')
            for name in library.COLUMNS['flights']:
                db.execute(f'ALTER TABLE flights DROP COLUMN {name}')
        library.ready.clear()
        library.update(app.find_ffmpeg())
        seen = library.view()
        self.assertEqual([p['name'] for p in seen['moments'][0]['projects']], ['A'])
        self.assertAlmostEqual(seen['flights'][0]['date'], (self.day/'hdz_0016.mp4').stat().st_mtime, places=3)

    def test_analyses_are_shared(self):
        name = 'hdz_0016.mp4'
        project = self.edit('A', self.day, [clip(name, 3)])
        track = project.scan_motion(name)
        library.known.clear()
        shutil.rmtree(library.FOLDER/'analysis')
        with library.database() as db:
            db.execute('UPDATE flights SET levels=NULL')
        library.borrow_analyses()
        self.assertEqual(library.view()['moments'][0]['energy'], track.level(90))
        with patch('app.scan', side_effect=AssertionError('Analysed again')):
            self.assertEqual(self.sort().scan_motion(name).spans, track.spans)

    def test_a_flight_moves_to_another_session(self):
        library.add_folder(self.dvr)
        self.session('other', b'other')
        library.scan(self.dvr)
        flight = library.identify(self.day/'hdz_0016.mp4')
        library.change_flights([flight], dict(places=['Quai']))
        (self.day/'hdz_0016.mp4').rename(self.dvr/'other'/'moved.mp4')
        library.update(app.find_ffmpeg())
        self.assertEqual({f['name']: f['places'] for f in library.view()['flights']}, {'hdz_0016.mp4': [], 'moved.mp4': ['Quai']})

    def test_copies_are_shared(self):
        project = self.edit('A', self.day, [])
        index = project.index('hdz_0016.mp4')
        own = project.proxy_path(index, 2)
        own.write_bytes(b'copy')
        project.share_copies()
        self.assertFalse(own.exists())
        other = self.edit('B', self.day, [])
        self.assertTrue(other.has_copy('hdz_0016.mp4'))
        self.assertEqual(other.playable(index).read_bytes(), b'copy')
        with patch('trash.recycle', side_effect=lambda path: path.unlink()):
            shutil.copyfile(DEMO/'motion.mp4', self.day/'spare.mp4')
            other = self.server.projects[app.register(self.server, self.day).strip('/')]
            (self.day/'twin.mp4').write_bytes((self.day/'hdz_0016.mp4').read_bytes())
            library.scan(self.day)
            other.remove('hdz_0016.mp4')
            self.assertTrue(library.copy_place(library.identify(self.day/'twin.mp4')).is_file())
        self.assertNotIn(str(self.day/'hdz_0016.mp4'), [f['path'] for f in library.view()['flights']])

    def test_backup_comes_back(self):
        self.edit('A', self.day, [clip('hdz_0016.mp4', 3)])
        (self.root/'Documents').mkdir()
        library.back_up()
        store = library.FOLDER/'library.db'
        store.write_bytes(b'damaged'*999)
        library.ready.clear()
        self.assertEqual(len(library.view()['moments']), 1)
        self.assertTrue(store.with_name('damaged.db').is_file())

    def test_trouble_never_stops_an_edit(self):
        with patch('library.database', side_effect=sqlite3.OperationalError('locked')), self.assertLogs('fpvcut'):
            project = self.edit('A', self.day, [clip('hdz_0016.mp4', 3)])
            self.assertFalse(project.has_copy('hdz_0016.mp4'))
            project.document.save(project, project.saved, app.VERSION)
        self.assertEqual(len(read_document(project.document.path)[0]['clips']), 1)

    def test_pictures_and_previews(self):
        self.edit('A', self.day, [clip('hdz_0016.mp4', 3)])
        ffmpeg = app.find_ffmpeg()
        library.update(ffmpeg)
        moment = library.view()['moments'][0]
        self.assertAlmostEqual(library.view()['flights'][0]['seconds'], 52, delta=1)
        self.assertTrue((library.FOLDER/'pictures'/f"{moment['id']}.jpg").is_file())
        self.assertGreater(library.preview(ffmpeg, moment['id'], 1, 2).stat().st_size, 1000)
        self.assertEqual(library.home()['pictures'], [moment['id']])
        # The picture stays when the flight is away.
        shutil.rmtree(self.day)
        self.assertTrue(library.picture(ffmpeg, moment['id']).is_file())
        with self.assertRaisesRegex(ValueError, 'missing'):
            library.preview(ffmpeg, moment['id'], 1, 3)
        for bad in ('x', '../'+moment['id'], moment['id']+'/..'):
            with self.assertRaises(ValueError):
                library.picture(ffmpeg, bad)


if __name__ == '__main__':
    unittest.main()
