"""The Windows window, checked without Windows. See also tools/windows/check.py."""
import json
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
            recent.remember(path, 'footage')
        recent.remember(self.folder/'5.fpv', 'moved')
        (self.folder/'6.fpv').unlink()
        self.assertEqual([p['name'] for p in recent.projects()], ['5', '7', '4', '3', '2'])
        recent.STORE.write_text(json.dumps([{'file': 1}]))
        self.assertEqual(recent.projects(), [])

    def test_only_a_known_footage_folder_is_not_confirmed(self):
        path, data = self.folder/'a.fpv', dict(sourceFolder=str(self.folder))
        with patch('app.pick', return_value=None) as pick:
            self.assertIsNone(app.footage(path, data))
            pick.assert_called_with('confirm', str(self.folder))
            recent.remember(path, self.folder)
            self.assertEqual(app.footage(path, data), self.folder)
            data['sourceFolder'] = str(self.folder/'elsewhere')
            app.footage(path, data)
            self.assertEqual(pick.call_count, 2)


if __name__ == '__main__':
    unittest.main()
