"""RETUBED.exe --play: gui.py playcheck (the rebuild page, the update page asked once a version, or the game at once),
gui.py set --play-past, and rl_play.py's RETUBED_UPDATE_AVAILABLE for the game. Made-up data and app folders only;
nothing is started and the network is never used.
    python -m unittest recomp.tests.test_play_check
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', 'release')))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..')))
import gui as G  # noqa: E402
import rl_play as RP  # noqa: E402

U = G.U


def put(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(doc if isinstance(doc, str) else json.dumps(doc))


class PlayCheckTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        t = self._td.name
        self.app, self.data = os.path.join(t, 'app'), os.path.join(t, 'recompdata')
        put(os.path.join(self.app, 'release.json'), {'version': '0.3.2', 'build_id': 'b32'})
        self.build('b32')
        for p in (mock.patch.object(G.FR, 'APP', self.app), mock.patch.object(U, 'spawn_check', lambda data: None)):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self._td.cleanup()

    def build(self, release_id):
        game = os.path.join(self.data, 'game')
        put(os.path.join(game, 'rl_build_stamp.json'), {'release_id': release_id})
        put(os.path.join(game, 'recomp_player.json'), {})

    def looks(self, on=True, **more):
        put(os.path.join(self.data, 'update', U.SETTINGS), dict({'check': on}, **more))

    def offer(self, version='0.3.3'):
        put(os.path.join(self.data, 'update', U.OFFER), {'version': version, 'build_id': 'x' + version})

    def decide(self):
        return G.play_decision(self.data)

    def run_gui(self, *argv):
        out = []
        with mock.patch.object(G, 'OUT', out):
            G.main(list(argv) + ['--data', self.data])
        return out[-1]

    def test_nothing_waiting_plays(self):
        self.assertEqual(self.decide(), (None, None))
        self.looks()
        self.assertEqual(self.decide(), (None, None))

    def test_offer_only_with_looks_on(self):
        self.offer()
        self.assertEqual(self.decide(), (None, None), 'no settings: never asked, never looked')
        self.looks(on=False)
        self.assertEqual(self.decide(), (None, None))
        self.looks()
        self.assertEqual(self.decide(), ('offer', '0.3.3'))

    def test_offer_of_this_version_or_older_plays(self):
        self.looks()
        self.offer('0.3.2')
        put(os.path.join(self.data, 'update', U.OFFER), {'version': '0.3.2', 'build_id': 'b32'})
        self.assertEqual(self.decide(), (None, None))
        self.offer('0.3.1')
        self.assertEqual(self.decide(), (None, None))

    def test_asked_once_a_version(self):
        self.looks()
        self.offer('0.3.3')
        self.assertEqual(self.run_gui('playcheck')['open'], 'offer')
        self.assertTrue(self.run_gui('set', '--play-past', '0.3.3')['ok'])
        self.assertEqual(self.decide(), (None, None))
        self.assertTrue(U.wanted(U.settings(self.data)), 'the look setting is left as it was')
        self.offer('0.3.4')
        self.assertEqual(self.decide(), ('offer', '0.3.4'), 'a newer one is asked again')

    def test_stale_first(self):
        self.build('b31')
        self.assertEqual(self.decide(), ('stale', None))
        self.looks(play_past='0.3.3')
        self.offer('0.3.3')
        self.assertEqual(self.run_gui('playcheck')['open'], 'stale')

    def test_damaged_files_play(self):
        put(os.path.join(self.data, 'update', U.SETTINGS), '{not json')
        put(os.path.join(self.data, 'update', U.OFFER), '{"version": ')
        self.assertEqual(self.decide(), (None, None))
        self.looks()
        put(os.path.join(self.data, 'update', U.OFFER), '[1, 2]')
        self.assertEqual(self.decide(), (None, None))
        put(os.path.join(self.data, 'game', 'rl_build_stamp.json'), '{broken')
        self.assertEqual(self.decide(), (None, None))
        with mock.patch.object(G, 'build_state', side_effect=OSError('no')):
            self.assertEqual(self.decide(), (None, None))

    def test_playcheck_starts_the_look_in_the_background(self):
        seen = []
        self.looks()
        with mock.patch.object(U, 'spawn_check', lambda data: seen.append(data)):
            r = self.run_gui('playcheck')
        self.assertTrue(r['ok'])
        self.assertIsNone(r['open'])
        self.assertEqual(seen, [self.data])

    def test_game_told_of_the_offer(self):
        env = {'RETUBED_UPDATE_AVAILABLE': 'stale'}
        with mock.patch('update.APP', self.app):
            self.assertIsNone(RP.update_env(self.data, env))
            self.assertNotIn(RP.UPDATE_ENV, env)
            self.looks(play_past='0.3.3')
            self.offer('0.3.3')
            self.assertEqual(RP.update_env(self.data, env), '0.3.3', 'told even after Play was pressed for it')
            self.assertEqual(env[RP.UPDATE_ENV], '0.3.3')
            env['RECOMPLAUNCHER'] = '1'
            self.assertIsNone(RP.update_env(self.data, env))
            self.assertNotIn(RP.UPDATE_ENV, env)


if __name__ == '__main__':
    unittest.main()
