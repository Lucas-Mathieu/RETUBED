"""recomp/release/steam_shortcut.py and gui.py steam: RETUBED as a non-Steam game in Steam's shortcuts.vdf.

Every Steam folder here is a made-up one in the test's own temporary folder: this PC's Steam is never read, written,
started, or closed.
    python -m unittest recomp.tests.test_steam_shortcut
"""
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', 'release')))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..')))
import steam_shortcut as SS  # noqa: E402

M, S, I = SS.T_MAP, SS.T_STR, SS.T_INT
ACCOUNT = '12345678'


def entry(n, name, exe, extra=()):
    return [M, str(n).encode(), [[I, b'appid', -12345 - n], [S, b'AppName', name.encode('utf-8')],
                                  [S, b'Exe', exe.encode('utf-8')], [S, b'StartDir', b'"C:\\Games\\"'],
                                  [I, b'OpenVR', 0], [M, b'tags', [[S, b'0', b'favorite']]]] + list(extra)]


def sample():
    return [[M, b'shortcuts', [
        entry(0, 'Some Game', '"C:\\Games\\some.exe"'),
        entry(1, 'Spiel für Größe 日本語', '"D:\\Spiele\\ö.exe"', [[SS.T_U64, b'big', b'\x01\x02\x03\x04\x05\x06\x07\x08']]),
        entry(2, 'Emulator', 'C:\\Emu\\emu.exe'),
    ]]]


class FormatTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = self._td.name
        self.path = os.path.join(self.tmp, 'config', SS.FILE)
        self.top = os.path.join(self.tmp, 'RETUBED folder')
        os.makedirs(os.path.dirname(self.path))

    def tearDown(self):
        self._td.cleanup()

    def put(self, root):
        with open(self.path, 'wb') as f:
            f.write(SS.dump(root))

    def blob(self, path=None):
        with open(path or self.path, 'rb') as f:
            return f.read()

    def ours(self, root):
        return [v for t, _k, v in SS.entries(root) if SS.same_exe(SS.text(SS.get(v, 'exe')), SS.fields(self.top)[0])]

    def test_round_trip_byte_for_byte(self):
        blob = SS.dump(sample())
        self.assertEqual(blob[:11], b'\x00shortcuts\x00')
        self.assertTrue(blob.endswith(b'\x08\x08'))
        self.assertEqual(SS.parse(blob), sample())
        self.assertEqual(SS.dump(SS.parse(blob)), blob)

    def test_add_keeps_the_others(self):
        self.put(sample())
        self.assertEqual(SS.write_entry(self.path, self.top), 'added')
        root = SS.parse(self.blob())
        items = SS.entries(root)
        self.assertEqual(items[:3], SS.entries(sample()))
        self.assertEqual(items[3][1], b'3')
        new = items[3][2]
        exe, start = SS.fields(self.top)
        self.assertEqual(SS.text(SS.get(new, 'AppName')), 'RETUBED')
        self.assertEqual(SS.text(SS.get(new, 'Exe')), exe)
        self.assertTrue(exe.startswith('"') and exe.endswith('RETUBED.exe"'))
        self.assertEqual(SS.text(SS.get(new, 'StartDir')), start)
        self.assertEqual(SS.text(SS.get(new, 'LaunchOptions')), '--play')
        self.assertEqual(SS.get(new, 'OpenVR'), 1)
        self.assertEqual(SS.get(new, 'appid'), SS.shortcut_id(exe, 'RETUBED'))
        self.assertLess(SS.get(new, 'appid'), 0, 'the top bit is set')

    def test_update_in_place_never_twice(self):
        root = sample()
        exe = SS.fields(self.top)[0]
        # RETUBED there already, written by hand: other case, no quotes, old options, the player's own tag
        SS.entries(root).insert(1, [M, b'7', [[S, b'appname', b'My RETUBED'], [S, b'exe', exe.strip('"').upper().encode()],
                                             [S, b'LaunchOptions', b'--desktop'], [I, b'OpenVR', 0],
                                             [M, b'tags', [[S, b'0', b'VR']]]]])
        self.put(root)
        self.assertEqual(SS.write_entry(self.path, self.top), 'updated')
        self.assertEqual(SS.write_entry(self.path, self.top), 'updated')
        got = SS.parse(self.blob())
        mine = self.ours(got)
        self.assertEqual(len(mine), 1)
        self.assertEqual(len(SS.entries(got)), 4)
        self.assertEqual(SS.text(SS.get(mine[0], 'LaunchOptions')), '--play')
        self.assertEqual(SS.get(mine[0], 'OpenVR'), 1)
        self.assertEqual(SS.get(mine[0], 'tags'), [[S, b'0', b'VR']])
        self.assertEqual([k for _t, k, _v in mine[0]][:2], [b'appname', b'exe'], 'its keys stay as they were written')

    def test_start_folder_as_steam_writes_it(self):
        exe, start = SS.fields(self.top)
        self.assertFalse(start.startswith('"'))
        self.assertTrue(start.endswith(os.sep))
        for had, want in (('"' + start + '"', '"' + start + '"'),                        # its own form, same folder
                          (self.top, self.top),
                          ('"C:\\Old folder\\"', start)):                               # another folder: ours
            root = [[M, b'shortcuts', [[M, b'0', [[S, b'Exe', exe.encode()], [S, b'StartDir', had.encode()]]]]]]
            self.put(root)
            SS.write_entry(self.path, self.top)
            self.assertEqual(SS.text(SS.get(self.ours(SS.parse(self.blob()))[0], 'StartDir')), want)

    def test_backup_made_once(self):
        self.put(sample())
        first = self.blob()
        SS.write_entry(self.path, self.top)
        backup = os.path.join(os.path.dirname(self.path), SS.BACKUP)
        self.assertEqual(self.blob(backup), first)
        self.put(sample()[:0] + [[M, b'shortcuts', []]])
        SS.write_entry(self.path, self.top)
        self.assertEqual(self.blob(backup), first, 'the backup is of the file before the first change only')
        self.assertFalse([n for n in os.listdir(os.path.dirname(self.path)) if n.endswith('tmp')])

    def test_missing_file_created(self):
        self.assertEqual(SS.write_entry(self.path, self.top), 'added')
        root = SS.parse(self.blob())
        self.assertEqual(len(SS.entries(root)), 1)
        self.assertEqual(SS.entries(root)[0][1], b'0')
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.path), SS.BACKUP)))

    def test_damaged_refused_without_writing(self):
        good = SS.dump(sample())
        for bad in (good[:-7], good + b'x', b'\x00shortcuts\x00\x09x\x00', b'\x01'):
            with open(self.path, 'wb') as f:
                f.write(bad)
            with self.assertRaises(SS.Damaged):
                SS.write_entry(self.path, self.top)
            self.assertEqual(self.blob(), bad)
            self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.path), SS.BACKUP)))


class FakeSteam:
    """the process side of a made-up Steam: running or not, what was started, closing when asked"""

    def __init__(self, running, closes=True):
        self.up, self.closes, self.started, self.t = running, closes, [], 0.0

    def is_running(self):
        return self.up

    def start(self, cmd):
        self.started.append(cmd)
        if cmd[1:] == ['-shutdown'] and self.closes:
            self.up = False
        elif cmd[1:] == []:
            self.up = True

    def sleep(self, s):
        self.t += s

    def clock(self):
        return self.t


class SteamFolder(unittest.TestCase):
    """a made-up Steam folder: two users, the most recent one ACCOUNT"""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = os.path.join(self._td.name, 'Steam')
        self.top = os.path.join(self._td.name, 'RETUBED')
        sid = str(int(ACCOUNT) + SS.STEAM_ID_BASE)
        for acc in (ACCOUNT, '999'):
            os.makedirs(os.path.join(self.root, 'userdata', acc, 'config'))
        os.makedirs(os.path.join(self.root, 'config'))
        with open(os.path.join(self.root, 'config', 'loginusers.vdf'), 'w', encoding='utf-8') as f:
            f.write('"users"\n{\n\t"76561197960266727"\n\t{\n\t\t"AccountName"\t\t"other"\n\t\t"MostRecent"\t\t"0"\n\t}\n'
                    f'\t"{sid}"\n\t{{\n\t\t"AccountName"\t\t"me"\n\t\t"MostRecent"\t\t"1"\n\t}}\n}}\n')

    def tearDown(self):
        self._td.cleanup()

    def steam(self, fake):
        return SS.Steam(self.root, fake.is_running, fake.start, fake.sleep, fake.clock)


