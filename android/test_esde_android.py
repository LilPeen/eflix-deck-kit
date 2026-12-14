"""Cheap unit tests for esde-android.py's pure helpers: python3 -I android/test_esde_android.py (no device, no RomM)."""
import importlib.util, os, unittest, urllib.request

_spec = importlib.util.spec_from_file_location('esde_android', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'esde-android.py'))
E = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E)


class GamelistTest(unittest.TestCase):
    def test_escapes_and_unicode(self):
        rel = "Tom & Jerry's \"Big\" <Chase> Pokémon.gba"
        s, n = E.gamelist_merge('', {rel: {'name': 'Tom & Jerry <1>', 'desc': 'a & b', 'meta': {}, 'save': ''}})
        self.assertEqual(n, 1)
        self.assertIn('<path>./Tom &amp; Jerry\'s "Big" &lt;Chase&gt; Pokémon.gba</path>', s)
        self.assertIn('<name>Tom &amp; Jerry &lt;1&gt;</name>', s)
        # a second run finds the escaped entry and adds nothing
        s2, n2 = E.gamelist_merge(s, {rel: {'name': 'Tom & Jerry <1>', 'desc': 'a & b', 'meta': {}, 'save': ''}})
        self.assertEqual((n2, s2), (0, s))

    def test_game_with_attributes_not_duplicated(self):
        old = '<?xml version="1.0"?>\n<gameList>\n\t<game id="12" source="ScreenScraper.fr">\n\t\t<path>./A.sfc</path>\n\t\t<name>A</name>\n\t</game>\n</gameList>\n'
        s, n = E.gamelist_merge(old, {'A.sfc': {'name': 'A', 'desc': '', 'meta': {}, 'save': ''}})
        self.assertEqual(s.count('<path>./A.sfc</path>'), 1)
        self.assertEqual(n, 0)

    def test_save_line_replaced_not_stacked(self):
        g = {'A.sfc': {'name': 'A', 'desc': 'Story', 'meta': {}, 'save': 'one'}}
        s, _ = E.gamelist_merge('', g)
        g['A.sfc']['save'] = 'two'
        s, _ = E.gamelist_merge(s, g)
        self.assertIn('<desc>%stwo\n\nStory</desc>' % E.SAVE_MARK, s)
        self.assertNotIn('one', s)


class SettingsTest(unittest.TestCase):
    def test_rom_dir(self):
        self.assertEqual(E.rom_dir('<string name="ROMDirectory" value="/storage/AB12-34CD/R &amp; D/" />'), '/storage/AB12-34CD/R & D')
        self.assertEqual(E.rom_dir(''), E.SD + '/ROMs')
        self.assertEqual(E.rom_dir('<string name="ROMDirectory" value=" " />'), E.SD + '/ROMs')

    def test_coll_setting(self):
        x = '<config>\n<string name="CollectionSystemsCustom" value="Faves,R &amp; B" />\n</config>\n'
        y = E.coll_setting(x, 'On this Tablet')
        self.assertIn('value="On this Tablet,Faves,R &amp; B"', y)
        self.assertIsNone(E.coll_setting(y, 'On this Tablet'))
        self.assertIsNone(E.coll_setting(x, 'R & B'))
        z = E.coll_setting('<config>\n</config>\n', 'On this "Kid\'s" Tab')
        self.assertIn('value="On this &quot;Kid&#x27;s&quot; Tab" />\n</config>', z)

    def test_ra_settings(self):
        s = E.ra_settings('input_quit_gamepad_combo = "0"\nvideo_driver = "vulkan"\n', False)
        self.assertIn('input_quit_gamepad_combo = "4"', s)
        self.assertIn('savestate_auto_load = "true"', s)
        self.assertIn('video_driver = "vulkan"', s)
        self.assertEqual(E.ra_settings(s, True), s)
        # once done, a user's later "false" stays
        t = s.replace('savestate_auto_load = "true"', 'savestate_auto_load = "false"')
        self.assertEqual(E.ra_settings(t, '2026-12-01'), t)


class SavesTest(unittest.TestCase):
    def test_pick_saves_stays_in_core(self):
        R = E.RA_SAVES
        tree = [R + '/Gambatte/Tetris.srm', R + '/FCEUmm/Tetris.srm', R + '/Tetris.srm', R + '/Gambatte/Other.srm',
                R + '/Some Unknown Core/Tetris.srm']
        self.assertEqual(E.pick_saves(tree, 'Tetris.srm', 'gambatte'),
                         [R + '/Gambatte/Tetris.srm', R + '/Tetris.srm', R + '/Some Unknown Core/Tetris.srm'])
        self.assertEqual(E.pick_saves(tree, 'Tetris.srm', 'fceumm'),
                         [R + '/FCEUmm/Tetris.srm', R + '/Tetris.srm', R + '/Some Unknown Core/Tetris.srm'])

    def test_ts_utc(self):
        self.assertEqual(E.ts('2026-01-01T00:00:00Z'), 1767225600.0)
        self.assertEqual(E.ts('2026-01-01T00:00:00'), 1767225600.0)       # naive = UTC
        self.assertEqual(E.ts('2025-12-31T19:00:00-05:00'), 1767225600.0)
        self.assertEqual(E.ts(None), 0.0)


class RedirectTest(unittest.TestCase):
    def _redir(self, src, dst):
        req = urllib.request.Request(src, headers={'Authorization': 'Bearer x', 'User-Agent': 'u'})
        return E._SameHostAuth().redirect_request(req, None, 302, 'Found', {}, dst)

    def test_token_kept_on_same_host_dropped_elsewhere(self):
        self.assertIn('Authorization', self._redir('https://g.example/api/a', 'https://g.example/api/b').headers)
        new = self._redir('https://g.example/api/a', 'https://cdn.other.example/b')
        self.assertNotIn('authorization', {k.lower() for k in new.headers})
        self.assertNotIn('authorization', {k.lower() for k in self._redir('https://g.example/a', 'http://g.example/a').headers})


if __name__ == '__main__':
    unittest.main()
