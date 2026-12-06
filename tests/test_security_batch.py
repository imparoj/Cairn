"""Regression tests for the security batch: custom SQL and regex limits, forged approvals, the access purpose, first-run
bootstrap, request limits, tamper-proof history, stored-HTML validation, classification removal, the sign-in limiter and
the small hardening items."""
import http.client
import os
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import uuid
from http.server import ThreadingHTTPServer

from helpers import ROOT, Client, Server, bootstrapped_server, free_port
from test_access import FIRST_STEP, USERS, iso, request, step_task
from test_api import MockIdP
import access  # noqa: E402
import sources  # noqa: E402
import validate  # noqa: E402
from store import LoginGuard, Store  # noqa: E402

HAS_NODE = bool(shutil.which('node'))
NEEDS_NODE = unittest.skipUnless(HAS_NODE, 'node is needed to build the demo workspace')


def uid(p):
    return f'{p}_{uuid.uuid4().hex[:8]}'


def asset(**kw):
    return dict({'id': uid('as'), 'name': 'sec.table', 'type': 'Table', 'domainId': 'dm_edw', 'status': 'Candidate', 'description': '', 'owner': 'u4',
                 'steward': None, 'classifications': [], 'attrs': {}, 'tier': None, 'certified': None, 'reviewers': [], 'followers': [], 'votes': {'up': [], 'down': []},
                 'versions': [], 'version': 0.1, 'comments': [], 'createdAt': '2026-01-01T00:00:00Z', 'updatedAt': '2026-01-01T00:00:00Z'}, **kw)


class Base(unittest.TestCase):
    env = None

    @classmethod
    def setUpClass(cls):
        cls.srv = bootstrapped_server(env=cls.env)
        cls.admin = Client(cls.srv)
        cls.admin.login('priya')
        cls.users = {}

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def client(self, who):
        if who not in self.users:
            c = Client(self.srv)
            self.assertEqual(c.login(who), 200)
            self.users[who] = c
        return self.users[who]

    def sync(self, who, changes):
        return self.client(who).call('POST', '/api/sync', {'changes': changes})

    def ws(self, who='priya'):
        return self.client(who).call('GET', '/api/workspace')[1]['workspace']

    def item(self, coll, iid, who='priya'):
        return next((x for x in self.ws(who)[coll] if x['id'] == iid), None)


# ------------------------------------------------------------------ 1. custom SQL and regular expressions
@NEEDS_NODE
class CustomChecks(Base):
    def preview(self, who, check, asset_id='c_email'):
        return self.client(who).call('POST', '/api/quality/preview', {'assetId': asset_id, 'check': check})

    def test_custom_sql_is_for_stewards_and_admins(self):
        sql = {'kind': 'sql', 'sql': 'SELECT 100.0'}
        self.assertEqual(self.preview('tom', sql)[0], 403)
        self.assertEqual(self.preview('grace', sql)[0], 403)
        self.assertEqual(self.preview('marcus', sql)[0], 200)
        self.assertEqual(self.preview('priya', sql)[0], 200)

    def test_an_editor_cannot_save_a_rule_with_custom_sql(self):
        rule = {'id': uid('q'), 'name': 'Sneaky', 'assetId': 'c_email', 'dimension': 'Validity', 'threshold': 90, 'results': [], 'check': {'kind': 'sql', 'sql': 'SELECT 100.0'}}
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [rule]}})[0], 403)
        self.assertEqual(self.sync('marcus', {'rules': {'upsert': [rule]}})[0], 200)

    def test_errors_do_not_quote_the_data_or_the_database(self):
        st, r = self.preview('marcus', {'kind': 'sql', 'sql': "SELECT CAST('a@b.example' AS INTEGER) / 0 + email FROM nowhere"})
        self.assertEqual(st, 400)
        self.assertNotIn('a@b.example', r['error'])
        self.assertNotIn('nowhere', r['error'])
        st, r = self.preview('marcus', {'kind': 'sql', 'sql': 'SELECT email FROM customers'})  # more than one number
        self.assertEqual(st, 400)
        self.assertNotIn('@', r['error'])
        self.assertNotIn(ROOT, r['error'])

    def test_a_pattern_is_refused_when_it_is_long_invalid_or_catastrophic(self):
        for name, pat in {'long': 'a' * 501, 'invalid': '([', 'nested repeat': '(a+)+$', 'alternatives': '(a|a)*b'}.items():
            with self.subTest(name):
                st, r = self.preview('tom', {'kind': 'regex', 'pattern': pat}, 'c_net')
                self.assertEqual(st, 400, r)
                self.assertNotIn('Traceback', str(r))
        self.assertEqual(self.preview('tom', {'kind': 'regex', 'pattern': r'^[0-9.]+$'}, 'c_net')[0], 200)

    def test_risky_pattern_screen(self):
        for p in ('(a+)+', '(a*)*', '(a|b)*c', '(.*)*', '(?:x+)+y', '(a|aa)+'):
            self.assertTrue(sources.risky_pattern(p), p)
        for p in (r'^\d{4}-\d{2}-\d{2}$', r'^[A-Z]{2}[0-9]+$', r'(ab)+', r'\(a+\)+', '[(a+)+]', r'^[^@]+@[^@]+$'):
            self.assertFalse(sources.risky_pattern(p), p)
        self.assertTrue(sources.risky_pattern('a*' * 9))

    def test_messages_never_copy_exception_text(self):
        e = ValueError("could not convert string to float: 'secret@example.com'")
        for kind in (None, 'sql', 'range'):
            self.assertNotIn('secret', sources.check_error_message(e, kind))
        self.assertEqual(sources.check_error_message(sqlite3.OperationalError('no such table: hidden_table')), 'The table or column was not found in the source. Scan the source again.')
        self.assertIn('syntax error near "FORM"', sources.check_error_message(sqlite3.OperationalError('near "FORM": syntax error'), 'sql'))
        self.assertEqual(sources.check_error_message(sqlite3.OperationalError('interrupted')), sources.TIMEOUT_MESSAGE)
        self.assertNotIn('/Users', sources.scan_error_message(OSError('/Users/x/secret.db: permission denied')))
        self.assertEqual(sources.scan_error_message(sources.ConnectorError('Database file not found: x.db'), admin=True), 'Database file not found: x.db')
        self.assertNotIn('x.db', sources.scan_error_message(sources.ConnectorError('Database file not found: x.db')))

    def test_a_stored_failure_does_not_carry_the_exception_text(self):
        st, r = self.client('priya').call('POST', '/api/quality/run', {})
        self.assertEqual(st, 200)
        for rule in self.ws()['rules']:
            self.assertNotIn('Traceback', str(rule.get('lastError') or ''))


