"""Edits made of moments picked in the library, over several sessions."""
import json
import shutil
from unittest.mock import patch

import app
import exports
import library
import ties
from project_files import Document, read_document
from tests.test_library import DEMO, Library, clip

NAME = 'hdz_0016.mp4'


class Edits(Library):
    """Two sessions. The tests of the library itself run in their own file."""
    def setUp(self):
        super().setUp()
        self.forest = self.session('27_12/videos', b'forest')
        (self.forest/'timing.m4a').rename(self.forest.parent/'whoop.m4a')
        library.add_folder(self.dvr)
        library.scan(self.dvr)
        self.keep(self.day, [clip(NAME, t, mark=f'a{t}') for t in (3, 16)])
        self.keep(self.forest, [clip(NAME, t, mark=f'b{t}') for t in (16, 29, 42)])

    def keep(self, folder, clips):
        page = self.server.projects[app.open_session(self.server, dict(session=str(folder))).strip('/')]
        page.keep_sorted(dict(page.saved, clips=clips))

    def send(self, **data):
        return self.server.projects[app.send(self.server, data).strip('/')]

    def create(self, project, name='Best of', **more):
        state = dict(project.start, music='25_12/timing.m4a', beats=[dict(t=t) for t in (2, 8, 14)], **more)
        project.document = Document.create(self.root, name, project, state, app.VERSION)
        project.record(state)
        return state


