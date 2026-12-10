"""Regression tests for the second round of the security batch (the review of the first): self-approval, idle sockets, TLS handshakes,
tiers, count oracles, the sign-in limiter, first run, contains relations, history and what non-admins are told about sources."""
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

from helpers import ROOT, Client, Server, bootstrapped_server, seed_workspace
from test_security_batch import Base, NEEDS_NODE, asset, iso, uid
import access  # noqa: E402
import sources  # noqa: E402
import validate  # noqa: E402
from store import Store  # noqa: E402


def run_of(wf, by, trigger):
    return {'id': uid('run'), 'wf': wf['id'], 'name': wf['name'], 'trigger': trigger, 'step': 0, 'steps': wf['steps'], 'onReject': '', 'startedAt': iso(), 'by': by, 'history': []}


def approval_task(aid, assignee, by, **kw):
    return dict({'id': uid('tk'), 'type': 'Approval', 'title': 'Approve', 'assetId': aid, 'assignee': assignee, 'status': 'Open', 'createdAt': iso(), 'createdBy': by}, **kw)


# ------------------------------------------------------------------ 1. self-approval and self-certification
@NEEDS_NODE
class SelfApproval(Base):
    def test_a_plain_review_is_never_routed_to_its_submitter(self):
        a = asset(status='Under Review', owner='u4')  # Tom owns it and is its only reviewer
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [approval_task(a['id'], 'u4', 'u4')]}})[0], 403)
        st, r = self.sync('tom', {'tasks': {'upsert': [approval_task(a['id'], 'u2', 'u4')]}})  # a steward does
        self.assertEqual(st, 200, r)

    def test_the_reviewers_cannot_be_made_himself_in_the_same_save(self):
        a = asset(owner='u2', reviewers=['u2'])
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [a]}})[0], 200)
        mine = dict(a, reviewers=['u4'], status='Under Review')
        task = approval_task(a['id'], 'u4', 'u4')
        st, r = self.sync('tom', {'assets': {'upsert': [mine]}, 'tasks': {'upsert': [task]}})
        self.assertEqual(st, 403, r)
        self.assertIn('being reviewed', r['error'])
        self.assertEqual(self.item('assets', a['id'])['reviewers'], ['u2'])

    def test_who_reviews_cannot_change_while_a_review_is_open_unless_you_are_a_steward(self):
        a = asset(status='Under Review', owner='u2', reviewers=['u2'])
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [a]}})[0], 200)
        self.assertEqual(self.sync('marcus', {'tasks': {'upsert': [approval_task(a['id'], 'u1', 'u2')]}})[0], 200)
        for change in ({'reviewers': ['u4']}, {'steward': 'u4'}, {'owner': 'u4'}, {'ownerTeam': 'tm_fin'}):
            with self.subTest(change):
                self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, **change)]}})[0], 403)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, description='an ordinary edit')]}})[0], 200)
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [dict(a, reviewers=['u2', 'u3'])]}})[0], 200)

    def test_a_run_cannot_be_routed_to_its_submitter(self):
        wf = next(w for w in self.ws()['workflows'] if w['id'] == 'wf_glossary')  # steward, then the reviewers
        a = asset(type='Business Term', domainId='dm_cg', status='Under Review', owner='u4', steward='u4', reviewers=['u4'])
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [dict(a, steward='u2', reviewers=['u2'])]}})[0], 200)
        stored = self.item('assets', a['id'])
        run = run_of(wf, 'u4', 'approval')
        st, r = self.sync('tom', {'assets': {'upsert': [dict(stored, workflow=run)]}, 'tasks': {'upsert': [approval_task(a['id'], 'u4', 'u4', run=run['id'], wfStep=0)]}})
        self.assertEqual(st, 403, r)
        st, r = self.sync('tom', {'assets': {'upsert': [dict(stored, workflow=run)]}, 'tasks': {'upsert': [approval_task(a['id'], 'u2', 'u4', run=run['id'], wfStep=0)]}})
        self.assertEqual(st, 200, r)

    def test_eligibility_helpers_never_return_the_submitter(self):
        users = {'u1', 'u2', 'u4'}
        roles = {'u1': 'admin', 'u2': 'steward', 'u4': 'editor'}
        a = {'id': 'x', 'owner': 'u4', 'steward': 'u4', 'reviewers': ['u4']}
        self.assertEqual(access.eligible_reviewers(a, 'u4', users, roles), {'u1', 'u2'})
        self.assertNotIn('u4', access.eligible_for_run({'assignee': 'reviewers'}, a, 'u4', {}, users, roles))
        self.assertNotIn('u4', access.eligible_for_run({'assignee': 'owner'}, a, 'u4', {}, users, roles))
        self.assertEqual(access.eligible_for_run({'assignee': 'role:steward'}, a, 'u2', {}, users, roles), {'u1'})

    def test_an_approval_run_can_accept_but_never_certify(self):
        wf = {'id': 'wf_rev2', 'name': 'Report review', 'trigger': 'approval', 'types': ['Report'], 'active': True, 'onReject': '', 'steps': [{'id': 's1', 'name': 'Check', 'assignee': 'user:u5', 'mode': 'any'}]}
        self.assertEqual(self.sync('priya', {'workflows': {'upsert': [wf]}})[0], 200)
        a = asset(type='Report', domainId='dm_bi', status='Under Review', owner='u2')
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [a]}})[0], 200)
        run = run_of(wf, 'u2', 'approval')
        task = approval_task(a['id'], 'u5', 'u2', run=run['id'], wfStep=0)
        st, r = self.sync('marcus', {'assets': {'upsert': [dict(a, workflow=run)]}, 'tasks': {'upsert': [task]}})
        self.assertEqual(st, 200, r)
        end = dict(run, endedAt=iso(), outcome='Approved', history=[{'step': 0, 'name': 'Check', 'user': 'u5', 'at': iso(), 'decision': 'Approved'}])
        done = dict(task, status='Done', resolution='Approved', closedAt=iso(), decidedBy='u5')
        both = dict(a, workflow=None, lastWorkflow=end, status='Accepted', certified={'by': 'u5', 'at': iso()})
        self.assertEqual(self.sync('grace', {'assets': {'upsert': [both]}, 'tasks': {'upsert': [done]}})[0], 403, 'accepted AND certified in one go')
        self.assertEqual(self.sync('grace', {'assets': {'upsert': [dict(both, certified=None)]}, 'tasks': {'upsert': [done]}})[0], 200)
        self.assertEqual(self.item('assets', a['id'])['status'], 'Accepted')
        self.assertFalse(self.item('assets', a['id']).get('certified'))

    def test_certifying_needs_a_certification_run_or_an_admin_while_a_certification_workflow_is_active(self):
        a = asset(status='Accepted', owner='u2')
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [a]}})[0], 200)
        cert = {'by': 'u2', 'at': iso()}
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [dict(a, certified=cert)]}})[0], 403, 'a steward goes through the workflow')
        self.assertEqual(self.sync('priya', {'assets': {'upsert': [dict(a, certified=dict(cert, by='u1'))]}})[0], 200)

    def test_without_a_certification_workflow_a_steward_may_certify(self):
        srv = bootstrapped_server()
        try:
            admin, marcus = Client(srv), Client(srv)
            admin.login('priya')
            marcus.login('marcus')
            ws = admin.call('GET', '/api/workspace')[1]['workspace']
            wf = next(w for w in ws['workflows'] if w['trigger'] == 'certification')
            self.assertEqual(admin.call('POST', '/api/sync', {'changes': {'workflows': {'upsert': [dict(wf, active=False)]}}})[0], 200)
            a = next(x for x in ws['assets'] if x['id'] == 'tb_stgo')
            st, r = marcus.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [dict(a, certified={'by': 'u2', 'at': iso()})]}}})
            self.assertEqual(st, 200, r)
        finally:
            srv.stop()


