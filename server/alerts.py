"""Cairn alerts: email and Slack.

Anything written to the workspace is watched (see Store.on_write). New notifications become email to the
person they are for, following their own alert settings; new incidents, approval requests, outcomes, schema
changes and announcements become Slack messages for the channels an admin has connected.

Nothing is sent from the request that caused it. Messages go into a table (the outbox) and a small
dispatcher thread sends them, retrying with a growing delay. Without CAIRN_SMTP_HOST email is written to
data/mail-outbox/ as .eml files instead, which is how Cairn demos and develops without a mail server.

Python standard library only.
"""
import email
import email.policy
import html as htmllib
import http.client as http_client
import json
import os
import re
import smtplib
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from urllib.parse import urlparse

import access
from store import ROLES, new_id, now

KINDS = ['approval', 'assignment', 'incident', 'mention', 'overdue', 'outcome', 'comment', 'announcement', 'schema', 'activity']
DEFAULT_KINDS = {'approval': True, 'assignment': True, 'incident': True, 'mention': True, 'overdue': True, 'outcome': True,
                 'comment': False, 'announcement': False, 'schema': False, 'activity': False}
KIND_LABEL = {'approval': 'Approvals', 'assignment': 'Assigned to you', 'incident': 'Incidents', 'mention': 'Mentions', 'overdue': 'Overdue',
              'outcome': 'Outcomes of your requests', 'comment': 'Comments', 'announcement': 'Announcements', 'schema': 'Schema changes',
              'activity': 'Other activity'}
MODES = ['immediate', 'digest', 'off']
EVENTS = ['incident', 'approval', 'outcome', 'schema', 'announcement', 'access']
EVENT_LABEL = {'incident': 'Incidents', 'approval': 'Review requests', 'outcome': 'Approvals and certifications', 'schema': 'Schema changes',
               'announcement': 'Announcements', 'access': 'Data access requests and decisions'}
SEVERITY = {'Low': 0, 'Medium': 1, 'High': 2, 'Critical': 3}
OUTCOME_VERBS = {'approved', 'rejected', 'certified'}
ACCESS_DECISIONS = {'Approved': 'approved', 'Denied': 'denied'}
SCHEMA_VERB = 'detected a schema change in'
BACKOFF_MINUTES = [1, 5, 15, 60]  # delay before retry 2, 3, 4, 5
MAX_ATTEMPTS = 5
SMTP_SECURITY = ('starttls', 'ssl', 'none')
LOCAL_HOSTS = ('localhost', '127.0.0.1')
STUCK_MINUTES = 10  # a row left 'sending' this long (the server died mid-send) goes back to pending
OVERDUE_WINDOW_HOURS = 48
TEST_LIMIT = (5, 600)  # test sends per user: count, seconds
OUTBOX_KEEP_DAYS = 90
OUTBOX_MAX_ROWS = 10000
TEAL = '#0f6e6a'

SCHEMA = '''
CREATE TABLE IF NOT EXISTS alert_prefs (user_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alert_destinations (id TEXT PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'slack', name TEXT, url TEXT,
  events TEXT, min_severity TEXT DEFAULT 'Low', created_by TEXT, created_at TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL, target TEXT, subject TEXT, body TEXT, html TEXT,
  payload TEXT, ref TEXT, created_at TEXT, send_after TEXT, sent_at TEXT, attempts INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending', last_error TEXT);
CREATE INDEX IF NOT EXISTS outbox_pending ON outbox(status, send_after);
CREATE INDEX IF NOT EXISTS outbox_ref ON outbox(ref);
CREATE TABLE IF NOT EXISTS digest_queue (user_id TEXT NOT NULL, at TEXT, kind TEXT, text TEXT, href TEXT, by TEXT);
CREATE INDEX IF NOT EXISTS digest_user ON digest_queue(user_id);
CREATE TABLE IF NOT EXISTS alert_rate (actor TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS alert_rate_actor ON alert_rate(actor, at);
'''


def infer_kind(n):
    """A kind for notifications written before kinds existed."""
    href, text = n.get('href') or '', n.get('text') or ''
    if 'quality?tab=incidents' in href:
        return 'incident'
    if 'asked you to approve' in text or 'needs your' in text:
        return 'approval'
    if 'mentioned you' in text:
        return 'mention'
    return 'activity'


