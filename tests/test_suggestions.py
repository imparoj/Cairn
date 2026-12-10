"""AI suggestions: creating them (server code only), deciding them as the accepting person, staleness, visibility and the tables' own guards."""
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import unittest
import uuid
from unittest import mock

import helpers
from helpers import Client, bootstrapped_server, seed_workspace, temp_store

import server  # noqa: E402
import suggestions  # noqa: E402

TOM = {'id': 'ac_tom', 'user_id': 'u4', 'email': 'tom@harbor.example', 'role': 'editor'}
PRIYA = {'id': 'ac_priya', 'user_id': 'u1', 'email': 'priya@harbor.example', 'role': 'admin'}


def mk(store, asset='tb_stgc', field='description', proposed='A fresh description.', **kw):
    return suggestions.create(store, feature=kw.pop('feature', 'describe'), asset_id=asset, field=field, proposed=proposed, model=kw.pop('model', 'claude-sonnet-5-5'), **kw)


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class InProcess(unittest.TestCase):
    def setUp(self):
        self.store, clean = temp_store()
        self.addCleanup(clean)
        self.store.replace_workspace(seed_workspace(), 'u1')
        self._old_store, server.store = getattr(server, 'store', None), self.store
        self.addCleanup(setattr, server, 'store', self._old_store)

    def rows(self):
        with self.store.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM suggestions ORDER BY created_at, id')]

    def test_create_validates_field_and_value(self):
        bad = [('tb_stgc', 'owner', 'u1'), ('tb_stgc', 'classifications', 'TopSecret'), ('tb_stgc', 'classifications', ['PII']), ('tb_stgc', 'represents', 'tb_cust'),
               ('tb_stgc', 'represents', 't_nope'), ('t_customer', 'represents', 't_customer'), ('tb_stgc', 'description', ''), ('tb_stgc', 'description', '   '),
               ('tb_stgc', 'description', 'x' * 5001), ('tb_stgc', 'description', 12), ('nope', 'description', 'text')]
        for aid, field, val in bad:
            with self.subTest(aid=aid, field=field, val=str(val)[:20]):
                with self.assertRaises(ValueError):
                    mk(self.store, aid, field, val)
        self.assertEqual(self.rows(), [])
        self.assertIsNotNone(mk(self.store, 'tb_stgc', 'description', 'x' * 5000))

    def test_description_is_cleaned(self):
        v = mk(self.store, proposed='  Line one\x00\x07\nline two\ttab  ')
        self.assertEqual(v['proposed'], 'Line one\nline two\ttab')

    def test_create_returns_none_when_already_so(self):
        cur = self.store.get('assets', 'tb_stgc')['description']
        self.assertIsNone(mk(self.store, proposed=cur))
        self.assertIsNone(mk(self.store, 'c_email', 'classifications', 'PII'))
        self.assertIsNone(mk(self.store, 'tb_cust', 'represents', 't_customer'))
        self.assertEqual(self.rows(), [])

    def test_a_newer_suggestion_supersedes_the_pending_one(self):
        a = mk(self.store, proposed='First idea')
        b = mk(self.store, proposed='Second idea')
        by = {r['id']: r for r in self.rows()}
        self.assertEqual((by[a['id']]['status'], by[a['id']]['reason'], by[a['id']]['decided_by']), ('superseded', 'replaced by a newer suggestion', 'system'))
        self.assertEqual(by[b['id']]['status'], 'pending')

    def test_the_view_has_the_documented_shape(self):
        v = mk(self.store, 'c_cid', 'classifications', 'PII', rationale='looks personal', confidence=1.7)
        self.assertEqual(set(v), {'id', 'assetId', 'assetName', 'assetType', 'field', 'proposed', 'current', 'rationale', 'model', 'confidence', 'feature', 'createdAt',
                                  'status', 'stale', 'staleReason', 'decidedBy', 'decidedAt', 'applied', 'reason', 'termName', 'ruleSummary'})
        self.assertEqual((v['assetName'], v['assetType'], v['current'], v['confidence'], v['status']), ('crm.customers.customer_id', 'Column', [], 1.0, 'pending'))
        t = mk(self.store, 'tb_stgc', 'represents', 't_customer')
        self.assertEqual((t['termName'], t['current']), ('Customer', []))

    def test_decided_suggestions_are_final_in_the_database(self):
        s = mk(self.store)
        res = suggestions.decide(self.store, server.permission_error, TOM, [{'id': s['id'], 'action': 'accept'}])
        self.assertEqual(res[0]['result'], 'accepted')
        with self.store.db() as c:
            for sql in ("UPDATE suggestions SET status='pending'", "UPDATE suggestions SET reason='x'"):
                with self.assertRaises(sqlite3.DatabaseError):
                    c.execute(sql)

    def test_suggestion_content_cannot_change(self):
        mk(self.store)
        with self.store.db() as c:
            for col in ('proposed', 'asset_id', 'model', 'rationale', 'base'):
                with self.subTest(col=col):
                    with self.assertRaises(sqlite3.DatabaseError):
                        c.execute(f"UPDATE suggestions SET {col}='x'")

    def test_suggestions_cannot_be_deleted(self):
        mk(self.store)
        with self.store.db() as c:
            with self.assertRaises(sqlite3.DatabaseError):
                c.execute('DELETE FROM suggestions')
        self.assertEqual(len(self.rows()), 1)

    def test_denied_accept_changes_nothing(self):
        s = mk(self.store)
        before = self.store.get('assets', 'tb_stgc')
        rev = self.store.rev()
        res = suggestions.decide(self.store, lambda acct, batch, cur: 'No', TOM, [{'id': s['id'], 'action': 'accept'}])
        self.assertEqual((res[0]['result'], res[0]['error']), ('denied', 'No'))
        self.assertEqual(self.rows()[0]['status'], 'pending')
        self.assertEqual(self.store.get('assets', 'tb_stgc'), before)
        self.assertEqual(self.store.rev(), rev)

    def test_accept_runs_check_changes_as_the_accepting_person(self):
        seen = []
        s = mk(self.store)

        def check(acct, batch, current):
            seen.append((acct['user_id'], batch))
            return server.permission_error(acct, batch, current)
        suggestions.decide(self.store, check, TOM, [{'id': s['id'], 'action': 'accept'}])
        self.assertEqual(seen[0][0], 'u4')
        self.assertEqual(seen[0][1]['assets']['upsert'][0]['versions'][-1]['user'], 'u4')

    def test_runs_are_discarded_and_suggestions_set_aside_in_the_same_hold_of_the_lock(self):
        # /api/reset and /api/import both go through server.replace_and_set_aside
        st = self.store
        mk(st)
        seen = []
        real_discard, real_supersede = server.ai_jobs.discard_open, suggestions.supersede_all_pending

        def replace():
            seen.append(('replace', st.lock._is_owned()))
            return st.replace_workspace(seed_workspace(), 'u1')

        def discard(*a):
            seen.append(('discard', st.lock._is_owned()))
            return real_discard(*a)

        def supersede(*a):
            seen.append(('supersede', st.lock._is_owned()))
            return real_supersede(*a)
        with mock.patch.object(server.ai_jobs, 'discard_open', discard), mock.patch.object(suggestions, 'supersede_all_pending', supersede), \
                mock.patch.object(server.ai_jobs, 'cancel_remote', lambda *a: seen.append(('remote', st.lock._is_owned()))):
            server.replace_and_set_aside(replace)
        self.assertEqual(seen, [('replace', True), ('discard', True), ('supersede', True), ('remote', False)])
        self.assertEqual([r['status'] for r in self.rows()], ['superseded'])

    def test_shared_reads_drop_what_they_kept_on_any_commit(self):
        # check_changes decides permissions from these reads; inside one request they are kept between calls, but never past a change
        aid = self.store.create_account('u9', 'nine@harbor.example', 'a long test password', 'editor')
        with server.shared_reads():
            self.assertEqual(server._routing({})['roles'].get('u9'), 'editor')
            self.store.update_account(aid, role='steward')  # an account's role is not a workspace item: the revision does not move
            self.assertEqual(server._routing({})['roles'].get('u9'), 'steward')
            self.assertFalse(server._sensitive_target('c_cid'))
            with self.store.db() as c:  # a change the revision does not show (as after a reset winds it back to where it was)
                c.execute("""UPDATE items SET data = json_set(data, '$.classifications', json('["PII"]')) WHERE coll = 'assets' AND id = 'c_cid'""")
            self.assertTrue(server._sensitive_target('c_cid'))
            self.assertTrue(server._check_reads_personal('c_dob', 'customer_id'), 'a check on one column that reads another')
            seen = []
            t = threading.Thread(target=lambda: seen.append(getattr(server._READS, 'cache', None)))
            t.start()
            t.join()
            self.assertEqual(seen, [None], 'another thread never shares this request’s reads')
        with self.assertRaises(RuntimeError), server.shared_reads():
            server._routing({})
            raise RuntimeError('boom')
        self.assertIsNone(server._READS.cache, 'cleared on the way out, also after an error')

    def test_classifications_constant_matches_the_app(self):
        js = open(os.path.join(helpers.ROOT, 'src', '10-constants.js'), encoding='utf-8').read()
        m = re.search(r'const CLASSIFICATIONS = \[([^\]]*)\]', js)
        self.assertEqual(tuple(re.findall(r"'([^']+)'", m.group(1))), suggestions.CLASSIFICATIONS)


