"""Email and Slack alerts: capture, preferences, digests, Slack destinations, retries, overdue reminders."""
import email
import email.policy
import json
import os
import sqlite3
import threading
import time
import unittest
import uuid
from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
from io import StringIO
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import helpers
from helpers import Client, Server, free_port
import alerts
from store import Store

HOOKS = {'CAIRN_ALERT_TEST_HOOKS': '1', 'CAIRN_ALERT_BACKOFF_SECONDS': '0'}


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).strftime('%Y-%m-%dT%H:%M:%SZ')


def asset(aid='a1', name='orders'):
    return {'id': aid, 'name': name, 'type': 'Table', 'domainId': 'd1', 'status': 'Approved'}


def uid(prefix):
    return f'{prefix}_{uuid.uuid4().hex[:8]}'


def mails(srv):
    """Every email in the preview outbox as a parsed message."""
    d = os.path.join(srv.dir, 'data', 'mail-outbox')
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d)):
        with open(os.path.join(d, f), 'rb') as fh:
            out.append(email.message_from_binary_file(fh, policy=email.policy.default))
    return out


def sync(c, **colls):
    st, r = c.call('POST', '/api/sync', {'changes': {k: {'upsert': v} for k, v in colls.items()}})
    assert st == 200, r
    return r


def notification(user, text, kind=None, href='#/home'):
    n = {'id': uid('nt'), 'user': user, 'at': '2026-01-01T00:00:00Z', 'text': text, 'href': href, 'read': False}
    if kind:
        n['kind'] = kind
    return n


def task(severity='High', typ='Issue', **kw):
    return dict({'id': uid('tk'), 'type': typ, 'title': 'Orders table is stale ' + uid('x'), 'assetId': 'a1', 'assignee': 'u3', 'severity': severity,
                 'status': 'Open', 'createdAt': '2026-01-01T00:00:00Z', 'createdBy': 'u1', 'note': 'Freshness check failed.'}, **kw)


class Base(unittest.TestCase):
    env = HOOKS

    @classmethod
    def setUpClass(cls):
        cls.srv = Server(env=cls.env)
        cls.admin = Client(cls.srv)
        assert cls.admin.login('priya') == 200

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def user(self, who):
        c = Client(self.srv)
        self.assertEqual(c.login(who), 200)
        return c

    def run_step(self, what, **kw):
        st, r = self.admin.call('POST', '/api/alerts/run', dict(kw, what=what))
        self.assertEqual(st, 200, r)
        return r