class Sending(Edits):
    def test_moments_of_two_sessions_in_one_edit(self):
        project = self.send(key=['a3', 'b16'], filler=['b29', 'a3'])
        self.assertEqual({(c['mark'], c['name'], c['role']) for c in project.start['clips']},
                         {('a3', '25_12/'+NAME, 'key'), ('b16', '27_12/'+NAME, 'key'), ('b29', '27_12/'+NAME, 'filler')})
        # The music of a session comes along, also from above a plain "videos" folder.
        self.assertEqual({m['name'] for m in project.media if m['kind'] == 'audio'}, {'25_12/timing.m4a', '27_12/whoop.m4a'})
        state = self.create(project)
        self.assertEqual(project.root, self.root/'Best of')
        saved = json.loads(project.document.path.read_text(encoding='utf-8'))
        self.assertTrue(saved['picked'])
        # The footage of other folders does not become a session of this one, nor takes its name.
        seen = library.view()
        self.assertEqual([s['name'] for s in seen['sessions']], ['FPV / 25_12', 'FPV / 27_12'])
        self.assertEqual({m['mark'] for m in seen['moments'] if m['edits'] or m['projects']}, {'a3', 'b16', 'b29'})
        # Music dropped beside the project is found, a video there is not footage.
        shutil.copyfile(DEMO/'timing.m4a', project.root/'new.m4a')
        shutil.copyfile(DEMO/'motion.mp4', project.root/'film.mp4')
        self.assertIn('new.m4a', {m['name'] for m in project.refresh_music()})
        # Sent again, a moment only changes its role. The same flight keeps its name.
        app.send(self.server, dict(edit=next(k for k, p in self.server.projects.items() if p is project), key=['b42'], filler=['b16']))
        self.assertEqual({(c['mark'], c['role'], c['name']) for c in project.incoming['clips']},
                         {('b42', 'key', '27_12/'+NAME), ('b16', 'filler', '27_12/'+NAME)})
        opened = self.open(project)
        self.assertEqual({c['mark']: c['name'] for c in opened.saved['clips']}, {c['mark']: c['name'] for c in state['clips']})
        self.assertNotIn('film.mp4', opened.paths)
        self.assertEqual(library.read_project(project.document.path), None)
        self.assertEqual(len([m for m in library.view()['moments'] if m['edits'] or m['projects']]), 3)

    def test_an_edit_follows_its_flights(self):
        project = self.send(key=['a3', 'b16'])
        self.create(project)
        new = self.root/'Elsewhere'
        shutil.move(self.forest, new)
        (new/NAME).rename(new/'garden.mp4')
        library.scan(new)
        with patch('app.pick') as pick:
            opened = self.open(project)
        pick.assert_not_called()
        self.assertEqual(opened.paths['27_12/'+NAME], new/'garden.mp4')
        # Unknown for now: ask once, and find it by its content.
        far = self.root/'Far'
        shutil.move(new, far)
        with patch('app.pick', return_value=far):
            opened = self.open(project)
        self.assertEqual(opened.paths['27_12/'+NAME], far/'garden.mp4')
        shutil.move(far, self.root/'Gone')
        with patch('app.pick', return_value=None):
            self.assertIsNone(app.open_document(self.server, project.document.path))
        with self.assertRaisesRegex(ValueError, 'missing'):
            self.send(key=['b16'])
        # The project folder may move too.
        shutil.move(self.root/'Gone', far)
        library.scan(far)
        shutil.move(project.document.directory, self.root/'Moved')
        url = app.open_document(self.server, self.root/'Moved'/'Best of.fpv')
        self.assertEqual(self.server.projects[url.strip('/')].root, self.root/'Moved')

    def test_a_folder_edit_takes_moments_from_elsewhere(self):
        project = self.edit('A', self.day, [clip(NAME, 3)])
        token = next(k for k, p in self.server.projects.items() if p is project)
        app.send(self.server, dict(edit=token, key=['b16', 'a16']))
        names = {c['mark']: c['name'] for c in project.incoming['clips']}
        self.assertEqual(names, {'b16': '27_12/'+NAME, 'a16': NAME})
        state = dict(project.saved, clips=project.saved['clips']+project.incoming['clips'])
        project.document.save(project, state, app.VERSION)
        project.record(state)
        opened = self.open(project)
        self.assertEqual(({c['name'] for c in opened.saved['clips']}, opened.picked), ({NAME, '27_12/'+NAME}, False))
        # Its own folder moves, the other one stays.
        shutil.move(self.day, self.root/'New')
        library.scan(self.root/'New')
        opened = self.open(project)
        self.assertEqual((opened.root, opened.paths['27_12/'+NAME]), (self.root/'New', self.forest/NAME))

    def test_wrong_choices(self):
        for data in ({}, dict(key=['x']), dict(key='a3'), dict(key=['a3'], edit='/x/'), dict(flights=['x'])):
            with self.assertRaises(ValueError):
                app.send(self.server, data)
        for sources in ([], {'a.mp4': 'x'}, {'a.mp4': dict(path='a.mp4')}, {'a.txt': dict(path=str(self.root/'a.txt'))}):
            with self.assertRaises(ValueError):
                library.sources_of(dict(sources=sources))

    def test_passages_only_from_chosen_flights(self):
        project = self.send(key=['a3'], filler=['b16'])
        data = dict(project.start, allFlights=True)
        self.assertEqual(project.scope(data), (['25_12/'+NAME, '27_12/'+NAME], {'27_12/'+NAME}))
        project = self.send(key=['a3'], filler=['b16'], flights=[library.identify(self.forest/NAME)])
        self.assertEqual(project.scope(data)[1], set())
        self.assertEqual(project.scope(dict(data, allFlights=False))[1], {'27_12/'+NAME})