MARCUS = {'id': 'ac_marcus', 'user_id': 'u2', 'email': 'marcus@harbor.example', 'role': 'steward'}


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class LargeInbox(unittest.TestCase):
    """About 1000 pending suggestions on a workspace of about 1000 assets: listing, counting and bulk deciding must scale."""
    TABLES = 250

    def setUp(self):
        self.store, clean = temp_store()
        self.addCleanup(clean)
        ws = seed_workspace()
        for i in range(self.TABLES):
            tid = f'tb_big{i}'
            ws['assets'].append({'id': tid, 'name': f'big.t{i}', 'type': 'Table', 'domainId': 'dm_dictionary', 'status': 'Candidate',
                                 'classifications': ['PII'] if i % 5 == 0 else [], 'source': {'conn': 'cn_demo', 'table': f't{i}'}})
            for j in range(3):
                cid = f'c_big{i}_{j}'
                ws['assets'].append({'id': cid, 'name': f'big.t{i}.c{j}', 'type': 'Column', 'domainId': 'dm_dictionary', 'status': 'Candidate',
                                     'classifications': [], 'source': {'conn': 'cn_demo', 'table': f't{i}', 'column': f'c{j}'}})
                ws['relations'].append({'id': f'rl_big{i}_{j}', 'type': 'contains', 'source': tid, 'target': cid})
        self.store.replace_workspace(ws, 'u1')
        self._old_store, server.store = getattr(server, 'store', None), self.store
        self.addCleanup(setattr, server, 'store', self._old_store)
        snap = suggestions._load(self.store)
        with self.store.lock, self.store.db() as c:
            for i in range(self.TABLES):
                for aid, field, val in ((f'c_big{i}_0', 'description', f'Column zero of table {i}.'),
                                        (f'c_big{i}_1', 'rule', {'name': f'Shape {i}', 'dimension': 'Validity', 'threshold': 95, 'check': {'kind': 'regex', 'pattern': '^[a-z]+$'}}),
                                        (f'c_big{i}_2', 'classifications', 'Confidential'),
                                        (f'tb_big{i}', 'rule', {'name': f'Fresh {i}', 'dimension': 'Timeliness', 'threshold': 95,
                                                                'check': {'kind': 'freshness', 'hours': 24, 'column': 'c0'}})):
                    self.assertIsNotNone(suggestions.create(self.store, feature='rules', asset_id=aid, field=field, proposed=val, model='m', c=c, ws=snap))

    def count_reads(self):
        calls = []
        real = self.store.collections
        def spy(names):
            calls.append(tuple(names))
            return real(names)
        return calls, mock.patch.object(self.store, 'collections', spy)

    def test_listing_1000_pending_reads_the_workspace_once_and_shows_the_same_set(self):
        rows = suggestions._select(self.store, 'pending')
        self.assertEqual(len(rows), 4 * self.TABLES)
        for acct, hidden in ((TOM, 2 * self.TABLES // 5), (MARCUS, 0)):  # an editor can't see value or freshness checks on the PII tables
            with self.subTest(role=acct['role']):
                before = [v['id'] for v in suggestions.visible(self.store, server.permission_error, acct, rows)]  # one fresh check per row, as before
                self.assertEqual(len(before), len(rows) - hidden)
                calls, spy = self.count_reads()
                with spy, server.shared_reads():
                    t = time.time()
                    code, body = suggestions.handle(self.store, server.permission_error, acct, 'GET', [], {'limit': '200'}, {})
                    took = time.time() - t
                self.assertEqual(code, 200)
                self.assertEqual(body['total'], len(before))
                self.assertEqual([v['id'] for v in body['suggestions']], before[:200])
                with server.shared_reads():
                    self.assertEqual([v['id'] for v in suggestions.visible(self.store, server.permission_error, acct, rows)], before)
                self.assertLessEqual(len(calls), 3, 'what check_changes needs from the store is read once per request, not once per row')
                self.assertLess(took, 0.75, f'listing {len(rows)} suggestions took {took:.2f}s')

    def test_count_is_remembered_until_something_changes(self):
        dry = []
        real = suggestions._dry_run
        def spy(*a):
            dry.append(1)
            return real(*a)
        with mock.patch.object(suggestions, '_dry_run', spy):
            first = suggestions.count_pending(self.store, server.permission_error, TOM)
            n = len(dry)
            self.assertGreater(n, 0)
            t = time.time()
            for _ in range(20):  # the badge's poll
                self.assertEqual(suggestions.count_pending(self.store, server.permission_error, TOM), first)
            self.assertLess(time.time() - t, 0.5)
            self.assertEqual(len(dry), n, 'asking again with nothing changed runs no dry run')
            v = suggestions.version(self.store)
            row = suggestions._select(self.store, 'pending', asset='c_big1_0')[0]
            suggestions.decide(self.store, server.permission_error, TOM, [{'id': row['id'], 'action': 'reject'}])
            self.assertNotEqual(suggestions.version(self.store), v)
            suggestions.count_pending(self.store, server.permission_error, TOM)
            self.assertGreater(len(dry), n, 'a decision makes the next count fresh')
            n = len(dry)
            a = self.store.get('assets', 'c_big2_1')
            self.store.write({'assets': {'upsert': [dict(a, classifications=['PII'])]}}, 'u1')
            self.assertEqual(suggestions.count_pending(self.store, server.permission_error, TOM), (500, True))
            self.assertGreater(len(dry), n, 'a workspace change makes the next count fresh')

    def test_bulk_decide_loads_the_workspace_once(self):
        loads = []
        real = suggestions._load
        def spy(*a, **k):
            loads.append(1)
            return real(*a, **k)
        ids = [r['id'] for r in suggestions._select(self.store, 'pending') if r['field'] in ('description', 'classifications')][:suggestions.DECIDE_MAX]
        with mock.patch.object(suggestions, '_load', spy), server.shared_reads():
            t = time.time()
            res = suggestions.decide(self.store, server.permission_error, TOM, [{'id': i, 'action': 'accept'} for i in ids])
            took = time.time() - t
        self.assertEqual({r['result'] for r in res}, {'accepted'})
        self.assertEqual(len(loads), 1)
        self.assertLess(took, 5.0)

    def test_bulk_decide_sees_its_own_changes(self):
        # Accepting PII on a column makes it personal data, so a value check on it that comes later in the same request needs a steward.
        aid = 'c_big1_1'
        rule = suggestions._select(self.store, 'pending', asset=aid)[0]
        label = suggestions.create(self.store, feature='classify', asset_id=aid, field='classifications', proposed='PII', model='m')
        with server.shared_reads():
            self.assertEqual(len(suggestions.visible(self.store, server.permission_error, TOM, [rule])), 1)
            res = suggestions.decide(self.store, server.permission_error, TOM, [{'id': label['id'], 'action': 'accept'}, {'id': rule['id'], 'action': 'accept'}])
            self.assertEqual([r['result'] for r in res], ['accepted', 'denied'])
            self.assertEqual(suggestions.visible(self.store, server.permission_error, TOM, [rule]), [])
        self.assertIn('PII', self.store.get('assets', aid)['classifications'])


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = bootstrapped_server(env={'CAIRN_AI_DEV': '1'})
        cls.users = {}
        cls.admin = cls.who('priya')

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    @classmethod
    def who(cls, name):
        if name not in cls.users:
            c = Client(cls.srv)
            assert c.login(name) == 200
            cls.users[name] = c
        return cls.users[name]

    # ---- helpers
    def asset(self, aid, c=None):
        ws = (c or self.admin).call('GET', '/api/workspace')[1]['workspace']
        return next(a for a in ws['assets'] if a['id'] == aid)

    def make(self, aid='tb_stgc', field='description', proposed=None, **extra):
        proposed = proposed or f'Suggested text {uuid.uuid4().hex[:6]}.'
        st, r = self.admin.call('POST', '/api/suggestions/dev', dict({'assetId': aid, 'field': field, 'proposed': proposed}, **extra))
        self.assertEqual(st, 201, r)
        return r['suggestion']

    def decide(self, who, decisions):
        return self.who(who).call('POST', '/api/suggestions/decide', {'decisions': decisions})

    def one(self, who, sid, action='accept', **kw):
        st, r = self.decide(who, [dict({'id': sid, 'action': action}, **kw)])
        self.assertEqual(st, 200, r)
        return r['results'][0]

    def listing(self, who, status='pending', **q):
        qs = '&'.join(f'{k}={v}' for k, v in dict(q, status=status).items())
        st, r = self.who(who).call('GET', '/api/suggestions?' + qs)
        self.assertEqual(st, 200, r)
        return r

    def stored(self, sid, status='all', who='priya'):
        return next((s for s in self.listing(who, status, limit=200)['suggestions'] if s['id'] == sid), None)

    # ---- who can write suggestions
    def test_sync_cannot_write_suggestions(self):
        row = {'id': 'sg_forged', 'assetId': 'tb_stgc', 'field': 'description', 'proposed': 'x', 'model': 'claude-opus-5-5'}
        for who in ('tom', 'priya'):
            st, r = self.who(who).call('POST', '/api/sync', {'changes': {'suggestions': {'upsert': [row]}}})
            self.assertEqual(st, 403, r)
            self.assertIn('Unknown collection', r['error'])

    def test_dev_route_needs_the_flag(self):
        srv = helpers.Server(env={'CAIRN_DEMO_AUTOSEED': '0'})
        try:
            c = Client(srv)
            c.login('priya')
            st, r = c.call('POST', '/api/suggestions/dev', {'assetId': 'x', 'field': 'description', 'proposed': 'y'})
            self.assertEqual(st, 404)
        finally:
            srv.stop()

    def test_dev_route_needs_admin(self):
        for who in ('marcus', 'tom'):
            st, r = self.who(who).call('POST', '/api/suggestions/dev', {'assetId': 'tb_stgc', 'field': 'description', 'proposed': 'y'})
            self.assertEqual(st, 403, r)

    def test_dev_suggestions_cannot_claim_a_model(self):
        s = self.make(model='claude-opus-5-5', feature='classify', created_by='u2')
        self.assertEqual((s['model'], s['feature']), ('dev', 'dev'))
        with sqlite3.connect(os.path.join(self.srv.dir, 'data', 'cairn.db')) as c:
            row = c.execute('SELECT model, feature, created_by FROM suggestions WHERE id=?', (s['id'],)).fetchone()
        self.assertEqual(row, ('dev', 'dev', 'u1'))

    def test_dev_route_validates_and_reports_nothing_to_do(self):
        bad = [{'assetId': 'nope', 'field': 'description', 'proposed': 'x'}, {'assetId': 'tb_stgc', 'field': 'owner', 'proposed': 'u1'},
               {'assetId': 'tb_stgc', 'field': 'classifications', 'proposed': 'Nope'}, {'assetId': 'tb_stgc', 'field': 'description', 'proposed': 'x', 'confidence': 'high'},
               {'field': 'description', 'proposed': 'x'}]
        for body in bad:
            with self.subTest(body=body):
                self.assertEqual(self.admin.call('POST', '/api/suggestions/dev', body)[0], 400)
        st, r = self.admin.call('POST', '/api/suggestions/dev', {'assetId': 'c_email', 'field': 'classifications', 'proposed': 'PII'})
        self.assertEqual((st, r), (200, {'suggestion': None, 'note': 'Already so'}))

    def test_viewers_cannot_list_or_decide(self):
        s = self.make()
        grace = self.who('grace')
        self.assertEqual(grace.call('GET', '/api/suggestions')[0], 403)
        self.assertEqual(grace.call('POST', '/api/suggestions/decide', {'decisions': [{'id': s['id'], 'action': 'accept'}]})[0], 403)
        self.assertEqual(grace.call('GET', '/api/suggestions/count'), (200, {'pending': 0, 'capped': False}))
        self.assertEqual(self.stored(s['id'], 'pending')['status'], 'pending')

    # ---- deciding
    def test_accept_applies_as_the_accepting_user(self):
        s = self.make('tb_ord', proposed='Orders placed through the shop, one row per order.')
        before = self.asset('tb_ord')
        r = self.one('tom', s['id'])
        self.assertEqual(r['result'], 'accepted')
        a = self.asset('tb_ord')
        self.assertEqual(a['description'], 'Orders placed through the shop, one row per order.')
        self.assertEqual(len(a['versions']), len(before.get('versions') or []) + 1)
        last = a['versions'][-1]
        self.assertEqual((last['user'], last['suggestion']), ('u4', s['id']))
        self.assertEqual(last['changes'][0]['field'], 'description')
        ws = self.admin.call('GET', '/api/workspace')[1]['workspace']
        ev = [e for e in ws['activity'] if e.get('assetId') == 'tb_ord' and 'AI suggestion' in (e.get('detail') or '')]
        self.assertTrue(ev and ev[0]['user'] == 'u4')
        audit = self.admin.call('GET', '/api/audit?limit=200')[1]['audit']
        self.assertTrue([e for e in audit if e['action'] == 'suggestion.accepted' and e['target'] == s['id'] and e['actor'] == 'tom@harbor.example'])
        done = self.stored(s['id'])
        self.assertEqual((done['status'], done['decidedBy'], done['applied']), ('accepted', 'u4', 'Orders placed through the shop, one row per order.'))

    def test_edit_then_accept_applies_the_edited_value(self):
        s = self.make('tb_items', proposed='The model’s wording.')
        r = self.one('tom', s['id'], value='Tom’s better wording.')
        self.assertEqual(r['result'], 'accepted')
        self.assertEqual(self.asset('tb_items')['description'], 'Tom’s better wording.')
        done = self.stored(s['id'])
        self.assertEqual((done['proposed'], done['applied']), ('The model’s wording.', 'Tom’s better wording.'))

    def test_edit_to_an_invalid_value_is_refused_and_stays_pending(self):
        s = self.make('c_ehash', 'classifications', 'Confidential')  # (an identical pending suggestion would not be made again)
        r = self.one('tom', s['id'], value='TopSecret')
        self.assertEqual(r['result'], 'invalid')
        self.assertEqual(self.stored(s['id'])['status'], 'pending')

    def test_accept_adds_one_classification_only(self):
        before = self.asset('c_dob')
        s = self.make('c_dob', 'classifications', 'Confidential')
        self.assertEqual(self.one('tom', s['id'])['result'], 'accepted')
        a = self.asset('c_dob')
        self.assertEqual(a['classifications'], before['classifications'] + ['Confidential'])
        self.assertEqual({k: v for k, v in a.items() if k not in ('classifications', 'version', 'versions', 'updatedAt')},
                         {k: v for k, v in before.items() if k not in ('classifications', 'version', 'versions', 'updatedAt')})

    def test_accept_term_link_creates_a_represents_relation(self):
        s = self.make('tb_dimc', 'represents', 't_customer')
        self.assertEqual(self.one('tom', s['id'])['result'], 'accepted')
        rels = self.admin.call('GET', '/api/workspace')[1]['workspace']['relations']
        mine = [r for r in rels if (r['type'], r['source'], r['target']) == ('represents', 'tb_dimc', 't_customer')]
        self.assertEqual(len(mine), 1)
        ws = self.admin.call('GET', '/api/workspace')[1]['workspace']
        ev = [e for e in ws['activity'] if e.get('assetId') == 'tb_dimc' and e.get('verb') == 'linked']
        self.assertTrue(ev and 'Customer' in ev[0]['detail'])

    def test_reject_changes_nothing_and_records_who(self):
        s = self.make('tb_mart', proposed='Never applied.')
        before, rev = self.asset('tb_mart'), self.admin.call('GET', '/api/changes?since=0')[1]['rev']
        r = self.one('tom', s['id'], 'reject', reason='not accurate')
        self.assertEqual(r['result'], 'rejected')
        self.assertEqual(self.asset('tb_mart'), before)
        self.assertEqual(self.admin.call('GET', '/api/changes?since=0')[1]['rev'], rev)
        done = self.stored(s['id'])
        self.assertEqual((done['status'], done['decidedBy'], done['reason']), ('rejected', 'u4', 'not accurate'))
        self.assertTrue([e for e in self.admin.call('GET', '/api/audit?limit=200')[1]['audit'] if e['action'] == 'suggestion.rejected'])

    def test_stale_description_is_set_aside(self):
        s = self.make('tb_fact', proposed='Model text.')
        st, r = self.admin.call('POST', '/api/v1/assets/tb_fact', {'description': 'A human edit that came later.'})
        self.assertEqual(st, 200, r)
        res = self.one('tom', s['id'])
        self.assertEqual(res['result'], 'stale')
        self.assertEqual(self.asset('tb_fact')['description'], 'A human edit that came later.')
        done = self.stored(s['id'])
        self.assertEqual((done['status'], done['decidedBy']), ('superseded', 'system'))
        self.assertIn('description changed', done['reason'])

    def test_a_stale_pending_row_is_flagged_in_the_list(self):
        s = self.make('tb_cust', proposed='Will go stale.')
        self.admin.call('POST', '/api/v1/assets/tb_cust', {'description': 'Changed by a person.'})
        row = self.stored(s['id'], 'pending')
        self.assertTrue(row['stale'])
        self.assertIn('description changed', row['staleReason'])

    def test_already_applied_classification_is_set_aside(self):
        s = self.make('c_ckey', 'classifications', 'Confidential')
        self.admin.call('POST', '/api/v1/assets/c_ckey', {'classifications': ['Confidential']})
        self.assertEqual(self.one('tom', s['id'])['result'], 'stale')
        self.assertEqual(self.asset('c_ckey')['classifications'], ['Confidential'])
        self.assertEqual(self.stored(s['id'])['reason'], 'already applied')

    def test_suggestion_for_a_deleted_asset_is_set_aside(self):
        aid = 'as_' + uuid.uuid4().hex[:8]
        asset = dict(self.asset('tb_stgo'), id=aid, name='tmp.to_delete', versions=[], version=0.1, workflow=None)
        self.assertEqual(self.admin.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [asset]}}})[0], 200)
        s = self.make(aid, proposed='Soon orphaned.')
        self.assertEqual(self.admin.call('POST', '/api/sync', {'changes': {'assets': {'delete': [aid]}}})[0], 200)
        self.assertEqual(self.one('tom', s['id'])['result'], 'stale')
        self.assertEqual(self.stored(s['id'])['reason'], 'the asset was deleted')

    def test_second_accept_is_already_decided(self):
        s = self.make('tb_stgo', proposed='Only once, please.')
        first = self.one('tom', s['id'])
        second = self.one('tom', s['id'])
        self.assertEqual((first['result'], second['result']), ('accepted', 'already_decided'))

    def test_concurrent_accepts_apply_once(self):
        s = self.make('tb_stgc', proposed='Race for this text.')
        n_before = len(self.asset('tb_stgc').get('versions') or [])
        clients = []
        for _ in range(5):
            c = Client(self.srv)
            c.login('tom')
            clients.append(c)
        out, barrier = [], threading.Barrier(5)

        def go(c):
            barrier.wait()
            out.append(c.call('POST', '/api/suggestions/decide', {'decisions': [{'id': s['id'], 'action': 'accept'}]})[1]['results'][0]['result'])
        ts = [threading.Thread(target=go, args=(c,)) for c in clients]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(out), ['accepted'] + ['already_decided'] * 4)
        self.assertEqual(len(self.asset('tb_stgc').get('versions') or []), n_before + 1)

    def test_bulk_decide_reports_each_item(self):
        a = self.make('tb_ord', proposed=f'Bulk accepted {uuid.uuid4().hex[:5]}')
        b = self.make('tb_cust', proposed='Will be stale.')
        self.admin.call('POST', '/api/v1/assets/tb_cust', {'description': f'Moved on {uuid.uuid4().hex[:5]}'})
        c = self.make('c_odate', 'classifications', 'Public')
        d = self.make('c_cid', 'classifications', 'PII')
        st, r = self.decide('tom', [{'id': a['id'], 'action': 'accept'}, {'id': b['id'], 'action': 'accept'}, {'id': 'sg_missing', 'action': 'accept'},
                                    {'id': c['id'], 'action': 'accept', 'value': 'Nonsense'}, {'id': d['id'], 'action': 'reject'}])
        self.assertEqual(st, 200)
        self.assertEqual([x['result'] for x in r['results']], ['accepted', 'stale', 'not_found', 'invalid', 'rejected'])
        self.assertEqual((r['accepted'], r['rejected'], r['stale'], r['denied']), (1, 1, 1, 0))
        self.assertIn('rev', r)

    def test_bulk_decide_limits(self):
        tom = self.who('tom')
        too_many = [{'id': f'sg_{i}', 'action': 'reject'} for i in range(101)]
        self.assertEqual(tom.call('POST', '/api/suggestions/decide', {'decisions': too_many})[0], 400)
        bad = [{'decisions': [{'id': 'sg_1', 'action': 'approve'}]}, {'decisions': []}, {'decisions': 'x'}, {'decisions': [{'action': 'accept'}]},
               {'decisions': [{'id': 'sg_1', 'action': 'reject', 'reason': 'x' * 501}]}, {'decisions': [{'id': 'sg_1', 'action': 'reject', 'reason': 5}]}, {}]
        for body in bad:
            with self.subTest(body=str(body)[:50]):
                self.assertEqual(tom.call('POST', '/api/suggestions/decide', body)[0], 400)
        self.assertEqual(tom.call('GET', '/api/suggestions?status=weird')[0], 400)

    def test_many_accepts_write_one_summary_activity(self):
        ids = ['tb_stgc', 'tb_stgo', 'tb_items', 'tb_ord', 'tb_dimc', 'tb_fact']
        sugg = [self.make(aid, proposed=f'Summary test {aid} {uuid.uuid4().hex[:4]}') for aid in ids]
        known = {e['id'] for e in self.admin.call('GET', '/api/workspace')[1]['workspace']['activity']}
        st, r = self.decide('tom', [{'id': s['id'], 'action': 'accept'} for s in sugg])
        self.assertEqual((st, r['accepted']), (200, 6))
        new = [e for e in self.admin.call('GET', '/api/workspace')[1]['workspace']['activity'] if e['id'] not in known]
        self.assertEqual([e['verb'] for e in new], ['bulk updated'])
        self.assertIn('6 assets', new[0]['detail'])
        self.assertEqual(new[0]['user'], 'u4')

    def test_suggestions_the_rules_refuse_are_hidden_and_denied(self):
        rts = self.admin.call('GET', '/api/workspace')[1]['workspace']['reltypes']
        rt = next(x for x in rts if x['id'] == 'represents')
        s = self.make('tb_items', 'represents', 't_order')
        self.assertIn(s['id'], [x['id'] for x in self.listing('tom')['suggestions']])
        try:
            st, r = self.admin.call('POST', '/api/sync', {'changes': {'reltypes': {'upsert': [dict(rt, **{'from': ['Column']})]}}})
            self.assertEqual(st, 200, r)
            self.assertNotIn(s['id'], [x['id'] for x in self.listing('tom')['suggestions']])
            res = self.one('tom', s['id'])
            self.assertEqual(res['result'], 'denied')
            self.assertIn('only connects', res['error'])
            rej = self.one('tom', s['id'], 'reject')  # someone who couldn't accept it can't bury it either
            self.assertEqual(rej['result'], 'denied')
            with sqlite3.connect(os.path.join(self.srv.dir, 'data', 'cairn.db')) as c:
                self.assertEqual(c.execute('SELECT status FROM suggestions WHERE id=?', (s['id'],)).fetchone()[0], 'pending')
        finally:
            self.admin.call('POST', '/api/sync', {'changes': {'reltypes': {'upsert': [rt]}}})
        self.assertIn(s['id'], [x['id'] for x in self.listing('tom')['suggestions']])

    def test_decided_history_is_for_stewards_and_the_decider(self):
        s = self.make('tb_mart', proposed=f'History {uuid.uuid4().hex[:5]}')
        self.assertEqual(self.one('tom', s['id'])['result'], 'accepted')
        self.assertIn(s['id'], [x['id'] for x in self.listing('tom', 'accepted', limit=200)['suggestions']])
        self.assertIn(s['id'], [x['id'] for x in self.listing('marcus', 'accepted', limit=200)['suggestions']])
        self.assertIn(s['id'], [x['id'] for x in self.listing('priya', 'all', limit=200)['suggestions']])
        # a different editor: make one by adding a person and an account
        self.admin.call('POST', '/api/sync', {'changes': {'users': {'upsert': [{'id': 'u9', 'name': 'Eddie Editor', 'role': 'Analyst'}]}}})
        st, r = self.admin.call('POST', '/api/accounts', {'email': 'eddie@harbor.example', 'password': 'a-long-enough-password', 'role': 'editor', 'user': 'u9'})
        self.assertIn(st, (200, 201), r)
        ed = Client(self.srv)
        self.assertEqual(ed.call('POST', '/api/login', {'email': 'eddie@harbor.example', 'password': 'a-long-enough-password'})[0], 200)
        st, r = ed.call('GET', '/api/suggestions?status=accepted&limit=200')
        self.assertEqual(st, 200)
        self.assertNotIn(s['id'], [x['id'] for x in r['suggestions']])

    def test_count_matches_the_visible_list(self):
        self.make('tb_cust', proposed=f'Counted {uuid.uuid4().hex[:4]}')
        for who in ('tom', 'marcus', 'priya'):
            st, c = self.who(who).call('GET', '/api/suggestions/count')
            self.assertEqual(st, 200)
            self.assertEqual(c['pending'], self.listing(who, 'pending', limit=200)['total'])
            self.assertFalse(c['capped'])

    def test_the_poll_carries_a_suggestions_stamp_that_changes_with_them(self):
        tom = self.who('tom')
        st, r = tom.call('GET', '/api/changes?since=0')
        self.assertEqual(st, 200)
        v1 = r['suggestions']
        rev = r['rev']
        self.assertEqual(tom.call('GET', f'/api/changes?since={rev}')[1]['suggestions'], v1, 'nothing changed')
        count = lambda: (tom.call('GET', '/api/suggestions/count')[1]['pending'], self.listing('tom', 'pending', limit=200)['total'])
        sg = self.make('tb_cust', proposed=f'Polled {uuid.uuid4().hex[:4]}')
        r = tom.call('GET', f'/api/changes?since={rev}')[1]
        self.assertNotEqual(r['suggestions'], v1, 'a new suggestion changes the stamp even though the workspace did not change')
        self.assertEqual(r['rev'], rev)
        self.assertEqual(len(set(count())), 1)
        self.assertIn(sg['id'], [x['id'] for x in self.listing('tom', 'pending', limit=200)['suggestions']])
        v2 = r['suggestions']
        self.one('marcus', sg['id'], 'reject')
        self.assertNotEqual(tom.call('GET', '/api/changes?since=0')[1]['suggestions'], v2, 'a decision changes it too')
        self.assertEqual(len(set(count())), 1)
        self.assertNotIn('suggestions', self.who('grace').call('GET', '/api/changes?since=0')[1], 'viewers have no inbox')

    def test_the_page_poll_refreshes_the_badge_when_the_stamp_changes(self):
        js = open(os.path.join(helpers.ROOT, 'src', '60-server-sync.js'), encoding='utf-8').read()
        poll = js[js.index('function poll()'):js.index('const refreshNow')]
        self.assertRegex(poll, r'res\.suggestions !== AIS\.ver\) \{ AIS\.ver = res\.suggestions; aiLoadCount\(\); \}')
        self.assertLess(poll.index('aiLoadCount'), poll.index('if (res.rev === API.rev) return'), 'checked even when the workspace did not change')

    def test_listing_filters_and_pages(self):
        s = self.make('tb_cust', proposed=f'For the asset filter {uuid.uuid4().hex[:4]}')
        only = self.listing('tom', 'pending', asset='tb_cust')
        self.assertEqual({x['assetId'] for x in only['suggestions']}, {'tb_cust'})
        page = self.listing('tom', 'all', limit=1, offset=0)
        self.assertEqual(len(page['suggestions']), 1)
        self.assertGreaterEqual(page['total'], 1)
        self.assertEqual(only['suggestions'][0]['id'], s['id'])


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class WorkspaceReplaced(unittest.TestCase):
    def setUp(self):
        self.srv = bootstrapped_server(env={'CAIRN_AI_DEV': '1'})
        self.addCleanup(self.srv.stop)
        self.admin = Client(self.srv)
        self.admin.login('priya')

    def pending_ids(self):
        return [s['id'] for s in self.admin.call('GET', '/api/suggestions?status=pending')[1]['suggestions']]

    def test_import_ignores_suggestions(self):
        ws = seed_workspace()
        ws['suggestions'] = {'upsert': [{'id': 'sg_planted', 'assetId': 'tb_stgc', 'field': 'description', 'proposed': 'planted', 'model': 'claude-opus-5-5'}]}
        ws['suggestions_list'] = [{'id': 'sg_planted2'}]
        self.assertEqual(self.admin.call('POST', '/api/import', {'workspace': ws})[0], 200)
        st, r = self.admin.call('GET', '/api/suggestions?status=all')
        self.assertEqual(st, 200)
        self.assertEqual(r['suggestions'], [])
        self.assertNotIn('suggestions', self.admin.call('GET', '/api/workspace')[1]['workspace'])

    def test_reset_and_import_set_pending_aside(self):
        st, r = self.admin.call('POST', '/api/suggestions/dev', {'assetId': 'tb_stgc', 'field': 'description', 'proposed': 'Before the import.'})
        sid = r['suggestion']['id']
        self.assertIn(sid, self.pending_ids())
        self.assertEqual(self.admin.call('POST', '/api/import', {'workspace': seed_workspace()})[0], 200)
        self.assertEqual(self.pending_ids(), [])
        row = next(x for x in self.admin.call('GET', '/api/suggestions?status=superseded')[1]['suggestions'] if x['id'] == sid)
        self.assertEqual(row['reason'], 'the workspace was replaced')
        st, r = self.admin.call('POST', '/api/suggestions/dev', {'assetId': 'tb_stgo', 'field': 'description', 'proposed': 'Before the reset.'})
        self.assertEqual(self.admin.call('POST', '/api/reset', {})[0], 200)
        self.assertEqual(self.admin.call('GET', '/api/suggestions?status=pending')[1]['suggestions'], [])


if __name__ == '__main__':
    unittest.main()