class Emails(Base):
    def setUp(self):
        self.elena = self.user('elena')
        self.elena.call('POST', '/api/alerts/prefs', {'mode': 'immediate', 'kinds': alerts.DEFAULT_KINDS})

    def test_immediate_email_is_queued_then_written_as_eml(self):
        text = 'Priya asked you to approve “orders” ' + uid('t')
        sync(self.admin, notifications=[notification('u3', text, 'approval', '#/asset/a1')])
        self.assertFalse([m for m in mails(self.srv) if text[:60] in m['Subject']])  # nothing is written until the sender runs
        self.assertGreaterEqual(self.run_step('dispatch')['sent'], 1)
        sent = [m for m in mails(self.srv) if text[:60] in m['Subject'] or text[:60] in m.get_body(('plain',)).get_content()]
        self.assertEqual(len(sent), 1)
        m = sent[0]
        self.assertEqual(m['To'], 'elena@harbor.example')
        self.assertTrue(m['Subject'].startswith('[Cairn] '))
        plain, page = m.get_body(('plain',)).get_content(), m.get_body(('html',)).get_content()
        self.assertIn('/#/asset/a1', plain)
        self.assertIn('You get these because of your alert settings', plain)
        self.assertIn('#0f6e6a', page)
        self.assertIn('Open in Cairn', page)

    def test_prefs_off_and_disabled_kind_send_nothing(self):
        t1, t2 = 'Comment one ' + uid('c'), 'Approval two ' + uid('a')
        sync(self.admin, notifications=[notification('u3', t1, 'comment')])  # comments are off by default
        self.run_step('dispatch')
        self.assertFalse([m for m in mails(self.srv) if t1 in m['Subject']])
        st, r = self.elena.call('POST', '/api/alerts/prefs', {'mode': 'off'})
        self.assertEqual(st, 200)
        sync(self.admin, notifications=[notification('u3', t2, 'approval')])
        self.run_step('dispatch')
        self.assertFalse([m for m in mails(self.srv) if t2 in m['Subject']])
        st, r = self.elena.call('GET', '/api/alerts/prefs')
        self.assertEqual(r['prefs']['mode'], 'off')

    def test_enabling_a_kind_sends_it(self):
        t = 'Comment on orders ' + uid('c')
        self.elena.call('POST', '/api/alerts/prefs', {'kinds': {'comment': True}})
        sync(self.admin, notifications=[notification('u3', t, 'comment')])
        self.run_step('dispatch')
        self.assertTrue([m for m in mails(self.srv) if t in m['Subject']])

    def test_old_notifications_without_a_kind_are_inferred(self):
        self.assertEqual(alerts.infer_kind({'href': '#/quality?tab=incidents', 'text': 'x'}), 'incident')
        self.assertEqual(alerts.infer_kind({'text': 'Priya asked you to approve “a”'}), 'approval')
        self.assertEqual(alerts.infer_kind({'text': 'WF: Priya needs your review of “a”'}), 'approval')
        self.assertEqual(alerts.infer_kind({'text': 'Priya mentioned you on a'}), 'mention')
        self.assertEqual(alerts.infer_kind({'text': 'something'}), 'activity')
        t = 'Marcus mentioned you on orders ' + uid('m')
        sync(self.admin, notifications=[notification('u3', t)])
        self.run_step('dispatch')
        self.assertTrue([m for m in mails(self.srv) if t in m['Subject']])

    def test_no_email_about_your_own_action(self):
        t = 'Self note ' + uid('s')
        sync(self.admin, notifications=[notification('u1', t, 'approval')])
        self.run_step('dispatch')
        self.assertFalse([m for m in mails(self.srv) if t in m['Subject']])

    def test_people_without_a_sign_in_get_no_email(self):
        t = 'No account ' + uid('n')
        sync(self.admin, notifications=[notification('u_nobody', t, 'approval')])
        self.run_step('dispatch')
        self.assertFalse([m for m in mails(self.srv) if t in m['Subject']])
        rows = self.admin.call('GET', '/api/alerts/deliveries?limit=200')[1]['deliveries']
        self.assertFalse([r for r in rows if t in r['subject']])

    def test_digest_queues_then_one_summary_is_sent(self):
        self.elena.call('POST', '/api/alerts/prefs', {'mode': 'digest'})
        t1, t2 = 'Digest approval ' + uid('d'), 'Digest incident ' + uid('d')
        sync(self.admin, notifications=[notification('u3', t1, 'approval'), notification('u3', t2, 'incident')])
        self.run_step('dispatch')
        self.assertFalse([m for m in mails(self.srv) if t1 in m['Subject']])
        self.assertEqual(self.run_step('digest', hour=3, today='2031-05-01')['sent'], 0)  # before the digest hour
        self.assertEqual(self.run_step('digest', force=True)['sent'], 1)
        self.run_step('dispatch')  # digests are queued; the sender delivers them
        digest = [m for m in mails(self.srv) if 'Your daily summary: 2 updates' in m['Subject']]
        self.assertEqual(len(digest), 1)
        body = digest[0].get_body(('plain',)).get_content()
        self.assertIn(t1, body)
        self.assertIn(t2, body)
        self.assertLess(body.index('Approvals'), body.index('Incidents'))
        self.assertEqual(self.run_step('digest', force=True)['sent'], 0)  # queue was cleared

    def test_digest_runs_once_a_day_after_the_hour(self):
        self.elena.call('POST', '/api/alerts/prefs', {'mode': 'digest'})
        sync(self.admin, notifications=[notification('u3', 'Daily one ' + uid('d'), 'approval')])
        self.assertEqual(self.run_step('digest', hour=9, today='2032-02-02')['sent'], 1)
        self.assertEqual(self.run_step('dispatch')['sent'], 1)
        sync(self.admin, notifications=[notification('u3', 'Daily two ' + uid('d'), 'approval')])
        self.assertEqual(self.run_step('digest', hour=10, today='2032-02-02')['sent'], 0)
        self.assertEqual(self.run_step('digest', hour=9, today='2032-02-03')['sent'], 1)

    def test_test_email_goes_to_the_caller_only(self):
        st, r = self.elena.call('POST', '/api/alerts/test', {'channel': 'email'})
        self.assertEqual(st, 200, r)
        self.assertTrue(r['ok'])
        self.assertEqual(r['mode'], 'file')
        self.assertTrue([m for m in mails(self.srv) if m['Subject'] == '[Cairn] Test email' and m['To'] == 'elena@harbor.example'])
        st, r = self.elena.call('POST', '/api/alerts/test', {'channel': 'slack', 'id': 'x'})
        self.assertEqual(st, 403)

    def test_status_and_admin_only_views(self):
        st, r = self.elena.call('GET', '/api/alerts/status')
        self.assertEqual(st, 200)
        self.assertEqual(r['email']['mode'], 'file')
        self.assertEqual(r['digestHourUtc'], 8)
        for path in ('/api/alerts/deliveries', '/api/alerts/destinations', '/api/alerts/mail/1'):
            self.assertEqual(self.user('grace').call('GET', path)[0], 403, path)
        self.assertEqual(Client(self.srv).call('GET', '/api/alerts/status')[0], 401)

    def test_overdue_reminder_fires_once(self):
        t = task(typ='Approval', title='Review orders ' + uid('o'), dueAt=ago(hours=2), severity=None)
        sync(self.admin, tasks=[t])
        self.assertEqual(self.run_step('overdue')['notified'], 1)
        self.assertEqual(self.run_step('overdue')['notified'], 0)
        st, ch = self.elena.call('GET', '/api/changes?since=0')
        mine = [n for n in ch['changes']['notifications']['upsert'] if n['text'] == 'Overdue: ' + t['title']]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]['kind'], 'overdue')
        self.assertEqual(mine[0]['href'], '#/tasks')
        self.assertTrue(next(x for x in ch['changes']['tasks']['upsert'] if x['id'] == t['id']).get('overdueNotifiedAt'))
        self.run_step('dispatch')
        self.assertTrue([m for m in mails(self.srv) if m['Subject'] == '[Cairn] Overdue: ' + t['title']])

    def test_done_and_future_tasks_are_not_overdue(self):
        done = task(title='Done ' + uid('d'), dueAt=ago(hours=2), status='Done')
        future = task(title='Future ' + uid('f'), dueAt='2999-01-01')
        sync(self.admin, tasks=[done, future])
        self.assertEqual(self.run_step('overdue')['notified'], 0)