class Planning(Edits):
    def test_key_moments_go_first(self):
        project = self.send(key=['a3', 'a16'], filler=['b16', 'b29', 'b42'])
        state = self.create(project)
        for c in state['clips']:
            c['rating'] = 3 if c['role'] == 'key' else 5
        two = dict(state, beats=[dict(t=2), dict(t=9)])
        plan = project.plan(two)
        self.assertEqual({state['clips'][p['clip']]['role'] for p in plan['pairs']}, {'key'})
        # Chosen filler takes the gap before any passage that FPV Cut finds.
        used = [state['clips'][i]['role'] for i in plan['order'] if i is not None]
        self.assertIn('filler', used)
        self.assertEqual({state['clips'][p['clip']]['role'] for p in project.plan(state)['pairs']}, {'key', 'filler'})
        # A flight that only gave a filler moment gives no other passage.
        for segments, order in [(plan['segments'], plan['order'])]:
            self.assertFalse([s for s, i in zip(segments, order) if i is None and s[0].startswith('27_12')])
        options = dict(count=2, duration=8, structure='impact')
        batch = project.plan_shorts(dict(state, shortOptions=options))
        self.assertEqual([state['clips'][p['opening']]['role'] for p in batch['plans']], ['key', 'key'])

    def test_the_clip_in_the_fewest_projects_wins_a_tie(self):
        self.create(self.send(key=['a3']), 'First')
        with library.database() as db:
            db.execute('INSERT INTO cuts SELECT project,flight,0,10 FROM moments')
        clips = self.send(key=['a3', 'a16']).start['clips']
        self.assertEqual([c['uses'] for c in clips], [1, 0])
        self.assertEqual(ties.ranks(clips), [1, 0])
        # The count stays as it was when the moment came into the edit.
        clips = [dict(c, t=t) for c, t in zip(clips, (3, 3))]
        self.assertEqual(ties.ranks(clips, draw=7), [1, 0])
        start = self.server.projects[app.register(self.server, self.day).strip('/')].start
        self.assertEqual([c['uses'] for c in start['clips']], [1, 0])


class Pages(Edits):
    def test_all_edits_and_their_exports(self):
        project = self.send(key=['a3', 'b16'])
        self.create(project)
        self.edit('A', self.day, [])
        folder = project.root
        (folder/'Exports').mkdir()
        (folder/'Shorts').mkdir()
        for name in ('Exports/Best of.mp4', 'Shorts/Best of_01.mp4', 'Shorts/Best of_02.mp4'):
            shutil.copyfile(DEMO/'motion.mp4', folder/name)
        (folder/'Shorts'/'Best of_01_cover.jpg').write_bytes(b'cover')
        seen = library.edits()
        found = {e['name']: (e['moments'], e['exports'], len(e['sessions']), bool(e['picture'])) for e in seen['edits']}
        self.assertEqual(found, {'Best of': (2, 3, 2, True), 'A': (0, 0, 0, False)})
        films = {f['name']: f for f in seen['exports']}
        self.assertEqual({f['kind'] for f in films.values()}, {'Full edit', 'Short'})
        store = self.root/'posters'
        self.assertEqual(exports.picture(project.ffmpeg, films['Best of_01']['id'], store).name, 'Best of_01_cover.jpg')
        self.assertGreater(exports.picture(project.ffmpeg, films['Best of_02']['id'], store).stat().st_size, 500)
        (folder/'Shorts'/'Best of_02.mp4').unlink()
        with self.assertRaises(ValueError):
            exports.path(films['Best of_02']['id'])
        with self.assertRaises(ValueError):
            exports.path('0'*32)

    def test_duplicate(self):
        project = self.send(key=['a3', 'b16'])
        state = self.create(project)
        shutil.copyfile(DEMO/'timing.m4a', project.root/'own.m4a')
        (project.root/'Exports').mkdir()
        raw = project.document.path.read_bytes()
        files = [Document.duplicate(project.document.path) for _ in range(2)]
        self.assertEqual([f.stem for f in files], ['Best of copy', 'Best of copy 2'])
        self.assertEqual(project.document.path.read_bytes(), raw)
        self.assertEqual({p.name for p in files[0].parent.iterdir()}, {'.fpv-cut', 'Best of copy.fpv'})
        opened = self.server.projects[app.open_document(self.server, files[0]).strip('/')]
        self.assertEqual(len(opened.saved['clips']), len(state['clips']))
        self.assertEqual(opened.paths['own.m4a'], project.root/'own.m4a')
        self.assertEqual(read_document(files[0])[0]['projectName'], 'Best of copy')


# Only the tests written here.
for name in [n for n in dir(Library) if n.startswith('test')]:
    setattr(Edits, name, None)
del Library, Edits
