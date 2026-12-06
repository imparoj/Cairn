"""End-to-end tests against a running Cairn server: sign-in, roles, sync, sources, checks,
the public API, API tokens, Ask Cairn, single sign-on and HTTPS."""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import Client, Server, bootstrapped_server, free_port, seed_workspace

HAS_NODE = seed_workspace is not None and __import__('shutil').which('node')


@unittest.skipUnless(HAS_NODE, 'node is needed to build the demo workspace')
class WorkspaceAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = bootstrapped_server()
        cls.admin = Client(cls.srv)
        cls.admin.login('priya')

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def client(self, who):
        c = Client(self.srv)
        self.assertEqual(c.login(who), 200)
        return c

    def asset(self, c, aid):
        st, ws = c.call('GET', '/api/workspace')
        return next(a for a in ws['workspace']['assets'] if a['id'] == aid), ws['revs']['assets'][aid]

    # ---- sign-in
    def test_wrong_password_and_lockout(self):
        c = Client(self.srv)
        for _ in range(5):
            self.assertEqual(c.login('sam', 'wrong-password'), 401)
        self.assertEqual(c.login('sam'), 429)  # locked out even with the right password

    def test_everything_needs_sign_in(self):
        c = Client(self.srv)
        for path in ('/api/workspace', '/api/v1/assets', '/api/search?q=x', '/api/connections'):
            self.assertEqual(c.call('GET', path)[0], 401, path)

    def test_writes_need_the_csrf_header(self):
        c = Client(self.srv, csrf=False)
        st, _ = c.call('POST', '/api/login', {'email': 'priya@harbor.example', 'password': 'harbor-demo'})
        self.assertEqual(st, 403)

    def test_session_cookie_flags(self):
        c = Client(self.srv)
        c.login('tom')
        cookie = c.last_headers.get('Set-Cookie', '')
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertNotIn('Secure', cookie)  # plain HTTP in this test

    # ---- first run
    def test_bootstrap_scanned_sources_and_ran_checks(self):
        st, r = self.admin.call('GET', '/api/connections')
        by = {c['id']: c for c in r['connections']}
        self.assertEqual(by['cn_edw']['last_status'], 'ok')
        self.assertGreaterEqual(by['cn_edw']['last_summary']['columnLineage'], 40)
        st, r = self.admin.call('GET', '/api/v1/quality/rules')
        live = [x for x in r['rules'] if x['check']]
        self.assertGreaterEqual(len(live), 7)
        email = next(x for x in live if x['id'] == 'q1')
        self.assertFalse(email['passing'])
        self.assertEqual(email['latest']['failed'], 142)

    def test_bootstrap_only_once(self):
        self.assertEqual(self.admin.call('POST', '/api/bootstrap', {'workspace': {'assets': []}})[0], 409)

    # ---- roles (enforced by the server)
    def test_viewer_limits(self):
        v = self.client('grace')
        a, rev = self.asset(v, 'tb_fact')
        sync = lambda item: v.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [item]}}, 'baseRevs': {'assets': {'tb_fact': rev}}})
        self.assertEqual(sync(dict(a, description='changed'))[0], 403)
        self.assertEqual(sync(dict(a, followers=(a.get('followers') or []) + ['u1']))[0], 403)
        self.assertEqual(sync(dict(a, followers=(a.get('followers') or []) + ['u5']))[0], 200)
        self.assertEqual(v.call('POST', '/api/sync', {'changes': {'assets': {'delete': ['tb_fact']}}})[0], 403)
        self.assertEqual(v.call('POST', '/api/quality/run', {})[0], 403)
        self.assertEqual(v.call('GET', '/api/audit')[0], 403)
        self.assertEqual(v.call('GET', '/api/accounts')[0], 403)

    def test_editor_cannot_certify_and_with_a_certification_workflow_only_an_admin_can_skip_it(self):
        e, s = self.client('tom'), self.client('marcus')
        a, rev = self.asset(e, 'tb_stgo')
        cert = dict(a, certified={'by': 'u4', 'at': '2026-12-01'})
        self.assertEqual(e.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [cert]}}})[0], 403)
        # the demo has an active certification workflow, so a steward goes through it; only an admin can certify directly
        self.assertEqual(s.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [dict(cert, certified={'by': 'u2', 'at': '2026-12-01'})]}}})[0], 403)
        self.assertEqual(self.admin.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [dict(cert, certified={'by': 'u1', 'at': '2026-12-01'})]}}})[0], 200)

    def test_conflicting_edits_are_refused(self):
        e, s = self.client('tom'), self.client('elena')
        a, rev = self.asset(e, 'tb_items')
        st, r = s.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [dict(a, description='Elena was here.')]}}, 'baseRevs': {'assets': {'tb_items': rev}}})
        self.assertEqual(r['conflicts'], [])
        st, r = e.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [dict(a, description='Tom was here.')]}}, 'baseRevs': {'assets': {'tb_items': rev}}})
        self.assertEqual(r['applied'], 0)
        self.assertEqual(r['conflicts'][0]['id'], 'tb_items')
        self.assertEqual(self.asset(e, 'tb_items')[0]['description'], 'Elena was here.')

    def test_change_feed_reaches_other_users(self):
        e, v = self.client('tom'), self.client('grace')
        rev0 = v.call('GET', '/api/workspace')[1]['rev']
        a, rev = self.asset(e, 'tb_cust')
        e.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [dict(a, description=a['description'] + ' Updated.')]}}, 'baseRevs': {'assets': {'tb_cust': rev}}})
        st, r = v.call('GET', f'/api/changes?since={rev0}')
        self.assertIn('tb_cust', [x['id'] for x in r['changes']['assets']['upsert']])
        self.assertEqual(r['changes']['assets']['by']['tb_cust'], 'u4')

    # ---- sources and checks
    def test_cairn_database_cannot_be_a_source(self):
        from store import Store
        other = os.path.join(tempfile.mkdtemp(), 'another-cairn.db')
        Store(other).create_account('u9', 'x@y.io', 'some long password', 'viewer')
        for path in (other, os.path.join(self.srv.dir, 'data', 'cairn.db')):
            st, r = self.admin.call('POST', '/api/connections', {'name': 'x', 'kind': 'sqlite', 'config': {'path': path}})
            self.assertEqual(st, 400, path)

    def test_check_preview_withholds_personal_examples(self):
        st, r = self.admin.call('POST', '/api/quality/preview', {'assetId': 'c_email', 'check': {'kind': 'regex', 'pattern': '^[^@]+@[^@]+$'}})
        self.assertEqual(st, 200)
        self.assertGreater(r['failed'], 0)
        self.assertNotIn('samples', r)
        self.assertTrue(r['samplesWithheld'])

    def test_check_preview_and_examples(self):
        st, r = self.admin.call('POST', '/api/quality/preview', {'assetId': 'c_cid', 'check': {'kind': 'unique'}})
        self.assertEqual(st, 200)
        self.assertEqual(r['failed'], 3)
        self.assertEqual(len(r['samples']), 3)

    # ---- public API + tokens
    def test_token_lifecycle_and_bearer_access(self):
        e = self.client('tom')
        st, r = e.call('POST', '/api/tokens', {'name': 'ci'})
        tok = r['token']
        api = Client(self.srv, token=tok, csrf=False)  # scripts send no CSRF header
        st, r = api.call('GET', '/api/v1/assets?type=Table&limit=3')
        self.assertEqual((st, r['limit'], len(r['assets'])), (200, 3, 3))
        self.assertGreater(r['total'], 3)
        st, r = api.call('POST', '/api/v1/assets/tb_ord', {'description': 'Orders from every channel.', 'tier': 2})
        self.assertEqual(st, 200)
        self.assertEqual(set(r['changed']), {'description', 'tier'})
        self.assertEqual(r['asset']['versions'][-1]['user'], 'u4')
        self.assertEqual(api.call('POST', '/api/v1/assets/tb_ord', {'certified': True})[0], 400)
        self.assertEqual(api.call('GET', '/api/tokens')[0], 403)  # tokens can't mint tokens
        tid = e.call('GET', '/api/tokens')[1]['tokens'][0]['id']
        e.call('DELETE', '/api/tokens/' + tid, {})
        self.assertEqual(api.call('GET', '/api/v1/assets')[0], 401)

    def test_viewer_token_is_read_only(self):
        v = self.client('grace')
        tok = v.call('POST', '/api/tokens', {'name': 'notebook'})[1]['token']
        api = Client(self.srv, token=tok, csrf=False)
        self.assertEqual(api.call('GET', '/api/v1/assets/tb_fact')[0], 200)
        self.assertEqual(api.call('POST', '/api/v1/assets/tb_fact', {'description': 'x'})[0], 403)
        self.assertEqual(api.call('POST', '/api/v1/quality/run', {})[0], 403)

    def test_lineage_and_search_endpoints(self):
        st, r = self.admin.call('GET', '/api/v1/assets/c_rev/lineage?direction=up')
        names = {x['name'] for x in r['upstream']}
        self.assertIn('analytics.fact_sales.net_amount', names)
        self.assertTrue(any(x['expression'] for x in r['upstream']))
        st, r = self.admin.call('GET', '/api/v1/search?q=email')
        self.assertEqual(r['results'][0]['name'], 'crm.customers.email')

    def test_create_asset_via_api(self):
        st, r = self.admin.call('POST', '/api/v1/assets', {'name': 'Repeat Purchase Rate', 'type': 'KPI', 'domainId': 'dm_sg', 'description': 'Share of customers who order again.'})
        self.assertEqual(st, 201)
        self.assertEqual(r['asset']['status'], 'Candidate')
        self.assertEqual(self.admin.call('POST', '/api/v1/assets', {'name': 'x', 'type': 'Spaceship', 'domainId': 'dm_sg'})[0], 400)

    # ---- Ask Cairn
    def test_ask_cairn(self):
        cases = {'What breaks if I drop analytics.fact_sales.net_amount?': 'drop',
                 'Where does marts.revenue_monthly.net_revenue come from?': 'upstream',
                 'Which personal data has no policy?': 'privacy', 'What is failing right now?': 'quality'}
        for q, intent in cases.items():
            with self.subTest(q=q):
                st, r = self.admin.call('POST', '/api/assistant', {'question': q})
                self.assertEqual((st, r['intent']), (200, intent))
                self.assertTrue(r['answer'])

    def test_ask_front_door_questions(self):
        elena = self.client('elena')
        st, r = elena.call('POST', '/api/assistant', {'question': "What's waiting for me?"})
        self.assertEqual(r['intent'], 'tasks')
        tasks = elena.call('GET', '/api/workspace')[1]['workspace']['tasks']
        mine = {t['id'] for t in tasks if t.get('status') == 'Open' and t.get('assignee') == 'u3'}
        self.assertEqual(set(r['facts']['tasks']), mine)  # only Elena's own open tasks
        st, r = elena.call('POST', '/api/assistant', {'question': 'What changed this week?'})
        self.assertEqual(r['intent'], 'changes')
        st, r = self.admin.call('POST', '/api/assistant', {'question': 'Show me customer tables'})
        self.assertEqual(r['intent'], 'find')
        types = {a['id']: a['type'] for a in self.admin.call('GET', '/api/workspace')[1]['workspace']['assets']}
        self.assertTrue(r['facts']['results'])
        self.assertTrue(all(types[x['id']] == 'Table' for x in r['facts']['results']))
        st, r = self.admin.call('POST', '/api/assistant', {'question': 'list PII columns'})
        self.assertEqual(r['intent'], 'find')
        self.assertIn('c_email', [x['id'] for x in r['facts']['results']])
        st, r = self.admin.call('POST', '/api/assistant', {'question': 'and who owns it?', 'contextAsset': 'tb_fact'})
        self.assertEqual((r['intent'], r['asset']), ('owner', 'tb_fact'))
        self.assertNotIn('impacted', r['facts'])  # an ownership answer stays short
        st, r = self.admin.call('POST', '/api/assistant', {'question': 'hello there'})
        self.assertEqual(r['intent'], 'help')
        self.assertIn('What breaks if I change', r['answer'])

    # ---- static files
    def test_app_is_served_and_built(self):
        st, body = Client(self.srv).call('GET', '/app.js')
        self.assertEqual(st, 200)
        self.assertIn(b'GENERATED FILE', body[:300])
        self.assertEqual(Client(self.srv).call('GET', '/server/store.py')[0], 404)