class SQLiteBudget(unittest.TestCase):
    def test_a_runaway_query_is_stopped_when_the_time_is_up(self):
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, 'x.db')
            c = sqlite3.connect(path)
            c.execute('CREATE TABLE t (n INTEGER)')
            c.executemany('INSERT INTO t VALUES (?)', [(i,) for i in range(200)])
            c.commit()
            c.close()
            src = sources.SQLiteSource({'path': path}, d)
            slow = 'WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 100000000) SELECT COUNT(*) FROM r'
            t0 = time.monotonic()
            with self.assertRaises(sqlite3.Error):
                with src.budget(0.3):
                    src.query(slow)
            self.assertLess(time.monotonic() - t0, 5)
            self.assertEqual(src.query('SELECT COUNT(*) FROM t')[0][0], 200, 'the connection is usable again once the budget is over')
            res = sources.run_check(src, 't', {'kind': 'sql', 'sql': slow}, timeout=0.3)  # run_check wraps the same budget
            self.fail(f'expected a timeout, got {res}')
        except sources.CheckError as e:
            pass
        except sqlite3.Error as e:
            self.assertEqual(sources.check_error_message(e, 'sql'), sources.TIMEOUT_MESSAGE)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_the_regex_check_reads_only_a_capped_number_of_rows(self):
        d = tempfile.mkdtemp()
        old = sources.REGEX_MAX_ROWS
        try:
            path = os.path.join(d, 'x.db')
            c = sqlite3.connect(path)
            c.execute('CREATE TABLE t (v TEXT)')
            c.executemany('INSERT INTO t VALUES (?)', [(f'a{i}',) for i in range(50)])
            c.commit()
            c.close()
            sources.REGEX_MAX_ROWS = 20
            src = sources.SQLiteSource({'path': path}, d)
            res = sources.run_check(src, 't', {'kind': 'regex', 'column': 'v', 'pattern': r'^a\d$'})
            self.assertEqual(res['rows'], 20)
            self.assertIn('first', res['detail'].lower())
        finally:
            sources.REGEX_MAX_ROWS = old
            shutil.rmtree(d, ignore_errors=True)


class FakePostgres(unittest.TestCase):
    """The PostgreSQL connector against a stand-in for psycopg2: read-only transaction, timeout, rollback, own connection for SQL."""

    class Cur:
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, params=None):
            self.conn.log.append(('execute', sql, params))

        def fetchall(self):
            return [(1, 0)]

        def fetchmany(self, n):
            return [(100.0,)]

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    class Conn:
        def __init__(self, log):
            self.log, self.autocommit, self.readonly, self.closed = log, True, None, False

        def set_session(self, **kw):
            self.log.append(('set_session', kw))
            self.readonly = kw.get('readonly')
            self.autocommit = kw.get('autocommit', self.autocommit)

        def cursor(self, *a, **k):
            return FakePostgres.Cur(self)

        def rollback(self):
            self.log.append(('rollback',))

        def commit(self):
            self.log.append(('commit',))

        def close(self):
            self.closed = True

    def setUp(self):
        self.log, self.conns = [], []
        log, conns = self.log, self.conns

        def connect(*a, **kw):
            conns.append((a, kw))
            return FakePostgres.Conn(log)
        fake = type(sys)('psycopg2')
        fake.connect = connect
        fake.extras = type(sys)('psycopg2.extras')
        self.old = sys.modules.get('psycopg2')
        sys.modules['psycopg2'] = fake
        sys.modules['psycopg2.extras'] = fake.extras

    def tearDown(self):
        if self.old is None:
            sys.modules.pop('psycopg2', None)
        else:
            sys.modules['psycopg2'] = self.old
        sys.modules.pop('psycopg2.extras', None)

    def test_a_check_runs_in_a_read_only_transaction_with_a_timeout_and_is_rolled_back(self):
        try:
            src = sources.PostgresSource({'host': 'h', 'database': 'd', 'user': 'u', 'password': 'p'}, ROOT)
        except Exception as e:  # pragma: no cover - depends on how the connector imports its driver
            self.skipTest(f'connector could not be opened against the stand-in driver: {e}')
        sources.run_check(src, 'public.t', {'kind': 'not_null', 'column': 'c'}, timeout=7)
        text = repr(self.log)
        self.assertIn("'readonly': True", text)
        self.assertIn('statement_timeout', text)
        self.assertIn('rollback', text)
        self.assertNotIn("('commit',)", text)
        self.assertTrue(any('default_transaction_read_only' in repr(kw) for _, kw in self.conns), 'the session itself defaults to read-only')

    def test_custom_sql_gets_a_connection_of_its_own(self):
        try:
            src = sources.PostgresSource({'host': 'h', 'database': 'd', 'user': 'u', 'password': 'p'}, ROOT)
        except Exception as e:  # pragma: no cover
            self.skipTest(f'connector could not be opened against the stand-in driver: {e}')
        before = len(self.conns)
        sources.run_check(src, 'public.t', {'kind': 'sql', 'sql': 'SELECT 100.0'}, timeout=7)
        self.assertEqual(len(self.conns), before + 1)


