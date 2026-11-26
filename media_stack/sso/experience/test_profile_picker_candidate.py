import re
import unittest

from profile_picker_candidate import ProfilePicker
from browser_profile_session_candidate import ProfileSessionDenied
from test_browser_profile_session_candidate import Fake, H1, H2, PA, PB, A, B

ROOT = '/api/hassio_ingress/fixture'
PC = 'p-' + 'c' * 24


class PickerTests(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.profiles = [
            {'key': PA, 'name': 'Alice', 'created_by': H1, 'id': A},
            {'key': PB, 'name': '<Child>', 'created_by': H1, 'id': B},
            {'key': PC, 'name': 'Foreign', 'created_by': H2, 'id': 'c' * 32},
        ]
        self.nonces = {}
        self.counter = 0
        def issue(owner):
            self.counter += 1
            token = str(self.counter).zfill(43)
            self.nonces[token] = owner
            return token
        def consume(token, owner):
            if self.nonces.get(token) != owner:
                return False
            del self.nonces[token]
            return True
        self.picker = ProfilePicker(
            sessions=self.fake.session, list_profiles=lambda: self.profiles,
            issue_open_csrf=issue, consume_open_csrf=consume)

    def csrf(self, html):
        return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    def open(self):
        html = self.picker.render(H1, ROOT)
        return self.picker.select(H1, ROOT, {'csrf': self.csrf(html), 'profile': PA},
                                  same_origin=True)

    def test_owned_cards_escape_and_no_native_ids(self):
        html = self.picker.render(H1, ROOT)
        self.assertIn("Who's watching?", html)
        self.assertIn('Alice', html)
        self.assertIn('&lt;Child&gt;', html)
        self.assertNotIn('<Child>', html)
        for secret in ('Foreign', PC, A, B, H1):
            self.assertNotIn(secret, html)
        self.assertIn('action="' + ROOT + '/jellyfin/profiles"', html)

    def test_open_only_once_and_scope(self):
        html = self.picker.render(H1, ROOT)
        fields = {'csrf': self.csrf(html), 'profile': PA}
        selection = self.picker.select(H1, ROOT, fields, same_origin=True)
        self.assertEqual(selection.location, ROOT + '/jellyfin/_profile_route/' + selection.route_nonce + '/1/web/index.html')
        self.assertNotIn(selection.session_cookie, selection.location)
        self.assertNotIn('private-native-token-', repr(selection))
        self.assertNotIn(A, repr(selection))
        with self.assertRaises(ProfileSessionDenied):
            self.picker.select(H1, ROOT, fields, same_origin=True)
        self.assertEqual(len(self.fake.tokens), 1)

    def test_switch_generation_and_preserve_other_browser(self):
        left, right = self.open(), self.open()
        right_token = self.fake.session.authorize(H1, right.session_cookie, 1,
                                                 assert_uri=lambda uid: uid == A, route_nonce=right.route_nonce)
        html = self.picker.render(H1, ROOT, handle=left.session_cookie, generation=1, route_nonce=left.route_nonce)
        self.assertIn('Current', html)
        self.assertNotIn(left.session_cookie, html)
        self.assertIn('/_profile_route/' + left.route_nonce + '/1/profiles', html)
        new = self.picker.select(H1, ROOT, {'csrf': self.csrf(html), 'profile': PB},
                                 same_origin=True, handle=left.session_cookie, generation=1, route_nonce=left.route_nonce)
        self.assertEqual(new.session_cookie, left.session_cookie)
        self.assertEqual(new.generation, 2)
        self.assertTrue(new.location.endswith('/_profile_route/' + left.route_nonce + '/2/web/index.html'))
        with self.assertRaises(ProfileSessionDenied):
            self.picker.render(H1, ROOT, handle=left.session_cookie, generation=1, route_nonce=left.route_nonce)
        self.assertEqual(self.fake.session.authorize(H1, right.session_cookie, 1,
                                                    assert_uri=lambda uid: uid == A, route_nonce=right.route_nonce), right_token)
        self.assertNotIn(right_token, repr(new))

    def test_reopen_must_not_reuse_route_of_expired_tab(self):
        old = self.open()
        self.fake.now += 121
        html = self.picker.render(H1, ROOT)
        new = self.picker.select(H1, ROOT, {'csrf': self.csrf(html), 'profile': PB},
                                 same_origin=True)
        self.assertNotEqual(old.location, new.location)
        self.assertNotEqual(old.route_nonce, new.route_nonce)
        self.assertNotIn(new.session_cookie, new.location)
        for uri in ('/Users/Me', '/Videos/abc/stream', '/Items', '/socket'):
            with self.subTest(uri=uri), self.assertRaises(ProfileSessionDenied):
                self.fake.session.authorize(
                    H1, new.session_cookie, old.generation, route_nonce=old.route_nonce,
                    assert_uri=lambda _: self.fail('Stale tab reached native URI guard'))
        with self.assertRaises(ProfileSessionDenied):
            self.picker.render(H1, ROOT, handle=new.session_cookie,
                               generation=old.generation, route_nonce=old.route_nonce)
        self.assertIsInstance(self.fake.session.authorize(
            H1, new.session_cookie, new.generation, route_nonce=new.route_nonce,
            assert_uri=lambda uid: uid == B), str)

    def test_cross_origin_foreign_and_extra_fields_no_native_calls(self):
        csrf = self.csrf(self.picker.render(H1, ROOT))
        for fields, origin in [
            ({'csrf': csrf, 'profile': PA}, False),
            ({'csrf': csrf, 'profile': PC}, True),
            ({'csrf': csrf, 'profile': PA, 'ha_id': H2}, True),
            ({'csrf': [csrf], 'profile': PA}, True),
        ]:
            with self.assertRaises(ProfileSessionDenied):
                self.picker.select(H1, ROOT, fields, same_origin=origin)
        self.assertEqual(len(self.fake.tokens), 0)

    def test_foreign_cookie_and_partial_binding(self):
        left = self.open()
        for owner, handle, gen in [
            (H2, left.session_cookie, 1), (H1, None, 1),
            (H1, left.session_cookie, None),
        ]:
            with self.assertRaises(ProfileSessionDenied):
                self.picker.render(owner, ROOT, handle=handle, generation=gen)

    def test_wrong_owner_cannot_reuse_open_nonce(self):
        csrf = self.csrf(self.picker.render(H1, ROOT))
        with self.assertRaises(ProfileSessionDenied):
            self.picker.select(H2, ROOT, {'csrf': csrf, 'profile': PC}, same_origin=True)
        self.assertEqual(len(self.fake.tokens), 0)

    def test_removed_profile_and_expired_session(self):
        left = self.open()
        self.profiles = [self.profiles[1]]
        with self.assertRaises(ProfileSessionDenied):
            self.picker.render(H1, ROOT, handle=left.session_cookie, generation=1, route_nonce=left.route_nonce)
        self.fake.now += 121
        with self.assertRaises(ProfileSessionDenied):
            self.picker.render(H1, ROOT, handle=left.session_cookie, generation=1, route_nonce=left.route_nonce)

    def test_bad_ingress_and_empty_inventory(self):
        for value in ('//host', ROOT + '/extra', ROOT + '?q=1', ROOT + '/..'):
            with self.assertRaises(ProfileSessionDenied):
                self.picker.render(H1, value)
        self.profiles = []
        self.assertIn('No profiles yet', self.picker.render(H1, ROOT))
        self.assertEqual(len(self.fake.tokens), 0)


if __name__ == '__main__':
    unittest.main()
