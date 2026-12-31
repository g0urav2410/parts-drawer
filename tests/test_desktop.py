"""Which folder the app opens. No window is needed for these."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import desktop as D
import server as W


class Folders(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        for p in (mock.patch.object(D, "note_path", lambda: os.path.join(self.dir, "conf", "folder.txt")), mock.patch.object(D, "FROZEN", True)):
            p.start()
            self.addCleanup(p.stop)

    def folder(self, *names):
        path = os.path.join(self.dir, *names)
        os.makedirs(path, exist_ok=True)
        return path

    def pick(self, picked, now=None):
        view = mock.Mock()
        view.create_file_dialog.return_value = picked
        w = D.Window(view, None)
        with mock.patch.dict(sys.modules, {"webview": mock.MagicMock()}), mock.patch.object(D.threading, "Timer"):
            return w.change_folder(now or self.folder("now")), w.restart_with

    def test_first_start_uses_the_persons_own_folder(self):
        self.assertEqual(D.data_folder(), os.path.join(os.path.expanduser("~"), "Parts Drawer"))

    def test_picked_folder_is_remembered(self):
        D.remember(self.folder("Bauteile äöü"))
        self.assertEqual(D.data_folder(), os.path.join(self.dir, "Bauteile äöü"))

    def test_missing_folder_never_starts_empty(self):
        D.remember(os.path.join(self.dir, "unplugged"))
        with self.assertRaises(W.Problem):
            D.data_folder()

    def test_picking(self):
        old = self.folder("old")
        open(os.path.join(old, "parts.db"), "w").close()
        self.assertEqual(self.pick((old,)), (True, old))
        self.assertEqual(self.pick(None), (False, None))
        self.assertEqual(self.pick((old,), now=old), (False, None))
        empty = self.folder("empty")
        self.assertEqual(self.pick((empty,)), (True, empty))

    def test_picking_the_program_folder_finds_its_data(self):
        data = self.folder("program", "data")
        open(os.path.join(data, "parts.db"), "w").close()
        self.assertEqual(self.pick((os.path.join(self.dir, "program"),)), (True, data))

    def test_folder_with_other_files_is_refused(self):
        other = self.folder("photos")
        open(os.path.join(other, "cat.jpg"), "w").close()
        with self.assertRaises(W.Problem):
            self.pick((other,))


if __name__ == "__main__":
    unittest.main()