class Mock:
    """A webhook receiver that records every JSON body posted to it."""

    def __init__(self):
        self.hits = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                outer.hits.append((self.path, body))
                code = 404 if self.path.startswith('/fail404') else 500 if self.path.startswith('/fail500') else 302 if self.path.startswith('/redirect') else 200
                self.send_response(code)
                if code == 302:
                    self.send_header('Location', outer.url('landed'))
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'ok')

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def url(self, name):
        return f'http://127.0.0.1:{self.port}/{name}'

    def got(self, name):
        return [b for p, b in self.hits if p == '/' + name]

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class Slack(Base):
    env = dict(HOOKS, CAIRN_ALLOW_LOCAL_WEBHOOKS='1', CAIRN_PUBLIC_URL='https://cairn.example.com')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mock = Mock()

    @classmethod
    def tearDownClass(cls):
        cls.mock.stop()
        super().tearDownClass()

    def add(self, name, **kw):
        body = dict({'name': name, 'url': self.mock.url(name), 'events': ['incident'], 'min_severity': 'Low', 'active': True}, **kw)
        st, r = self.admin.call('POST', '/api/alerts/destinations', body)
        self.assertEqual(st, 200, r)
        return r['destination']

    def test_incident_message_and_severity_filter(self):
        self.add('sev', min_severity='High')
        high, medium, critical = task('High'), task('Medium'), task('Critical')
        sync(self.admin, tasks=[high])
        sync(self.admin, tasks=[medium])
        sync(self.admin, tasks=[critical])
        self.run_step('dispatch')
        got = self.mock.got('sev')
        titles = ' '.join(g['text'] for g in got)
        self.assertEqual(len(got), 2, titles)
        self.assertIn(high['title'], titles)
        self.assertIn(critical['title'], titles)
        self.assertNotIn(medium['title'], titles)
        msg = next(g for g in got if high['title'] in g['text'])
        self.assertTrue(msg['text'].startswith('[Cairn] High incident'))
        kinds = [b['type'] for b in msg['blocks']]
        self.assertEqual(kinds, ['section', 'context', 'actions'])
        btn = msg['blocks'][2]['elements'][0]
        self.assertEqual(btn['text']['text'], 'Open in Cairn')
        self.assertEqual(btn['url'], 'https://cairn.example.com/#/quality?tab=incidents')
        self.assertIn('*High incident', msg['blocks'][0]['text']['text'])

    def test_each_event_type_reaches_only_subscribed_channels(self):
        sync(self.admin, assets=[asset()])
        self.add('ev', events=['approval', 'outcome', 'schema', 'announcement'])
        self.add('only-inc', events=['incident'])
        sync(self.admin, tasks=[task(typ='Approval', title='Approve orders ' + uid('a'), severity=None)])
        sync(self.admin, activity=[{'id': uid('ev'), 'at': '2026-01-01T00:00:00Z', 'user': 'u1', 'assetId': 'a1', 'assetName': 'orders', 'verb': 'certified', 'detail': 'v1'}])
        sync(self.admin, activity=[{'id': uid('ev'), 'at': '2026-01-01T00:00:00Z', 'user': 'u1', 'assetId': 'a1', 'assetName': 'edw', 'verb': 'detected a schema change in', 'detail': '2 missing'}])
        sync(self.admin, activity=[{'id': uid('ev'), 'at': '2026-01-01T00:00:00Z', 'user': 'u1', 'assetId': 'a1', 'assetName': 'orders', 'verb': 'viewed', 'detail': ''}])
        sync(self.admin, announcements=[{'id': uid('an'), 'assetId': 'a1', 'kind': 'Notice', 'title': 'Maintenance tonight', 'body': 'Back by 9.', 'start': '2026-01-01', 'end': '2026-01-02', 'by': 'u1', 'at': '2026-01-01T00:00:00Z'}])
        self.run_step('dispatch')
        texts = [g['text'] for g in self.mock.got('ev')]
        self.assertEqual(len(texts), 4, texts)
        self.assertTrue(any('Review requested' in t for t in texts))
        self.assertTrue(any('was certified' in t for t in texts))
        self.assertTrue(any('Schema change detected' in t for t in texts))
        self.assertTrue(any('Maintenance tonight' in t for t in texts))
        self.assertEqual(self.mock.got('only-inc'), [])

    def test_edited_tasks_do_not_resend(self):
        self.add('once')
        t = task('High')
        sync(self.admin, tasks=[t])
        sync(self.admin, tasks=[dict(t, note='Updated')])
        self.run_step('dispatch')
        self.assertEqual(len(self.mock.got('once')), 1)

    def test_inactive_channel_gets_nothing(self):
        d = self.add('off', active=False)
        sync(self.admin, tasks=[task('Critical')])
        self.run_step('dispatch')
        self.assertEqual(self.mock.got('off'), [])
        st, r = self.admin.call('POST', '/api/alerts/destinations', {'id': d['id'], 'name': 'off', 'events': ['incident'], 'active': True})
        self.assertEqual(st, 200)
        sync(self.admin, tasks=[task('Critical')])
        self.run_step('dispatch')
        self.assertEqual(len(self.mock.got('off')), 1)  # the url was kept on update

    def test_send_test_message(self):
        d = self.add('probe', events=['announcement'])
        st, r = self.admin.call('POST', '/api/alerts/test', {'channel': 'slack', 'id': d['id']})
        self.assertEqual(st, 200, r)
        self.assertTrue(r['ok'])
        self.assertIn('Test message from Cairn', self.mock.got('probe')[0]['text'])

    def test_url_is_masked_everywhere(self):
        secret = 'SECRETTOKEN123'
        d = self.add('masked', url=self.mock.url('masked/' + secret))
        st, raw = self.admin.call('GET', '/api/alerts/destinations')
        self.assertNotIn(secret, json.dumps(raw))
        self.assertIn('••••', json.dumps(raw, ensure_ascii=False))
        self.assertNotIn(secret, json.dumps(d))
        st, a = self.admin.call('GET', '/api/audit?limit=200')
        self.assertNotIn(secret, json.dumps(a))
        st, dl = self.admin.call('GET', '/api/alerts/deliveries?limit=50')
        self.assertNotIn(secret, json.dumps(dl))

    def test_masking_of_slack_urls(self):
        self.assertEqual(alerts.Alerts.mask_url('https://hooks.slack.com/services/T0123/B0456/abcdef'), 'https://hooks.slack.com/services/T0123/…/••••')

    def test_only_admins_manage_channels(self):
        body = {'name': 'x', 'url': self.mock.url('x'), 'events': ['incident']}
        for who in ('elena', 'tom', 'grace'):
            c = self.user(who)
            self.assertEqual(c.call('POST', '/api/alerts/destinations', body)[0], 403, who)
            self.assertEqual(c.call('GET', '/api/alerts/destinations')[0], 403, who)
            self.assertEqual(c.call('DELETE', '/api/alerts/destinations/dst_x')[0], 403, who)

    def test_remove_channel(self):
        d = self.add('gone')
        self.assertEqual(self.admin.call('DELETE', '/api/alerts/destinations/' + d['id'])[0], 200)
        sync(self.admin, tasks=[task('Critical')])
        self.run_step('dispatch')
        self.assertEqual(self.mock.got('gone'), [])
        self.assertEqual(self.admin.call('DELETE', '/api/alerts/destinations/' + d['id'])[0], 404)

    def test_validation_messages(self):
        st, r = self.admin.call('POST', '/api/alerts/destinations', {'name': '', 'url': self.mock.url('v'), 'events': ['incident']})
        self.assertEqual(st, 400)
        st, r = self.admin.call('POST', '/api/alerts/destinations', {'name': 'n', 'url': self.mock.url('v'), 'events': []})
        self.assertEqual(st, 400)
        st, r = self.admin.call('POST', '/api/alerts/destinations', {'name': 'n', 'events': ['incident']})
        self.assertEqual(st, 400)

    def test_failed_delivery_retries_then_gives_up(self):
        dead = f'http://127.0.0.1:{free_port()}/hook'
        self.add('dead', url=dead)
        t = task('Critical')
        sync(self.admin, tasks=[t])

        def row():
            rows = self.admin.call('GET', '/api/alerts/deliveries?limit=50')[1]['deliveries']
            return next(r for r in rows if t['title'] in r['subject'] and r['target'] == 'dead')

        self.run_step('dispatch')
        r = row()
        self.assertEqual((r['status'], r['attempts']), ('pending', 1))
        self.assertTrue(r['last_error'])
        self.assertNotIn('127.0.0.1', r['last_error'])
        for expected in (2, 3, 4):
            self.run_step('dispatch')
            r = row()
            self.assertEqual((r['status'], r['attempts']), ('pending', expected))
        self.run_step('dispatch')
        r = row()
        self.assertEqual((r['status'], r['attempts']), ('failed', 5))
        self.run_step('dispatch')
        self.assertEqual(row()['attempts'], 5)
        st, a = self.admin.call('GET', '/api/audit?limit=200')
        failed = [x for x in a['audit'] if x['action'] == 'alert.failed' and 'slack:' in x['target']]
        self.assertTrue(failed)

    def row_for(self, name, title):
        rows = self.admin.call('GET', '/api/alerts/deliveries?limit=100')[1]['deliveries']
        return next(r for r in rows if title in r['subject'] and r['target'] == name)

    def test_slack_4xx_fails_at_once_with_a_clear_message(self):
        self.add('fail404', url=self.mock.url('fail404/SECRETBIT'))
        t = task('Critical')
        sync(self.admin, tasks=[t])
        self.run_step('dispatch')
        r = self.row_for('fail404', t['title'])
        self.assertEqual((r['status'], r['attempts']), ('failed', 1))
        self.assertIn('Slack rejected the message (404). Check the webhook link.', r['last_error'])
        self.assertNotIn('SECRETBIT', json.dumps(r))

    def test_slack_5xx_is_retried_and_redirects_are_not_followed(self):
        self.add('fail500')
        self.add('redirect')
        t = task('Critical')
        sync(self.admin, tasks=[t])
        self.run_step('dispatch')
        r = self.row_for('fail500', t['title'])
        self.assertEqual((r['status'], r['attempts']), ('pending', 1))
        r = self.row_for('redirect', t['title'])
        self.assertEqual((r['status'], r['attempts']), ('failed', 1))
        self.assertEqual(self.mock.got('landed'), [])