# ------------------------------------------------------------------ 2. approval and certification forgery
@NEEDS_NODE
class ApprovalForgery(Base):
    def test_an_editor_cannot_forge_an_approval_task_and_accept_an_asset(self):
        a = asset(status='Under Review', reviewers=['u2'])  # Marcus is the reviewer, so Tom can't hand the task to himself
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        task = {'id': uid('tk'), 'type': 'Approval', 'title': 'Approve', 'assetId': a['id'], 'assignee': 'u4', 'status': 'Open', 'createdAt': iso(), 'createdBy': 'u4'}
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [task]}})[0], 403, 'no forged task to himself')
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [dict(task, createdBy='u2')]}})[0], 403, 'nor one signed with someone else’s name')
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [dict(task, assetId='tb_fact')]}})[0], 403, 'nor one for an asset that is not under review')
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [dict(task, assignee='u2')]}})[0], 200, 'the real submission is fine')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, status='Accepted')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, certified={'by': 'u4', 'at': iso()})]}})[0], 403)

    def test_a_new_asset_cannot_arrive_accepted_certified_or_with_a_run(self):
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [asset(status='Accepted')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [asset(certified={'by': 'u4', 'at': iso()})]}})[0], 403)
        run = {'id': uid('run'), 'wf': 'wf_x', 'name': 'x', 'trigger': 'certification', 'step': 0, 'steps': [], 'onReject': '', 'startedAt': iso(), 'by': 'u4', 'history': []}
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [asset(workflow=run)]}})[0], 403)
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [asset(status='Accepted')]}})[0], 200, 'a steward may')

    def test_a_forged_run_on_a_real_asset_is_refused(self):
        a = asset(status='Under Review')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        steps = [{'id': 's1', 'name': 'Me', 'assignee': 'user:u4', 'mode': 'any'}]  # the editor wrote his own route
        run = {'id': uid('run'), 'wf': 'wf_x', 'name': 'Mine', 'trigger': 'approval', 'step': 0, 'steps': steps, 'onReject': '', 'startedAt': iso(), 'by': 'u4', 'history': []}
        task = {'id': uid('tk'), 'type': 'Approval', 'title': 'Approve', 'assetId': a['id'], 'assignee': 'u4', 'status': 'Open', 'run': run['id'], 'wfStep': 0, 'createdAt': iso(), 'createdBy': 'u4'}
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, workflow=run)]}, 'tasks': {'upsert': [task]}})[0], 403)

    def test_a_task_that_belongs_to_a_run_cannot_be_rewritten(self):
        w = self.ws()
        steps = [{'id': 's1', 'name': 'Check', 'assignee': 'user:u5', 'mode': 'any'}]
        wf = {'id': 'wf_imm', 'name': 'Report check', 'trigger': 'certification', 'types': ['Report'], 'active': True, 'steps': steps, 'onReject': ''}
        self.assertEqual(self.sync('priya', {'workflows': {'upsert': [wf]}})[0], 200)
        a = next(x for x in w['assets'] if x['id'] == 'rp_churn')
        run = {'id': uid('run'), 'wf': 'wf_imm', 'name': 'Report check', 'trigger': 'certification', 'step': 0, 'steps': steps, 'onReject': '', 'startedAt': iso(), 'by': 'u2', 'history': []}
        task = {'id': uid('tk'), 'type': 'Approval', 'title': 'Check', 'assetId': 'rp_churn', 'assignee': 'u5', 'status': 'Open', 'run': run['id'], 'wfStep': 0, 'createdAt': iso(), 'createdBy': 'u2'}
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [dict(a, workflow=run)]}, 'tasks': {'upsert': [task]}})[0], 200)
        for name, change in {'assignee': {'assignee': 'u4'}, 'asset': {'assetId': 'rp_exec'}, 'step': {'wfStep': 3}, 'run': {'run': 'other'}, 'creator': {'createdBy': 'u5'}}.items():
            with self.subTest(name):
                self.assertEqual(self.sync('grace', {'tasks': {'upsert': [dict(task, **change)]}})[0], 403)
        # the final-step holder may certify; somebody else may not
        decided = dict(a, workflow=None, lastWorkflow=dict(run, outcome='Approved'), certified={'by': 'u5', 'at': iso()})
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [decided]}})[0], 403)
        self.assertEqual(self.sync('grace', {'assets': {'upsert': [decided]}, 'tasks': {'upsert': [dict(task, status='Done', resolution='Approved')]}})[0], 200)

    def test_stewards_and_admins_keep_the_legacy_direct_flow(self):
        a = asset(status='Under Review')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [dict(a, status='Accepted')]}})[0], 200)
        b = asset(status='Under Review')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [b]}})[0], 200)
        self.assertEqual(self.sync('priya', {'assets': {'upsert': [dict(b, status='Accepted')]}})[0], 200)


# ------------------------------------------------------------------ 3. the purpose of an access request
@NEEDS_NODE
class AccessPurpose(Base):
    PURPOSE = 'Quarterly audit of the payroll tie-out for the CFO'

    def make(self):
        acc = request(USERS['grace'], 'p_pii', steps=next(w for w in self.ws()['workflows'] if w['trigger'] == 'access' and w.get('active'))['steps'], purpose=self.PURPOSE)
        task = step_task(acc, FIRST_STEP['p_pii'])
        st, r = self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [task]}})
        self.assertEqual(st, 200, r)
        return acc, task

    def test_people_outside_the_request_see_neither_it_nor_its_task_nor_the_purpose(self):
        acc, task = self.make()
        for who in ('tom',):  # stewards (Marcus, Elena) and admins see every request, an editor outside it sees none
            blob = repr(self.client(who).call('GET', '/api/workspace')[1])
            self.assertNotIn(self.PURPOSE, blob, who)
            self.assertNotIn(task['id'], blob, who)
            ch = repr(self.client(who).call('GET', '/api/changes?since=0')[1])
            self.assertNotIn(self.PURPOSE, ch, who)
            self.assertNotIn(task['id'], ch, who)
        for who in ('grace', 'sam', 'priya'):
            self.assertIn(task['id'], {t['id'] for t in self.ws(who)['tasks']}, who)
        self.assertIn(self.PURPOSE, repr(self.ws('sam')['access']))

    def test_the_task_note_and_the_activity_do_not_carry_the_purpose(self):
        acc, task = self.make()
        blob = repr(self.ws('priya')['tasks']) + repr(self.ws('priya')['activity'])
        self.assertNotIn(self.PURPOSE, blob)
        self.assertNotIn(self.PURPOSE, repr(self.client('tom').call('GET', '/api/changes?since=0')[1]))

    def test_access_activity_is_generic_for_everyone(self):
        acc, task = self.make()
        self.assertEqual(self.sync('grace', {'activity': {'upsert': [{'id': uid('ev'), 'at': iso(), 'user': 'u5', 'verb': 'requested access to', 'target': 'p_pii', 'detail': self.PURPOSE}]}})[0], 200)
        events = [e for e in self.ws('tom')['activity'] if e.get('target') == 'p_pii']
        self.assertTrue(events)
        for e in events:
            if 'access' in e.get('verb', ''):
                self.assertEqual(e['verb'], access.GENERIC_ACCESS_VERB)
                self.assertFalse(e.get('detail'))
        self.assertNotIn(self.PURPOSE, repr(self.ws('priya')['activity']), 'stored generic too, not only filtered on read')

    def test_generic_activity_helper(self):
        ev = access.generic_activity({'id': 'e', 'verb': 'granted access to', 'detail': 'purpose text', 'target': 't', 'user': 'u1'})
        self.assertEqual((ev['verb'], ev['detail']), (access.GENERIC_ACCESS_VERB, ''))
        plain = {'id': 'e', 'verb': 'updated', 'detail': 'x'}
        self.assertEqual(access.generic_activity(plain), plain)

    def test_an_editor_cannot_delete_an_access_task(self):
        acc, task = self.make()
        st, r = self.sync('tom', {'tasks': {'delete': [task['id']]}})
        self.assertEqual(st, 403)