# ------------------------------------------------------------------ single sign-on
class MockIdP(BaseHTTPRequestHandler):
    """A tiny OpenID Connect provider that checks PKCE and the client secret."""
    codes, tokens = {}, {}

    def log_message(self, *a):
        pass

    def reply(self, code, body=None, headers=None):
        data = json.dumps(body or {}).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        base = f'http://localhost:{self.server.server_port}'
        if u.path == '/.well-known/openid-configuration':
            return self.reply(200, {'issuer': base, 'authorization_endpoint': base + '/authorize', 'token_endpoint': base + '/token', 'userinfo_endpoint': base + '/userinfo'})
        if u.path == '/authorize':  # the user "signs in" as whoever the test chose
            code = secrets.token_hex(8)
            MockIdP.codes[code] = (q['code_challenge'], q['redirect_uri'], self.server.who)
            return self.reply(302, headers={'Location': q['redirect_uri'] + '?' + urllib.parse.urlencode({'code': code, 'state': q['state']})})
        if u.path == '/userinfo':
            email = MockIdP.tokens.get((self.headers.get('Authorization') or '')[7:])
            return self.reply(200, {'email': email, 'email_verified': True, 'name': 'Casey Rivera'}) if email else self.reply(401)
        self.reply(404)

    def do_POST(self):
        f = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers['Content-Length'])).decode()))
        c = MockIdP.codes.pop(f.get('code'), None)
        ok = c and f.get('client_secret') == 'test-secret' and f.get('redirect_uri') == c[1] and \
            base64.urlsafe_b64encode(hashlib.sha256(f.get('code_verifier', '').encode()).digest()).rstrip(b'=').decode() == c[0]
        if not ok:
            return self.reply(400, {'error': 'invalid_grant'})
        at = secrets.token_hex(12)
        MockIdP.tokens[at] = c[2]
        self.reply(200, {'access_token': at, 'token_type': 'Bearer'})