class ClientWrites(Base):
    """Things a signed-in person's browser writes are not trusted the way the server's own writes are."""
    env = dict(HOOKS, CAIRN_ALLOW_LOCAL_WEBHOOKS='1', CAIRN_PUBLIC_URL='https://cairn.example.com')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mock = Mock()
        sync(cls.admin, assets=[asset('a1', 'orders')])
        for who in ('elena',):
            c = Client(cls.srv)
            c.login(who)
            c.call('POST', '/api/alerts/prefs', {'mode': 'immediate', 'kinds': alerts.DEFAULT_KINDS})

    @classmethod
    def tearDownClass(cls):
        cls.mock.stop()
        super().tearDownClass()

    def add(self, name, **kw):
        body = dict({'name': name, 'url': self.mock.url(name), 'events': ['incident'], 'min_severity': 'Low', 'active': True}, **kw)
        st, r = self.admin.call('POST', '/api/alerts/destinations', body)
        self.assertEqual(st, 200, r)
        return r['destination']

    def test_email_from_a_browser_written_notification_says_who_sent_it(self):
        t = 'Please click here ' + uid('v')
        sync(self.user('grace'), notifications=[notification('u3', t, 'approval', '#/asset/a1')])
        self.run_step('dispatch')
        m = next(m for m in mails(self.srv) if t in m['Subject'])
        plain, page = m.get_body(('plain',)).get_content(), m.get_body(('html',)).get_content()
        line = 'Sent by u5 (grace@harbor.example) through Cairn.'
        self.assertIn(line, plain)
        self.assertIn(line, page)
        self.assertLess(plain.index(line), plain.index('You get these because'))
        self.assertIn('https://cairn.example.com/#/asset/a1', plain)

    def test_server_written_notifications_carry_no_attribution(self):
        t = 'Overdue: server note ' + uid('s')
        st = task(typ='Approval', title=t, dueAt=ago(hours=1), severity=None)
        sync(self.admin, tasks=[st])
        self.run_step('overdue')
        self.run_step('dispatch')
        m = next(m for m in mails(self.srv) if t in m['Subject'])
        self.assertNotIn('Sent by', m.get_body(('plain',)).get_content())

    def test_alert_emails_from_one_person_are_limited_per_hour(self):
        tag = uid('rl')
        tom = self.user('tom')
        sync(tom, notifications=[notification('u3', f'Spam {i} {tag}', 'approval') for i in range(31)])
        self.run_step('dispatch')
        self.assertEqual(len([m for m in mails(self.srv) if tag in m['Subject']]), 30)
        sync(tom, notifications=[notification('u3', f'More spam {i} {tag}', 'approval') for i in range(3)])
        self.run_step('dispatch')
        self.assertEqual(len([m for m in mails(self.srv) if tag in m['Subject']]), 30)
        st, a = self.admin.call('GET', '/api/audit?limit=200')
        self.assertEqual(len([x for x in a['audit'] if x['action'] == 'alert.rate_limited' and x['target'] == 'u4']), 1)
        # the in-app notifications are still there
        st, ch = self.user('elena').call('GET', '/api/changes?since=0')
        self.assertTrue([n for n in ch['changes']['notifications']['upsert'] if n['text'] == f'Spam 30 {tag}'])

    def test_viewer_cannot_post_outcomes_to_slack_but_an_editor_can(self):
        self.add('out', events=['outcome', 'schema'])
        ev = lambda who, verb, **kw: {'id': uid('ev'), 'at': '2026-01-01T00:00:00Z', 'user': who, 'assetId': 'a1', 'assetName': 'FAKE NAME', 'verb': verb, 'detail': '', **kw}
        sync(self.user('grace'), activity=[ev('u5', 'certified')])
        sync(self.user('tom'), activity=[ev('u4', 'approved'), ev('u4', 'rejected', assetId='no_such_asset'), ev(None, 'rejected')])
        self.run_step('dispatch')
        texts = [g['text'] for g in self.mock.got('out')]
        self.assertEqual(len(texts), 1, texts)
        self.assertIn('orders was approved', texts[0])
        self.assertNotIn('FAKE', json.dumps(self.mock.got('out')))
        self.assertIn('By u4', json.dumps(self.mock.got('out')[0]))

    def test_viewer_issue_severity_is_capped_and_attributed(self):
        self.add('hi', min_severity='High')
        self.add('lo', min_severity='Low')
        t = task('Critical', createdBy='u1', assignee='u3')
        sync(self.user('grace'), tasks=[t])
        self.run_step('dispatch')
        self.assertEqual(self.mock.got('hi'), [])
        got = self.mock.got('lo')
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0]['text'].startswith('[Cairn] Medium incident'))
        self.assertIn('Reported by u5', json.dumps(got[0]))
        t2 = task('Critical')  # an editor's own severity stands
        sync(self.user('tom'), tasks=[t2])
        self.run_step('dispatch')
        self.assertEqual(len(self.mock.got('hi')), 1)

    def test_announcement_is_posted_by_the_writer_not_the_by_field(self):
        self.add('ann', events=['announcement'])
        sync(self.user('tom'), announcements=[{'id': uid('an'), 'assetId': 'a1', 'kind': 'Notice', 'title': 'Hello ' + uid('h'), 'body': 'x', 'start': '2026-01-01',
                                                'end': '2026-01-02', 'by': 'u1', 'at': '2026-01-01T00:00:00Z'}])
        self.run_step('dispatch')
        blob = json.dumps(self.mock.got('ann'))
        self.assertIn('Posted by u4', blob)
        self.assertNotIn('Posted by u1', blob)