class SteamTests(SteamFolder):
    def test_most_recent_user_only(self):
        self.assertEqual(SS.user_ids(self.root), [ACCOUNT])
        os.remove(os.path.join(self.root, 'config', 'loginusers.vdf'))
        self.assertEqual(SS.user_ids(self.root), [ACCOUNT, '999'])

    def test_add_while_closed(self):
        fake = FakeSteam(False)
        s = self.steam(fake)
        self.assertEqual(s.state(self.top), {'found': True, 'added': False, 'running': False})
        self.assertEqual(s.add(self.top), {'how': ['added'], 'restarted': False})
        self.assertEqual(fake.started, [])
        self.assertTrue(s.state(self.top)['added'])
        self.assertFalse(os.path.exists(os.path.join(self.root, 'userdata', '999', 'config', SS.FILE)))

    def test_running_refused_then_restarted(self):
        fake = FakeSteam(True)
        s = self.steam(fake)
        with self.assertRaises(SS.SteamRunning):
            s.add(self.top)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'userdata', ACCOUNT, 'config', SS.FILE)))
        self.assertEqual(s.add(self.top, restart=True)['restarted'], True)
        exe = os.path.join(self.root, 'steam.exe')
        self.assertEqual(fake.started, [[exe, '-shutdown'], [exe]])
        self.assertTrue(s.state(self.top)['added'])

    def test_not_closing_changes_nothing(self):
        fake = FakeSteam(True, closes=False)
        with self.assertRaises(SS.NotClosed):
            self.steam(fake).add(self.top, restart=True)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'userdata', ACCOUNT, 'config', SS.FILE)))
        self.assertEqual(len(fake.started), 1, 'asked to close, never started again or ended')

    def test_damaged_before_closing(self):
        p = os.path.join(self.root, 'userdata', ACCOUNT, 'config', SS.FILE)
        with open(p, 'wb') as f:
            f.write(b'\x00shortcuts\x00\x00')
        fake = FakeSteam(True)
        with self.assertRaises(SS.Damaged) as e:
            self.steam(fake).add(self.top, restart=True)
        self.assertEqual(str(e.exception), p)
        self.assertEqual(fake.started, [])

    def test_no_steam(self):
        self.assertEqual(SS.Steam(None).state(self.top), {'found': False, 'added': False, 'running': False})


class GuiSteamTests(SteamFolder):
    """gui.py steam add|skip and the "steam" block of status, on the made-up Steam"""

    def run_gui(self, fake, *argv):
        import gui as G
        out = []
        data = os.path.join(self._td.name, 'data')
        with mock.patch.object(G, 'OUT', out), mock.patch.object(G, 'STEAM', self.steam(fake)), \
                mock.patch.object(G.FR, 'TOP', self.top):
            G.main(list(argv) + ['--data', data])
            return out[-1], G.steam_view(data, self.steam(fake))

    def test_gui_add_skip_and_running(self):
        res, view = self.run_gui(FakeSteam(True), 'steam', 'add')
        self.assertFalse(res['ok'])
        self.assertTrue(res['running'])
        self.assertTrue(view['asked'])
        self.assertFalse(view['added'])
        res, view = self.run_gui(FakeSteam(False), 'steam', 'add')
        self.assertTrue(res['ok'])
        self.assertTrue(res['steam']['added'] and view['added'])

    def test_gui_skip(self):
        res, view = self.run_gui(FakeSteam(False), 'steam', 'skip')
        self.assertTrue(res['ok'])
        self.assertTrue(view['asked'])
        self.assertFalse(view['added'])

    def test_tests_never_see_the_real_steam(self):
        import gui as G
        with mock.patch.object(G, 'OUT', []):
            self.assertIsNone(G.steam_here().root)


if __name__ == '__main__':
    unittest.main()