# ------------------------------------------------------------------ 4. first run
@NEEDS_NODE
class FirstRun(unittest.TestCase):
    def test_bootstrap_is_admin_only_and_only_while_unseeded(self):
        from helpers import seed_workspace
        ws = seed_workspace()
        srv = Server()
        try:
            self.assertEqual(Client(srv).call('POST', '/api/bootstrap', {'workspace': ws})[0], 401)
            tom = Client(srv)
            tom.login('tom')
            self.assertEqual(tom.call('POST', '/api/bootstrap', {'workspace': ws})[0], 403)
            admin = Client(srv)
            admin.login('priya')
            self.assertEqual(admin.call('POST', '/api/bootstrap', {'workspace': {'assets': [], 'domains': [{'id': 'bad id<script>'}]}})[0], 400)
            self.assertEqual(admin.call('POST', '/api/bootstrap', {'workspace': ws})[0], 200)
            self.assertEqual(admin.call('POST', '/api/bootstrap', {'workspace': ws})[0], 409)
            self.assertEqual(tom.call('POST', '/api/bootstrap', {'workspace': ws})[0], 403)
        finally:
            srv.stop()

    def test_a_non_demo_install_with_data_is_not_open_to_a_takeover(self):
        srv = Server(env={'CAIRN_DEMO': '0'})
        try:
            env = dict(os.environ, CAIRN_DATA_DIR=os.path.join(srv.dir, 'data'), ADMIN_PW='a-long-admin-password')
            r = __import__('subprocess').run([sys.executable, os.path.join(ROOT, 'server', 'manage.py'), 'create-admin', '--email', 'ada@company.example', '--name', 'Ada',
                                               '--password-env', 'ADMIN_PW'], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            c = Client(srv)
            self.assertEqual(c.call('POST', '/api/login', {'email': 'ada@company.example', 'password': 'a-long-admin-password'})[0], 200)
            self.assertEqual(c.call('GET', '/api/workspace')[0], 200)  # the starter workspace is created on the first load
            self.assertEqual(c.call('POST', '/api/bootstrap', {'workspace': {'assets': []}})[0], 409, 'and counts as seeded')
        finally:
            srv.stop()

    def test_reset_needs_an_admin_and_the_next_load_needs_one_too(self):
        from helpers import seed_workspace
        ws = seed_workspace()
        srv = bootstrapped_server()
        try:
            tom, admin = Client(srv), Client(srv)
            tom.login('tom')
            admin.login('priya')
            self.assertEqual(tom.call('POST', '/api/reset', {})[0], 403)
            self.assertEqual(admin.call('POST', '/api/reset', {})[0], 200)
            self.assertEqual(tom.call('POST', '/api/bootstrap', {'workspace': ws})[0], 403)
            self.assertEqual(admin.call('POST', '/api/bootstrap', {'workspace': ws})[0], 200)
        finally:
            srv.stop()


class SeededFlag(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.d, 'cairn.db'))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_flag_lifecycle(self):
        self.assertFalse(self.store.seeded())
        self.store.mark_seeded()
        self.assertTrue(self.store.seeded())
        self.store.clear_seeded()
        self.assertFalse(self.store.seeded())

    def test_an_emptied_but_seeded_workspace_is_not_treated_as_new(self):
        self.store.write({'assets': {'upsert': [asset(id='a1')]}}, 'u1')
        self.assertTrue(Store(os.path.join(self.d, 'cairn.db')).seeded(), 'a workspace that has assets is seeded, and stays so')
        self.store.write({'assets': {'delete': ['a1']}}, 'u1')
        self.assertTrue(self.store.seeded(), 'deleting everything does not make it look fresh')
        self.assertTrue(Store(os.path.join(self.d, 'cairn.db')).seeded())


# ------------------------------------------------------------------ 5. request limits
def raw(port, data, read=True, wait=5):
    s = socket.create_connection(('127.0.0.1', port), timeout=wait)
    try:
        s.sendall(data)
        if not read:
            return s
        out = b''
        try:
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                out += chunk
                if b'\r\n\r\n' in out and len(out) > 20:
                    break
        except (socket.timeout, ConnectionError):
            pass
        return out
    finally:
        if read:
            s.close()