class SendingAndTiming(Base):
    def test_test_sends_are_limited_per_person(self):
        grace = self.user('grace')
        for _ in range(5):
            self.assertEqual(grace.call('POST', '/api/alerts/test', {'channel': 'email'})[0], 200)
        st, r = grace.call('POST', '/api/alerts/test', {'channel': 'email'})
        self.assertEqual(st, 429)
        self.assertIn('test messages', r['error'])
        self.assertEqual(self.user('tom').call('POST', '/api/alerts/test', {'channel': 'email'})[0], 200)

    def test_non_object_body_is_a_400(self):
        for path in ('/api/alerts/prefs', '/api/alerts/test', '/api/alerts/destinations'):
            st, r = self.admin.call('POST', path, [1, 2])
            self.assertEqual(st, 400, path)


class Overdue(Base):
    def setUp(self):
        self.elena = self.user('elena')

    def mark(self, tid):
        st, ch = self.elena.call('GET', '/api/changes?since=0')
        return next(x for x in ch['changes']['tasks']['upsert'] if x['id'] == tid)

    def reminders(self, title):
        st, ch = self.elena.call('GET', '/api/changes?since=0')
        return [n for n in ch['changes'].get('notifications', {}).get('upsert', []) if n['text'] == 'Overdue: ' + title]

    def test_long_overdue_tasks_are_stamped_without_a_reminder(self):
        t = task(typ='Approval', title='Ancient ' + uid('o'), dueAt=ago(days=5), severity=None)
        sync(self.admin, tasks=[t])
        self.assertEqual(self.run_step('overdue')['notified'], 0)
        self.assertEqual(self.reminders(t['title']), [])
        m = self.mark(t['id'])
        self.assertTrue(m['overdueNotifiedAt'])
        self.assertEqual(m['overdueNotifiedFor'], t['dueAt'])
        self.assertEqual(self.run_step('overdue')['notified'], 0)

    def test_recently_overdue_is_reminded_once_and_again_after_the_date_moves(self):
        t = task(typ='Approval', title='Recent ' + uid('o'), dueAt=ago(hours=2), severity=None)
        sync(self.admin, tasks=[t])
        self.assertEqual(self.run_step('overdue')['notified'], 1)
        self.assertEqual(self.run_step('overdue')['notified'], 0)
        self.assertEqual(len(self.reminders(t['title'])), 1)
        moved = dict(self.mark(t['id']), dueAt=ago(hours=1))
        sync(self.admin, tasks=[moved])
        self.assertEqual(self.run_step('overdue')['notified'], 1)
        self.assertEqual(len(self.reminders(t['title'])), 2)
        self.assertEqual(self.run_step('overdue')['notified'], 0)