# ------------------------------------------------------------------ 2 and 3. idle sockets, per-address limits, TLS handshakes
class Sockets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Server(env={'CAIRN_DEMO_AUTOSEED': '0'})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def test_the_default_limits(self):
        sys.path.insert(0, os.path.join(ROOT, 'server'))
        import server
        self.assertEqual((server.MAX_THREADS, server.IDLE_TIMEOUT, server.REQUEST_TIMEOUT), (256, 5, 30))

    def test_a_silent_connection_is_dropped_after_the_idle_timeout(self):
        srv = Server(env={'CAIRN_IDLE_TIMEOUT': '1'})
        try:
            s = socket.create_connection(('127.0.0.1', srv.port))
            s.settimeout(6)
            t0 = time.monotonic()
            self.assertEqual(s.recv(10), b'')  # the server closed it
            self.assertLess(time.monotonic() - t0, 4)
            s.close()
        finally:
            srv.stop()

    def test_a_keep_alive_connection_that_goes_quiet_is_closed_too(self):
        srv = Server(env={'CAIRN_IDLE_TIMEOUT': '1'})
        try:
            h = http.client.HTTPConnection('127.0.0.1', srv.port, timeout=5)
            h.request('GET', '/api/health')
            r = h.getresponse()
            r.read()
            self.assertEqual(r.status, 200)
            self.assertIn('timeout=1', r.getheader('Keep-Alive') or '')
            time.sleep(2.5)
            h.sock.settimeout(3)
            self.assertEqual(h.sock.recv(10), b'')
            h.close()
        finally:
            srv.stop()

    def test_sixty_four_silent_sockets_do_not_keep_a_real_request_out(self):
        socks = [socket.create_connection(('127.0.0.1', self.srv.port)) for _ in range(64)]
        try:
            time.sleep(0.4)
            self.assertEqual(Client(self.srv).call('GET', '/api/health')[0], 200)
        finally:
            for s in socks:
                s.close()

    def test_seventy_keep_alive_pollers_get_no_503(self):
        c = Client(self.srv)
        c.login('grace')
        conn = http.client.HTTPConnection('127.0.0.1', self.srv.port)
        conn.request('POST', '/api/login', json.dumps({'email': 'grace@harbor.example', 'password': 'harbor-demo'}), {'X-Cairn': '1', 'Content-Type': 'application/json'})
        r = conn.getresponse()
        r.read()
        cookie = r.getheader('Set-Cookie').split(';')[0]
        conn.close()
        codes, lock = {}, threading.Lock()

        def tab():
            h = http.client.HTTPConnection('127.0.0.1', self.srv.port, timeout=10)
            for _ in range(4):
                try:
                    h.request('GET', '/api/changes?since=0', headers={'Cookie': cookie})
                    resp = h.getresponse()
                    resp.read()
                    k = resp.status
                except Exception as e:
                    k = type(e).__name__
                with lock:
                    codes[k] = codes.get(k, 0) + 1
                time.sleep(1)
        th = [threading.Thread(target=tab) for _ in range(70)]
        [t.start() for t in th]
        [t.join() for t in th]
        self.assertEqual(set(codes), {200}, codes)

    def test_when_every_slot_is_busy_a_new_connection_waits_for_one(self):
        srv = Server(env={'CAIRN_MAX_THREADS': '2', 'CAIRN_QUEUE_WAIT': '4', 'CAIRN_REQUEST_TIMEOUT': '1', 'CAIRN_MAX_FRESH_PER_IP': '0'})
        try:
            held = []
            for _ in range(2):  # half a request each: they hold a slot until the 1 s request timeout
                s = socket.create_connection(('127.0.0.1', srv.port))
                s.sendall(b'GET /api/health HTTP/1.1\r\nHost: x\r\n')
                held.append(s)
            time.sleep(0.3)
            t0 = time.monotonic()
            h = http.client.HTTPConnection('127.0.0.1', srv.port, timeout=8)
            h.request('GET', '/api/health')
            r = h.getresponse()
            self.assertEqual(r.status, 200)
            self.assertGreater(time.monotonic() - t0, 0.3, 'it waited for a slot')
            for s in held:
                s.close()
        finally:
            srv.stop()

    def test_no_slot_in_time_is_a_503(self):
        srv = Server(env={'CAIRN_MAX_THREADS': '1', 'CAIRN_QUEUE_WAIT': '0.5', 'CAIRN_REQUEST_TIMEOUT': '8', 'CAIRN_MAX_FRESH_PER_IP': '0'})
        try:
            s = socket.create_connection(('127.0.0.1', srv.port))
            s.sendall(b'GET /api/health HTTP/1.1\r\nHost: x\r\n')
            time.sleep(0.3)
            h = http.client.HTTPConnection('127.0.0.1', srv.port, timeout=8)
            h.request('GET', '/api/health')
            self.assertEqual(h.getresponse().status, 503)
            s.close()
        finally:
            srv.stop()


