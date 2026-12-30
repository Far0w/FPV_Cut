"""The Windows window, checked without Windows. See also tools/windows/check.py."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'fpvcut'))
import app
import recent
from desktop import Desktop


class Closing(unittest.TestCase):
    def setUp(self):
        self.window = MagicMock()
        self.desktop = Desktop(self.window)

    def test_closes_at_once_when_nothing_is_lost(self):
        self.desktop.update(dict(title='Flight', dirty=False, busy=False))
        self.assertTrue(self.desktop.closing())
        self.window.set_title.assert_called_with('Flight')

    def test_asks_the_page_first(self):
        for state in (dict(dirty=True), dict(busy=True)):
            self.desktop.update(state)
            with patch('desktop.threading.Thread') as thread:
                self.assertFalse(self.desktop.closing())
            thread.assert_called_once()
        with patch('desktop.threading.Timer') as timer:
            self.desktop.update(dict(dirty=True, quit=True))
        self.assertIs(timer.call_args.args[1], self.window.destroy)
        self.assertTrue(self.desktop.closing())

    def test_a_page_that_does_not_answer_cannot_block_closing(self):
        self.window.evaluate_js.side_effect = RuntimeError
        with patch.object(self.desktop, 'confirm', return_value=6), self.assertLogs('fpvcut'):
            self.desktop.ask()
        self.window.destroy.assert_called_once()


class Recent(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        store = patch.object(recent, 'STORE', self.folder/'store'/'recent.json')
        store.start()
        self.addCleanup(store.stop)

    def test_last_first_without_missing_files(self):
        for i in range(8):
            path = self.folder/f'{i}.fpv'
            path.touch()
            recent.remember(path)
        recent.remember(self.folder/'5.fpv')
        (self.folder/'6.fpv').unlink()
        self.assertEqual([p['name'] for p in recent.projects()], ['5', '7', '4', '3', '2'])
        recent.STORE.write_text(json.dumps([{'file': 1}]))
        self.assertEqual(recent.projects(), [])


class Footage(Recent):
    def setUp(self):
        super().setUp()
        self.server = type('Server', (), dict(cache=self.folder, projects={}))()
        self.footage = self.folder/'footage'
        shutil.copytree(app.DEMOS/'shorts-demo', self.footage)
        state = dict(mode='adaptive', music='timing.m4a', beats=[dict(t=2)], clips=[dict(name='motion.mp4', t=3)])
        first = self.project(app.register(self.server, self.footage))
        self.path = app.Document.create(self.folder, 'Flight', first, state, app.VERSION).path

    def project(self, url):
        return self.server.projects[url.strip('/')]

    def test_opens_with_the_saved_folder_without_asking(self):
        with patch('app.pick') as pick:
            project = self.project(app.open_document(self.server, self.path))
        pick.assert_not_called()
        self.assertEqual((project.root, project.moved), (self.footage, False))
        self.assertEqual(recent.files(), [str(self.path)])

    def test_an_old_json_is_not_listed_before_its_first_save(self):
        old = self.path.with_suffix('.json')
        self.path.rename(old)
        # Versions before 0.26 kept it in the list.
        recent.STORE.parent.mkdir(exist_ok=True)
        recent.STORE.write_text(json.dumps([dict(file=str(old))]))
        self.assertEqual(recent.projects(), [])
        project = self.project(app.open_document(self.server, old))
        self.assertEqual(recent.files(), [])
        project.document.save(project, project.saved, app.VERSION)
        recent.remember(project.document.path)
        self.assertEqual([p['file'] for p in recent.projects()], [str(self.path)])
        self.assertTrue(old.is_file())

    def test_asks_only_when_the_folder_no_longer_works(self):
        moved = self.folder/'elsewhere'
        self.footage.rename(moved)
        with patch('app.pick', return_value=None) as pick:
            self.assertIsNone(app.open_document(self.server, self.path))
            self.assertIn(str(self.footage), pick.call_args.args[1])
            self.footage.mkdir()            # There, but empty.
            pick.return_value = moved
            project = self.project(app.open_document(self.server, self.path))
        self.assertEqual((project.root, project.moved), (moved, True))
        project.document.save(project, project.saved, app.VERSION)
        with patch('app.pick') as pick:
            app.open_document(self.server, self.path)
        pick.assert_not_called()

    def test_another_folder_from_setup_keeps_the_edit(self):
        project = self.project(app.open_document(self.server, self.path))
        other = self.folder/'other'
        shutil.copytree(self.footage, other)
        state = dict(project.saved, clips=[dict(name='motion.mp4', t=9)])
        with patch('app.pick', return_value=other) as pick:
            changed = self.project(app.change_source(self.server, project, state))
            self.assertEqual((changed.root, changed.moved, changed.saved['clips'][0]['t']), (other, True, 9))
            self.assertIsNone(app.change_source(self.server, changed, state))
            (other/'motion.mp4').rename(other/'renamed.mp4')
            pick.return_value = other
            with self.assertRaisesRegex(ValueError, 'Missing footage'):
                app.change_source(self.server, project, state)


if __name__ == '__main__':
    unittest.main()