class InProcess(unittest.TestCase):
    """The service driven directly, with the transport faked."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp(prefix='cairn-alerts-')
        self.store = Store(os.path.join(self.dir, 'cairn.db'))
        self.al = alerts.Alerts(self.store, self.dir)
        self.store.create_account('u9', 'nine@example.com', 'pw-pw-pw-1', 'viewer')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def row(self, rid):
        with self.store.db() as c:
            return dict(c.execute('SELECT * FROM outbox WHERE id=?', (rid,)).fetchone())

    def fake_send(self):
        sent = []
        self.al._send_email = lambda row, session=None, timeout=15: sent.append(row['id']) or {'file': 'x.eml'}
        return sent

    def test_a_failed_success_update_never_causes_a_resend(self):
        rid = self.al.enqueue('email', 'x@example.com', '[Cairn] hi', 'body')
        sent = self.fake_send()

        def boom(c, row, extra):
            raise sqlite3.OperationalError('database is locked')

        self.al._write_sent = boom
        with redirect_stderr(StringIO()) as err:
            self.al.dispatch()
        self.assertEqual(sent, [rid])
        self.assertEqual(self.row(rid)['status'], 'sending')  # not moved back to pending
        self.al.dispatch()
        self.al.dispatch()
        self.assertEqual(sent, [rid])
        self.assertIn('could not be marked as sent', err.getvalue())

    def test_a_row_can_only_be_claimed_once(self):
        rid = self.al.enqueue('email', 'x@example.com', '[Cairn] hi', 'body')
        self.assertTrue(self.al._claim(rid))
        self.assertFalse(self.al._claim(rid))

    def test_rows_stuck_in_sending_return_to_pending_on_startup(self):
        old, fresh = self.al.enqueue('email', 'a@example.com', 's', 'b'), self.al.enqueue('email', 'b@example.com', 's', 'b')
        with self.store.db() as c:
            c.execute("UPDATE outbox SET status='sending', claimed_at=? WHERE id=?", (alerts.stamp(-11 * 60), old))
            c.execute("UPDATE outbox SET status='sending', claimed_at=? WHERE id=?", (alerts.stamp(-60), fresh))
        self.store.on_write.clear()
        alerts.Alerts(self.store, self.dir)
        self.assertEqual(self.row(old)['status'], 'pending')
        self.assertEqual(self.row(fresh)['status'], 'sending')

    def test_tick_queues_but_does_not_send(self):
        sent = self.fake_send()
        self.al.digest_hour = 0
        with self.store.db() as c:
            c.execute("INSERT INTO digest_queue(user_id,at,kind,text,href) VALUES('u9','2026-01-01T00:00:00Z','approval','Something','#/home')")
        self.al.tick()
        self.assertEqual(sent, [])
        with self.store.db() as c:
            rows = [dict(r) for r in c.execute('SELECT * FROM outbox')]
        self.assertEqual([r['status'] for r in rows], ['pending'])
        self.assertIn('daily summary', rows[0]['subject'])
        self.assertTrue(self.al.wake.is_set())

    def test_digest_is_queued_once_per_person_per_day(self):
        def queue():
            with self.store.db() as c:
                c.execute("INSERT INTO digest_queue(user_id,at,kind,text,href) VALUES('u9','2026-01-01T00:00:00Z','approval','Something','#/home')")
        queue()
        self.assertEqual(self.al.send_digests(force=True, today='2040-01-01'), 1)
        queue()
        self.assertEqual(self.al.send_digests(force=True, today='2040-01-01'), 0)
        self.assertEqual(self.al.send_digests(force=True, today='2040-01-02'), 1)
        with self.store.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM outbox WHERE ref LIKE 'digest:u9:%'").fetchone()[0], 2)

    def test_prefs_store_only_what_was_changed(self):
        self.al.set_prefs('u9', {'mode': 'digest'})
        with self.store.db() as c:
            raw = json.loads(c.execute("SELECT data FROM alert_prefs WHERE user_id='u9'").fetchone()['data'])
        self.assertEqual(raw, {'mode': 'digest', 'kinds': {}})
        self.assertEqual(self.al.get_prefs('u9')['kinds'], alerts.DEFAULT_KINDS)

    def test_one_smtp_connection_serves_a_whole_batch(self):
        calls = {'connect': 0, 'send': 0, 'quit': 0}

        class FakeSMTP:
            def send_message(self, msg):
                calls['send'] += 1

            def quit(self):
                calls['quit'] += 1

        def connect(timeout):
            calls['connect'] += 1
            return FakeSMTP()

        self.al.smtp_host = 'mail.example.com'
        self.al._smtp_connect = connect
        for i in range(3):
            self.al.enqueue('email', f'p{i}@example.com', '[Cairn] hi', 'body')
        self.assertEqual(self.al.dispatch(), 3)
        self.assertEqual(calls, {'connect': 1, 'send': 3, 'quit': 1})

    def test_outbox_pruning(self):
        old_sent, old_pending, new_sent = (self.al.enqueue('email', f'{i}@example.com', 's', 'b') for i in range(3))
        with self.store.db() as c:
            c.execute("UPDATE outbox SET status='sent', created_at='2020-01-01T00:00:00.000Z' WHERE id=?", (old_sent,))
            c.execute("UPDATE outbox SET created_at='2020-01-01T00:00:00.000Z' WHERE id=?", (old_pending,))
            c.execute("UPDATE outbox SET status='sent' WHERE id=?", (new_sent,))
        self.assertEqual(self.al.prune(), 1)
        with self.store.db() as c:
            ids = [r[0] for r in c.execute('SELECT id FROM outbox ORDER BY id')]
        self.assertEqual(ids, [old_pending, new_sent])
        with mock.patch.object(alerts, 'OUTBOX_MAX_ROWS', 3):
            more = [self.al.enqueue('email', f'm{i}@example.com', 's', 'b') for i in range(5)]
            with self.store.db() as c:
                c.execute("UPDATE outbox SET status='sent' WHERE id IN (%s)" % ','.join(map(str, more)))
            self.al.prune()
        with self.store.db() as c:
            left = c.execute("SELECT COUNT(*) FROM outbox WHERE status='sent'").fetchone()[0]
        self.assertLessEqual(left, 3)

    def test_unknown_smtp_security_turns_email_off(self):
        for sec in ('tls', 'STARTTLS ', 'plaintext'):
            with mock.patch.dict(os.environ, {'CAIRN_SMTP_HOST': 'mail.example.com', 'CAIRN_SMTP_SECURITY': sec}), redirect_stderr(StringIO()) as err:
                a = alerts.Alerts(self.store, self.dir)
            if sec.strip().lower() == 'starttls':
                self.assertIsNone(a.config_error)
            else:
                self.assertIn('CAIRN_SMTP_SECURITY', a.config_error)
                self.assertEqual(a.status()['email']['mode'], 'off')
                self.assertIn('CAIRN_SMTP_SECURITY', err.getvalue())
        with mock.patch.dict(os.environ, {'CAIRN_SMTP_HOST': 'mail.example.com', 'CAIRN_SMTP_SECURITY': 'none', 'CAIRN_SMTP_USER': 'u'}), redirect_stderr(StringIO()):
            self.assertIn('unencrypted', alerts.Alerts(self.store, self.dir).config_error)
        with mock.patch.dict(os.environ, {'CAIRN_SMTP_HOST': 'localhost', 'CAIRN_SMTP_SECURITY': 'none', 'CAIRN_SMTP_USER': 'u'}):
            self.assertIsNone(alerts.Alerts(self.store, self.dir).config_error)

    def test_webhook_url_rules(self):
        ok = 'https://hooks.slack.com/services/T0/B0/XYZ'
        self.al.validate_url(ok)
        for bad in (ok.replace('.com/', '.com:8443/'), ok + ' x', ok + '\nx', 'https://user:pw@hooks.slack.com/services/T0/B0/XYZ', 'https://a@hooks.slack.com/services/T0/B0/X'):
            with self.assertRaises(ValueError, msg=bad):
                self.al.validate_url(bad)
        self.al.allow_local = True
        with self.assertRaises(ValueError):
            self.al.validate_url('http://user:pw@127.0.0.1:9/x')
        self.al.validate_url('http://127.0.0.1:9/x')
        masked = alerts.Alerts.mask_url('http://user:secret@127.0.0.1:9/hook/TOKEN')
        self.assertNotIn('secret', masked)
        self.assertNotIn('user', masked)
        self.assertNotIn('TOKEN', masked)

    def test_invalid_url_text_never_reaches_last_error(self):
        did = 'dst_x'
        with self.store.db() as c:
            c.execute("INSERT INTO alert_destinations(id,kind,name,url,events,min_severity,created_at,active) VALUES(?,?,?,?,?,?,?,1)",
                      (did, 'slack', 'bad', 'https://hooks.slack.com/services/T0/B0/TOKEN\x7f', '["incident"]', 'Low', 'now'))
        rid = self.al.enqueue('slack', did, 's', 's', None, {'text': 'x'})
        self.al.dispatch()
        r = self.row(rid)
        self.assertEqual(r['status'], 'failed')
        self.assertNotIn('TOKEN', r['last_error'])


class SlackUrlRules(Base):
    """No CAIRN_ALLOW_LOCAL_WEBHOOKS here: only real Slack webhook URLs are accepted."""

    def test_rejects_anything_but_slack(self):
        for url in ('https://example.com/hook', 'http://127.0.0.1:9/x', 'http://hooks.slack.com/services/T/B/X', 'https://hooks.slack.com.evil.example/services/T/B/X',
                    'https://hooks.slack.com/', 'ftp://hooks.slack.com/services/T/B/X'):
            st, r = self.admin.call('POST', '/api/alerts/destinations', {'name': 'bad', 'url': url, 'events': ['incident']})
            self.assertEqual(st, 400, url)
            self.assertIn('hooks.slack.com', r['error'])

    def test_accepts_and_masks_a_slack_url(self):
        secret = 'XXXXSECRET'
        st, r = self.admin.call('POST', '/api/alerts/destinations', {'name': 'real', 'url': f'https://hooks.slack.com/services/T0123/B0456/{secret}', 'events': ['incident', 'approval']})
        self.assertEqual(st, 200, r)
        st, listing = self.admin.call('GET', '/api/alerts/destinations')
        text = json.dumps(listing, ensure_ascii=False)
        self.assertNotIn(secret, text)
        self.assertIn('https://hooks.slack.com/services/T0123/…/••••', text)


class BackgroundSender(Base):
    """Without the test hooks the sender runs by itself and email goes out within seconds."""
    env = {}

    def test_email_is_sent_without_being_asked(self):
        t = 'Background approval ' + uid('b')
        elena = self.user('elena')
        self.assertEqual(elena.call('GET', '/api/alerts/prefs')[1]['prefs']['mode'], 'immediate')
        sync(self.admin, notifications=[notification('u3', t, 'approval')])
        deadline = time.time() + 20
        while time.time() < deadline and not [m for m in mails(self.srv) if t in m['Subject']]:
            time.sleep(0.25)
        self.assertTrue([m for m in mails(self.srv) if t in m['Subject']])
        st, r = self.admin.call('GET', '/api/alerts/deliveries?limit=10')
        row = next(x for x in r['deliveries'] if t in x['subject'])
        self.assertEqual(row['status'], 'sent')
        self.assertTrue(row['preview'])
        st, m = self.admin.call('GET', f'/api/alerts/mail/{row["id"]}')
        self.assertEqual(st, 200)
        self.assertEqual(m['to'], 'elena@harbor.example')
        self.assertIn(t, m['text'])
        self.assertEqual(self.user('tom').call('GET', f'/api/alerts/mail/{row["id"]}')[0], 403)


if __name__ == '__main__':
    unittest.main()