@NEEDS_NODE
class RequestLimits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = bootstrapped_server(env={'CAIRN_REQUEST_TIMEOUT': '1', 'CAIRN_MAX_THREADS': '3', 'CAIRN_QUEUE_WAIT': '0.3', 'CAIRN_IDLE_TIMEOUT': '30', 'CAIRN_MAX_FRESH_PER_IP': '0'})
        cls.c = Client(cls.srv)
        cls.c.login('priya')

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def post(self, headers, body=b''):
        head = 'POST /api/sync HTTP/1.1\r\nHost: x\r\nX-Cairn: 1\r\nContent-Type: application/json\r\n' + headers + '\r\n\r\n'
        return raw(self.srv.port, head.encode() + body)

    def test_bad_content_lengths_are_refused_with_400(self):
        for cl in ('-1', 'abc', '1e3', '99999999999999999999', '1, 2'):
            with self.subTest(cl):
                self.assertTrue(self.post(f'Content-Length: {cl}').startswith(b'HTTP/1.0 400') or self.post(f'Content-Length: {cl}').startswith(b'HTTP/1.1 400'), cl)

    def test_a_chunked_body_is_refused(self):
        out = self.post('Transfer-Encoding: chunked', b'0\r\n\r\n')
        self.assertIn(b' 400 ', out.split(b'\r\n')[0])

    def test_an_oversized_body_is_refused_before_it_is_read(self):
        out = self.post('Content-Length: 999999999')
        self.assertTrue(out.split(b'\r\n')[0].split()[1] in (b'400', b'413'), out[:60])

    def test_a_silent_client_is_dropped_after_the_timeout(self):
        s = raw(self.srv.port, b'POST /api/sync HTTP/1.1\r\nHost: x\r\nContent-Length: 50\r\n\r\n{', read=False, wait=8)
        try:
            t0 = time.monotonic()
            s.settimeout(8)
            try:
                data = s.recv(4096)
            except (socket.timeout, ConnectionError):
                data = None
            self.assertLess(time.monotonic() - t0, 6, 'the server gave up on the stalled body')
            self.assertNotEqual(data, None)
        finally:
            s.close()

    def test_too_many_connections_get_503_and_the_server_recovers(self):
        held = [raw(self.srv.port, b'GET /api/health HTTP/1.1\r\nHost: x\r\n', read=False) for _ in range(3)]
        try:
            time.sleep(0.3)
            out = raw(self.srv.port, b'GET /api/health HTTP/1.1\r\nHost: x\r\n\r\n', wait=3)
            self.assertIn(b' 503 ', out.split(b'\r\n')[0], out[:80])
        finally:
            for s in held:
                s.close()
        time.sleep(1.5)  # the stalled ones time out and free their threads
        self.assertEqual(Client(self.srv).call('GET', '/api/health')[0], 200)

    def test_a_normal_request_still_works(self):
        self.assertEqual(self.c.call('GET', '/api/workspace')[0], 200)