@unittest.skipUnless(shutil.which('openssl'), 'openssl is not available')
class TlsHandshake(unittest.TestCase):
    def test_a_client_that_never_starts_the_handshake_does_not_freeze_https(self):
        import ssl
        import urllib.request
        d = tempfile.mkdtemp()
        cert, key = os.path.join(d, 'c.pem'), os.path.join(d, 'k.pem')
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=localhost', '-keyout', key, '-out', cert], check=True, capture_output=True)
        srv = Server(args=['--cert', cert, '--key', key], tls=True, env={'CAIRN_HANDSHAKE_TIMEOUT': '2'})
        try:
            ctx = ssl._create_unverified_context()
            self.assertEqual(urllib.request.urlopen(srv.url + '/api/health', context=ctx, timeout=5).status, 200)
            silent = [socket.create_connection(('127.0.0.1', srv.port)) for _ in range(3)]  # TCP only, no ClientHello
            time.sleep(0.4)
            t0 = time.monotonic()
            self.assertEqual(urllib.request.urlopen(srv.url + '/api/health', context=ctx, timeout=8).status, 200)
            self.assertLess(time.monotonic() - t0, 2)
            time.sleep(2.5)  # the silent ones are dropped when their handshake time is up
            silent[0].settimeout(2)
            self.assertEqual(silent[0].recv(10), b'')
            for s in silent:
                s.close()
        finally:
            srv.stop()
            shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ 4. tiers and legacy values
@NEEDS_NODE
class Tiers(Base):
    def test_tier_four_is_allowed_everywhere(self):
        a = asset(tier=4)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        st, r = self.client('tom').call('POST', '/api/v1/assets/' + a['id'], {'tier': 3})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, tier=5)]}})[0], 403)
        with open(os.path.join(ROOT, 'src', '30-renderers.js'), encoding='utf-8') as f:
            self.assertIn('[1, 2, 3, 4].includes(Number(t))', f.read())

    def test_only_changed_fields_are_checked_so_legacy_items_stay_editable(self):
        old = {'id': 'x', 'tier': 9, 'description': 'a'}
        validate.check_item('assets', dict(old, description='b'), old)
        with self.assertRaises(validate.Invalid) as e:
            validate.check_item('assets', dict(old, tier=8), old)
        self.assertEqual(e.exception.field, 'tier')
        with self.assertRaises(validate.Invalid):
            validate.check_item('assets', old)  # a new item is checked in full

    def test_the_seed_and_older_exports_validate(self):
        ws = seed_workspace()
        self.assertEqual(validate.check_workspace(ws), [])
        legacy = json.loads(json.dumps(ws))
        for a in legacy['assets'][:3]:
            a['tier'] = '2'  # an old export that stored tiers as text
        for r in legacy['rules'][:1]:
            r['threshold'] = '95'
        warnings = validate.check_workspace(legacy, clean=True)
        self.assertEqual(len(warnings), 4)
        self.assertTrue(all('Left out' in w for w in warnings))
        self.assertNotIn('tier', legacy['assets'][0])

    def test_an_import_with_old_values_loads_and_says_what_it_left_out(self):
        ws = self.ws()
        bad = json.loads(json.dumps(ws))
        bad['assets'][0]['tier'] = 'high'
        st, r = self.admin.call('POST', '/api/import', {'workspace': bad})
        self.assertEqual(st, 200, r)
        self.assertEqual(len(r['warnings']), 1)
        self.assertIn('tier', r['warnings'][0])
        bad['assets'][1]['id'] = 'bad id<x>'
        self.assertEqual(self.admin.call('POST', '/api/import', {'workspace': bad})[0], 400, 'an id can’t be repaired, so the file is refused')


