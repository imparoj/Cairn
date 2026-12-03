"""Storage: item revisions, change feed, caps, search ranking, accounts, sessions and tokens."""
import os
import tempfile
import unittest

import helpers  # noqa: F401
from store import RateLimiter, Store


def asset(i, name, typ='Table', desc=''):
    return {'id': i, 'name': name, 'type': typ, 'description': desc, 'attrs': {}, 'classifications': [], 'domainId': None}


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.s = Store(os.path.join(tempfile.mkdtemp(), 'c.db'))

    def test_write_bumps_revision_and_change_feed(self):
        r1 = self.s.write({'assets': {'upsert': [asset('a', 'one')]}}, 'u1')
        r2 = self.s.write({'assets': {'upsert': [asset('b', 'two')], 'delete': ['a']}}, 'u2')
        self.assertEqual((r1, r2), (1, 2))
        ch, rev, revs = self.s.changes_since(1)
        self.assertEqual(rev, 2)
        self.assertEqual([x['id'] for x in ch['assets']['upsert']], ['b'])
        self.assertEqual(ch['assets']['delete'], ['a'])
        self.assertEqual(ch['assets']['by']['b'], 'u2')
        self.assertEqual(revs['assets']['b'], 2)

    def test_workspace_filters_notifications_to_the_user(self):
        self.s.write({'notifications': {'upsert': [{'id': 'n1', 'user': 'u1', 'at': '2026-01-01'}, {'id': 'n2', 'user': 'u2', 'at': '2026-01-02'}]}}, 'x')
        ws, _, _ = self.s.workspace('u1')
        self.assertEqual([n['id'] for n in ws['notifications']], ['n1'])

    def test_activity_is_capped(self):
        self.s.write({'activity': {'upsert': [{'id': f'e{i}', 'at': f'2026-01-01T00:{i // 60:02d}:{i % 60:02d}'} for i in range(410)]}}, 'x')
        ws, _, _ = self.s.workspace()
        self.assertEqual(len(ws['activity']), 400)
        self.assertNotIn('e0', {e['id'] for e in ws['activity']})

    def test_search_prefers_the_assets_own_name(self):
        self.s.write({'assets': {'upsert': [
            asset('t', 'Net Revenue', 'Business Term', 'Sales after returns.'),
            asset('m', 'marts.revenue_monthly.month', 'Column'),
            asset('c', 'marts.revenue_monthly.net_revenue', 'Column', 'Sum of net amount.'),
            asset('e', 'crm.customers.email', 'Column'), asset('n', 'staging.customers.email_normalized', 'Column')]}}, 'x')
        ids = [h['id'] for h in self.s.search('net revenue')]
        self.assertEqual(set(ids[:2]), {'t', 'c'})
        self.assertEqual(self.s.search('email')[0]['id'], 'e')
        self.assertIn('t', [h['id'] for h in self.s.search('revenu')])  # prefix match

    def test_login_sessions_and_disable(self):
        aid = self.s.create_account('u1', 'Pat@Example.com', 'correct horse battery', 'editor')
        self.assertIsNone(self.s.check_login('pat@example.com', 'wrong'))
        self.assertEqual(self.s.check_login('PAT@example.com', 'correct horse battery')['id'], aid)
        tok = self.s.new_session(aid)
        self.assertEqual(self.s.session_account(tok)['role'], 'editor')
        self.s.update_account(aid, active=0)
        self.assertIsNone(self.s.session_account(tok))
        self.assertIsNone(self.s.check_login('pat@example.com', 'correct horse battery'))

    def test_password_change_ends_sessions(self):
        aid = self.s.create_account('u1', 'p@x.io', 'first password', 'viewer')
        tok = self.s.new_session(aid)
        self.s.update_account(aid, password='second password')
        self.assertIsNone(self.s.session_account(tok))
        self.assertTrue(self.s.check_login('p@x.io', 'second password'))

    def test_api_tokens(self):
        aid = self.s.create_account('u1', 't@x.io', 'some password', 'steward')
        tid, tok = self.s.create_token(aid, 'nightly sync')
        self.assertTrue(tok.startswith('cairn_'))
        self.assertEqual(self.s.token_account(tok)['role'], 'steward')
        self.assertIsNone(self.s.token_account(tok + 'x'))
        self.assertEqual(self.s.tokens(aid)[0]['prefix'], tok[:12])
        self.assertEqual(self.s.revoke_token(tid, 'someone-else'), 0)
        self.s.revoke_token(tid, aid)
        self.assertIsNone(self.s.token_account(tok))

    def test_rate_limiter(self):
        rl = RateLimiter(3, 60)
        for _ in range(3):
            self.assertFalse(rl.blocked('k'))
            rl.fail('k')
        self.assertTrue(rl.blocked('k'))
        rl.clear('k')
        self.assertFalse(rl.blocked('k'))


if __name__ == '__main__':
    unittest.main()