# ------------------------------------------------------------------ 6. history cannot be rewritten
@NEEDS_NODE
class History(Base):
    def test_activity_is_append_only(self):
        ev = {'id': uid('ev'), 'at': iso(), 'user': 'u4', 'verb': 'updated', 'target': 'tb_fact', 'detail': 'x'}
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [ev]}})[0], 200)
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [dict(ev, detail='rewritten')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'activity': {'delete': [ev['id']]}})[0], 403)
        self.assertEqual(self.sync('priya', {'activity': {'upsert': [dict(ev, detail='admin edit')]}})[0], 200, 'an admin may correct the log')
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [dict(ev, id=uid('ev'), user='u1')]}})[0], 403, 'and nobody writes in another person’s name')

    def test_comments_are_the_authors(self):
        a = asset()
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        mine = {'id': uid('cm'), 'user': 'u4', 'at': iso(), 'text': 'first'}
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, comments=[mine])]}})[0], 200)
        grace = self.sync('grace', {'assets': {'upsert': [dict(a, comments=[dict(mine, text='forged')])]}})
        self.assertEqual(grace[0], 403)
        self.assertEqual(self.sync('grace', {'assets': {'upsert': [dict(a, comments=[])]}})[0], 403, 'nor delete somebody else’s comment')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, comments=[dict(mine, text='edited')])]}})[0], 200, 'the author may edit')
        self.assertEqual(self.sync('priya', {'assets': {'upsert': [dict(a, comments=[])]}})[0], 200, 'an admin may remove one')

    def test_notifications_are_your_own(self):
        # people do notify each other (a mention, a task), so posting a new one is allowed; changing or deleting one is for its owner
        n = {'id': uid('nt'), 'user': 'u5', 'at': iso(), 'text': 'hello', 'href': '#/home', 'read': False, 'kind': 'mention'}
        self.assertEqual(self.sync('tom', {'notifications': {'upsert': [n]}})[0], 200, 'a new notification for someone else')
        self.assertEqual(self.sync('tom', {'notifications': {'upsert': [dict(n, read=True)]}})[0], 403, 'cannot touch it afterwards')
        self.assertEqual(self.sync('tom', {'notifications': {'upsert': [dict(n, text='rewritten')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'notifications': {'delete': [n['id']]}})[0], 403)
        self.assertEqual(self.sync('grace', {'notifications': {'upsert': [dict(n, read=True)]}})[0], 200, 'the owner marks it read')
        self.assertEqual(self.sync('grace', {'notifications': {'delete': [n['id']]}})[0], 200)

    def test_snapshots_are_for_stewards(self):
        s = {'id': '2026-12-01', 'date': '2026-12-01', 'values': {'assets': 10}}
        self.assertEqual(self.sync('tom', {'snapshots': {'upsert': [s]}})[0], 200, 'ignored without an error, so the app keeps working')
        self.assertFalse(any(x.get('date') == '2026-12-01' and x.get('values', {}).get('assets') == 10 for x in self.ws()['snapshots'] if x.get('id') == s['id'] and x.get('values', {}).get('assets') == 10))
        self.assertEqual(self.sync('marcus', {'snapshots': {'upsert': [dict(s, id='2026-12-02', date='2026-12-02')]}})[0], 200)
        self.assertTrue(any(x['date'] == '2026-12-02' for x in self.ws()['snapshots']))
        self.sync('tom', {'snapshots': {'delete': ['2026-12-02']}})  # dropped like his writes
        self.assertTrue(any(x['date'] == '2026-12-02' for x in self.ws()['snapshots']))


# ------------------------------------------------------------------ 7. stored HTML
@NEEDS_NODE
class StoredHtml(Base):
    def test_fields_the_app_renders_unescaped_are_validated(self):
        a = asset()
        bad = {
            'tier': dict(a, id=uid('as'), tier='1"><img src=x onerror=alert(1)>'),
            'tier bool': dict(a, id=uid('as'), tier=True),
            'contract number': dict(a, id=uid('as'), contract={'freshnessHours': '<b>1</b>'}),
            'contract date': dict(a, id=uid('as'), contract={'since': '<i>x</i>'}),
            'classifications': dict(a, id=uid('as'), classifications='PII'),
            'id': dict(a, id='x" onclick="alert(1)'),
        }
        for name, item in bad.items():
            with self.subTest(name):
                self.assertEqual(self.sync('tom', {'assets': {'upsert': [item]}})[0], 403, name)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, tier=2, contract={'freshnessHours': 24, 'minQuality': 99.5, 'since': '2026-01-31'})]}})[0], 200)

    def test_rule_threshold_and_results_must_be_numbers(self):
        r = {'id': uid('q'), 'name': 'n', 'assetId': 'c_email', 'dimension': 'Validity', 'threshold': 90, 'results': [{'date': '2026-12-01', 'pass': 99}]}
        for name, item in {'threshold': dict(r, threshold='9"><x>'), 'range': dict(r, threshold=140), 'nan': dict(r, threshold=None, results=[{'date': 'd', 'pass': '<x>'}])}.items():
            with self.subTest(name):
                self.assertEqual(self.sync('marcus', {'rules': {'upsert': [dict(item, id=uid('q'))]}})[0], 403)
        self.assertEqual(self.sync('marcus', {'rules': {'upsert': [r]}})[0], 200)

    def test_type_colour_abbreviation_and_ids(self):
        t = {'id': 'Sec Type', 'name': 'Sec Type', 'color': '#12ab34', 'abbr': 'ST', 'kind': 'asset'}
        for name, item in {'color': dict(t, color='red;"><script>'), 'abbr': dict(t, abbr='<s>'), 'long abbr': dict(t, abbr='ABCD')}.items():
            with self.subTest(name):
                self.assertEqual(self.sync('priya', {'types': {'upsert': [item]}})[0], 403)
        self.assertEqual(self.sync('priya', {'types': {'upsert': [t]}})[0], 200)

    def test_incident_severity_is_one_of_the_known_values(self):
        t = {'id': uid('tk'), 'type': 'Incident', 'title': 't', 'assetId': 'c_email', 'severity': '<b>x</b>', 'status': 'Open', 'createdAt': iso(), 'createdBy': 'u4'}
        self.assertEqual(self.sync('priya', {'tasks': {'upsert': [t]}})[0], 403)

    def test_import_checks_ids_and_fields_too(self):
        ws = {'assets': [asset(id='ok_1'), asset(id='bad"id', name='x')]}
        st, r = self.admin.call('POST', '/api/import', {'workspace': ws})
        self.assertEqual(st, 400, r)
        ws = {'assets': [asset(id='ok_2', tier='<x>')]}  # an odd value in an old export is left out, and the import says so
        st, r = self.admin.call('POST', '/api/import', {'workspace': ws})
        self.assertEqual(st, 200, r)
        self.assertTrue(any('tier' in w for w in r['warnings']), r)
        self.assertIsNone(next(a for a in self.ws()['assets'] if a['id'] == 'ok_2').get('tier'))

    def test_validate_module(self):
        self.assertTrue(validate.valid_id('a_b.c:d-1'))
        for bad in ('a b', 'a"b', '', 'x' * 81, None, 5, '<x>'):
            self.assertFalse(validate.valid_id(bad), bad)
        with self.assertRaises(ValueError):
            validate.check_item('assets', {'tier': 1.5})
        with self.assertRaises(ValueError):
            validate.check_item('snapshots', {'date': 'x'})
        validate.check_item('assets', {'tier': None})

    def test_headers_restrict_forms_bases_and_framing(self):
        st, body = Client(self.srv).call('GET', '/')
        csp = Client(self.srv).call('GET', '/') and None
        c = Client(self.srv)
        c.call('GET', '/')
        csp = c.last_headers.get('Content-Security-Policy', '')
        for part in ("form-action 'self'", "base-uri 'none'", "frame-ancestors 'none'", "object-src 'none'"):
            self.assertIn(part, csp)

    def test_the_app_has_no_inline_event_handlers_in_its_scripts(self):
        for name in sorted(os.listdir(os.path.join(ROOT, 'src'))):
            if name.endswith('.js'):
                with open(os.path.join(ROOT, 'src', name), encoding='utf-8') as f:
                    text = f.read()
                self.assertIsNone(re.search(r'''\bon(?:click|error|load)\s*=\s*["']''', text), f'{name} has an inline handler')

    def test_the_interpolated_ids_in_attributes_are_escaped(self):
        for name in sorted(os.listdir(os.path.join(ROOT, 'src'))):
            if name.endswith('.js'):
                with open(os.path.join(ROOT, 'src', name), encoding='utf-8') as f:
                    text = f.read()
                for m in re.finditer(r'''(?:data-[\w-]+|href|value|id)="\$\{(?![^}]*(?:esc|CSS\.escape)\()[^}]*(?:\.id|Id)\}"''', text):
                    self.fail(f'{name}: unescaped id in an attribute: {m.group(0)}')


# ------------------------------------------------------------------ 8. classifications
@NEEDS_NODE
class Classifications(Base):
    def test_removing_pii_needs_a_steward(self):
        a = asset(classifications=['PII', 'Internal'])
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [a]}})[0], 200)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, classifications=['Internal'])]}})[0], 403)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, classifications=['PII', 'Internal', 'Confidential'])]}})[0], 200, 'adding is fine')
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [dict(a, classifications=['Internal'])]}})[0], 200)

    def test_detected_personal_data_counts_as_sensitive(self):
        a, plain = asset(live={'detected': ['email']}), asset()
        assets = {a['id']: a, plain['id']: plain}
        self.assertTrue(access.is_sensitive(a['id'], assets, {}))
        self.assertFalse(access.is_sensitive(plain['id'], assets, {}))
        a['live'] = {'detected': []}
        self.assertFalse(access.is_sensitive(a['id'], assets, {}))

    def test_an_editor_cannot_edit_the_scan_result(self):
        a = asset()
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, live={'detected': ['email']})]}})[0], 403, 'not on a new asset')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, live={'detected': ['email']})]}})[0], 403, 'nor on an existing one')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, source={'connection': 'cn_edw'})]}})[0], 403)