# ------------------------------------------------------------------ 5. count oracle on sensitive data
@NEEDS_NODE
class CountOracle(Base):
    env = {'CAIRN_PREVIEW_LIMIT': '6'}

    def preview(self, who, aid, check):
        return self.client(who).call('POST', '/api/quality/preview', {'assetId': aid, 'check': check})

    def test_previews_on_personal_data_are_for_stewards(self):
        rx = {'kind': 'regex', 'pattern': '^a'}
        st, r = self.preview('tom', 'c_email', rx)  # a PII column
        self.assertEqual(st, 403)
        self.assertIn('steward', r['error'])
        self.assertEqual(self.preview('tom', 'tb_cust', {'kind': 'not_null', 'column': 'customer_id'})[0], 403, 'a table that holds a PII column')
        self.assertEqual(self.preview('marcus', 'c_email', rx)[0], 200)
        self.assertEqual(self.preview('tom', 'c_net', {'kind': 'regex', 'pattern': '^1'})[0], 200, 'not personal data')

    def test_a_column_of_a_personal_data_table_counts_as_personal(self):
        t = asset(type='Table', classifications=['PII'], source={'conn': 'cn_edw', 'table': 'analytics.fact_sales'})
        c = asset(type='Column', name='sec.col', source={'conn': 'cn_edw', 'table': 'analytics.fact_sales', 'column': 'channel'})
        rel = {'id': uid('r'), 'type': 'contains', 'source': t['id'], 'target': c['id']}
        self.assertEqual(self.sync('priya', {'assets': {'upsert': [t, c]}, 'relations': {'upsert': [rel]}})[0], 200)  # (only an admin links an asset to a source by hand)
        self.assertEqual(self.preview('tom', c['id'], {'kind': 'not_null'})[0], 403)

    def test_a_preview_on_one_column_naming_another_is_judged_by_the_one_it_reads(self):
        # the check runs on the named column of the column's table; that column's name gives nothing away, its classification does
        src = {'conn': 'cn_edw', 'table': 'analytics.fact_sales'}
        t = asset(type='Table', source=src)
        c1 = asset(type='Column', name='sec.channel', source=dict(src, column='channel'))
        c2 = asset(type='Column', name='sec.net_amount', classifications=['PII'], source=dict(src, column='net_amount'))
        rels = [{'id': uid('r'), 'type': 'contains', 'source': t['id'], 'target': x['id']} for x in (c1, c2)]
        self.assertEqual(self.sync('priya', {'assets': {'upsert': [t, c1, c2]}, 'relations': {'upsert': rels}})[0], 200)
        self.assertEqual(self.preview('tom', c1['id'], {'kind': 'not_null', 'column': 'net_amount'})[0], 403)
        self.assertEqual(self.preview('marcus', c1['id'], {'kind': 'not_null', 'column': 'net_amount'})[0], 200)
        # a steward may save it; when it runs, the failing values it reads are still not kept as samples, as on the PII column itself
        rule = {'id': uid('q'), 'name': 'r', 'assetId': c1['id'], 'dimension': 'Validity', 'threshold': 90, 'results': [],
                'check': {'kind': 'regex', 'column': 'net_amount', 'pattern': '^zzz$'}}
        self.assertEqual(self.sync('marcus', {'rules': {'upsert': [rule]}})[0], 200)
        st, r = self.client('marcus').call('POST', '/api/quality/run', {'rules': [rule['id']]})
        self.assertEqual((st, r['ran']), (200, 1), r)
        last = self.item('rules', rule['id'])['results'][-1]
        self.assertGreater(last['failed'], 0)
        self.assertEqual((last.get('samplesWithheld'), last.get('samples')), (True, None))

    def test_what_a_scan_detected_counts_as_personal(self):
        # the same rule as the privacy step of an access request (live.detected, not only the classification and the column's name)
        a = {'t': {'id': 't', 'classifications': []}, 'c': {'id': 'c', 'classifications': [], 'live': {'detected': ['email']}}}
        self.assertTrue(access.target_sensitive('c', a, {}))
        self.assertTrue(access.target_sensitive('t', a, {'t': ['c']}))
        self.assertFalse(access.target_sensitive('t', a, {}))
        a['t']['classifications'] = ['Sensitive']
        self.assertTrue(access.target_sensitive('c', a, {'t': ['c']}), 'inside a Sensitive table')

    def test_previews_are_rate_limited_per_person(self):
        codes = [self.preview('elena', 'c_net', {'kind': 'row_count'})[0] for _ in range(8)]
        self.assertEqual(codes[:6], [200] * 6)
        self.assertEqual(codes[6:], [429, 429])
        self.assertEqual(self.preview('sam', 'c_net', {'kind': 'row_count'})[0], 200, 'someone else is not affected')


# ------------------------------------------------------------------ 6. the sign-in limiter
def jar_of(client):
    import urllib.request
    return next(h.cookiejar for h in client.op.handlers if isinstance(h, urllib.request.HTTPCookieProcessor))



@NEEDS_NODE
class SignInLimits(unittest.TestCase):
    def test_a_browser_that_signed_in_before_skips_the_account_wait(self):
        srv = bootstrapped_server()
        try:
            mine = Client(srv)
            self.assertEqual(mine.login('sam'), 200)
            self.assertIn('cairn_known', [c.name for c in jar_of(mine)])
            attacker = Client(srv)
            for _ in range(6):
                attacker.login('sam', 'wrong-password')
            self.assertEqual(attacker.login('sam'), 429, 'a stranger is held to the wait')
            forged = Client(srv)
            forged.op.addheaders = [('Cookie', 'cairn_known=0123456789abcdef.' + '0' * 32)]
            self.assertEqual(forged.login('sam'), 429, 'a made-up cookie does nothing')
            self.assertEqual(mine.login('sam'), 200, 'the usual browser is not held')
            self.assertEqual(mine.login('grace'), 200, 'and the cookie says nothing about other accounts')
        finally:
            srv.stop()

    def test_the_cookie_is_a_signed_http_only_cookie_for_the_login_path(self):
        srv = bootstrapped_server()
        try:
            c = Client(srv)
            c.login('tom')
            known = next(x for x in jar_of(c) if x.name == 'cairn_known')
            self.assertEqual(known.path, '/api/login')
            self.assertTrue(known.has_nonstandard_attr('HttpOnly'))
            self.assertNotIn('tom', known.value, 'hashes, not addresses')
            self.assertRegex(known.value, r'^[0-9a-f,]+\.[0-9a-f]{32}$')
            self.assertGreater(known.expires - time.time(), 300 * 86400, 'long-lived')
        finally:
            srv.stop()

    def test_admins_get_the_same_treatment(self):
        srv = bootstrapped_server()
        try:
            mine = Client(srv)
            self.assertEqual(mine.login('priya'), 200)
            for _ in range(6):
                Client(srv).login('priya', 'wrong-password')
            self.assertEqual(Client(srv).login('priya'), 429)
            self.assertEqual(mine.login('priya'), 200)
        finally:
            srv.stop()

    def test_one_noisy_address_is_slowed_not_locked_out_for_ten_minutes(self):
        srv = bootstrapped_server()
        try:
            for i in range(31):
                Client(srv).call('POST', '/api/login', {'email': f'x{i}@y.z', 'password': 'bad'})
            c = Client(srv)
            st, r = c.call('POST', '/api/login', {'email': 'marcus@harbor.example', 'password': 'harbor-demo'})
            self.assertEqual(st, 429)
            self.assertLessEqual(int(c.last_headers['Retry-After']), 3)
            time.sleep(3.2)
            self.assertEqual(c.login('marcus'), 200)
        finally:
            srv.stop()

    def test_a_warning_is_logged_once_when_x_forwarded_for_arrives_without_trust_proxy(self):
        srv = Server()
        try:
            for _ in range(3):
                h = http.client.HTTPConnection('127.0.0.1', srv.port, timeout=5)
                h.request('GET', '/api/health', headers={'X-Forwarded-For': '203.0.113.9'})
                h.getresponse().read()
                h.close()
                c = Client(srv)
                c.op.addheaders = [('X-Forwarded-For', '203.0.113.9')]
                c.call('POST', '/api/login', {'email': 'a@b.c', 'password': 'x'})
            srv.proc.terminate()
            out = srv.proc.stdout.read()
            self.assertEqual(out.count('X-Forwarded-For but CAIRN_TRUST_PROXY is not set'), 1, out)
        finally:
            srv.stop()


