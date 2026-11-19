"""Offline contract for native Reco+ history proof, without Docker or users."""
from unittest import TestCase
from unittest.mock import patch

from ci_reco_native import run_history
from je_seerr import ExperienceError


class RecoHistoryTests(TestCase):
    def setUp(self):
        self.alice_id = '1' * 32
        self.bob_id = '2' * 32
        self.users = [(self.alice_id, 'alice-secret'), (self.bob_id, 'bob-secret')]
        self.movies = [f'{i:032x}' for i in range(1, 9)]
        self.mutations = []

    def api(self, path, token=None, data=None):
        if path.startswith('/RecoPlus/Preview?'):
            return 403, None
        raise AssertionError('Unexpected endpoint ' + path)

    def require(self, path, token=None, data=None, expected=(200,)):
        if path.startswith('/Library/VirtualFolders?'):
            self.assertEqual(token, 'admin-secret')
            self.mutations.append('library')
            return None
        if path.startswith('/Items?'):
            return {'Items': [{'Name': 'Reco Fixture ' + str(i), 'Id': uid}
                              for i, uid in enumerate(self.movies, start=1)]}
        if path.startswith('/UserPlayedItems/'):
            self.mutations.append(('played', token, path.rsplit('/', 1)[-1]))
            return None
        if path.startswith('/UserItems/') and path.endswith('/UserData'):
            uid = path.split('/')[2]
            own = self.movies[0] if token == 'alice-secret' else self.movies[-1]
            return {'Played': uid == own}
        if path == '/RecoPlus/Recompute':
            self.assertEqual(token, 'admin-secret')
            self.mutations.append('recompute')
            return None
        if path.startswith('/RecoPlus/Preview?'):
            self.assertEqual(token, 'admin-secret')
            return {'computedAt': '2026-11-19T00:00:00Z', 'items': []}
        raise AssertionError('Unexpected endpoint ' + path)

    def test_scanned_movies_do_not_mix_watch_history_and_recompute(self):
        with patch('ci_reco_native.require', side_effect=self.require), \
             patch('ci_reco_native.api', side_effect=self.api), \
             patch('ci_reco_native.time.sleep') as sleep:
            run_history('admin-secret', self.users)
        self.assertEqual(self.mutations, [
            'library', ('played', 'alice-secret', self.movies[0]),
            ('played', 'bob-secret', self.movies[-1]), 'recompute'])
        sleep.assert_not_called()

    def test_rejects_cross_profile_history_visibility(self):
        def leak(path, token=None, data=None):
            return 200, {'computedAt': 'leaked'}
        with patch('ci_reco_native.require', side_effect=self.require), \
             patch('ci_reco_native.api', side_effect=leak), \
             patch('ci_reco_native.time.sleep'):
            with self.assertRaisesRegex(ExperienceError, 'another profile'):
                run_history('admin-secret', self.users)

    def test_absent_media_refuses_unproven_recommendations(self):
        def no_movies(path, token=None, data=None, expected=(200,)):
            if path.startswith('/Library/VirtualFolders?'):
                return None
            return {'Items': []}
        with patch('ci_reco_native.require', side_effect=no_movies), \
             patch('ci_reco_native.time.sleep'):
            with self.assertRaisesRegex(ExperienceError, 'eight disposable'):
                run_history('admin-secret', self.users)