# ------------------------------------------------------------------ 9. the sign-in limiter
class LoginGuardUnit(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.g = LoginGuard(free=3, max_wait=60, forget=3600, ip_limit=10, ip_window=600, clock=lambda: self.now)

    def test_the_first_failures_are_free_then_the_wait_doubles(self):
        for _ in range(3):
            self.assertEqual(self.g.wait('a@x', '1.1.1.1')[0], 0)
            self.g.fail('a@x', '1.1.1.1')
        waits = []
        for _ in range(4):
            w, why = self.g.wait('a@x', '1.1.1.1')
            self.assertEqual(why, 'account')
            waits.append(w)
            self.now += w
            self.g.fail('a@x', '1.1.1.1')
        self.assertEqual(waits, [1, 2, 4, 8])

    def test_a_correct_password_clears_the_wait(self):
        for _ in range(5):
            self.g.fail('a@x', '1.1.1.1')
        self.now += 120
        self.assertEqual(self.g.wait('a@x', '1.1.1.1')[0], 0)
        self.g.success('a@x')
        self.g.fail('a@x', '1.1.1.1')
        self.assertEqual(self.g.wait('a@x', '1.1.1.1')[0], 0)

    def test_the_wait_is_capped(self):
        for _ in range(40):
            self.now += 100
            self.g.fail('a@x', '1.1.1.1')
        self.assertLessEqual(self.g.wait('a@x', '1.1.1.1')[0], 60)

    def test_one_address_spraying_many_accounts_is_blocked(self):
        for i in range(10):
            self.g.fail(f'user{i}@x', '9.9.9.9')
        self.assertEqual(self.g.wait('fresh@x', '9.9.9.9')[0], 0, 'the limit itself costs nothing')
        self.g.fail('user10@x', '9.9.9.9')
        w, why = self.g.wait('fresh@x', '9.9.9.9')
        self.assertEqual((w, why), (1, 'address'))
        self.assertEqual(self.g.wait('fresh@x', '8.8.8.8')[0], 0)
        waits = []
        for _ in range(8):  # a slowdown that doubles, up to the cap, never a ten-minute block
            self.now += w
            self.g.fail('x@x', '9.9.9.9')
            w = self.g.wait('fresh@x', '9.9.9.9')[0]
            waits.append(w)
        self.assertEqual(waits[:5], [2, 4, 8, 16, 32])
        self.assertLessEqual(max(waits), 60)
        self.now += 601
        self.assertEqual(self.g.wait('fresh@x', '9.9.9.9')[0], 0)

    def test_a_known_browser_skips_the_account_wait_but_not_the_address_slowdown(self):
        for _ in range(8):
            self.g.fail('a@x', '1.1.1.1')
        self.assertEqual(self.g.wait('a@x', '2.2.2.2')[1], 'account')
        self.assertEqual(self.g.wait('a@x', '2.2.2.2', known=True), (0, None))
        before = self.g.accounts['a@x'][0]
        self.g.fail('a@x', '2.2.2.2', known=True)
        self.assertEqual(self.g.accounts['a@x'][0], before, 'its mistakes do not lock the account for others')
        for _ in range(12):
            self.g.fail('b@x', '3.3.3.3', known=True)
        self.assertEqual(self.g.wait('a@x', '3.3.3.3', known=True)[1], 'address')

    def test_a_refused_try_during_a_wait_does_not_extend_it(self):
        for _ in range(4):
            self.g.fail('a@x', '1.1.1.1')
        w1 = self.g.wait('a@x', '1.1.1.1')[0]
        w2 = self.g.wait('a@x', '1.1.1.1')[0]
        self.assertEqual(w1, w2)

    def test_old_entries_are_forgotten_and_the_tables_are_capped(self):
        self.g.fail('old@x', '5.5.5.5')
        self.now += 4000
        self.g.MAX_KEYS = 5
        for i in range(8):
            self.g.fail(f'k{i}@x', f'10.0.0.{i}')
        self.assertNotIn('old@x', self.g.accounts)
        self.assertLessEqual(len(self.g.accounts), 8)
        self.g.MAX_KEYS = 3
        self.g.fail('z@x', '7.7.7.7')
        self.assertLessEqual(len(self.g.accounts), 4)


@NEEDS_NODE
class LoginHttp(unittest.TestCase):
    def test_backoff_message_retry_after_and_other_accounts_unaffected(self):
        srv = bootstrapped_server()
        try:
            c = Client(srv)
            for _ in range(5):
                self.assertEqual(c.login('sam', 'wrong'), 401)
            st, r = c.call('POST', '/api/login', {'email': 'sam@harbor.example', 'password': 'harbor-demo'})
            self.assertEqual(st, 429)
            self.assertIn('Retry-After', c.last_headers)
            self.assertGreaterEqual(int(c.last_headers['Retry-After']), 1)
            self.assertIn('error', r)
            self.assertEqual(Client(srv).login('grace'), 200, 'one account’s wait does not lock the others out')
        finally:
            srv.stop()

    def test_forwarded_for_is_ignored_unless_the_proxy_is_trusted(self):
        for trust, blocked in (('0', True), ('1', False)):
            srv = bootstrapped_server(env={'CAIRN_TRUST_PROXY': trust})
            try:
                conn = http.client.HTTPConnection('127.0.0.1', srv.port, timeout=5)
                codes = []
                for i in range(40):
                    body = '{"email":"nobody%d@x.example","password":"wrong"}' % i
                    conn.request('POST', '/api/login', body, {'Content-Type': 'application/json', 'X-Cairn': '1', 'X-Forwarded-For': f'203.0.113.{i}'})
                    r = conn.getresponse()
                    r.read()
                    codes.append(r.status)
                self.assertEqual(429 in codes, blocked, (trust, set(codes)))
                conn.close()
            finally:
                srv.stop()


# ------------------------------------------------------------------ 10. small hardening
@NEEDS_NODE
class Hardening(Base):
    def test_bad_numbers_and_bodies_are_400_not_500(self):
        c = self.client('priya')
        for path in ('/api/search?q=x&limit=abc', '/api/search?q=x&limit=1e9x', '/api/changes?since=zzz', '/api/audit?limit=x'):
            self.assertEqual(c.call('GET', path)[0], 400, path)
        for path in ('/api/sync', '/api/quality/preview', '/api/assistant', '/api/import'):
            self.assertEqual(c.call('POST', path, [1, 2])[0], 400, path)
            self.assertEqual(c.call('POST', path, 'text')[0], 400, path)
        self.assertEqual(c.call('GET', '/api/search?q=x&limit=5')[0], 200)

    def test_backups_before_import_and_reset_and_rotation_is_per_kind(self):
        srv = bootstrapped_server()
        try:
            admin = Client(srv)
            admin.login('priya')
            ws = admin.call('GET', '/api/workspace')[1]['workspace']
            kinds = lambda: [b['kind'] for b in admin.call('GET', '/api/backups')[1]['backups']]
            self.assertEqual(admin.call('POST', '/api/import', {'workspace': ws})[0], 200)
            self.assertIn('pre-import', kinds())
            for _ in range(3):
                time.sleep(1.1)
                admin.call('POST', '/api/backups', {})
            self.assertIn('pre-import', kinds(), 'manual backups do not push the safety copy out')
            self.assertEqual(admin.call('POST', '/api/reset', {})[0], 200)
            self.assertIn('pre-reset', kinds())
            self.assertEqual(kinds().count('manual'), 3)
        finally:
            srv.stop()

    def test_backup_groups_prune_only_themselves(self):
        d = tempfile.mkdtemp()
        try:
            store = Store(os.path.join(d, 'cairn.db'))
            out = os.path.join(d, 'b')
            for label in ('auto', 'manual', 'auto', 'manual', 'auto'):
                p = store.backup(out, keep=2, label=label, group=label)
                os.utime(p, None)
                time.sleep(1.05)
            kinds = sorted(b['kind'] for b in Store.backups(out))
            self.assertEqual(kinds, ['auto', 'auto', 'manual', 'manual'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_viewer_cannot_make_or_list_backups(self):
        self.assertEqual(self.client('grace').call('POST', '/api/backups', {})[0], 403)


@NEEDS_NODE
class SsoHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idp = ThreadingHTTPServer(('127.0.0.1', free_port()), MockIdP)
        cls.idp.who = 'tom@harbor.example'
        threading.Thread(target=cls.idp.serve_forever, daemon=True).start()
        cls.srv = bootstrapped_server(env={'CAIRN_OIDC_ISSUER': f'http://localhost:{cls.idp.server_port}', 'CAIRN_OIDC_CLIENT_ID': 'cairn',
                                           'CAIRN_OIDC_CLIENT_SECRET': 'test-secret', 'CAIRN_OIDC_LABEL': 'TestIdP', 'CAIRN_OIDC_NEW_USER_ROLE': 'viewer'})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.idp.shutdown()

    def begin(self):
        """Start sign-in as 'victim' and let the provider send back the callback address, without following it."""
        victim = Client(self.srv, follow=False)
        victim.call('GET', '/api/sso/start')
        auth = victim.last_headers['Location']
        self.assertIn('cairn_sso', victim.last_headers.get('Set-Cookie', ''))
        self.assertIn('HttpOnly', victim.last_headers['Set-Cookie'])
        import urllib.request
        from helpers import NoRedirect
        try:  # the provider "signs the person in" and sends the browser back to Cairn; we read where without going there
            urllib.request.build_opener(NoRedirect()).open(auth)
        except urllib.error.HTTPError as e:
            return victim, e.headers['Location']
        self.fail('the provider did not redirect')

    def test_the_callback_works_only_in_the_browser_that_started_it(self):
        self.idp.who = 'tom@harbor.example'
        victim, callback = self.begin()
        path = urllib.parse.urlparse(callback)
        target = path.path + '?' + path.query
        attacker = Client(self.srv, follow=False)  # a different browser carrying the victim's callback link
        attacker.call('GET', target)
        self.assertIn('sso-error', attacker.last_headers.get('Location', ''))
        self.assertEqual(attacker.call('GET', '/api/me')[0], 401)
        self.assertEqual(victim.call('GET', '/api/sso/callback?' + path.query)[0], 302)
        self.assertNotIn('sso-error', victim.last_headers.get('Location', ''))
        self.assertEqual(victim.call('GET', '/api/me')[0], 200)

    def test_a_state_works_once(self):
        self.idp.who = 'tom@harbor.example'
        victim, callback = self.begin()
        q = urllib.parse.urlparse(callback).query
        victim.call('GET', '/api/sso/callback?' + q)
        again = Client(self.srv, follow=False)
        again.cookies = None
        victim.call('GET', '/api/sso/callback?' + q)
        self.assertIn('sso-error', victim.last_headers.get('Location', ''))


class SsoUnit(unittest.TestCase):
    def provider(self, **info):
        import sso
        o = sso.OIDC({'CAIRN_OIDC_ISSUER': 'https://idp.example', 'CAIRN_OIDC_CLIENT_ID': 'c', 'CAIRN_OIDC_CLIENT_SECRET': 's'})
        o._meta = {'authorization_endpoint': 'https://idp.example/a', 'token_endpoint': 'https://idp.example/t', 'userinfo_endpoint': 'https://idp.example/u'}
        o._post_form = lambda url, form: {'access_token': 'tok'}
        o._get = lambda url, headers=None: dict({'email': 'a@x.example', 'name': 'A'}, **info)
        return o

    def login(self, o):
        url, state = o.start('http://localhost:1')
        return o.finish('code', state)

    def test_the_state_cap_evicts_the_oldest(self):
        import sso
        o = self.provider()
        first = o.start('http://localhost:1')[1]
        for _ in range(sso.MAX_STATES + 20):
            o.start('http://localhost:1')
        self.assertLessEqual(len(o._states), sso.MAX_STATES)
        self.assertNotIn(first, o._states)

    def test_an_unverified_address_is_refused(self):
        import sso
        for v in (False, 'false', 'FALSE'):
            with self.subTest(v):
                with self.assertRaises(sso.SSOError):
                    self.login(self.provider(email_verified=v))
        self.assertEqual(self.login(self.provider(email_verified=True))[0], 'a@x.example')
        self.assertEqual(self.login(self.provider())[0], 'a@x.example', 'a provider that does not report it is accepted')


if __name__ == '__main__':
    unittest.main()