# ------------------------------------------------------------------ 7. first run of the demo
class DemoFirstRun(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
    def test_the_server_loads_the_demo_so_any_first_sign_in_finds_it_ready(self):
        for first in ('grace', 'priya'):
            with self.subTest(first):
                srv = Server(env={'CAIRN_DEMO_AUTOSEED': '1'})
                try:
                    c = Client(srv)
                    self.assertEqual(c.login(first), 200)
                    st, r = c.call('GET', '/api/workspace')
                    self.assertEqual(st, 200)
                    self.assertNotIn('empty', r)
                    ws = r['workspace']
                    self.assertGreater(len(ws['assets']), 100)
                    self.assertTrue(any(a.get('live') for a in ws['assets']), 'the demo databases were scanned')
                    self.assertTrue(any(x.get('check') and x.get('results') for x in ws['rules']), 'and the first checks ran')
                    self.assertEqual(next(a for a in ws['assets'] if a['id'] == 'tb_fact')['tier'], 1, 'the seed carries the app’s own upgrades')
                    self.assertEqual(c.call('POST', '/api/bootstrap', {'workspace': {'assets': []}})[0], 403 if first == 'grace' else 409)
                finally:
                    srv.stop()

    def test_the_wait_screen_has_a_neutral_heading_and_a_way_out(self):
        with open(os.path.join(ROOT, 'src', '61-startup.js'), encoding='utf-8') as f:
            text = f.read()
        self.assertNotIn('Something went wrong', text)
        self.assertIn('data-setup-signout', text)
        self.assertIn('Waiting for setup', text)
        self.assertNotIn('onclick=', text)


# ------------------------------------------------------------------ 8. contains relations
@NEEDS_NODE
class ContainsRelations(Base):
    def make(self):
        t = asset(type='Table', classifications=['PII'])
        c = asset(type='Column', name='sec.col')
        rel = {'id': uid('r'), 'type': 'contains', 'source': t['id'], 'target': c['id']}
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [t, c]}, 'relations': {'upsert': [rel]}})[0], 200)
        return t, c, rel

    def test_an_editor_cannot_delete_or_move_a_contains_relation_of_personal_data(self):
        t, c, rel = self.make()
        self.assertEqual(self.sync('tom', {'relations': {'delete': [rel['id']]}})[0], 403)
        other = asset(type='Table')
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [other]}})[0], 200)
        self.assertEqual(self.sync('tom', {'relations': {'upsert': [dict(rel, source=other['id'])]}})[0], 403)
        self.assertEqual(self.sync('marcus', {'relations': {'delete': [rel['id']]}})[0], 200)

    def test_an_editor_can_still_remove_other_relations(self):
        a, b = asset(type='Table'), asset(type='Table')
        rel = {'id': uid('r'), 'type': 'contains', 'source': a['id'], 'target': b['id']}
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a, b]}})[0], 200)
        self.assertEqual(self.sync('tom', {'relations': {'upsert': [rel]}})[0], 200)
        self.assertEqual(self.sync('tom', {'relations': {'delete': [rel['id']]}})[0], 200)

    def test_what_a_scan_detected_counts_too(self):
        a = {'a': {'id': 'a', 'classifications': [], 'live': {'detected': ['email']}}, 'b': {'id': 'b', 'classifications': []}}
        self.assertTrue(access.is_sensitive('a', a, {}))


