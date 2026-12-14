"""decksync unit tests (python3 -m pytest lib/test_decksync.py). No RomM, no Deck needed."""
import importlib.util, os, unittest

spec = importlib.util.spec_from_file_location('decksync', os.path.join(os.path.dirname(__file__), 'decksync.py'))
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


class RemoteMovedTest(unittest.TestCase):
    """RomM 5.5 replaces '<rom>.srm' in place: same id, new bytes (2026-12-14 chain test)."""
    files = {'/x/Game.srm': b'mine'}

    def test_new_id(self):
        self.assertTrue(ds.remote_moved({'id': 2, 'content_hash': 'a'}, {'remote_id': 1}, self.files, 'ra'))

    def test_same_id_new_bytes_with_recorded_hash(self):
        rec = {'remote_id': 1, 'remote_hash': 'old', 'local': ds.set_hash(self.files)}
        self.assertTrue(ds.remote_moved({'id': 1, 'content_hash': 'new'}, rec, self.files, 'ra'))
        self.assertFalse(ds.remote_moved({'id': 1, 'content_hash': 'old'}, rec, self.files, 'ra'))

    def test_older_record_without_hash(self):
        rec = {'remote_id': 1, 'local': ds.set_hash(self.files)}
        same = ds.md5(b'mine')
        self.assertFalse(ds.remote_moved({'id': 1, 'content_hash': same}, rec, self.files, 'raw'))
        self.assertTrue(ds.remote_moved({'id': 1, 'content_hash': 'other'}, rec, self.files, 'raw'))
        # local changed too: can't tell from an old record, the id rule decides (no false pull)
        self.assertFalse(ds.remote_moved({'id': 1, 'content_hash': 'other'}, rec, {'/x/Game.srm': b'new'}, 'raw'))

    def test_no_remote(self):
        self.assertFalse(ds.remote_moved(None, {}, self.files, 'ra'))


if __name__ == '__main__':
    unittest.main()