def stamp(offset_seconds=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def short(text, n):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text if len(text) <= n else text[:n - 1].rstrip() + '…'


def clean_error(e):
    """A short error that carries no URLs (webhook URLs are secrets) or credentials."""
    msg = re.sub(r'https?://\S+', '<url>', f'{type(e).__name__}: {e}' if not str(e) else str(e))
    return short(msg, 160)


class Permanent(Exception):
    """A delivery failure that retrying cannot fix. The message is safe to show (no URLs or tokens)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


SLACK_OPENER = urllib.request.build_opener(_NoRedirect)


def slack_escape(s):
    return str(s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


class Alerts:
    def __init__(self, store, data_dir, port=8765):
        self.store = store
        self.data_dir = data_dir
        self.mail_dir = os.path.join(data_dir, 'mail-outbox')
        env = os.environ
        self.public_url = (env.get('CAIRN_PUBLIC_URL') or f'http://localhost:{port}').rstrip('/')
        self.smtp_host = (env.get('CAIRN_SMTP_HOST') or '').strip()
        try:
            self.smtp_port = int(env.get('CAIRN_SMTP_PORT') or 587)
        except ValueError:
            self.smtp_port = 587
        self.smtp_security = (env.get('CAIRN_SMTP_SECURITY') or 'starttls').strip().lower()
        self.smtp_user = env.get('CAIRN_SMTP_USER') or ''
        self.smtp_password = env.get('CAIRN_SMTP_PASSWORD') or ''
        self.mail_from = env.get('CAIRN_MAIL_FROM') or 'Cairn <cairn@localhost>'
        try:
            self.digest_hour = max(0, min(23, int(env.get('CAIRN_DIGEST_HOUR') or 8)))
        except ValueError:
            self.digest_hour = 8
        b = env.get('CAIRN_ALERT_BACKOFF_SECONDS')
        self.backoff_override = float(b) if b not in (None, '') else None
        try:
            self.rate_per_hour = max(1, int(env.get('CAIRN_ALERT_RATE_PER_HOUR') or 30))
        except ValueError:
            self.rate_per_hour = 30
        self.allow_local = env.get('CAIRN_ALLOW_LOCAL_WEBHOOKS') == '1'
        self.config_error = None
        if self.smtp_host and self.smtp_security not in SMTP_SECURITY:
            self.config_error = 'CAIRN_SMTP_SECURITY must be starttls, ssl or none. Email is turned off until it is fixed.'
        elif self.smtp_host and self.smtp_user and self.smtp_security == 'none' and self.smtp_host.lower() not in LOCAL_HOSTS:
            self.config_error = 'Cairn will not send the SMTP password over an unencrypted connection. Use starttls or ssl. Email is turned off until it is fixed.'
        if self.config_error:
            print('Alerts: ' + self.config_error, file=sys.stderr)
        self.test_hooks = env.get('CAIRN_ALERT_TEST_HOOKS') == '1'
        self.wake = threading.Event()
        self._started = False
        self._test_hits = {}
        self._test_lock = threading.Lock()
        self._last_prune = 0.0
        with store.db() as c:
            c.executescript(SCHEMA)
            for table, col in (('outbox', 'claimed_at'), ('digest_queue', 'by')):  # columns added after the first release
                if col not in [r[1] for r in c.execute(f'PRAGMA table_info({table})')]:
                    c.execute(f'ALTER TABLE {table} ADD COLUMN {col} TEXT')
        self.reset_stuck()
        store.on_write.append(self.on_write)

    # ------------------------------------------------------------ lifecycle
    @property
    def file_mode(self):
        return not self.smtp_host

    @property
    def background(self):
        """Background work is off under the test hooks, so tests drive it step by step."""
        return not self.test_hooks

    def start(self):
        if self._started or not self.background:
            return
        self._started = True
        threading.Thread(target=self._dispatcher, daemon=True, name='alert-dispatcher').start()

    def _dispatcher(self):
        while True:
            self.wake.wait(10)
            self.wake.clear()
            try:
                self.dispatch()
                self.maybe_prune()
            except Exception:
                traceback.print_exc()

    def tick(self):
        """Called from the scheduler loop: queue the daily and overdue messages. Only the dispatcher thread sends."""
        if not self.background:
            return
        for fn in (self.send_digests, self.overdue_reminders):
            try:
                fn()
            except Exception:
                traceback.print_exc()
        self.wake.set()

    # ------------------------------------------------------------ helpers
    def link(self, href):
        href = href or ''
        return f'{self.public_url}/{href}' if href.startswith('#') else f'{self.public_url}/#/home'

    def settings_link(self):
        return f'{self.public_url}/#/settings'

    @contextmanager
    def _conn(self, c=None):
        """The given connection, or a fresh one that commits when the block ends."""
        if c is not None:
            yield c
        else:
            with self.store.db() as c2:
                yield c2

    def email_for(self, user_id, c=None):
        if self.config_error:
            return None
        with self._conn(c) as c:
            r = c.execute('SELECT email, active FROM accounts WHERE user_id=?', (user_id,)).fetchone()
        return r['email'] if r and r['active'] and r['email'] else None

    def role_of(self, user_id, c=None):
        """The highest role among this person's active accounts. Unknown people count as viewers."""
        with self._conn(c) as c:
            rows = c.execute('SELECT role FROM accounts WHERE user_id=? AND active=1', (user_id,)).fetchall()
        roles = [r['role'] for r in rows if r['role'] in ROLES]
        return max(roles, key=ROLES.index) if roles else 'viewer'

    def user_name(self, user_id):
        u = self.store.get('users', user_id) if user_id else None
        return (u or {}).get('name') or ('Cairn' if user_id in (None, 'system', '') else str(user_id))

    def attribution(self, actor, c=None):
        with self._conn(c) as c:
            r = c.execute('SELECT email FROM accounts WHERE user_id=? ORDER BY active DESC LIMIT 1', (actor,)).fetchone()
        who = self.user_name(actor)
        return f'Sent by {who} ({r["email"]}) through Cairn.' if r and r['email'] else f'Sent by {who} through Cairn.'

    # ------------------------------------------------------------ preferences
    def get_prefs(self, user_id, c=None):
        with self._conn(c) as c:
            r = c.execute('SELECT data FROM alert_prefs WHERE user_id=?', (user_id,)).fetchone()
        saved = json.loads(r['data']) if r else {}
        mode = saved.get('mode') if saved.get('mode') in MODES else 'immediate'
        kinds = dict(DEFAULT_KINDS)
        kinds.update({k: bool(v) for k, v in (saved.get('kinds') or {}).items() if k in KINDS})
        return {'mode': mode, 'kinds': kinds}

    def set_prefs(self, user_id, data):
        """Saves only what the person changed, so later changes to the defaults still reach them."""
        with self.store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            r = c.execute('SELECT data FROM alert_prefs WHERE user_id=?', (user_id,)).fetchone()
            saved = json.loads(r['data']) if r else {}
            saved.pop('lastDigest', None)
            if 'mode' in data:
                if data['mode'] not in MODES:
                    raise ValueError('Choose immediately, daily summary or off.')
                saved['mode'] = data['mode']
            kinds = saved.get('kinds') if isinstance(saved.get('kinds'), dict) else {}
            if isinstance(data.get('kinds'), dict):
                for k, v in data['kinds'].items():
                    if k in KINDS:
                        kinds[k] = bool(v)
            saved['kinds'] = kinds
            c.execute('INSERT INTO alert_prefs(user_id, data) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data', (user_id, json.dumps(saved)))
        return self.get_prefs(user_id)

    # ------------------------------------------------------------ outbox
    def enqueue(self, channel, target, subject, body, html=None, payload=None, ref=None, send_after=None, c=None, status='pending'):
        """Adds a message. With a connection given, the caller commits and wakes the sender."""
        with self._conn(c) as cc:
            if ref and cc.execute('SELECT 1 FROM outbox WHERE ref=?', (ref,)).fetchone():
                return None
            cur = cc.execute('INSERT INTO outbox(channel,target,subject,body,html,payload,ref,created_at,send_after,status,claimed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                             (channel, target, subject, body, html, json.dumps(payload) if payload is not None else None, ref, stamp(), send_after or stamp(), status,
                              stamp() if status == 'sending' else None))
            rid = cur.lastrowid
        if c is None:
            self.wake.set()
        return rid

    def _email_parts(self, text, href, heading=None, attribution=None):
        url = self.link(href)
        plain = (f'{text}\n\nOpen in Cairn: {url}\n\n' + (f'{attribution}\n\n' if attribution else '') +
                 f'--\nYou get these because of your alert settings: {self.settings_link()}\n')
        by = (f'<p style="font-size:12px;color:#6b7b7a;margin:0 0 12px">{htmllib.escape(attribution)}</p>' if attribution else '')
        page = (f'<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:560px;margin:0 auto;color:#1b2a2a">'
                f'<div style="border-top:4px solid {TEAL};padding:18px 0 4px;font-weight:700;color:{TEAL};font-size:15px">Cairn</div>'
                f'<p style="font-size:16px;line-height:1.5;margin:8px 0 18px">{htmllib.escape(text)}</p>'
                f'<p style="margin:0 0 24px"><a href="{htmllib.escape(url)}" style="background:{TEAL};color:#ffffff;text-decoration:none;padding:9px 16px;border-radius:6px;display:inline-block;font-size:14px">Open in Cairn</a></p>'
                f'{by}'
                f'<p style="border-top:1px solid #dfe7e6;padding-top:12px;font-size:12px;color:#6b7b7a;margin:0">You get these because of your alert settings: '
                f'<a href="{htmllib.escape(self.settings_link())}" style="color:{TEAL}">{htmllib.escape(self.settings_link())}</a></p></div>')
        return plain, page

    # ------------------------------------------------------------ capture
    def on_write(self, changes, actor, new):
        try:
            self._capture(changes, actor, new)
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _parse(s):
        try:
            d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        except ValueError:
            return None
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

    def _fresh(self, changes, new, coll):
        ids = new.get(coll) or set()
        return [x for x in (changes.get(coll) or {}).get('upsert', []) if str(x.get('id')) in ids]

    def _capture(self, changes, actor, new):
        """Everything one write causes is queued in a single transaction. `client` is true for writes
        that came from someone's browser or API client: their content is not trusted."""
        client = self.store.is_client_write()
        notes = self._fresh(changes, new, 'notifications')
        slack = []
        for t in self._fresh(changes, new, 'tasks'):
            if t.get('status', 'Open') != 'Open':
                continue
            if t.get('type') == 'Issue':
                slack.append(('incident', t))
            elif t.get('type') == 'Approval':
                slack.append(('approval', t))
            elif t.get('type') == 'Access':
                slack.append(('access', t))
        prev = new.get('access_prev') or {}
        for x in (changes.get('access') or {}).get('upsert', []):  # a decision is a request that was pending before this write and is decided now
            before = prev.get(str(x.get('id')))
            if before and before.get('status') == 'Pending' and x.get('status') in ACCESS_DECISIONS:
                slack.append(('access', dict(x, decision=ACCESS_DECISIONS[x['status']])))
        for a in self._fresh(changes, new, 'announcements'):
            slack.append(('announcement', a))
        for ev in self._fresh(changes, new, 'activity'):
            if ev.get('verb') in OUTCOME_VERBS:
                slack.append(('outcome', ev))
            elif ev.get('verb') == SCHEMA_VERB:
                slack.append(('schema', ev))
        if not notes and not slack:
            return
        audits = []
        with self.store.db() as c:
            if notes:
                self._capture_notifications(c, notes, actor, client, audits)
            if slack:
                self._capture_slack(c, slack, actor, client)
        for action, target, detail in audits:
            self.store.audit('system', action, target, detail)
        self.wake.set()

    def _rate_ok(self, c, actor, audits):
        """One hit per alert email caused by this person's browser writes, at most rate_per_hour in any hour."""
        cutoff = stamp(-3600)
        c.execute('DELETE FROM alert_rate WHERE at<?', (cutoff,))
        n = c.execute('SELECT COUNT(*) FROM alert_rate WHERE actor=?', (actor,)).fetchone()[0]
        if n >= self.rate_per_hour:
            key = f'alerts_rl:{actor}'
            last = self.store.meta(c, key)
            if not last or last < cutoff:
                self.store.set_meta(c, key, stamp())
                audits.append(('alert.rate_limited', str(actor), f'More than {self.rate_per_hour} alert emails in an hour; the rest were not emailed'))
            return False
        c.execute('INSERT INTO alert_rate(actor, at) VALUES(?,?)', (actor, stamp()))
        return True

    def _capture_notifications(self, c, notes, actor, client, audits):
        if self.config_error:
            return
        seen, who = set(), None
        for n in notes:
            nid = str(n.get('id'))
            if nid in seen:
                continue
            seen.add(nid)
            user = n.get('user')
            if not user or user == actor:
                continue
            kind = n.get('kind') if n.get('kind') in KINDS else infer_kind(n)
            prefs = self.get_prefs(user, c)
            if prefs['mode'] == 'off' or not prefs['kinds'].get(kind):
                continue
            to = self.email_for(user, c)
            if not to:
                continue
            if client:
                if not self._rate_ok(c, actor, audits):
                    continue
                who = who or self.attribution(actor, c)
            text, href = n.get('text') or 'You have a new notification', n.get('href')
            if prefs['mode'] == 'digest':
                c.execute('INSERT INTO digest_queue(user_id,at,kind,text,href,by) VALUES(?,?,?,?,?,?)',
                          (user, n.get('at') or stamp(), kind, n.get('text') or '', n.get('href') or '#/home', who if client else None))
                continue
            plain, page = self._email_parts(text, href, attribution=who if client else None)
            self.enqueue('email', to, '[Cairn] ' + short(text, 90), plain, page, {'kind': kind, 'user': user, **({'by': actor} if client else {})}, f'nt:{nid}', c=c)

    # ------------------------------------------------------------ slack messages
    def slack_message(self, event, item):
        """(summary text, Slack payload) for one event."""
        asset = self.store.get('assets', item.get('assetId')) if item.get('assetId') else None
        aname = (asset or {}).get('name') or item.get('assetName') or ''
        if event == 'incident':
            sev = item.get('severity') or 'Medium'
            title, detail = f'{sev} incident: {item.get("title") or "Untitled"}', item.get('note') or ''
            who = f'Reported by {self.user_name(item["reportedBy"])}' if item.get('reportedBy') else f'Assigned to {self.user_name(item.get("assignee"))}'
            href = '#/quality?tab=incidents'
        elif event == 'approval':
            title, detail = f'Review requested: {item.get("title") or "Untitled"}', item.get('note') or ''
            who = f'Waiting on {self.user_name(item.get("assignee"))}'
            href = f'#/asset/{item["assetId"]}' if item.get('assetId') else '#/tasks'
        elif event == 'outcome':
            title, detail = f'{aname or "An asset"} was {item.get("verb")}', item.get('detail') or ''
            who, href = f'By {self.user_name(item.get("user"))}', f'#/asset/{item["assetId"]}' if item.get('assetId') else '#/home'
        elif event == 'schema':
            title, detail = f'Schema change detected in {aname or "a source"}', item.get('detail') or ''
            who, href = f'Found by {self.user_name(item.get("user"))}', f'#/asset/{item["assetId"]}' if item.get('assetId') else '#/home'
        elif event == 'access' and item.get('decision'):
            who_for = self.user_name(item.get('requester'))
            title, detail = f'Access to {aname or "an asset"} was {item["decision"]} for {who_for}', f'{item.get("level") or "Read"} · {item.get("purpose") or ""}'
            who, href = f'By {self.user_name(item.get("decidedBy"))}', f'#/asset/{item["assetId"]}/access' if item.get('assetId') else '#/home'
        elif event == 'access':
            title, detail = f'Access requested: {item.get("title") or "Untitled"}', item.get('note') or ''
            who = f'Waiting on {self.user_name(item.get("assignee"))}'
            href = f'#/asset/{item["assetId"]}/access' if item.get('assetId') else '#/tasks'
        else:
            title, detail = item.get('title') or 'Announcement', item.get('body') or ''
            who, href = f'Posted by {self.user_name(item.get("by"))}', f'#/asset/{item["assetId"]}' if item.get('assetId') else '#/home'
        ctx = ' · '.join(x for x in (aname, who) if x)
        blocks = [{'type': 'section', 'text': {'type': 'mrkdwn', 'text': f'*{slack_escape(title)}*' + (f'\n{slack_escape(short(detail, 200))}' if detail else '')}},
                  {'type': 'context', 'elements': [{'type': 'mrkdwn', 'text': slack_escape(ctx or 'Cairn')}]},
                  {'type': 'actions', 'elements': [{'type': 'button', 'text': {'type': 'plain_text', 'text': 'Open in Cairn'}, 'url': self.link(href)}]}]
        text = f'[Cairn] {title}' + (f' ({aname})' if aname else '')
        return text, {'text': text, 'blocks': blocks}

    def _vet_client_event(self, c, event, item, actor, role):
        """What a Slack message may say about something a person's browser wrote, or None to say nothing."""
        it = dict(item)
        it.pop('assetName', None)  # names come from the workspace, never from the browser
        if event in ('outcome', 'schema'):
            if item.get('user') != actor or ROLES.index(role) < ROLES.index('editor'):
                return None
            asset = self.store.get('assets', item.get('assetId')) if item.get('assetId') else None
            if not asset:
                return None
            it['user'] = actor
        elif event == 'incident':
            if role == 'viewer':
                if SEVERITY.get(it.get('severity') or 'Medium', 1) > SEVERITY['Medium']:
                    it['severity'] = 'Medium'
                it['reportedBy'] = actor
        elif event == 'announcement':
            it['by'] = actor
        elif event == 'access':
            # everything a message says about a request comes from the request itself, never from what the browser typed
            acc = self.store.get('access', item.get('accessId') or item.get('id'))
            asset = self.store.get('assets', acc.get('assetId')) if acc else None
            if not acc or not asset:
                return None
            it = {'id': item.get('id'), 'assetId': acc['assetId'], 'accessId': acc['id'], 'requester': acc.get('requester'), 'level': acc.get('level'),
                  'purpose': acc.get('purpose'), 'wfStep': item.get('wfStep')}
            if item.get('decision'):
                it.update(decision=item['decision'], decidedBy=acc.get('decidedBy'))
            else:
                it.update(title=f'Access request: {asset.get("name")} for {self.user_name(acc.get("requester"))}', note=short(acc.get('purpose'), 200),
                          assignee=item.get('assignee'))
        return it

    def _capture_slack(self, c, events, actor, client):
        dests = [d for d in self._destinations(c) if d['active']]
        if not dests:
            return
        role = self.role_of(actor, c) if client else None
        for event, item in events:
            if client:
                item = self._vet_client_event(c, event, item, actor, role)
                if item is None:
                    continue
            for d in dests:
                if event not in d['events']:
                    continue
                if event == 'incident' and SEVERITY.get(item.get('severity') or 'Medium', 1) < SEVERITY.get(d['min_severity'], 0):
                    continue
                text, payload = self.slack_message(event, item)
                ref = (f'access:{item.get("accessId")}:step{item.get("wfStep")}:{d["id"]}' if event == 'access' and item.get('accessId') and not item.get('decision')
                       else f'{event}:{item.get("id")}:{d["id"]}')  # one message per step of a request, however many people hold it
                self.enqueue('slack', d['id'], text, text, None, payload, ref=ref, c=c)

    # ------------------------------------------------------------ destinations
    def _destinations(self, c=None):
        with self._conn(c) as c:
            rows = c.execute('SELECT * FROM alert_destinations ORDER BY created_at, id').fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d['events'] = json.loads(d['events'] or '[]')
            d['active'] = bool(d['active'])
            out.append(d)
        return out

    def _destination(self, did):
        return next((d for d in self._destinations() if d['id'] == did), None)

    @staticmethod
    def mask_url(url):
        """A webhook URL with its secret parts hidden; never shows userinfo or the token."""
        p = urlparse(url or '')
        if p.hostname == 'hooks.slack.com':
            first = next((s for s in p.path.split('/') if s and s != 'services'), '')
            return f'https://hooks.slack.com/services/{first}/…/••••'
        return f'{p.scheme}://{p.hostname or ""}/…/••••'

    def validate_url(self, url):
        url = (url or '').strip()
        bad = ValueError('Use a Slack incoming webhook URL. It starts with https://hooks.slack.com/.')
        if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
            raise bad
        try:
            p = urlparse(url)
            port = p.port
        except ValueError:
            raise bad from None
        if p.username is not None or p.password is not None or '@' in p.netloc:
            raise bad
        if p.scheme == 'https' and p.hostname == 'hooks.slack.com' and port is None and len(p.path) > 1:
            return
        if self.allow_local and p.scheme in ('http', 'https') and p.hostname in ('127.0.0.1', 'localhost'):
            return
        raise bad

    def _public_destination(self, d, last):
        return {'id': d['id'], 'name': d['name'], 'kind': d['kind'], 'url': self.mask_url(d['url']), 'events': d['events'],
                'min_severity': d['min_severity'], 'active': d['active'], 'created_at': d['created_at'], 'last': last}

    def list_destinations(self):
        out = []
        with self.store.db() as c:
            for d in self._destinations():
                r = c.execute("SELECT status, attempts, last_error, created_at, sent_at FROM outbox WHERE channel='slack' AND target=? ORDER BY id DESC LIMIT 1", (d['id'],)).fetchone()
                last = {'status': r['status'], 'at': r['sent_at'] or r['created_at'], 'error': r['last_error']} if r else None
                out.append(self._public_destination(d, last))
        return out

    def save_destination(self, actor_email, actor_user, data):
        name = short(data.get('name'), 80)
        if not name:
            raise ValueError('Give the channel a name.')
        events = [e for e in (data.get('events') or []) if e in EVENTS]
        if not events:
            raise ValueError('Choose at least one thing to send to this channel.')
        sev = data.get('min_severity') or 'Low'
        if sev not in SEVERITY:
            raise ValueError('Minimum severity must be Critical, High, Medium or Low.')
        did = data.get('id')
        old = self._destination(did) if did else None
        if did and not old:
            raise LookupError('No such channel.')
        url = (data.get('url') or '').strip()
        if url or not old:
            if not url:
                raise ValueError('Paste the Slack webhook URL.')
            self.validate_url(url)
        else:
            url = old['url']
        active = 1 if data.get('active', True) else 0
        with self.store.db() as c:
            if old:
                c.execute('UPDATE alert_destinations SET name=?, url=?, events=?, min_severity=?, active=? WHERE id=?',
                          (name, url, json.dumps(events), sev, active, did))
            else:
                did = new_id('dst')
                c.execute('INSERT INTO alert_destinations(id,kind,name,url,events,min_severity,created_by,created_at,active) VALUES(?,?,?,?,?,?,?,?,?)',
                          (did, 'slack', name, url, json.dumps(events), sev, actor_user, now(), active))
        self.store.audit(actor_email, 'alert.destination_update' if old else 'alert.destination_add', did, f'{name} · {",".join(events)} · {self.mask_url(url)}')
        return self._public_destination(self._destination(did), None)

    def remove_destination(self, actor_email, did):
        d = self._destination(did)
        if not d:
            raise LookupError('No such channel.')
        with self.store.db() as c:
            c.execute('DELETE FROM alert_destinations WHERE id=?', (did,))
            c.execute("UPDATE outbox SET status='failed', last_error='Channel removed' WHERE channel='slack' AND target=? AND status='pending'", (did,))
        self.store.audit(actor_email, 'alert.destination_remove', did, d['name'])

    # ------------------------------------------------------------ sending
    def _message(self, row):
        m = EmailMessage()
        m['From'] = self.mail_from
        m['To'] = row['target']
        m['Subject'] = re.sub(r'\s+', ' ', row['subject'] or '')
        m['Date'] = formatdate(localtime=False)
        m['Message-ID'] = make_msgid(domain='cairn.local')
        m['Auto-Submitted'] = 'auto-generated'
        m.set_content(row['body'] or '')
        if row['html']:
            m.add_alternative(row['html'], subtype='html')
        return m

    def _smtp_connect(self, timeout):
        ctx = ssl.create_default_context()
        if self.smtp_security == 'ssl':
            s = smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=timeout, context=ctx)
        else:
            s = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=timeout)
        try:
            s.ehlo()
            if self.smtp_security == 'starttls':
                s.starttls(context=ctx)
                s.ehlo()
            if self.smtp_user:
                if self.smtp_security == 'none' and self.smtp_host.lower() not in LOCAL_HOSTS:
                    raise Permanent('Cairn will not send the SMTP password over an unencrypted connection.')
                s.login(self.smtp_user, self.smtp_password)
        except BaseException:
            try:
                s.close()
            except Exception:
                pass
            raise
        return s

    def _send_email(self, row, session=None, timeout=15):
        """Sends one email. `session` ({'smtp': connection or None}) lets a batch reuse one SMTP connection."""
        if self.config_error:
            raise Permanent('Email is turned off: ' + self.config_error)
        msg = self._message(row)
        if self.file_mode:
            os.makedirs(self.mail_dir, exist_ok=True)
            name = f'{row["id"]:06d}-{datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")}.eml'
            with open(os.path.join(self.mail_dir, name), 'wb') as fh:
                fh.write(msg.as_bytes())
            return {'file': name}
        session = session if session is not None else {}
        for tries in (1, 2):
            reused = session.get('smtp') is not None
            if not reused:
                session['smtp'] = self._smtp_connect(timeout)
            try:
                session['smtp'].send_message(msg)
                break
            except (smtplib.SMTPServerDisconnected, ConnectionError, TimeoutError, ssl.SSLError) as e:
                self._smtp_close(session)  # a connection that sat idle may have been closed: reconnect once
                if not reused or tries == 2:
                    raise
            except smtplib.SMTPRecipientsRefused:
                raise
            except Exception:
                self._smtp_close(session)
                raise
        if timeout != 15:  # a one-off send (the test button) does not keep its connection
            self._smtp_close(session)
        return {}

    @staticmethod
    def _smtp_close(session):
        s, session['smtp'] = session.get('smtp'), None
        if s is not None:
            try:
                s.quit()
            except Exception:
                try:
                    s.close()
                except Exception:
                    pass

    def _send_slack(self, row, timeout=10):
        d = self._destination(row['target'])
        if not d:
            raise LookupError('Channel was removed')
        if not d['active']:
            raise LookupError('Channel is turned off')
        try:
            self.validate_url(d['url'])
        except ValueError:
            raise Permanent('The saved webhook link is not valid. Edit the channel and paste it again.') from None
        try:
            req = urllib.request.Request(d['url'], data=(row['payload'] or '{}').encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'User-Agent': 'Cairn-alerts'})
            with SLACK_OPENER.open(req, timeout=timeout) as r:
                r.read(1024)
        except urllib.error.HTTPError as e:  # also what a redirect becomes: they are not followed
            code = e.code
            if code == 429 or code >= 500:
                raise RuntimeError(f'Slack is busy or down ({code}). Cairn will try again.') from None
            if 300 <= code < 400:
                raise Permanent(f'Slack answered with a redirect ({code}). Check the webhook link.') from None
            raise Permanent(f'Slack rejected the message ({code}). Check the webhook link.') from None
        except ValueError:  # http.client.InvalidURL and friends: the text may contain the link
            raise Permanent('The webhook link is not valid.') from None
        except (OSError, http_client.HTTPException):
            raise RuntimeError('Could not reach Slack (network error). Cairn will try again.') from None
        return {}

    def _backoff(self, attempts):
        if self.backoff_override is not None:
            return self.backoff_override
        return BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)] * 60

    def _sql(self, fn, tries=4):
        """Runs a bookkeeping write, retrying briefly if the database is busy. Returns True once it succeeded."""
        for i in range(tries):
            try:
                with self.store.db() as c:
                    fn(c)
                return True
            except Exception:  # noqa: BLE001
                if i == tries - 1:
                    traceback.print_exc()
                    return False
                time.sleep(0.05 * (i + 1))

    def _write_sent(self, c, row, extra):
        payload = json.loads(row['payload'] or 'null') or {}
        payload.update(extra)
        c.execute("UPDATE outbox SET status='sent', sent_at=?, attempts=attempts+1, last_error=NULL, payload=? WHERE id=?",
                  (stamp(), json.dumps(payload) if row['channel'] == 'email' else row['payload'], row['id']))

    def _record_sent(self, row, extra):
        """After a successful send: note it. If even that fails the row stays 'sending'; it is never put back to pending."""
        if not self._sql(lambda c: self._write_sent(c, row, extra)):
            print(f'Alerts: {row["channel"]} {row["id"]} was sent but could not be marked as sent.', file=sys.stderr)
            return
        self.store.audit('system', 'alert.sent', f'{row["channel"]}:{row["id"]}', short(row['subject'], 120))

    def _record_failure(self, row, e, once):
        err = clean_error(e) if not isinstance(e, (Permanent, LookupError)) else short(str(e).strip("'\""), 160)
        attempts = row['attempts'] + 1
        final = once or attempts >= MAX_ATTEMPTS or isinstance(e, (LookupError, Permanent))
        self._sql(lambda c: c.execute('UPDATE outbox SET attempts=?, last_error=?, status=?, send_after=? WHERE id=?',
                                      (attempts, err, 'failed' if final else 'pending', stamp(self._backoff(attempts)), row['id'])))
        if attempts == 1 or final:
            self.store.audit('system', 'alert.failed', f'{row["channel"]}:{row["id"]}', ('gave up: ' if final else 'will retry: ') + err)
        return 'failed' if final else 'pending'

    def _claim(self, rid):
        """Take a pending row before sending it, so two senders can never both send it."""
        with self.store.db() as c:
            cur = c.execute("UPDATE outbox SET status='sending', claimed_at=? WHERE id=? AND status='pending'", (stamp(), rid))
            return cur.rowcount == 1

    def _attempt(self, row, once=False, session=None, test=False):
        """Send one claimed outbox row and record the result. Only the transport call can lead to a retry."""
        try:
            if row['channel'] == 'email':
                extra = self._send_email(row, session, timeout=10 if test else 15)
            else:
                extra = self._send_slack(row, timeout=8 if test else 10)
        except Exception as e:  # noqa: BLE001 - any transport failure is retried
            return self._record_failure(row, e, once), None
        self._record_sent(row, extra)
        return 'sent', None

    def dispatch(self, only=None, once=False):
        """Send pending rows that are due (or just the given ids). Returns how many were sent."""
        sent = 0
        with self.store.db() as c:
            if only:
                q = ','.join('?' * len(only))
                rows = c.execute(f"SELECT * FROM outbox WHERE status='pending' AND id IN ({q}) ORDER BY id", tuple(only)).fetchall()
            else:
                rows = c.execute("SELECT * FROM outbox WHERE status='pending' AND send_after<=? ORDER BY id LIMIT 50", (stamp(),)).fetchall()
        session = {}
        try:
            for r in rows:
                if not self._claim(r['id']):
                    continue
                if self._attempt(dict(r), once, session)[0] == 'sent':
                    sent += 1
        finally:
            self._smtp_close(session)
        return sent

    def send_now(self, rid):
        """Send one row that was queued already claimed (the test buttons): no waiting on the dispatcher."""
        with self.store.db() as c:
            row = c.execute("SELECT * FROM outbox WHERE id=? AND status='sending'", (rid,)).fetchone()
        if row:
            self._attempt(dict(row), once=True, session={}, test=True)

    def reset_stuck(self):
        """Rows left 'sending' by a server that died go back to pending."""
        with self.store.db() as c:
            c.execute("UPDATE outbox SET status='pending' WHERE status='sending' AND (claimed_at IS NULL OR claimed_at<?)", (stamp(-60 * STUCK_MINUTES),))

    def prune(self):
        """Forget old finished messages: older than 90 days, and anything past the newest 10,000."""
        with self.store.db() as c:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=OUTBOX_KEEP_DAYS)).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            n = c.execute("DELETE FROM outbox WHERE status IN ('sent','failed') AND created_at<?", (cutoff,)).rowcount
            edge = c.execute('SELECT id FROM outbox ORDER BY id DESC LIMIT 1 OFFSET ?', (OUTBOX_MAX_ROWS,)).fetchone()
            if edge:
                n += c.execute("DELETE FROM outbox WHERE status IN ('sent','failed') AND id<=?", (edge['id'],)).rowcount
            c.execute('DELETE FROM alert_rate WHERE at<?', (stamp(-3600),))
        return n

    def maybe_prune(self):
        if time.time() - self._last_prune >= 3600:
            self._last_prune = time.time()
            self.reset_stuck()
            self.prune()

    def result(self, rid):
        with self.store.db() as c:
            r = c.execute('SELECT id, channel, status, attempts, last_error FROM outbox WHERE id=?', (rid,)).fetchone()
        return {'ok': bool(r) and r['status'] == 'sent', 'id': rid, 'status': r['status'] if r else 'failed', 'error': r['last_error'] if r else 'Could not queue the message',
                'mode': ('file' if self.file_mode else 'smtp') if r and r['channel'] == 'email' else None}

    # ------------------------------------------------------------ digests and reminders
    def send_digests(self, force=False, today=None, hour=None):
        """Once a day, from CAIRN_DIGEST_HOUR (UTC): one summary email per person with queued items. Queues only; the dispatcher sends."""
        t = datetime.now(timezone.utc)
        today = today or t.strftime('%Y-%m-%d')
        hour = t.hour if hour is None else hour
        if not force:
            if hour < self.digest_hour or self.store.meta_value('alerts_digest_day') == today:
                return 0
        with self.store.db() as c:
            users = [r[0] for r in c.execute('SELECT DISTINCT user_id FROM digest_queue')]
        sent = 0
        for u in users:
            key = f'alerts_lastdigest:{u}'
            if not force and self.store.meta_value(key) == today:
                continue
            prefs = self.get_prefs(u)
            with self.store.db() as c:
                items = [dict(r) for r in c.execute('SELECT rowid AS rid, at, kind, text, href, by FROM digest_queue WHERE user_id=? ORDER BY at', (u,))]
            to = self.email_for(u)
            queued = True
            if items and to and prefs['mode'] != 'off':
                queued = self._queue_digest(u, to, items, today) is not None  # one per person per day: a repeat is left for tomorrow
                sent += 1 if queued else 0
            if queued:
                with self.store.db() as c:
                    c.execute('DELETE FROM digest_queue WHERE user_id=? AND rowid<=?', (u, max([i['rid'] for i in items] or [0])))
                    self.store.set_meta(c, key, today)
        if not force:
            with self.store.db() as c:
                self.store.set_meta(c, 'alerts_digest_day', today)
        if sent:
            self.wake.set()
        return sent

    def _queue_digest(self, user, to, items, today):
        n = len(items)
        groups = {}
        for i in items:
            groups.setdefault(i['kind'] if i['kind'] in KIND_LABEL else 'activity', []).append(i)
        lines, parts = [], []
        for k in KINDS:
            if k not in groups:
                continue
            lines.append(f'{KIND_LABEL[k]} ({len(groups[k])})')
            parts.append(f'<h3 style="font-size:13px;color:{TEAL};margin:18px 0 6px;text-transform:uppercase;letter-spacing:.04em">{htmllib.escape(KIND_LABEL[k])} ({len(groups[k])})</h3>')
            for i in groups[k]:
                by = f'\n    {i["by"]}' if i.get('by') else ''
                lines.append(f'  - {i["text"]}{by}\n    {self.link(i["href"])}')
                parts.append(f'<p style="margin:0 0 8px;font-size:14px;line-height:1.45">{htmllib.escape(i["text"])} '
                             f'<a href="{htmllib.escape(self.link(i["href"]))}" style="color:{TEAL}">Open</a>'
                             + (f'<br><span style="font-size:12px;color:#6b7b7a">{htmllib.escape(i["by"])}</span>' if i.get('by') else '') + '</p>')
            lines.append('')
        plain = f'You have {n} update{"" if n == 1 else "s"} in Cairn.\n\n' + '\n'.join(lines) + f'\n--\nYou get these because of your alert settings: {self.settings_link()}\n'
        page = (f'<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:560px;margin:0 auto;color:#1b2a2a">'
                f'<div style="border-top:4px solid {TEAL};padding:18px 0 4px;font-weight:700;color:{TEAL};font-size:15px">Cairn</div>'
                f'<p style="font-size:16px;margin:8px 0">You have {n} update{"" if n == 1 else "s"} in Cairn.</p>{"".join(parts)}'
                f'<p style="margin:22px 0"><a href="{htmllib.escape(self.public_url)}" style="background:{TEAL};color:#ffffff;text-decoration:none;padding:9px 16px;border-radius:6px;display:inline-block;font-size:14px">Open in Cairn</a></p>'
                f'<p style="border-top:1px solid #dfe7e6;padding-top:12px;font-size:12px;color:#6b7b7a;margin:0">You get these because of your alert settings: '
                f'<a href="{htmllib.escape(self.settings_link())}" style="color:{TEAL}">{htmllib.escape(self.settings_link())}</a></p></div>')
        return self.enqueue('email', to, f'[Cairn] Your daily summary: {n} update{"" if n == 1 else "s"}', plain, page,
                            {'kind': 'digest', 'user': user, 'count': n}, ref=f'digest:{user}:{today}')

    @staticmethod
    def _due_moment(due):
        """When a task's due date ends: a date alone is due until the end of that day (UTC)."""
        s = str(due or '')
        try:
            if len(s) <= 10:
                return datetime.strptime(s, '%Y-%m-%d').replace(tzinfo=timezone.utc) + timedelta(days=1)
            d = datetime.fromisoformat(s.replace('Z', '+00:00'))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    def overdue_reminders(self):
        """Tell the assignee once when an open task passes its due date (only if that was in the last 48 hours; older
        ones are marked quietly). The date that was reminded about is kept, so moving it and missing it again reminds again."""
        ref = datetime.now(timezone.utc)

        def pending(t):
            return bool(t and t.get('status') == 'Open' and t.get('dueAt') and t.get('assignee') and t.get('overdueNotifiedFor') != t['dueAt'])

        def passed(t):
            m = self._due_moment(t['dueAt'])
            return m, bool(m and m < ref)

        ids = [t['id'] for t in self.store.collections(['tasks'])['tasks'] if pending(t) and passed(t)[1]]
        if not ids:
            return 0
        ts, notes, upd = now(), [], []
        with self.store.lock:  # read, decide and write as one step, so a change made in between is not reverted
            for tid in ids:
                t = self.store.get('tasks', tid)
                if not pending(t):
                    continue
                m, late = passed(t)
                if not late:
                    continue
                legacy = bool(t.get('overdueNotifiedAt')) and 'overdueNotifiedFor' not in t  # reminded before the date was recorded
                fresh = ref - m <= timedelta(hours=OVERDUE_WINDOW_HOURS) and not legacy
                if fresh:
                    notes.append({'id': new_id('nt'), 'user': t['assignee'], 'at': ts, 'read': False, 'kind': 'overdue', 'href': '#/tasks',
                                  'text': f'Overdue: {t.get("title") or "A task"}'})
                upd.append(dict(t, overdueNotifiedAt=ts, overdueNotifiedFor=t['dueAt']))
            changes = {'tasks': {'upsert': upd}}
            if notes:
                changes['notifications'] = {'upsert': notes}
            if upd:
                self.store.write(changes, 'system', hook=False)
        if notes:  # listeners run after the lock is released
            self.on_write(changes, 'system', {'notifications': {n['id'] for n in notes}})
        return len(notes)

    # ------------------------------------------------------------ http api
    def _need(self, acct, role):
        if ROLES.index(acct['role']) < ROLES.index(role):
            return (403, {'error': f'This needs the {role.title()} role or higher.'})
        return None

    def status(self):
        mode = 'off' if self.config_error else 'file' if self.file_mode else 'smtp'
        return {'email': dict({'mode': mode, 'from': self.mail_from}, **({'error': self.config_error} if self.config_error else {})), 'digestHourUtc': self.digest_hour}

    def handle(self, verb, path, acct, data, q):
        """Returns (http status, body) for /api/alerts/..."""
        if not isinstance(data, dict):
            return 400, {'error': 'The request body must be a JSON object.'}
        parts = [x for x in path.split('/') if x][2:]
        route = parts[0] if parts else ''
        try:
            if route == 'status' and verb == 'GET':
                return 200, self.status()
            if route == 'prefs':
                if verb == 'GET':
                    p = self.get_prefs(acct['user_id'])
                    return 200, {'prefs': {'mode': p['mode'], 'kinds': p['kinds']}, 'email': acct['email'], 'kinds': KINDS}
                if verb == 'POST':
                    p = self.set_prefs(acct['user_id'], data)
                    self.store.audit(acct['email'], 'alert.prefs', '', p['mode'])
                    return 200, {'prefs': {'mode': p['mode'], 'kinds': p['kinds']}}
            if route == 'destinations':
                denied = self._need(acct, 'admin')
                if denied:
                    return denied
                if verb == 'GET' and len(parts) == 1:
                    return 200, {'destinations': self.list_destinations(), 'events': EVENTS}
                if verb == 'POST' and len(parts) == 1:
                    return 200, {'destination': self.save_destination(acct['email'], acct['user_id'], data)}
                if verb == 'DELETE' and len(parts) == 2:
                    self.remove_destination(acct['email'], parts[1])
                    return 200, {'ok': True}
            if route == 'test' and verb == 'POST':
                return self._test(acct, data)
            if route == 'deliveries' and verb == 'GET':
                denied = self._need(acct, 'admin')
                return denied or (200, {'deliveries': self.deliveries(int(q.get('limit') or 30))})
            if route == 'mail' and verb == 'GET' and len(parts) == 2:
                denied = self._need(acct, 'admin')
                return denied or self.mail_preview(parts[1])
            if route == 'run' and verb == 'POST' and self.test_hooks:
                denied = self._need(acct, 'admin')
                return denied or (200, self.run_step(data))
        except ValueError as e:
            return 400, {'error': str(e)}
        except LookupError as e:
            return 404, {'error': str(e)}
        return 404, {'error': 'Unknown API route'}

    def _test_allowed(self, user_id):
        count, window = TEST_LIMIT
        t = time.time()
        with self._test_lock:
            hits = [h for h in self._test_hits.get(user_id, []) if h > t - window]
            ok = len(hits) < count
            if ok:
                hits.append(t)
            self._test_hits[user_id] = hits
        return ok

    def _test(self, acct, data):
        """Test sends go out right here, not through the dispatcher, so a slow server cannot hold the page up."""
        channel = data.get('channel')
        if channel not in ('email', 'slack'):
            return 400, {'error': 'Choose email or slack.'}
        d = None
        if channel == 'slack':
            denied = self._need(acct, 'admin')
            if denied:
                return denied
            d = self._destination(data.get('id'))
            if not d:
                return 404, {'error': 'No such channel.'}
        if not self._test_allowed(acct['user_id']):
            return 429, {'error': f'That is {TEST_LIMIT[0]} test messages in {TEST_LIMIT[1] // 60} minutes. Wait a few minutes and try again.'}
        if channel == 'email':
            text, page = self._email_parts('This is a test email from Cairn. If you can read it, alerts can reach you.', '#/settings')
            rid = self.enqueue('email', acct['email'], '[Cairn] Test email', text, page, {'kind': 'test', 'user': acct['user_id']}, status='sending')
        else:
            text, payload = self.slack_message('announcement', {'id': 'test', 'title': 'Test message from Cairn', 'body': 'If you can read this, alerts can reach this channel.', 'by': acct['user_id']})
            rid = self.enqueue('slack', d['id'], text, text, None, payload, status='sending')
            self.store.audit(acct['email'], 'alert.test', d['id'], d['name'])
        self.send_now(rid)
        return 200, self.result(rid)

    def deliveries(self, limit=30):
        limit = max(1, min(limit, 200))
        names = {d['id']: d['name'] for d in self._destinations()}
        with self.store.db() as c:
            rows = c.execute('SELECT * FROM outbox ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        out = []
        for r in rows:
            payload = json.loads(r['payload'] or 'null') or {}
            out.append({'id': r['id'], 'channel': r['channel'], 'target': names.get(r['target'], 'Removed channel') if r['channel'] == 'slack' else r['target'],
                        'subject': r['subject'], 'status': r['status'], 'attempts': r['attempts'], 'last_error': r['last_error'],
                        'created_at': r['created_at'], 'sent_at': r['sent_at'], 'preview': bool(r['channel'] == 'email' and payload.get('file'))})
        return out

    def mail_preview(self, rid):
        if not self.file_mode:
            return 404, {'error': 'Previews are only kept in preview mode.'}
        with self.store.db() as c:
            r = c.execute("SELECT payload, created_at FROM outbox WHERE id=? AND channel='email'", (rid,)).fetchone()
        name = (json.loads(r['payload'] or 'null') or {}).get('file') if r else None
        path = os.path.join(self.mail_dir, os.path.basename(name or ''))
        if not name or not os.path.isfile(path):
            return 404, {'error': 'That email was not saved.'}
        with open(path, 'rb') as fh:
            m = email.message_from_binary_file(fh, policy=email.policy.default)
        body = m.get_body(('plain',))
        return 200, {'to': m['To'], 'from': m['From'], 'subject': m['Subject'], 'text': body.get_content() if body else '', 'at': r['created_at']}

    def run_step(self, data):
        """Test hook: drive the background steps by hand."""
        what = data.get('what')
        if what == 'dispatch':
            return {'sent': self.dispatch()}
        if what == 'digest':
            return {'sent': self.send_digests(force=bool(data.get('force')), today=data.get('today'), hour=data.get('hour'))}
        if what == 'overdue':
            return {'notified': self.overdue_reminders()}
        if what == 'access':
            expired, warned = access.tick(self.store, at=self._parse(data.get('at')) if data.get('at') else None)
            return {'expired': expired, 'warned': warned}
        if what == 'prune':
            return {'deleted': self.prune()}
        raise ValueError('Unknown step')