# ------------------------------------------------------------------ 9, 10, 11. what the client may write
@NEEDS_NODE
class ClientWrites(Base):
    def note(self, **kw):
        return dict({'id': uid('nt'), 'user': 'u5', 'at': iso(), 'text': 'hello', 'href': '#/home', 'read': False, 'kind': 'mention'}, **kw)

    def test_notifications_are_limited_in_what_they_can_say(self):
        far = '2099-01-01T00:00:00.000Z'
        bad = {'external link': self.note(href='https://evil.example/login'), 'script link': self.note(href='javascript:alert(1)'), 'relative': self.note(href='/home'),
               'future': self.note(at=far), 'old': self.note(at='2020-01-01T00:00:00.000Z'), 'not a time': self.note(at='yesterday'),
               'unknown kind': self.note(kind='security'), 'long text': self.note(text='x' * 501)}
        for name, n in bad.items():
            with self.subTest(name):
                self.assertEqual(self.sync('grace', {'notifications': {'upsert': [n]}})[0], 403)
        self.assertEqual(self.sync('grace', {'notifications': {'upsert': [self.note(text='x' * 500, href='#/asset/tb_fact?tab=access')]}})[0], 200)

    def test_activity_is_in_your_own_name_and_in_the_present(self):
        ev = lambda **kw: dict({'id': uid('ev'), 'at': iso(), 'user': 'u4', 'assetId': 'tb_fact', 'assetName': 'x', 'verb': 'updated', 'detail': ''}, **kw)
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [ev()]}})[0], 200)
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [ev(user=None)]}})[0], 403, 'no “system” entries from a browser')
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [ev(user='u1')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [ev(at='2099-01-01T00:00:00.000Z')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [ev(at='2020-01-01T00:00:00.000Z')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [ev(at='junk')]}})[0], 403)

    def test_version_history_is_append_only(self):
        a = asset(versions=[{'v': 0.2, 'at': iso(), 'user': 'u2', 'changes': []}, {'v': 0.3, 'at': iso(), 'user': 'u2', 'changes': []}], version=0.3)
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [a]}})[0], 200)
        mine = {'v': 0.4, 'at': iso(), 'user': 'u4', 'changes': [{'field': 'description'}]}
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, versions=a['versions'] + [mine], version=0.4)]}})[0], 200, 'appending is the normal edit')
        a = self.item('assets', a['id'])
        v = a['versions']
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, versions=[])]}})[0], 403, 'wiping')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, versions=v[1:])]}})[0], 403, 'dropping the oldest')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, versions=[dict(v[0], user='u4')] + v[1:])]}})[0], 403, 'rewriting an entry')
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, versions=v + [dict(mine, user='u2')])]}})[0], 403, 'adding one in someone else’s name')
        self.assertEqual(self.sync('priya', {'assets': {'upsert': [dict(a, versions=v[1:])]}})[0], 200, 'an admin may')

    def test_the_oldest_entries_may_fall_off_once_the_list_is_at_its_cap(self):
        full = [{'v': i / 10, 'at': iso(), 'user': 'u2', 'changes': []} for i in range(50)]
        a = asset(versions=full)
        self.assertEqual(self.sync('marcus', {'assets': {'upsert': [a]}})[0], 200)
        mine = {'v': 9.9, 'at': iso(), 'user': 'u4', 'changes': []}
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [dict(a, versions=full[1:] + [mine])]}})[0], 200)


# ------------------------------------------------------------------ 12, 13. access activity
class AccessActivity(unittest.TestCase):
    def test_step_decisions_of_an_access_run_are_generic(self):
        names = access.access_run_names([{'trigger': 'access', 'name': 'Data access'}, {'trigger': 'access', 'name': 'Privacy review'}, {'trigger': 'approval', 'name': 'Glossary approval'}])
        ev = lambda detail: {'id': 'e', 'verb': 'approved a step of', 'detail': detail, 'user': 'u2'}
        for d in ('Owner or team approval (Data access)', 'Privacy step (Privacy review), waiting on Sam Whitaker, Priya Raman'):
            self.assertEqual(access.generic_activity(ev(d), names)['verb'], access.GENERIC_ACCESS_VERB)
            self.assertEqual(access.generic_activity(ev(d), names)['detail'], '')
        glossary = ev('Steward review (Glossary approval)')
        self.assertEqual(access.generic_activity(glossary, names), glossary, 'a review of a term is not about access')

    def test_the_client_logs_the_generic_verb_for_access_runs(self):
        with open(os.path.join(ROOT, 'src', '86-workflow-engine.js'), encoding='utf-8') as f:
            lines = [ln for ln in f if "'approved a step of'" in ln]
        self.assertEqual(len(lines), 2)
        for ln in lines:
            self.assertIn('isAccessItem(h)) log(a, ACCESS_LOG)', ln)

    def test_old_activity_is_rewritten_once(self):
        d = tempfile.mkdtemp()
        try:
            store = Store(os.path.join(d, 'cairn.db'))
            ev = lambda i, verb, detail: {'id': i, 'at': iso(), 'user': 'u5', 'assetId': 'a1', 'assetName': 'orders', 'verb': verb, 'detail': detail}
            store.write({'activity': {'upsert': [ev('e1', 'requested access to', 'Quarterly audit of payroll'), ev('e2', 'approved a step of', 'Owner approval (Data access), waiting on Marcus Bell'),
                                                  ev('e3', 'approved a step of', 'Steward review (Glossary approval)'), ev('e4', 'updated', 'description')]},
                         'workflows': {'upsert': [{'id': 'wf_access', 'name': 'Data access', 'trigger': 'access', 'active': True, 'steps': []}]}}, 'system')
            self.assertEqual(access.generify_activity(store), 2)
            got = {e['id']: e for e in store.collections(['activity'])['activity']}
            self.assertEqual((got['e1']['verb'], got['e1']['detail']), (access.GENERIC_ACCESS_VERB, ''))
            self.assertEqual(got['e2']['verb'], access.GENERIC_ACCESS_VERB)
            self.assertEqual(got['e3']['detail'], 'Steward review (Glossary approval)')
            self.assertEqual(got['e4']['detail'], 'description')
            store.write({'activity': {'upsert': [ev('e5', 'requested access to', 'a later one')]}}, 'system')
            self.assertEqual(access.generify_activity(store), 0, 'one time only')
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_ask_cairn_says_nothing_more_than_the_feed(self):
        import assistant
        d = tempfile.mkdtemp()
        try:
            store = Store(os.path.join(d, 'cairn.db'))
            store.write({'users': {'upsert': [{'id': 'u5', 'name': 'Grace Lin', 'role': 'x'}, {'id': 'u4', 'name': 'Tom', 'role': 'x'}]},
                         'assets': {'upsert': [{'id': 'a1', 'name': 'orders', 'type': 'Table', 'status': 'Accepted', 'owner': 'u4', 'followers': ['u4'], 'classifications': []}]},
                         'activity': {'upsert': [{'id': 'e1', 'at': iso(), 'user': 'u5', 'assetId': 'a1', 'assetName': 'orders', 'verb': 'requested access to', 'detail': 'Payroll audit for the CFO'}]}}, 'system')
            res = assistant.answer(store, 'what changed recently', use_model=False, user_id='u4', role='editor')
            self.assertNotIn('Payroll', res['answer'])
            self.assertNotIn('requested access', res['answer'])
            self.assertIn('changed access on', res['answer'])
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ 14. what non-admins are told about a source
@NEEDS_NODE
class ConnectorErrors(Base):
    def test_only_admins_see_what_the_driver_said(self):
        st, r = self.admin.call('POST', '/api/connections', {'kind': 'sqlite', 'name': 'Missing', 'config': {'path': '/nowhere/secret-host-file.db'}})
        self.assertEqual(st, 200, r)
        cid = r['connection']['id']
        st, r = self.client('tom').call('POST', f'/api/connections/{cid}/test', {})
        self.assertFalse(r['ok'])
        self.assertNotIn('nowhere', r['error'])
        self.assertNotIn('secret-host-file', r['error'])
        st, r = self.admin.call('POST', f'/api/connections/{cid}/test', {})
        self.assertIn('not found', r['error'])
        st, r = self.client('tom').call('POST', f'/api/connections/{cid}/scan', {})
        self.assertEqual(st, 400)
        self.assertNotIn('secret-host-file', r['error'])
        summary = lambda who: json.dumps([c.get('last_summary') for c in self.client(who).call('GET', '/api/connections')[1]['connections']])
        self.assertNotIn('secret-host-file', summary('tom'))
        self.assertIn('secret-host-file', summary('priya'))

    def test_the_messages(self):
        e = sources.ConnectorError('FATAL: password authentication failed for user "etl" at db.internal:5432')
        self.assertIn('db.internal', sources.scan_error_message(e, admin=True))
        self.assertNotIn('db.internal', sources.scan_error_message(e))
        self.assertNotIn('etl', sources.scan_error_message(e))