@unittest.skipUnless(HAS_NODE, 'node is needed to build the demo workspace')
class SingleSignOn(unittest.TestCase):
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

    def sso_login(self, who):
        self.idp.who = who
        c = Client(self.srv)  # follows redirects: Cairn → IdP → Cairn callback → /
        c.call('GET', '/api/sso/start')
        return c

    def test_login_page_offers_sso(self):
        st, r = Client(self.srv).call('GET', '/api/me')
        self.assertEqual((st, r['sso']), (401, 'TestIdP'))

    def test_existing_account_signs_in(self):
        c = self.sso_login('tom@harbor.example')
        st, me = c.call('GET', '/api/me')
        self.assertEqual((st, me['email'], me['role']), (200, 'tom@harbor.example', 'editor'))

    def test_unknown_person_gets_new_user_role(self):
        c = self.sso_login('casey@harbor.example')
        st, me = c.call('GET', '/api/me')
        self.assertEqual((st, me['role']), (200, 'viewer'))
        st, ws = c.call('GET', '/api/workspace')
        self.assertIn('Casey Rivera', [u['name'] for u in ws['workspace']['users']])

    def test_forged_state_is_refused(self):
        c = Client(self.srv, follow=False)
        st, _ = c.call('GET', '/api/sso/callback?code=abc&state=forged')
        self.assertEqual(st, 302)
        self.assertIn('sso-error', c.last_headers['Location'])
        self.assertEqual(c.call('GET', '/api/me')[0], 401)

    def test_disabled_account_is_refused(self):
        admin = Client(self.srv)
        admin.login('priya')
        sam = next(a for a in admin.call('GET', '/api/accounts')[1]['accounts'] if a['email'] == 'sam@harbor.example')
        admin.call('POST', '/api/accounts/' + sam['id'], {'active': False})
        c = self.sso_login('sam@harbor.example')
        self.assertEqual(c.call('GET', '/api/me')[0], 401)


# ------------------------------------------------------------------ HTTPS
class HTTPS(unittest.TestCase):
    def test_tls_secure_cookie_and_hsts(self):
        d = tempfile.mkdtemp()
        cert, key = os.path.join(d, 'c.pem'), os.path.join(d, 'k.pem')
        try:
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=localhost',
                            '-keyout', key, '-out', cert], check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest('openssl is not available')
        srv = Server(args=['--cert', cert, '--key', key], tls=True)
        try:
            c = Client(srv)
            self.assertEqual(c.login('priya'), 200)
            self.assertIn('Secure', c.last_headers.get('Set-Cookie', ''))
            self.assertIn('max-age', c.last_headers.get('Strict-Transport-Security', ''))
        finally:
            srv.stop()


if __name__ == '__main__':
    unittest.main()