# ------------------------------------------------------------------ follow-up A: the demo seed needs no Node
class SeedWithoutNode(unittest.TestCase):
    def test_a_fresh_demo_server_with_no_node_on_the_path_loads_the_seed_for_a_viewer(self):
        empty = tempfile.mkdtemp()
        self.assertIsNone(shutil.which('node', path=empty))
        srv = Server(env={'CAIRN_DEMO_AUTOSEED': '1', 'PATH': empty})
        try:
            c = Client(srv)
            self.assertEqual(c.login('grace'), 200)
            st, r = c.call('GET', '/api/workspace')
            self.assertEqual(st, 200)
            self.assertNotIn('empty', r)
            ws = r['workspace']
            self.assertGreater(len(ws['assets']), 100)
            self.assertTrue(any(a.get('live') for a in ws['assets']), 'scanned')
            self.assertEqual(next(a for a in ws['assets'] if a['id'] == 'tb_fact')['tier'], 1)
            self.assertTrue(any(x.get('check') and x.get('results') for x in ws['rules']))
        finally:
            srv.stop()
            shutil.rmtree(empty, ignore_errors=True)

    def test_the_seed_dates_are_moved_to_the_day_the_server_starts(self):
        sys.path.insert(0, os.path.join(ROOT, 'server'))
        import server
        from datetime import datetime, timedelta, timezone
        ws = server.demo_workspace()
        newest = max(e['at'] for e in ws['activity'])
        age = datetime.now(timezone.utc) - datetime.strptime(newest[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc)
        self.assertLess(abs(age), timedelta(days=1), newest)  # the newest event is "0.2 days ago" in the seed
        series = next(r for r in ws['rules'] if r['id'] == 'q1')['results']
        self.assertEqual(series[-1]['date'], datetime.now(timezone.utc).strftime('%Y-%m-%d'))
        self.assertEqual(server.shift_dates({'a': ['2026-01-01', '2026-01-01T09:00:00.000Z', 'text', 5]}, 31), {'a': ['2026-02-01', '2026-02-01T09:00:00.000Z', 'text', 5]})

    def test_seed_json_is_current_and_the_server_does_not_need_node(self):
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import build
        if shutil.which('node'):
            self.assertTrue(build.seed_current(), 'seed.json is out of date: run python3 tools/build.py')
        with open(os.path.join(ROOT, 'server', 'server.py'), encoding='utf-8') as f:
            text = f.read()
        self.assertNotIn('subprocess', text)
        self.assertNotIn("'node'", text)

    @unittest.skipUnless(shutil.which('node'), 'node is needed to build the seed')
    def test_check_fails_when_seed_json_is_stale(self):
        sys.path.insert(0, os.path.join(ROOT, 'tools'))
        import build
        keep = open(build.SEED_OUT, encoding='utf-8').read()
        try:
            with open(build.SEED_OUT, 'w', encoding='utf-8') as f:
                f.write(keep.replace('Harbor', 'Harbour', 1))
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build.py'), '--check'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn('seed.json is out of date', r.stdout)
        finally:
            with open(build.SEED_OUT, 'w', encoding='utf-8') as f:
                f.write(keep)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build.py'), '--check'], capture_output=True).returncode, 0)


# ------------------------------------------------------------------ follow-up B: saved rules on personal data
@NEEDS_NODE
class SavedRules(Base):
    def rule(self, aid='c_email', **chk):
        return {'id': uid('q'), 'name': 'r', 'assetId': aid, 'dimension': 'Validity', 'threshold': 90, 'results': [], 'check': chk}

    def test_value_checks_on_personal_data_are_for_stewards(self):
        for chk in ({'kind': 'regex', 'column': 'email', 'pattern': '^a'}, {'kind': 'range', 'column': 'email', 'min': 1}, {'kind': 'allowed', 'column': 'email', 'values': 'a'}):
            with self.subTest(chk['kind']):
                st, r = self.sync('tom', {'rules': {'upsert': [self.rule(**chk)]}})
                self.assertEqual(st, 403)
                self.assertIn('Ask a steward to add value checks on personal data', r['error'])
                self.assertEqual(self.sync('marcus', {'rules': {'upsert': [self.rule(**chk)]}})[0], 200)

    def test_non_revealing_checks_stay_open_to_editors(self):
        cases = [('c_net', {'kind': 'not_null'}), ('c_net', {'kind': 'unique'}), ('c_net', {'kind': 'freshness', 'hours': 24}),
                 ('tb_fact', {'kind': 'row_count', 'min': 10}), ('tb_cust', {'kind': 'freshness', 'hours': 24}),  # a table's load time
                 ('c_email', {'kind': 'not_null', 'column': 'email'}), ('c_email', {'kind': 'unique', 'column': 'email'}), ('c_email', {'kind': 'row_count', 'min': 10})]
        for aid, chk in cases:
            with self.subTest(aid=aid, kind=chk['kind']):
                self.assertEqual(self.sync('tom', {'rules': {'upsert': [self.rule(aid, **chk)]}})[0], 200)

    def test_a_freshness_check_on_a_personal_column_is_for_stewards(self):
        # with no column named, a rule on a column reads that column: its result says how old the column's newest value is
        t, col = uid('tb'), uid('c')
        st, _ = self.sync('priya', {'assets': {'upsert': [asset(id=t, type='Table', name='hr.people', classifications=['PII']), asset(id=col, type='Column', name='hr.people.team_code')]},
                                    'relations': {'upsert': [{'id': uid('rl'), 'type': 'contains', 'source': t, 'target': col}]}})
        self.assertEqual(st, 200)
        for aid in ('c_email', col):  # a PII column; an unclassified column inside a PII table
            with self.subTest(aid):
                r = self.rule(aid, kind='freshness', hours=24)
                st, body = self.sync('tom', {'rules': {'upsert': [r]}})
                self.assertEqual(st, 403)
                self.assertIn('Ask a steward to add value checks on personal data', body['error'])
                self.assertEqual(self.sync('marcus', {'rules': {'upsert': [r]}})[0], 200)
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [self.rule('c_net', kind='freshness', hours=24)]}})[0], 200, 'not personal data')

    def test_a_check_on_one_column_naming_another_is_judged_by_the_one_it_reads(self):
        # the check runs against the column's table, on the column it names: c_cid is not personal data, the email beside it is
        for chk in ({'kind': 'regex', 'column': 'email', 'pattern': '^a'}, {'kind': 'freshness', 'column': 'full_name', 'hours': 24},
                    {'kind': 'allowed', 'column': 'not_catalogued', 'values': 'a'}):
            with self.subTest(chk['kind']):
                st, body = self.sync('tom', {'rules': {'upsert': [self.rule('c_cid', **chk)]}})
                self.assertEqual(st, 403)
                self.assertIn('Ask a steward', body['error'])
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [self.rule('c_cid', kind='regex', column='customer_id', pattern='^C')]}})[0], 200)

    def test_a_freshness_check_on_a_personal_column_of_a_table_is_for_stewards(self):
        # its result says how old the newest value is
        for col in ('email', 'full_name'):
            with self.subTest(col):
                r = self.rule('tb_cust', kind='freshness', column=col, hours=24)
                st, body = self.sync('tom', {'rules': {'upsert': [r]}})
                self.assertEqual(st, 403)
                self.assertIn('Ask a steward to add value checks on personal data', body['error'])
                self.assertEqual(self.sync('marcus', {'rules': {'upsert': [r]}})[0], 200)
        ok = self.rule('tb_cust', kind='freshness', column='customer_id', hours=24)
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [ok]}})[0], 200, 'a column that is not personal data')
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [dict(ok, check={'kind': 'freshness', 'column': 'email', 'hours': 24})]}})[0], 403, 'pointed at one')
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [self.rule('tb_cust', kind='freshness', hours=24)]}})[0], 200, 'no column: the load time')
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [self.rule('tb_cust', kind='freshness', column='not_catalogued', hours=24)]}})[0], 403,
                         'a column the catalog does not know, in a table holding personal data')

    def test_editors_keep_full_rights_on_other_data(self):
        for chk in ({'kind': 'regex', 'pattern': '^1'}, {'kind': 'range', 'min': 0}, {'kind': 'allowed', 'values': '1,2'}):
            with self.subTest(chk['kind']):
                self.assertEqual(self.sync('tom', {'rules': {'upsert': [self.rule('c_net', **chk)]}})[0], 200)

    def test_a_check_cannot_be_changed_or_pointed_at_personal_data(self):
        r = self.rule('c_net', kind='regex', pattern='^1')
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [r]}})[0], 200)
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [dict(r, assetId='c_email')]}})[0], 403, 'moved to a personal column')
        safe = self.rule('c_email', kind='not_null', column='email')
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [safe]}})[0], 200)
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [dict(safe, check={'kind': 'regex', 'column': 'email', 'pattern': '^a'})]}})[0], 403, 'swapped for a value check')

    def test_existing_rules_stay_runnable_and_editable_in_other_ways(self):
        existing = self.rule(kind='regex', column='email', pattern='^[^@]+@')
        self.assertEqual(self.sync('marcus', {'rules': {'upsert': [existing]}})[0], 200)
        self.assertEqual(self.sync('tom', {'rules': {'upsert': [dict(existing, name='renamed', threshold=80)]}})[0], 200, 'name and threshold are not the check')
        st, r = self.client('tom').call('POST', '/api/quality/run', {'rules': [existing['id']]})
        self.assertEqual(st, 200)
        self.assertEqual(r['ran'], 1)


if __name__ == '__main__':
    unittest.main()
