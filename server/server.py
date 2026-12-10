"""Cairn server: serves the app and a JSON API backed by SQLite.

  python3 server/server.py [--port 8765] [--host 127.0.0.1]

Python 3.9+ standard library only. Optional: `pip install anthropic` (Ask Cairn
answers written by Claude; set ANTHROPIC_API_KEY, or run `ant auth login` and switch Claude on in Settings → AI), `pip install psycopg2-binary` (PostgreSQL connector).
"""
import argparse
import hmac
import json
import os
import re
import sys
import secrets
import socket
import ssl
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'demo'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import access  # noqa: E402
import ai  # noqa: E402
import ai_features  # noqa: E402
import ai_jobs  # noqa: E402
import alerts  # noqa: E402
import api_v1  # noqa: E402
import assistant  # noqa: E402
import build  # noqa: E402
import sources  # noqa: E402
import sso  # noqa: E402
import suggestions  # noqa: E402
import validate  # noqa: E402
from store import COLLECTIONS, ROLES, ROLE_LABEL, LoginGuard, RateLimiter, Store, new_id, now  # noqa: E402
from validate import FREE_ID_COLLECTIONS, ID_PATTERN  # noqa: E402

DATA_DIR = os.environ.get('CAIRN_DATA_DIR', os.path.join(ROOT, 'data'))
STATIC = {'/': 'index.html', '/index.html': 'index.html', '/app.js': 'app.js', '/styles.css': 'styles.css', '/seed.js': 'seed.js', '/defaults.js': 'defaults.js'}
METAMODEL = ('types', 'reltypes', 'workflows')


def load_defaults():
    """defaults.js is shared with the app: a JS assignment whose right-hand side is JSON."""
    with open(os.path.join(ROOT, 'defaults.js'), encoding='utf-8') as fh:
        text = fh.read()
    marker = 'window.CairnDefaults = '
    body = text[text.index(marker) + len(marker):].strip().rstrip(';')
    return json.loads(body)
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8'}
COOKIE = 'cairn_session'
SSO_COOKIE = 'cairn_sso'
MAX_BODY = 25 * 1024 * 1024
RANK = {r: i for i, r in enumerate(ROLES)}

# Demo sign-ins (see README.md). Change CAIRN_DEMO_PASSWORD before first start to use your own.
DEMO_PASSWORD = os.environ.get('CAIRN_DEMO_PASSWORD', 'harbor-demo')
DEMO = os.environ.get('CAIRN_DEMO', '1') != '0'  # CAIRN_DEMO=0: no demo company, sign-ins or sources
BACKUP_DIR = os.environ.get('CAIRN_BACKUP_DIR', os.path.join(DATA_DIR, 'backups'))
BACKUP_HOURS = float(os.environ.get('CAIRN_BACKUP_HOURS', 24))  # 0 turns automatic backups off
BACKUP_KEEP = int(os.environ.get('CAIRN_BACKUP_KEEP', 14))
DEMO_ACCOUNTS = [('u1', 'priya@harbor.example', 'admin'), ('u2', 'marcus@harbor.example', 'steward'),
                 ('u3', 'elena@harbor.example', 'steward'), ('u4', 'tom@harbor.example', 'editor'),
                 ('u5', 'grace@harbor.example', 'viewer'), ('u6', 'sam@harbor.example', 'steward')]
DEMO_CONNECTIONS = [
    {'id': 'cn_crm', 'name': 'crm_prod', 'kind': 'sqlite', 'config': {'path': 'demo/crm_prod.db', 'databaseName': 'crm_prod'}},
    {'id': 'cn_edw', 'name': 'edw', 'kind': 'sqlite', 'config': {'path': 'demo/edw.db', 'databaseName': 'edw', 'modelsDir': 'demo/models'}},
    {'id': 'cn_mkt', 'name': 'marketing_exports', 'kind': 'csv', 'config': {'path': 'demo/csv', 'databaseName': 'marketing_exports'}},
]
DEMO_CHECKS = {
    'q1': {'kind': 'regex', 'pattern': r'^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$'},
    'q2': {'kind': 'unique'},
    'q3': {'kind': 'not_null'},
    'q4': {'kind': 'freshness', 'column': 'loaded_at', 'hours': 24},
    'q5': {'kind': 'sql', 'sql': 'SELECT 100 - 100.0 * ABS((SELECT SUM(net_revenue) FROM "marts.revenue_monthly") - (SELECT SUM(net_amount) FROM "analytics.fact_sales")) / (SELECT SUM(net_amount) FROM "analytics.fact_sales")'},
    'q6': {'kind': 'range', 'min': '1900-01-01', 'max': 'today-13y'},
    'q7': {'kind': 'range', 'max': 'today'},
}

store = None
alert_service = None
login_guard = LoginGuard()
preview_limiter = RateLimiter(int(os.environ.get('CAIRN_PREVIEW_LIMIT', 30)), 600)  # previews per person per ten minutes
_warned_xff = False
KNOWN_COOKIE = 'cairn_known'
TRUST_PROXY = os.environ.get('CAIRN_TRUST_PROXY') == '1'  # read the client address from X-Forwarded-For (only behind a proxy that sets it)
MAX_THREADS = int(os.environ.get('CAIRN_MAX_THREADS', 256))  # connections served at once; beyond it a new one waits briefly, then gets a 503
REQUEST_TIMEOUT = float(os.environ.get('CAIRN_REQUEST_TIMEOUT', 30))  # seconds a client may stay silent mid-request
IDLE_TIMEOUT = float(os.environ.get('CAIRN_IDLE_TIMEOUT', 5))  # seconds a connection may sit idle between requests (or before its first)
QUEUE_WAIT = float(os.environ.get('CAIRN_QUEUE_WAIT', 5))  # seconds a new connection waits for a free slot before it gets the 503
MAX_QUEUED = 64  # connections allowed to wait for a slot at once
MAX_FRESH_PER_IP = int(os.environ.get('CAIRN_MAX_FRESH_PER_IP', 16))  # connections per address that have not yet sent a request; beyond it the oldest is dropped (0: no limit)
HANDSHAKE_TIMEOUT = float(os.environ.get('CAIRN_HANDSHAKE_TIMEOUT', 5))  # seconds a TLS client has to complete the handshake
BODY_DEADLINE = 120  # seconds to receive a whole request body
BACKUP_KEEP_MANUAL = int(os.environ.get('CAIRN_BACKUP_KEEP_MANUAL', 14))
BACKUP_KEEP_SAFETY = 5  # automatic backups taken before an import or a reset
TLS = False  # set in main(): cookies get the Secure flag and responses send HSTS
OIDC = None
DEMO_PW_IN_USE = set()  # account ids still using the published demo password
SCHEDULES = {'15m': 900, 'hourly': 3600, 'daily': 86400}


class Denied(Exception):
    pass


# ------------------------------------------------------------------ permissions
VIEWER_ASSET_KEYS = {'followers', 'votes', 'comments', 'updatedAt'}
APPROVER_ASSET_KEYS = {'workflow', 'lastWorkflow', 'status', 'certified', 'version', 'versions', 'updatedAt'}  # what deciding a workflow step changes
SYSTEM_KEYS = {'live', 'source'}


def _role_ok(acct, need):
    return RANK[acct['role']] >= RANK[need]


def _changed_keys(old, new):
    keys = set(old) | set(new)
    return {k for k in keys if json.dumps(old.get(k), sort_keys=True) != json.dumps(new.get(k), sort_keys=True)}


def _memo(memo, key, fn):
    if key not in memo:
        shared = _shared_cache(memo) if key in STORE_READS else None
        if shared is None:
            memo[key] = fn()
        else:
            if key not in shared:
                shared[key] = fn()
            memo[key] = shared[key]
    return memo[key]


# What check_changes reads from the store, by memo key. Inside shared_reads() these reads are kept between calls (one request asking
# about many batches, like the suggestions inbox), and all of them are dropped as soon as anything is committed to the database by any
# connection (SQLite's data_version): an item, an account's role, a reset that winds the revision back. So a kept read is never older
# than the last commit before the check_changes call that uses it, as with a fresh read. check_changes still decides every batch.
STORE_READS = frozenset({'tasks', 'routing', 'reltypes', 'asset_types', 'store_team_ids', 'sensitive'})
_READS = threading.local()


@contextmanager
def shared_reads():
    """Within this block (one request, one thread), check_changes reuses what it read from the store across calls while the database
    is unchanged."""
    if getattr(_READS, 'cache', None) is not None:
        yield
        return
    _READS.cache, _READS.conn = {}, store.raw()  # only ever reads, and outside a transaction: data_version counts every other commit
    try:
        yield
    finally:
        _READS.conn.close()
        _READS.cache = _READS.conn = None


def _shared_cache(memo):
    """The request's shared read cache, checked once per check_changes call (None outside shared_reads())."""
    if '__shared' not in memo:
        cache = getattr(_READS, 'cache', None)
        if cache is not None:
            ver = _READS.conn.execute('PRAGMA data_version').fetchone()[0]  # read before anything is loaded under it
            if cache.get('__ver') != ver:
                cache.clear()
                cache['__ver'] = ver
        memo['__shared'] = cache
    return memo['__shared']


def _open_tasks(memo):
    return _memo(memo, 'tasks', lambda: store.collections(['tasks'])['tasks'])


def _workflow_approver(user, asset_id, memo=None):
    """True if this person holds an open approval task for the asset (a workflow step assigned to them)."""
    tasks = _open_tasks(memo) if memo is not None else store.collections(['tasks'])['tasks']
    return any(t.get('assetId') == asset_id and t.get('status') == 'Open' and t.get('type') == 'Approval' and t.get('assignee') == user for t in tasks)


ACCESS_LEVELS = ('Read', 'Read and export')
ACCESS_DURATIONS = (30, 90, 180, 0)
ACCESS_IMMUTABLE = ('assetId', 'requester', 'purpose', 'level', 'durationDays', 'createdAt')
ACCESS_DECISION_KEYS = {'status', 'decidedAt', 'decidedBy', 'expiresAt', 'workflow', 'lastWorkflow'}
ACCESS_TEXT_MAX = 2000
CLOCK_SKEW_DAYS = 2


def _batch_index(memo, changes, coll):
    """The items a batch upserts to one collection, by id, indexed once."""
    return _memo(memo, 'batch:' + coll, lambda: {str(x.get('id')): x for x in (changes.get(coll) or {}).get('upsert', [])})


def _team_lead(user, team_id):
    team = store.get('teams', team_id) if team_id else None
    return bool(team and user in (team.get('leads') or []))


def _access_manager(acct, asset_id):
    """Who may mark access provisioned or revoke it: the asset's owner or steward, a lead of its owning team, stewards and admins.
    Read from the store, so it describes the asset as it was before the batch being checked."""
    if _role_ok(acct, 'steward'):
        return True
    asset = store.get('assets', asset_id) or {}
    return acct['user_id'] in (asset.get('owner'), asset.get('steward')) or _team_lead(acct['user_id'], asset.get('ownerTeam'))


def _routing(memo):
    """What the routing rules need, read once per batch."""
    def load():
        ws = store.collections(['assets', 'relations', 'teams', 'users', 'workflows'])
        contains = {}
        for r in ws['relations']:
            if r.get('type') == 'contains':
                contains.setdefault(r.get('source'), []).append(r.get('target'))
        return {'assets': {a['id']: a for a in ws['assets']}, 'contains': contains, 'teams': {t['id']: t for t in ws['teams']},
                'users': {u['id'] for u in ws['users']}, 'roles': roles_by_user(), 'workflows': ws['workflows']}
    return _memo(memo, 'routing', load)


def _sensitivity_index(memo):
    """(assets by id, contains by source id, containers by target id, memoised answers), read once per batch (or per request, inside
    shared_reads())."""
    def load():
        ws = store.collections(['assets', 'relations'])
        contains, parents = {}, {}
        for r in ws['relations']:
            if r.get('type') == 'contains':
                contains.setdefault(r.get('source'), []).append(r.get('target'))
                parents.setdefault(r.get('target'), []).append(r.get('source'))
        return {a['id']: a for a in ws['assets']}, contains, parents, {}
    return _memo({} if memo is None else memo, 'sensitive', load)


def _sensitive_target(asset_id, memo=None):
    """Is this asset personal or sensitive data? The same rule as the privacy step of an access request: the asset, what it contains
    and what it sits inside are classified PII or Sensitive, or a scan found personal data in them."""
    assets, contains, _, known = _sensitivity_index(memo)
    if asset_id not in known:
        known[asset_id] = access.target_sensitive(asset_id, assets, contains)
    return known[asset_id]


def _columns_read(asset_id, column, memo=None):
    """access.columns_read on this batch's (or request's) read of the catalog."""
    assets, contains, parents, _ = _sensitivity_index(memo)
    return access.columns_read(asset_id, column, assets, contains, parents)


def _check_reads_personal(asset_id, column, memo=None):
    """Does a value check on this asset (reading `column`, if named) look at personal or sensitive data?"""
    return _sensitive_target(asset_id, memo) or any(_sensitive_target(x, memo) for x in _columns_read(asset_id, column, memo))


def _run_of(acc):
    run = acc.get('workflow')
    return run if isinstance(run, dict) and isinstance(run.get('steps'), list) and run['steps'] else None


def _steps(memo, acc):
    """(run, steps, indexes of the steps that run) for a request, with sensitivity worked out from the stored asset and its columns."""
    r = _routing(memo)
    run = _run_of(acc)
    if not run:
        return None, [], []
    sens = access.is_sensitive(acc.get('assetId'), r['assets'], r['contains'])
    return run, run['steps'], access.active_steps(run['steps'], sens)


def _holds_task(memo, user, acc_id, step=None, run_id=None):
    """True if this person holds an open Access task for this request (optionally at this step of this run)."""
    return any(t.get('type') == 'Access' and t.get('accessId') == acc_id and t.get('status') == 'Open' and t.get('assignee') == user
               and (step is None or t.get('wfStep') == step) and (run_id is None or t.get('run') == run_id) for t in _open_tasks(memo))


def _check_team(acct, item, old, changes, memo):
    me = acct['user_id']
    for k in ('members', 'leads'):
        if not isinstance(item.get(k, []), list) or not all(isinstance(x, str) for x in item.get(k, [])):
            raise Denied(f'A team’s {k} must be a list of people')
    name = str(item.get('name') or '').strip()
    if not name:
        raise Denied('Give the team a name')
    users = _routing(memo)['users']
    if any(u not in users for u in list(item.get('members') or []) + list(item.get('leads') or [])):
        raise Denied('Team members and leads must be people in this workspace')
    if not set(item.get('leads') or []) <= set(item.get('members') or []):
        raise Denied('A team lead must also be a member of the team')
    others = [t for t in _routing(memo)['teams'].values() if t['id'] != item['id']] + [t for i, t in _batch_index(memo, changes, 'teams').items() if i != str(item['id'])]
    if any(str(t.get('name') or '').strip().lower() == name.lower() for t in others):
        raise Denied('Another team already has that name')
    if _role_ok(acct, 'steward'):
        return
    if old is None:
        raise Denied('Only stewards and admins can create teams')
    if me in (old.get('leads') or []) and _changed_keys(old, item) <= {'members'}:
        return
    raise Denied('Only stewards and admins can change a team’s name, description or leads. A team lead can change its members.')


def _check_new_access(acct, item, changes, memo):
    me = acct['user_id']
    if item.get('requester') != me:
        raise Denied('Access requests must be made in your own name')
    if item.get('status') != 'Pending' or any(item.get(k) for k in ('decidedBy', 'decidedAt', 'expiresAt', 'provisioned', 'provisionedBy', 'provisionedAt', 'revokedBy', 'revokedAt')):
        raise Denied('A new access request must start as pending, not yet decided or provisioned')
    days = item.get('durationDays')
    if item.get('level') not in ACCESS_LEVELS or type(days) is not int or days not in ACCESS_DURATIONS:
        raise Denied('Choose Read or Read and export, and a duration of 30, 90 or 180 days or no end date')
    purpose = item.get('purpose')
    if not isinstance(purpose, str) or len(purpose.strip()) < 10:
        raise Denied('Say what the access is for, in at least 10 characters')
    if len(purpose) > ACCESS_TEXT_MAX or len(str(item.get('note') or '')) > ACCESS_TEXT_MAX or not isinstance(item.get('note') or '', str):
        raise Denied(f'The purpose and note can each be at most {ACCESS_TEXT_MAX} characters')
    r = _routing(memo)
    asset = r['assets'].get(item.get('assetId'))
    if not asset:
        raise Denied('That asset no longer exists')
    run = _run_of(item)
    if not run or not isinstance(run.get('id'), str) or run.get('by') != me:
        raise Denied('A new access request must start its approval run')
    if not access.same_steps(run['steps'], access.expected_steps(r['workflows'], asset)):
        raise Denied('The access workflow changed while you were filling this in. Reload and try again.')
    sens = access.is_sensitive(asset['id'], r['assets'], r['contains'])
    if run.get('step') != access.active_steps(run['steps'], sens)[0]:
        raise Denied('A new access request must start at its first step')


def _check_access_item(acct, item, old, changes, memo):
    """The rules for data access requests: anyone may ask in their own name; only the people the workflow routes the
    request to (or an admin) may decide it, and only the holder of the last step that runs may approve; only the asset's
    owners and stewards record provisioning or revoke."""
    me = acct['user_id']
    admin = _role_ok(acct, 'admin')
    if old is None:
        _check_new_access(acct, item, changes, memo)
        return
    for k in ACCESS_IMMUTABLE:
        if item.get(k) != old.get(k):
            raise Denied('An access request’s asset, requester, purpose, level and duration can’t be changed after it is made')
    keys = _changed_keys(old, item)
    if not keys:
        return
    old_status, new_status = old.get('status'), item.get('status')
    not_requester = old.get('requester') != me
    if new_status != old_status:
        if new_status == 'Withdrawn':
            gone = item.get('assetId') in ((changes.get('assets') or {}).get('delete') or [])
            if old_status != 'Pending' or not (old.get('requester') == me or admin or (gone and _role_ok(acct, 'steward'))):
                raise Denied('Only the person who asked can withdraw a pending request')
            allowed = {'status', 'workflow', 'lastWorkflow', 'decidedAt'}
        elif new_status in ('Approved', 'Denied'):
            if old_status != 'Pending':
                raise Denied('Only a pending request can be approved or denied')
            if item.get('decidedBy') != me:
                raise Denied('A decision must be recorded in your own name')
            run, steps, act = _steps(memo, old)
            if new_status == 'Denied':
                ok = admin or (not_requester and _holds_task(memo, me, old['id'], run_id=(run or {}).get('id')))
            else:
                last = act[-1] if act else None
                ok = admin or (not_requester and run is not None and _holds_task(memo, me, old['id'], step=last, run_id=run.get('id')))
                if ok and not admin and steps[last].get('mode') == 'all' and any(
                        t.get('accessId') == old['id'] and t.get('status') == 'Open' and t.get('wfStep') == last and t.get('assignee') != me for t in _open_tasks(memo)):
                    raise Denied('Everyone assigned to this step must approve first')
            if not ok:
                raise Denied('Only the person holding the last approval step, or an admin, can approve this request; any current approver can deny it')
            allowed = ACCESS_DECISION_KEYS
            if new_status == 'Approved':
                end = access.parse_time(item.get('expiresAt'))
                if not item.get('durationDays'):
                    if item.get('expiresAt'):
                        raise Denied('This request has no end date')
                elif not end or end > datetime.now(timezone.utc) + timedelta(days=item['durationDays'] + CLOCK_SKEW_DAYS):
                    raise Denied('Access can’t be granted for longer than was requested')
        elif new_status == 'Revoked':
            if old_status != 'Approved':
                raise Denied('Only granted access can be revoked')
            if not _access_manager(acct, old.get('assetId')):
                raise Denied('Only the asset’s owner or steward, a lead of its owning team, or a steward or admin can revoke access')
            if item.get('revokedBy') != me:
                raise Denied('Revoking must be recorded in your own name')
            allowed = {'status', 'revokedAt', 'revokedBy', 'revokeReason'}
        else:
            raise Denied('That status change isn’t allowed')
        bad = keys - allowed
        if bad:
            raise Denied(f'A change of status can’t also change {", ".join(sorted(bad))}')
        return
    if old_status == 'Pending':
        run = _run_of(old)
        if not (admin or (not_requester and _holds_task(memo, me, old['id'], run_id=(run or {}).get('id')))):
            raise Denied('Only the person this request is waiting on can move it along')
        if keys - {'workflow', 'lastWorkflow'}:
            raise Denied('A pending request’s details can’t be changed')
        if item.get('workflow') is not None and (_run_of(item) or {}).get('steps') != (run or {}).get('steps'):
            raise Denied('The steps of a request in progress can’t be changed')
        return
    if old_status == 'Approved' and keys <= {'provisioned', 'provisionedBy', 'provisionedAt'}:
        if not _access_manager(acct, old.get('assetId')):
            raise Denied('Only the asset’s owner or steward, a lead of its owning team, or a steward or admin can record provisioning')
        if item.get('provisioned') and item.get('provisionedBy') != me:
            raise Denied('Provisioning must be recorded in your own name')
        return
    if keys <= {'expiryWarnedAt'} and admin:
        return
    raise Denied('That change to an access request isn’t allowed')


ACCESS_TASK_IDENTITY = ('accessId', 'assetId', 'run', 'wfStep', 'type')
ACCESS_TASK_CLOSE_KEYS = {'status', 'resolution', 'closedAt', 'decidedBy'}


def _check_access_task(acct, item, old, changes, memo):
    """Tasks that route an access request. The requester creates the first step's tasks together with the request; the holder of
    the previous step creates the next step's. Whoever is given a step must be eligible for it under the step's rule."""
    me = acct['user_id']
    admin = _role_ok(acct, 'admin')
    if old is not None:
        for k in ACCESS_TASK_IDENTITY:
            if item.get(k) != old.get(k):
                raise Denied('A task can’t be moved to another request, step or type')
        if item.get('assignee') != old.get('assignee'):
            raise Denied('Access tasks can’t be reassigned')
        if _changed_keys(old, item) - ACCESS_TASK_CLOSE_KEYS:
            raise Denied('Only the outcome of an access task can change')
        acc_id = old.get('accessId')
        stored = store.get('access', acc_id)
        batch = _batch_index(memo, changes, 'access').get(str(acc_id))
        closing = item.get('status') == 'Done'
        withdrawing = bool(stored and stored.get('requester') == me and batch and batch.get('status') == 'Withdrawn' and closing)
        if admin or old.get('assignee') == me or withdrawing or (closing and _holds_task(memo, me, acc_id, step=old.get('wfStep'), run_id=old.get('run'))):
            return
        raise Denied('Only the assignee, or someone who holds the same step of this request, can update this task')
    acc_id = item.get('accessId')
    if not isinstance(acc_id, str):
        raise Denied('An access task must say which request it belongs to')
    stored = store.get('access', acc_id)
    acc = stored or _batch_index(memo, changes, 'access').get(acc_id)
    if not acc:
        raise Denied('That access request no longer exists')
    if acc.get('status') != 'Pending':
        raise Denied('That access request is no longer pending')
    if item.get('type') != 'Access' or item.get('assetId') != acc.get('assetId'):
        raise Denied('An access task must point at the requested asset')
    run, steps, act = _steps(memo, acc)
    idx = item.get('wfStep')
    if not run or item.get('run') != run.get('id') or type(idx) is not int or idx not in act:
        raise Denied('That task doesn’t belong to a step this request will run')
    if stored is None:
        if acc.get('requester') != me or idx != act[0]:
            raise Denied('Only the requester can create the first step’s tasks, and only with the request')
    elif not admin:
        pos = act.index(idx)
        if pos == 0 or not _holds_task(memo, me, acc_id, step=act[pos - 1], run_id=run.get('id')):
            raise Denied('Only the holder of the previous step can open the next step')
    r = _routing(memo)
    if item.get('assignee') not in access.eligible(steps[idx], r['assets'][acc['assetId']], acc.get('requester'), r['teams'], r['users'], r['roles']):
        raise Denied('That person can’t be given this step of the request. The requester can never approve their own request.')


APPROVAL_TYPES = ('Approval', 'Certification')  # the tasks of an asset's review or certification run
RUN_TRIGGERS = ('approval', 'certification')
RUN_FIXED = ('id', 'wf', 'name', 'trigger', 'steps', 'onReject', 'startedAt', 'by')  # what a run in progress can't change
APPROVAL_TASK_IDENTITY = ('assetId', 'run', 'wfStep', 'type', 'assignee')
APPROVAL_TASK_CLOSE_KEYS = {'status', 'resolution', 'closedAt', 'decidedBy'}
PROTECTED_CLASSES = {'PII', 'Sensitive'}
ROUTING_KEYS = {'owner', 'steward', 'reviewers', 'ownerTeam'}  # who a review is routed to is worked out from these
RUN_OUTCOMES = ('Approved', 'Rejected', 'Cancelled')


def _approval_tasks(memo, asset_id):
    return [t for t in _open_tasks(memo) if t.get('assetId') == asset_id and t.get('status') == 'Open' and t.get('type') in APPROVAL_TYPES]


def _holds_review(memo, user, asset_id, run_id, step):
    """True if this person holds an open task at this step of this run."""
    return any(t.get('assignee') == user and t.get('run') == run_id and t.get('wfStep') == step for t in _approval_tasks(memo, asset_id))


def _may_finalize(acct, asset_id, old_asset, memo, what):
    """Who may accept an asset (what='accept') or certify it (what='certify'). With a review or certification in progress: only the
    holder of the last step's task (once everyone on that step has had their say) or an admin, so nobody can skip the steps in
    between, and only a certification run certifies: a review or approval run, or a plain review, can accept but never certify.
    Without a run: a steward or admin; certifying also needs that no certification workflow is active for the asset (then it runs
    as a certification run); accepting may also be done by the person holding the single task of a plain review."""
    me = acct['user_id']
    if _role_ok(acct, 'admin'):
        return True
    run = _run_of(old_asset)
    tasks = _approval_tasks(memo, asset_id)
    if run:
        if (run.get('trigger') == 'certification') != (what == 'certify'):
            return False
        last = len(run['steps']) - 1
        if not any(t.get('assignee') == me and t.get('run') == run.get('id') and t.get('wfStep') == last for t in tasks):
            return False
        return not (run['steps'][last].get('mode') == 'all' and any(
            t.get('assignee') != me and t.get('run') == run.get('id') and t.get('wfStep') == last for t in tasks))
    if what == 'certify':
        return _role_ok(acct, 'steward') and not access.pick_workflow(_routing(memo)['workflows'], old_asset, 'certification')
    return _role_ok(acct, 'steward') or any(t.get('assignee') == me and not t.get('run') for t in tasks)


def _check_asset_run(acct, old, item, memo):
    """The review or certification run stored on an asset (its `workflow`) and the record of the last one (`lastWorkflow`).
    A run starts with the steps of the workflow that is active for the asset, in the name of the person starting it; its steps
    can't be changed while it runs; it moves one step at a time, and only the person holding that step moves it; it ends
    with the outcome the holder gave. The tasks of each step are checked on their own (_check_approval_task)."""
    me = acct['user_id']
    admin = _role_ok(acct, 'admin')
    o_run, n_run = _run_of(old), _run_of(item)
    for k in ('workflow', 'lastWorkflow'):
        if item.get(k) is not None and not isinstance(item.get(k), dict):
            raise Denied('That review record is not valid')
    if item.get('workflow') is not None and n_run is None:
        raise Denied('That review record is not valid')
    if item.get('lastWorkflow') != old.get('lastWorkflow') and not (o_run and not n_run):
        raise Denied('The record of the last review is written by the review itself and can’t be edited')
    if not o_run and not n_run:
        return
    r = _routing(memo)
    if not o_run:  # a run starts
        if not _role_ok(acct, 'editor'):
            raise Denied('Viewers can’t submit assets for review or request certification')
        trig = n_run.get('trigger')
        wf = access.pick_workflow(r['workflows'], item, trig) if trig in RUN_TRIGGERS else None
        if not wf or not access.same_steps(n_run['steps'], wf['steps']) or n_run.get('wf') != wf.get('id'):
            raise Denied('The review doesn’t match the workflow set up for this kind of asset. Reload and try again.')
        if n_run.get('by') != me or n_run.get('step') != 0 or type(n_run.get('step')) is not int or n_run.get('history') != [] or not ID_PATTERN.match(str(n_run.get('id') or '')):
            raise Denied('A review must start at its first step, in your own name')
        if trig == 'approval' and item.get('status') != 'Under Review':
            raise Denied('An asset in review must have the status Under Review')
        if trig == 'certification' and (old.get('status') != 'Accepted' or old.get('certified')):
            raise Denied('Only an accepted asset that isn’t certified can be put forward for certification')
        return
    if n_run:  # a run goes on
        if any(n_run.get(k) != o_run.get(k) for k in RUN_FIXED):
            raise Denied('The steps of a review in progress can’t be changed')
        if n_run == o_run:
            return
        step, oldstep = n_run.get('step'), o_run.get('step')
        if type(step) is not int or type(oldstep) is not int or step not in (oldstep, oldstep + 1) or step >= len(o_run['steps']):
            raise Denied('A review moves one step at a time')
        oh, nh = o_run.get('history') or [], n_run.get('history')
        if not isinstance(nh, list) or nh[:len(oh)] != oh or len(nh) - len(oh) > 1 or any(not isinstance(e, dict) or e.get('user') != me for e in nh[len(oh):]):
            raise Denied('A review’s history can only be added to, in your own name')
        if not admin:
            if not _holds_review(memo, me, old['id'], o_run['id'], oldstep):
                raise Denied('Only the person this review is waiting on can move it along')
            if step != oldstep and o_run['steps'][oldstep].get('mode') == 'all' and any(
                    t.get('run') == o_run['id'] and t.get('wfStep') == oldstep and t.get('assignee') != me for t in _approval_tasks(memo, old['id'])):
                raise Denied('Everyone assigned to this step must approve first')
        return
    # the run ends
    last = item.get('lastWorkflow')
    if not isinstance(last, dict) or any(last.get(k) != o_run.get(k) for k in RUN_FIXED) or last.get('outcome') not in RUN_OUTCOMES:
        raise Denied('A review ends with a record of how it ended')
    oh, nh = o_run.get('history') or [], last.get('history')
    if not isinstance(nh, list) or nh[:len(oh)] != oh or len(nh) - len(oh) > 1 or any(not isinstance(e, dict) or e.get('user') != me for e in nh[len(oh):]):
        raise Denied('A review’s history can only be added to, in your own name')
    outcome = last['outcome']
    if outcome == 'Cancelled':
        if not (admin or _role_ok(acct, 'steward') or o_run.get('by') == me):
            raise Denied('Only the person who asked, a steward or an admin can withdraw a review')
    elif outcome == 'Rejected':
        if not (admin or _holds_review(memo, me, old['id'], o_run['id'], o_run.get('step'))):
            raise Denied('Only the person this review is waiting on can reject it')
    else:
        if not _may_finalize(acct, old['id'], old, memo, 'certify' if o_run.get('trigger') == 'certification' else 'accept') or o_run.get('step') != len(o_run['steps']) - 1:
            raise Denied('Only the person holding the last approval step, or an admin, can approve this')
        if o_run.get('trigger') == 'approval' and item.get('status') != 'Accepted':
            raise Denied('An approved review accepts the asset')
        if o_run.get('trigger') == 'certification' and not item.get('certified'):
            raise Denied('An approved certification certifies the asset')


def _check_approval_task(acct, item, old, changes, memo):
    """The tasks of an asset's review or certification. They are created only as part of a valid run of the asset (or, with no
    workflow set up, as the single approval task of a plain review), only for people eligible for that step, and never moved
    to another asset, step or person afterwards. Whoever signs off cannot be the person who submitted if anyone else will do."""
    me = acct['user_id']
    admin = _role_ok(acct, 'admin')
    r = _routing(memo)
    if old is not None:
        for k in APPROVAL_TASK_IDENTITY:
            if item.get(k) != old.get(k):
                raise Denied('An approval task can’t be moved to another asset, step, type or person')
        keys = _changed_keys(old, item)
        if not keys:
            return
        if 'decidedBy' in keys and item.get('decidedBy') != me:
            raise Denied('A decision must be recorded in your own name')
        if admin:
            return  # an admin can also change a task's due date or note
        if keys - APPROVAL_TASK_CLOSE_KEYS:
            raise Denied('Only the outcome of an approval task can change')
        if old.get('status') != 'Open':
            raise Denied('A finished approval task can’t be reopened or changed')
        if item.get('status') != 'Done':
            raise Denied('An approval task can only be closed')
        aid, run_id = old.get('assetId'), old.get('run')
        run = _run_of(r['assets'].get(aid))
        if (old.get('assignee') == me or _role_ok(acct, 'steward')
                or (run_id and _holds_review(memo, me, aid, run_id, old.get('wfStep')))        # closing the others when one person decides
                or (run_id and run and run.get('id') == run_id and run.get('by') == me)         # withdrawing your own request
                or (not run_id and any(t.get('assignee') == me and not t.get('run') for t in _approval_tasks(memo, aid)))):
            return
        raise Denied('Only the assignee, or someone who holds the same step of this review, can update this task')
    run_id = item.get('run')
    if admin and not run_id:
        return  # an admin can hand anyone a plain review task; the tasks of a run are checked below, whoever creates them
    aid = item.get('assetId')
    stored = r['assets'].get(aid)
    asset = _batch_index(memo, changes, 'assets').get(str(aid)) or stored
    if not asset:
        raise Denied('That asset no longer exists')
    if item.get('status') != 'Open' or any(item.get(k) for k in ('resolution', 'closedAt', 'decidedBy')):
        raise Denied('An approval task must be created open')
    if not run_id:  # the plain review: one task to a reviewer, when there is no approval workflow for this asset
        if not _role_ok(acct, 'editor') or item.get('createdBy') != me:
            raise Denied('Only an editor can submit an asset for review, in their own name')
        if access.pick_workflow(r['workflows'], asset, 'approval'):
            raise Denied('Reviews of this asset go through its approval workflow')
        if asset.get('status') != 'Under Review' or item.get('wfStep') is not None:
            raise Denied('An approval task belongs to an asset that is Under Review')
        if item.get('assignee') not in access.eligible_reviewers(stored or asset, me, r['users'], r['roles']):
            raise Denied('That person can’t review this asset. Nobody reviews their own submission while someone else can.')
        return
    run, o_run = _run_of(asset), _run_of(stored)
    idx = item.get('wfStep')
    if not run or run.get('id') != run_id or run.get('trigger') not in RUN_TRIGGERS or item.get('createdBy') != run.get('by'):
        raise Denied('That task doesn’t belong to a review of this asset')
    if type(idx) is not int or idx != run.get('step') or not 0 <= idx < len(run['steps']):
        raise Denied('That task doesn’t belong to the step this review is on')
    if not o_run or o_run.get('id') != run_id:  # the run starts in this batch
        if idx != 0 or run.get('by') != me:
            raise Denied('Only the person who submitted the asset can open the first step')
    elif idx != o_run.get('step') + 1 or not (admin or _holds_review(memo, me, aid, run_id, o_run.get('step'))):
        raise Denied('Only the holder of the previous step can open the next step')
    who = item.get('assignee')
    # who is eligible comes from the asset as stored, never from the copy in this batch (which could name anyone as owner or reviewer)
    if who not in access.eligible_for_run(run['steps'][idx], stored or asset, run.get('by'), r['teams'], r['users'], r['roles']) and not (admin and who == me):
        raise Denied('That person can’t be given this step. The person who submitted an asset can’t approve it while anyone else can.')


def _check_comments(acct, old, item):
    """Comments belong to their author: anyone may add one, only the author may change or remove it, and an admin may remove any."""
    me, admin = acct['user_id'], _role_ok(acct, 'admin')
    oc, nc = old.get('comments') or [], item.get('comments') or []
    if not isinstance(nc, list) or not all(isinstance(c, dict) for c in nc):
        raise Denied('Comments must be a list of comments')
    key = lambda lst: {(c.get('id') or f'#{i}'): c for i, c in enumerate(lst)}
    before, after = key(oc), key(nc)
    if len(after) != len(nc):
        raise Denied('Every comment needs its own id')
    for cid, c in before.items():
        if cid not in after:
            if not (admin or c.get('user') == me):
                raise Denied('You can only delete your own comments')
        elif after[cid] != c and (c.get('user') != me or after[cid].get('user') != c.get('user')):
            raise Denied('You can only edit your own comments')
    for cid, c in after.items():
        if cid not in before and c.get('user') != me:
            raise Denied('Comments must be posted as yourself')


NOTIFICATION_KINDS = ('activity', 'announcement', 'approval', 'assignment', 'comment', 'incident', 'mention', 'outcome')
STAMP_SLACK = 300  # seconds a written timestamp may differ from the server's clock


def _check_stamp(at):
    """A time written by a client must be a real time close to now, so history and notifications can't be back- or forward-dated."""
    try:
        t = datetime.strptime(str(at)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc)
    except ValueError:
        raise Denied('That entry needs a valid time')
    if abs((datetime.now(timezone.utc) - t).total_seconds()) > STAMP_SLACK:
        raise Denied('That entry’s time is not now. Check your computer’s clock.')


def _check_notification(item, old):
    """Notifications are written for other people by the app (a task, a mention), so what they can say is limited: a link that stays
    inside the app, a known kind, a short text and the time it is written."""
    changed = lambda k: old is None or item.get(k) != old.get(k)
    if changed('href') and not (isinstance(item.get('href'), str) and item['href'].startswith('#/') and len(item['href']) <= 300):
        raise Denied('A notification can only link to a page inside Cairn')
    if changed('kind') and item.get('kind') is not None and item['kind'] not in NOTIFICATION_KINDS:  # no kind: the server infers one (alerts.infer_kind)
        raise Denied('That kind of notification isn’t known')
    if changed('text') and not (isinstance(item.get('text'), str) and len(item['text']) <= 500):
        raise Denied('A notification can be at most 500 characters')
    if changed('at'):
        _check_stamp(item.get('at'))


def _check_versions(acct, old, item):
    """An asset's version history can only be added to, in the name of whoever adds to it. The app keeps the newest 50, so the oldest
    entries may fall off the front once the list is that long."""
    ov, nv = old.get('versions') or [], item.get('versions')
    if not isinstance(nv, list) or not all(isinstance(e, dict) for e in nv):
        raise Denied('The version history must be a list')
    for k in range(len(ov) + 1):
        keep = ov[k:]
        if nv[:len(keep)] == keep and (k == 0 or len(nv) >= 50):
            added = nv[len(keep):]
            if len(added) <= 20 and all(e.get('user') == acct['user_id'] for e in added):
                return
    raise Denied('The version history can only be added to, in your own name')


NON_REVEALING_CHECKS = ('not_null', 'unique', 'freshness', 'row_count')  # counts that say nothing about what a value is


def _check_rule(acct, item, old, memo=None):
    chk = item.get('check')
    changed = old is None or (old.get('check') or {}) != (chk or {}) or old.get('assetId') != item.get('assetId')
    if isinstance(chk, dict) and chk.get('kind') == 'sql' and not _role_ok(acct, 'steward') and changed:
        raise Denied('Custom SQL checks can be created or changed by stewards and admins only')
    column = chk.get('column') if isinstance(chk, dict) and isinstance(chk.get('column'), str) else None
    if isinstance(chk, dict) and chk.get('kind') not in NON_REVEALING_CHECKS and changed and not _role_ok(acct, 'steward') \
            and _check_reads_personal(item.get('assetId'), column, memo):
        # a pattern, range or list of values run again and again tells you what the values are, even if you only see the pass rate
        raise Denied('This check looks at the values of personal or sensitive data. Ask a steward to add value checks on personal data.')
    if isinstance(chk, dict) and chk.get('kind') == 'freshness' and changed and not _role_ok(acct, 'steward') \
            and any(_sensitive_target(x, memo) for x in _columns_read(item.get('assetId'), column, memo)):
        # its result says how old the newest value of the column it reads is (a named column, or the column the rule is on): on a date
        # of birth, say, that is a value. A table's freshness with no column named reads its load time, which stays open to editors.
        raise Denied('This freshness check looks at a personal or sensitive column. Ask a steward to add value checks on personal data.')


def _check_contains_change(acct, old, memo):
    """What an asset contains decides whether it counts as personal data (see access.is_sensitive), so taking a column or table
    out of a PII or Sensitive asset, or moving it, needs a steward or admin, like taking the classification off."""
    if old.get('type') != 'contains' or _role_ok(acct, 'steward'):
        return
    r = _routing(memo)
    t = old.get('target')
    if access.is_sensitive(t, r['assets'], r['contains']) or access.is_sensitive(old.get('source'), r['assets'], r['contains']):
        raise Denied('Taking something out of a PII or Sensitive asset, or moving it, needs a steward or admin')


def _check_relation(r, memo):
    """Relation types can limit which asset types they connect."""
    rts = _memo(memo, 'reltypes', lambda: store.collections(['reltypes'])['reltypes'])
    rt = next((x for x in rts if x['id'] == r.get('type')), None)
    if rts and not rt:
        raise Denied(f'Unknown relation type “{r.get("type")}”')
    if not rt:
        return
    types = _memo(memo, 'asset_types', lambda: {a['id']: a.get('type') for a in store.collections(['assets'])['assets']})
    for side, allowed in (('source', rt.get('from') or []), ('target', rt.get('to') or [])):
        t = types.get(r.get(side))
        if allowed and t and t not in allowed:
            raise Denied(f'“{rt["fwd"]}” only connects {" or ".join(rt.get("from") or ["any type"])} to {" or ".join(rt.get("to") or ["any type"])}')


def permission_error(acct, changes, current):
    """check_changes as a message (or None), for code that wants to ask without handling the exception."""
    try:
        check_changes(acct, changes, current)
    except Denied as e:
        return str(e)
    return None


def check_changes(acct, changes, current):
    """Raise Denied if this account's role does not allow every change in the batch."""
    me, role = acct['user_id'], acct['role']
    label = ROLE_LABEL[role]
    memo = {}  # whatever a batch needs from the store is read once, however many items it has
    team_ids = lambda: _memo(memo, 'team_ids', lambda: _memo(memo, 'store_team_ids', lambda: {x['id'] for x in store.collections(['teams'])['teams']})
                             | set(_batch_index(memo, changes, 'teams')))
    for coll, ch in changes.items():
        if coll not in COLLECTIONS:
            raise Denied(f'Unknown collection “{coll}”')
        if coll not in FREE_ID_COLLECTIONS:
            for iid in [x.get('id') for x in ch.get('upsert', [])] + list(ch.get('delete', [])):
                if not isinstance(iid, str) or not ID_PATTERN.match(iid):
                    raise Denied(validate.ID_MESSAGE)
        olds = current.get(coll, {})
        for item in ch.get('upsert', []):
            old = (olds.get(str(item.get('id'))) or (None, None, None))[1]
            if coll != 'views':
                try:
                    validate.check_item(coll, item, old)  # fields the app renders must hold what they should
                except ValueError as e:
                    raise Denied(str(e))
            if coll == 'views':
                if item['id'] != me:
                    raise Denied('You can only change your own recently-viewed list')
            elif coll == 'snapshots':
                if not _role_ok(acct, 'steward') or item.get('id') != item.get('date'):
                    raise Denied('Only stewards and admins record KPI snapshots')
            elif coll == 'notifications':
                if old is not None and (old.get('user') != me or item.get('user') != old.get('user')):
                    raise Denied('You can only change your own notifications')
                _check_notification(item, old)
            elif coll == 'activity':
                if old is not None:
                    if not _role_ok(acct, 'admin'):
                        raise Denied('The activity log can only be added to')
                elif not _role_ok(acct, 'admin') and item.get('user') != me:
                    raise Denied('Activity must be recorded as yourself')
                if old is None or item.get('at') != old.get('at'):
                    _check_stamp(item.get('at'))
            elif coll == 'users':
                if not _role_ok(acct, 'admin'):
                    raise Denied('Only admins can manage people')
            elif coll in METAMODEL:
                if not _role_ok(acct, 'admin'):
                    raise Denied('Only admins can change the data model and workflows')
                if old is not None and old.get('builtin') and coll != 'workflows':
                    if coll == 'types' and item.get('name') != old.get('name'):
                        raise Denied('Built-in asset types can’t be renamed')
                    if coll == 'reltypes' and item.get('id') != old.get('id'):
                        raise Denied('Built-in relation types can’t be changed that way')
            elif coll in ('communities', 'domains', 'kpis'):
                if not _role_ok(acct, 'steward'):
                    raise Denied(f'{label}s cannot change {coll}; a steward or admin can')
            elif coll == 'teams':
                _check_team(acct, item, old, changes, memo)
            elif coll == 'access':
                _check_access_item(acct, item, old, changes, memo)
            elif coll == 'tasks' and (item.get('type') == 'Access' or (old or {}).get('type') == 'Access'):
                _check_access_task(acct, item, old, changes, memo)
            elif coll == 'tasks' and (item.get('type') in APPROVAL_TYPES or (old or {}).get('type') in APPROVAL_TYPES):
                _check_approval_task(acct, item, old, changes, memo)
            elif coll == 'tasks':
                if old is None:
                    if role == 'viewer' and item.get('type') not in ('Suggestion', 'Issue'):
                        raise Denied('Viewers can suggest changes and report incidents only')
                else:
                    if item.get('type') != old.get('type') or item.get('assetId') != old.get('assetId'):
                        raise Denied('A task can’t be moved to another asset or type')
                    if not (_role_ok(acct, 'editor') or old.get('assignee') == me):
                        raise Denied('Only the assignee or an editor can update this task')
            elif coll == 'assets':
                if old is None:
                    if not _role_ok(acct, 'editor'):
                        raise Denied('Viewers cannot create assets')
                    if item.get('ownerTeam') and item['ownerTeam'] not in team_ids():
                        raise Denied('That team no longer exists')
                    if item.get('workflow') or item.get('lastWorkflow'):
                        raise Denied('A new asset can’t start with a review in progress')
                    if (item.get('live') or item.get('source')) and not _role_ok(acct, 'admin'):
                        raise Denied('What a scan found about an asset can’t be written by hand')
                    if (item.get('status') == 'Accepted' or item.get('certified')) and not _role_ok(acct, 'steward'):
                        raise Denied('New assets start as candidates. Submit one for review to have it accepted.')
                    continue
                changed = _changed_keys(old, item)
                if changed & SYSTEM_KEYS and not _role_ok(acct, 'admin'):
                    raise Denied('What a scan found about an asset can’t be edited')
                keys = changed - SYSTEM_KEYS
                if keys & ROUTING_KEYS and not _role_ok(acct, 'steward') and (
                        _run_of(old) or item.get('workflow') or _approval_tasks(memo, old['id'])
                        or any(t.get('assetId') == old['id'] and t.get('type') in APPROVAL_TYPES for t in _batch_index(memo, changes, 'tasks').values())):
                    raise Denied('Who owns, stewards or reviews an asset can’t be changed while it is being reviewed, or in the same save that submits it. Ask a steward.')
                if 'ownerTeam' in keys and item.get('ownerTeam') and item['ownerTeam'] not in team_ids():
                    raise Denied('That team no longer exists')
                if 'classifications' in keys and (set(old.get('classifications') or []) - set(item.get('classifications') or [])) & PROTECTED_CLASSES \
                        and not _role_ok(acct, 'steward'):
                    raise Denied('Taking off a PII or Sensitive classification needs a steward or admin')
                if 'comments' in keys:
                    _check_comments(acct, old, item)
                if 'versions' in keys and not _role_ok(acct, 'admin'):
                    _check_versions(acct, old, item)
                if 'workflow' in keys or 'lastWorkflow' in keys:
                    _check_asset_run(acct, old, item, memo)
                if role == 'viewer':
                    allowed = VIEWER_ASSET_KEYS | (APPROVER_ASSET_KEYS if _workflow_approver(me, old['id'], memo) else set())
                    bad = keys - allowed
                    if bad:
                        raise Denied(f'Viewers cannot edit {", ".join(sorted(bad))} on assets')
                    for k in ('followers',):
                        if (set(old.get(k) or []) ^ set(item.get(k) or [])) - {me}:
                            raise Denied('You can only follow or unfollow for yourself')
                    for d in ('up', 'down'):
                        if (set((old.get('votes') or {}).get(d) or []) ^ set((item.get('votes') or {}).get(d) or [])) - {me}:
                            raise Denied('You can only vote for yourself')
                if 'certified' in keys:
                    if item.get('certified'):
                        if not _may_finalize(acct, old['id'], old, memo, 'certify'):
                            raise Denied('Only the person holding the last step of a certification, or a steward or admin where no certification workflow is set up, can certify assets')
                        if item['certified'].get('by') != me:
                            raise Denied('Certification must be recorded in your own name')
                    elif not _role_ok(acct, 'steward') and not _workflow_approver(me, old['id'], memo):
                        raise Denied('Only stewards, admins or the assigned workflow approver can remove certification')
                if 'contract' in keys and not _role_ok(acct, 'steward') and old.get('owner') != me:
                    raise Denied('Only the owner, a steward or an admin can change a data contract')
                if 'status' in keys and item.get('status') == 'Accepted':
                    if not _may_finalize(acct, old['id'], old, memo, 'accept'):
                        raise Denied('Only the person holding the last approval step, or a steward or admin when nothing is in review, can mark an asset Accepted')
            else:  # relations, rules, announcements, products
                if not _role_ok(acct, 'editor'):
                    raise Denied(f'Viewers cannot change {coll}')
                if coll == 'relations' and old is None:
                    _check_relation(item, memo)
                if coll == 'relations' and old is not None and any(item.get(k) != old.get(k) for k in ('type', 'source', 'target')):
                    _check_contains_change(acct, old, memo)
                if coll == 'rules':
                    _check_rule(acct, item, old, memo)
        for iid in ch.get('delete', []):
            old = (olds.get(str(iid)) or (None, None, None))[1]
            if coll == 'activity':
                if not _role_ok(acct, 'admin'):
                    raise Denied('The activity log can only be added to')
                continue
            if coll == 'notifications':
                if old is not None and old.get('user') != me:
                    raise Denied('You can only delete your own notifications')
                continue
            if coll == 'snapshots':
                if not _role_ok(acct, 'steward'):
                    raise Denied('Only stewards and admins can remove KPI snapshots')
                continue
            if coll in METAMODEL:
                if not _role_ok(acct, 'admin'):
                    raise Denied('Only admins can change the data model and workflows')
                if old and old.get('builtin') and coll != 'workflows':
                    raise Denied('Built-in types can’t be deleted')
                if coll == 'types' and old and any(a.get('type') == old.get('name') for a in store.collections(['assets'])['assets']):
                    raise Denied(f'Assets still use the type “{old.get("name")}”. Change or delete them first.')
                continue
            if coll == 'relations' and old:
                _check_contains_change(acct, old, memo)
            if coll == 'assets' and not _role_ok(acct, 'steward'):
                raise Denied('Only stewards and admins can delete assets')
            if coll == 'tasks' and old and old.get('type') in ('Access',) + APPROVAL_TYPES and not _role_ok(acct, 'steward'):
                raise Denied('Only stewards and admins can delete approval tasks')
            if coll in ('users',) and not _role_ok(acct, 'admin'):
                raise Denied('Only admins can remove people')
            if coll in ('communities', 'domains', 'kpis', 'products', 'teams', 'access') and not _role_ok(acct, 'steward'):
                raise Denied(f'Only stewards and admins can delete {coll}')
            if not _role_ok(acct, 'editor'):
                raise Denied(f'Viewers cannot delete {coll}')


# ------------------------------------------------------------------ setup
def ensure_demo_accounts():
    if not store.accounts():
        for uid, email, role in DEMO_ACCOUNTS:
            store.create_account(uid, email, DEMO_PASSWORD, role)
        print('Created demo sign-ins (see README.md for the accounts).')
    with store.db() as c:
        for r in c.execute('SELECT id, salt, pw, active FROM accounts'):
            if r['active'] and store.hash_pw(DEMO_PASSWORD, r['salt']) == r['pw']:
                DEMO_PW_IN_USE.add(r['id'])


def auto_backup():
    """Take a backup if the newest one is older than BACKUP_HOURS."""
    if BACKUP_HOURS <= 0 or not store.seeded():
        return
    newest = [b for b in store.backups(BACKUP_DIR) if b['kind'] == 'auto']  # manual backups don't count as the daily one
    if newest:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(newest[0]['at'])).total_seconds() / 3600
        if age < BACKUP_HOURS:
            return
    path = store.backup(BACKUP_DIR, keep=BACKUP_KEEP, label='auto', group='auto')
    store.audit('system', 'backup.create', os.path.basename(path), 'automatic')


def starter_workspace(user_id):
    """A clean workspace for real use (CAIRN_DEMO=0): one community, four domains, the default data model."""
    d = {'version': 3, 'users': [u for u in store.collections(['users'])['users']],
         'communities': [{'id': 'cm_office', 'name': 'Data Office', 'description': 'Enterprise data governance.'}],
         'domains': [{'id': 'dm_glossary', 'name': 'Business Glossary', 'type': 'Glossary', 'communityId': 'cm_office', 'description': 'Agreed business terms and KPIs.'},
                     {'id': 'dm_dictionary', 'name': 'Data Dictionary', 'type': 'Physical Data Dictionary', 'communityId': 'cm_office', 'description': 'Databases, tables and columns.'},
                     {'id': 'dm_reports', 'name': 'Reports', 'type': 'Report Catalog', 'communityId': 'cm_office', 'description': 'Dashboards and reports.'},
                     {'id': 'dm_policies', 'name': 'Policies', 'type': 'Policy Set', 'communityId': 'cm_office', 'description': 'Data policies and standards.'}],
         'assets': [], 'relations': [], 'rules': [], 'tasks': [], 'activity': [], 'announcements': [], 'products': [],
         'kpis': [], 'notifications': [], 'snapshots': [], 'views': {}}
    store.replace_workspace(d, user_id)
    with store.db() as c:
        store.set_meta(c, 'started', now())
    d2 = load_defaults()
    store.write({'types': {'upsert': d2['types']}, 'reltypes': {'upsert': d2['reltypes']}, 'workflows': {'upsert': d2['workflows']}}, 'system')
    access.seed_workflow(store, d2, allow_empty=True)
    store.mark_seeded()
    store.audit(user_id, 'workspace.start', '', 'empty starter workspace')


WORKSPACE_REPLACED = 'the workspace was replaced'


def replace_and_set_aside(replace):
    """Reset and import: replace() swaps the workspace; then open AI runs are marked discard (first: from then on no batch result makes
    a suggestion) and pending suggestions are set aside, all under one hold of the store lock, so no suggestion about the old workspace
    can be written in between. Asking Anthropic to cancel the runs is a network call, made after the lock is released."""
    with store.lock:
        out = replace()
        jobs = ai_jobs.discard_open(store, WORKSPACE_REPLACED)
        suggestions.supersede_all_pending(store, WORKSPACE_REPLACED)
    ai_jobs.cancel_remote(store, jobs, WORKSPACE_REPLACED)
    return out


def scheduler_loop():
    """Run scheduled scans (then re-run the checks on that source's assets) and automatic backups."""
    while True:
        time.sleep(30)
        try:
            auto_backup()
        except Exception:
            traceback.print_exc()
        try:
            access.tick(store)
        except Exception:
            traceback.print_exc()
        try:
            ai_jobs.tick(store)
        except Exception:
            traceback.print_exc()
        alert_service.tick()
        try:
            if not store.seeded():
                continue
            for c in store.connections():
                every = SCHEDULES.get((c.get('config') or {}).get('schedule'))
                if not every:
                    continue
                last = c.get('last_scan')
                if last:
                    age = (datetime.now(timezone.utc) - datetime.fromisoformat(last.replace('Z', '+00:00'))).total_seconds()
                    if age < every:
                        continue
                try:
                    summary = sources.scan(store, c, ROOT, 'system')
                    ws = store.collections(['assets', 'rules'])
                    owned = {a['id'] for a in ws['assets'] if (a.get('source') or {}).get('conn') == c['id']}
                    ids = [r['id'] for r in ws['rules'] if r.get('check') and r.get('assetId') in owned]
                    q = sources.run_quality(store, ROOT, 'system', ids) if ids else {'ran': 0, 'incidents': 0}
                    store.audit('system', 'schedule.scan', c['id'], f'{summary["tables"]} tables · {q["ran"]} checks · {q["incidents"]} incident(s)')
                except Exception as e:
                    msg = sources.scan_error_message(e)  # the kind of error, never text from the data
                    c.update(last_status='error', last_summary={'error': msg, 'detail': sources.scan_error_message(e, admin=True)}, last_scan=now())
                    store.save_connection(c)
                    store.audit('system', 'schedule.scan_failed', c['id'], msg)
        except Exception:
            traceback.print_exc()


def ensure_demo_connections():
    have = {c['id'] for c in store.connections()}
    for c in DEMO_CONNECTIONS:
        if c['id'] not in have:
            store.save_connection(dict(c, owner='u4', created_at=now()))


def ensure_metamodel(actor='system'):
    """Load the default data model, workflows and their demo assets into a workspace that has none yet."""
    if not store.seeded() or store.collections(['types'])['types']:
        return False
    d = load_defaults()
    ws = store.collections(['assets', 'relations'])
    have = {a['id'] for a in ws['assets']}
    ts = now()
    assets, rels = [], []
    for x in d.get('demoAssets', []):
        if x['id'] in have or 'tb_fact' not in have:
            continue
        a = {k: x[k] for k in ('id', 'name', 'type', 'domainId', 'status', 'owner', 'steward', 'tier', 'description', 'attrs')}
        a.update(classifications=[], certified=None, reviewers=[x['owner']], followers=[x['owner']], votes={'up': [], 'down': []},
                 versions=[], version=1.0 if x['status'] == 'Accepted' else 0.1, comments=[], createdAt=ts, updatedAt=ts)
        assets.append(a)
        for rt in ('produces', 'trainedOn', 'usedBy'):
            for t in x.get(rt, []):
                if t in have:
                    rels.append({'id': new_id('r'), 'type': rt, 'source': x['id'], 'target': t})
    store.write({'types': {'upsert': d['types']}, 'reltypes': {'upsert': d['reltypes']}, 'workflows': {'upsert': d['workflows']},
                 'assets': {'upsert': assets}, 'relations': {'upsert': rels}}, actor)
    store.audit(actor, 'metamodel.seed', '', f'{len(d["types"])} types, {len(d["workflows"])} workflows, {len(assets)} demo assets')
    return True


def ensure_teams_and_access():
    """Seed what newer versions add to an existing workspace: the demo teams and the "Data access" workflow."""
    defaults = load_defaults()
    teams = access.seed_demo_teams(store, defaults)
    wf = access.seed_workflow(store, defaults, allow_empty=not DEMO)
    if teams or wf:
        store.audit('system', 'access.seed', '', ('demo teams ' if teams else '') + ('data access workflow' if wf else ''))
    return teams, wf


def roles_by_user():
    return {a['user_id']: a['role'] for a in store.accounts() if a['active']}


DATE_ONLY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
DATE_TIME = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$')


def shift_dates(x, days):
    """Move every date in a loaded document by whole days (seed.json holds dates relative to the day it was built)."""
    if isinstance(x, dict):
        return {k: shift_dates(v, days) for k, v in x.items()}
    if isinstance(x, list):
        return [shift_dates(v, days) for v in x]
    if isinstance(x, str) and len(x) <= 30:
        if DATE_ONLY.match(x):
            return (datetime.strptime(x, '%Y-%m-%d') + timedelta(days=days)).strftime('%Y-%m-%d')
        if DATE_TIME.match(x):
            t = datetime.strptime(x[:19], '%Y-%m-%dT%H:%M:%S') + timedelta(days=days)
            return t.strftime('%Y-%m-%dT%H:%M:%S') + (x[19:] if x[19:] else '.000Z')
    return x


def demo_workspace():
    """The demo company as the app would load it on first run: seed.json (made by tools/build.py), with its dates moved to today, so
    "three days ago" is three days before the server started. Plain Python. Without seed.json, builds it with Node if that is installed."""
    path = os.path.join(ROOT, 'seed.json')
    try:
        with open(path, encoding='utf-8') as fh:
            ws = json.load(fh)
    except FileNotFoundError:
        text = None
        try:
            text = build.render_seed()
        except Exception as e:
            print('Could not build the demo workspace:', str(e)[:300], file=sys.stderr)
        if text is None:
            return None
        ws = json.loads(text)
    days = (datetime.now(timezone.utc).date() - datetime.strptime(build.SEED_DAY, '%Y-%m-%d').date()).days
    return shift_dates(ws, days)


def seed_demo(actor='system'):
    """Set the demo workspace up on the server at start-up (an unseeded demo install), so whoever signs in first, whatever their
    role, finds it ready. Returns True if it was loaded."""
    if store.seeded() or os.environ.get('CAIRN_DEMO_AUTOSEED', '1') == '0':
        return False
    ws = demo_workspace()
    if ws is None:
        print('The demo workspace could not be loaded automatically (seed.json is missing, and Node.js is not installed to make it); an admin loads it by signing in first.')
        return False
    validate.check_workspace(ws, clean=True)
    with store.lock:
        if store.seeded():
            return False
        store.replace_workspace(ws, 'u1')
        store.mark_seeded()
    after_bootstrap(actor)
    print('Loaded the demo workspace')
    return True


def after_bootstrap(actor):
    """First load of the demo workspace: harvest the demo sources and run real checks."""
    import build_demo
    build_demo.ensure()
    ensure_demo_connections()
    out = {}
    for c in store.connections():
        try:
            out[c['id']] = sources.scan(store, c, ROOT, 'system')
        except Exception as e:
            c.update(last_status='error', last_summary={'error': sources.scan_error_message(e), 'detail': sources.scan_error_message(e, admin=True)})
            store.save_connection(c)
    rules = store.collections(['rules'])['rules']
    up = []
    for r in rules:
        if r['id'] in DEMO_CHECKS and not r.get('check'):
            up.append(dict(r, check=DEMO_CHECKS[r['id']], results=[]))
    if up:
        store.write({'rules': {'upsert': up}}, 'system')
    out['quality'] = sources.run_quality(store, ROOT, 'system')
    ensure_metamodel()
    ensure_teams_and_access()
    store.audit(actor, 'workspace.bootstrap', '', {'scans': list(out.keys())})
    return out


# ------------------------------------------------------------------ HTTP
class BadRequest(Exception):
    """The request itself is wrong (not the server): answered with a 400."""


class Handler(BaseHTTPRequestHandler):
    server_version = 'Cairn/1.0'
    protocol_version = 'HTTP/1.1'
    timeout = REQUEST_TIMEOUT  # a client that goes quiet mid-request is dropped, so it can't hold a thread forever

    def setup(self):
        # With TLS the handshake happens here, in this connection's own thread and against a short deadline, so a client that
        # connects and says nothing can't hold up the accept loop (or anyone else).
        if isinstance(self.request, ssl.SSLSocket):
            self.request.settimeout(HANDSHAKE_TIMEOUT)
            self.request.do_handshake()
        super().setup()

    def handle_one_request(self):
        # Between requests a connection may idle only briefly (IDLE_TIMEOUT); once a request starts it gets REQUEST_TIMEOUT.
        try:
            self.connection.settimeout(IDLE_TIMEOUT)
            if not self.rfile.peek(1):
                self.close_connection = True
                return
        except (OSError, ValueError):
            self.close_connection = True
            return
        self.server.started(self.request)
        self.connection.settimeout(REQUEST_TIMEOUT)
        super().handle_one_request()

    def log_message(self, fmt, *args):
        if os.environ.get('CAIRN_QUIET'):
            return
        sys.stderr.write('%s %s\n' % (self.log_date_time_string(), fmt % args))

    # ---- helpers
    def send(self, code, body=b'', ctype='application/json; charset=utf-8', headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cache-Control', 'no-store')
        if self.close_connection:
            self.send_header('Connection', 'close')
        else:
            self.send_header('Keep-Alive', f'timeout={max(1, int(IDLE_TIMEOUT))}')
        if TLS:
            self.send_header('Strict-Transport-Security', 'max-age=31536000')
        if ctype.startswith('text/html'):
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                                        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                                                        "form-action 'self'; base-uri 'none'; object-src 'none'")
        for k, v in (headers or {}).items():
            for one in (v if isinstance(v, list) else [v]):  # a header can be given twice (two Set-Cookie)
                self.send_header(k, one)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def err(self, code, msg, headers=None):
        self.send(code, {'error': msg}, headers=headers)

    def client_ip(self):
        """The address the request came from. Behind a reverse proxy that sets X-Forwarded-For, start Cairn with
        CAIRN_TRUST_PROXY=1 and the address the proxy saw (the last entry) is used; otherwise the header is ignored, because anyone
        can send it."""
        global _warned_xff
        if not TRUST_PROXY and self.headers.get('X-Forwarded-For') and not _warned_xff:
            _warned_xff = True
            print('Warning: a request carried X-Forwarded-For but CAIRN_TRUST_PROXY is not set, so it is ignored and every client behind '
                  'the proxy shares its address (sign-in limits and connection limits apply to the proxy as one). If Cairn runs behind a '
                  'reverse proxy you control, start it with CAIRN_TRUST_PROXY=1 (see docs/DEPLOY.md).', file=sys.stderr, flush=True)
        if TRUST_PROXY:
            last = (self.headers.get('X-Forwarded-For') or '').split(',')[-1].strip()
            if re.fullmatch(r'[0-9A-Fa-f:.]{2,45}', last):
                return last
        return self.client_address[0]

    # ---- browsers that have signed in before: a long-lived signed cookie names the accounts (as keyed hashes, not emails)
    @staticmethod
    def _known_tag(email):
        return hmac.new(store.secret('known').encode(), email.encode(), 'sha256').hexdigest()[:16]

    def known_browser(self, email):
        c = cookies.SimpleCookie(self.headers.get('Cookie') or '')
        if KNOWN_COOKIE not in c or '.' not in c[KNOWN_COOKIE].value:
            return False
        tags, _, sig = c[KNOWN_COOKIE].value.rpartition('.')
        good = hmac.new(store.secret('known').encode(), tags.encode(), 'sha256').hexdigest()[:32]
        return bool(email) and hmac.compare_digest(sig, good) and self._known_tag(email) in tags.split(',')

    def known_cookie(self, email):
        c = cookies.SimpleCookie(self.headers.get('Cookie') or '')
        tags = []
        if KNOWN_COOKIE in c:
            old, _, sig = c[KNOWN_COOKIE].value.rpartition('.')
            if hmac.compare_digest(sig, hmac.new(store.secret('known').encode(), old.encode(), 'sha256').hexdigest()[:32]):
                tags = [t for t in old.split(',') if t]
        mine = self._known_tag(email)
        tags = ([t for t in tags if t != mine] + [mine])[-8:]
        val = ','.join(tags)
        sig = hmac.new(store.secret('known').encode(), val.encode(), 'sha256').hexdigest()[:32]
        return f'{KNOWN_COOKIE}={val}.{sig}; Path=/api/login; Max-Age={365 * 86400}; HttpOnly; SameSite=Strict' + ('; Secure' if TLS else '')

    def body(self):
        """The JSON object sent with a write. The length must be given and sane before anything is read: a negative length
        would make the read wait for the connection to close."""
        if self.headers.get('Transfer-Encoding'):
            self.close_connection = True
            raise BadRequest('Send the body with a Content-Length, not chunked')
        raw_len = (self.headers.get('Content-Length') or '').strip()
        if not raw_len:
            return {}  # no body, no length: nothing to read
        if not raw_len.isascii() or not raw_len.isdigit():
            self.close_connection = True  # the body, if any, was not read: this connection can't be reused
            raise BadRequest('Content-Length must be a whole number')
        n = int(raw_len)
        if n > MAX_BODY:
            self.close_connection = True
            raise BadRequest('Request too large')
        chunks, left, deadline = [], n, time.monotonic() + BODY_DEADLINE
        while left:
            if time.monotonic() > deadline:
                self.close_connection = True
                raise BadRequest('The request took too long to arrive')
            piece = self.rfile.read(min(left, 65536))
            if not piece:
                self.close_connection = True
                raise BadRequest('The request ended before its body did')
            chunks.append(piece)
            left -= len(piece)
        try:
            data = json.loads(b''.join(chunks) or b'{}')
        except (ValueError, RecursionError):
            raise BadRequest('Bad JSON')
        if not isinstance(data, dict):
            raise BadRequest('Send a JSON object')
        return data

    def token(self):
        c = cookies.SimpleCookie(self.headers.get('Cookie') or '')
        return c[COOKIE].value if COOKIE in c else None

    def bearer(self):
        h = self.headers.get('Authorization') or ''
        return h[7:].strip() if h.lower().startswith('bearer ') else None

    def account(self):
        b = self.bearer()
        if b:
            return store.token_account(b)
        return store.session_account(self.token())

    @staticmethod
    def sso_cookie(value, max_age):
        return f'{SSO_COOKIE}={value}; Path=/api/sso; Max-Age={max_age}; HttpOnly; SameSite=Lax' + ('; Secure' if TLS else '')

    @staticmethod
    def cookie(tok, max_age=7 * 86400):
        return f'{COOKIE}={tok}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict' + ('; Secure' if TLS else '')

    def base_url(self):
        return f'{"https" if TLS else "http"}://{self.headers.get("Host") or "localhost"}'

    def redirect(self, url, headers=None):
        self.send(302, b'', 'text/plain', dict({'Location': url}, **(headers or {})))

    @staticmethod
    def qint(q, name, default, lo=None, hi=None):
        """A whole number from the query string, or a 400 (not a 500) when it isn't one."""
        raw = q.get(name)
        if raw in (None, ''):
            return default
        try:
            n = int(raw)
        except ValueError:
            raise BadRequest(f'“{name}” must be a whole number')
        return n if lo is None else max(lo, n) if hi is None else max(lo, min(hi, n))

    def need(self, role='viewer'):
        a = self.account()
        if not a:
            self.err(401, 'Please sign in')
            return None
        if RANK[a['role']] < RANK[role]:
            self.err(403, f'This needs the {ROLE_LABEL[role]} role or higher. You are signed in as {ROLE_LABEL[a["role"]]}.')
            return None
        return a

    # ---- verbs
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            u = urlparse(self.path)
            if not u.path.startswith('/api/'):
                return self.static(u.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            return self.route('GET', u.path, q, None)
        except BadRequest as e:
            self.err(400, str(e))
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self.err(500, 'Server error')

    def do_POST(self):
        self._write_verb('POST')

    def do_DELETE(self):
        self._write_verb('DELETE')

    def _write_verb(self, verb):
        try:
            u = urlparse(self.path)
            if self.headers.get('X-Cairn') != '1' and not self.bearer():  # blocks cross-site form posts (CSRF); API tokens aren't sent by browsers
                self.close_connection = True  # the body wasn't read
                return self.err(403, 'Missing X-Cairn header')
            data = self.body()
            return self.route(verb, u.path, {}, data)
        except BadRequest as e:
            self.err(400, str(e))
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self.err(500, 'Server error')

    def static(self, path):
        f = STATIC.get(path)
        if not f:
            return self.err(404, 'Not found')
        if f == 'app.js':
            build.build()  # rebuild from src/ if a source file changed
        with open(os.path.join(ROOT, f), 'rb') as fh:
            data = fh.read()
        self.send(200, data, TYPES[os.path.splitext(f)[1]])

    # ---- API
    def route(self, verb, path, q, data):
        p = path.rstrip('/')
        if verb == 'GET' and p == '/api/health':
            return self.send(200, {'ok': True, 'rev': store.rev()})
        if verb == 'POST' and p == '/api/login':
            return self.login(data)
        if verb == 'POST' and p == '/api/logout':
            a = self.account()
            store.end_session(self.token())
            if a:
                store.audit(a['email'], 'auth.logout')
            return self.send(200, {'ok': True}, headers={'Set-Cookie': self.cookie('', 0)})
        if verb == 'GET' and p == '/api/sso/start':
            try:
                url, state = OIDC.start(self.base_url())
                # the state also goes into a short-lived cookie that the callback must present, so a sign-in someone else
                # started can't be completed in this browser (Lax, not Strict: the callback is a redirect from another site)
                return self.redirect(url, {'Set-Cookie': self.sso_cookie(state, sso.STATE_TTL)})
            except Exception as e:
                return self.redirect('/#sso-error=' + quote(str(e) if isinstance(e, sso.SSOError) else 'Could not reach the identity provider.'))
        if verb == 'GET' and p == '/api/sso/callback':
            return self.sso_callback(q)
        if verb == 'GET' and p == '/api/me' and not self.account():
            return self.send(401, {'error': 'Please sign in', 'sso': OIDC.label if OIDC.enabled else None})
        a = self.need('viewer')
        if not a:
            return
        if p.startswith('/api/v1'):
            parts = [x for x in p[len('/api/v1'):].split('/') if x]
            try:
                code, body = api_v1.handle(store, check_changes, sources, ROOT, a, verb, parts, q, data or {})
            except api_v1.APIError as e:
                return self.err(e.code, str(e))
            except Denied as e:
                store.audit(a['email'], 'api.denied', '/'.join(parts), str(e))
                return self.err(403, str(e))
            except (ValueError, TypeError):
                return self.err(400, 'Check the request parameters')
            return self.send(code, body)
        if p == '/api/alerts' or p.startswith('/api/alerts/'):
            code, body = alert_service.handle(verb, p, a, data or {}, q)
            return self.send(code, body)
        if p == '/api/tokens' or p.startswith('/api/tokens/'):
            return self.api_tokens(verb, p, a, data)
        if p == '/api/ai/suggest':
            code, body = ai_features.handle_suggest(store, permission_error, a, verb, data or {})
            return self.send(code, body)
        if p == '/api/ai/jobs' or p.startswith('/api/ai/jobs/'):
            code, body = ai_jobs.handle(store, permission_error, a, verb, [x for x in p.split('/') if x][3:], q, data or {})
            return self.send(code, body)
        if p == '/api/ai' or p.startswith('/api/ai/'):
            code, body = ai.handle(store, a, verb, [x for x in p.split('/') if x][2:], q, data or {})
            return self.send(code, body)
        if p == '/api/suggestions' or p.startswith('/api/suggestions/'):
            with shared_reads():  # one dry run per suggestion: what check_changes reads from the store is read once per request
                code, body = suggestions.handle(store, permission_error, a, verb, [x for x in p.split('/') if x][2:], q, data or {},
                                                dev=os.environ.get('CAIRN_AI_DEV') == '1')
            return self.send(code, body)
        me = {'account': a['id'], 'user': a['user_id'], 'email': a['email'], 'role': a['role'], 'roleLabel': ROLE_LABEL[a['role']]}
        if verb == 'GET' and p == '/api/me':
            extra = {'demoPassword': a['id'] in DEMO_PW_IN_USE}
            ai_status = ai.public_status(store)
            if a['role'] == 'admin':
                extra['demoPasswordAccounts'] = len(DEMO_PW_IN_USE)
            return self.send(200, dict(me, empty=not store.seeded(), demo=DEMO, assistantModel=ai_status['askModel'], ai=ai_status, viaToken=bool(self.bearer()), **extra))
        if verb == 'POST' and p == '/api/me/password':
            cur, new = data.get('current') or '', data.get('password') or ''
            if not store.check_login(a['email'], cur):
                store.audit(a['email'], 'auth.password_change_failed')
                return self.err(400, 'Your current password is not correct.')
            if len(new) < 10:
                return self.err(400, 'Use at least 10 characters.')
            if new == cur or new == DEMO_PASSWORD:
                return self.err(400, 'Choose a password you haven’t used here before.')
            store.update_account(a['id'], password=new)  # signs out every session, including this one
            DEMO_PW_IN_USE.discard(a['id'])
            tok = store.new_session(a['id'])
            store.audit(a['email'], 'auth.password_changed')
            return self.send(200, {'ok': True}, headers={'Set-Cookie': self.cookie(tok)})
        if verb == 'GET' and p == '/api/workspace':
            if not store.seeded() and not DEMO:
                with store.lock:
                    if not store.seeded():
                        starter_workspace(a['user_id'])
            if not store.seeded() and DEMO:
                return self.send(200, {'empty': True})
            ws, rev, revs = store.workspace(a['user_id'], a['role'])  # the store hides what this person may not see
            return self.send(200, {'workspace': ws, 'rev': rev, 'revs': revs, 'roles': roles_by_user()})
        if verb == 'GET' and p == '/api/changes':
            ch, rev, revs = store.changes_since(self.qint(q, 'since', 0, 0), a['user_id'], a['role'])  # the store hides what this person may not see
            body = {'changes': ch, 'rev': rev, 'revs': revs}
            if _role_ok(a, 'editor'):  # cheap: when it changes, the page asks for its count of waiting suggestions again
                body['suggestions'] = suggestions.version(store)
            return self.send(200, body)
        if verb == 'POST' and p == '/api/sync':
            return self.sync(a, data)
        if verb == 'POST' and p == '/api/bootstrap':
            # First load of the demo workspace. It replaces everything, so it is open only until the workspace has been set up
            # (loaded, imported or started empty), and then only to an admin. After a reset it is an admin again.
            if not _role_ok(a, 'admin'):
                return self.err(403, 'Only an admin can load the workspace. Ask an admin to sign in first.')
            if not isinstance(data.get('workspace'), dict):
                return self.err(400, 'Missing workspace')
            try:
                warnings = validate.check_workspace(data['workspace'], clean=True)
            except ValueError as e:
                return self.err(400, str(e))
            with store.lock:
                if store.seeded():
                    return self.err(409, 'The workspace already has data')
                store.replace_workspace(data['workspace'], a['user_id'])
                store.mark_seeded()
            summary = after_bootstrap(a['email'])
            return self.send(200, {'ok': True, 'rev': store.rev(), 'summary': summary, 'warnings': warnings[:20]})
        if verb == 'POST' and p in ('/api/reset', '/api/import'):
            if not self.need('admin'):
                return
            if p == '/api/reset' and not DEMO:
                return self.err(400, 'Reset only applies to the demo workspace. Restore a backup instead.')
            if p == '/api/import':
                ws = data.get('workspace')
                if not isinstance(ws, dict) or not isinstance(ws.get('assets'), list):
                    return self.err(400, 'That file is not a valid Cairn export')
                try:
                    warnings = validate.check_workspace(ws, clean=True)  # ids and the fields the app renders; an odd value in an old export is left out and reported
                except ValueError as e:
                    return self.err(400, str(e))
                self.safety_backup('pre-import', a)
                replace_and_set_aside(lambda: store.replace_workspace(ws, a['user_id']))
                store.mark_seeded()
                access.reset_flags(store)  # an imported workspace is seeded as if it were new
                ensure_metamodel()
                ensure_teams_and_access()
                rev = store.rev()
                store.audit(a['email'], 'workspace.import', '', f'{len(ws["assets"])} assets')
                return self.send(200, {'ok': True, 'rev': rev, 'warnings': warnings[:20]})
            self.safety_backup('pre-reset', a)

            def empty():
                store.clear_seeded()  # the next load of the workspace needs an admin again
                with store.db() as c:
                    c.execute('DELETE FROM items')
                    c.execute('DELETE FROM search')
                    c.execute("DELETE FROM meta WHERE k IN ('rev','seq')")
                access.reset_flags(store)
            replace_and_set_aside(empty)
            store.audit(a['email'], 'workspace.reset')
            return self.send(200, {'ok': True, 'empty': True})
        if verb == 'GET' and p == '/api/search':
            return self.send(200, {'hits': store.search(q.get('q', ''), self.qint(q, 'limit', 40, 1, 200))})
        if verb == 'POST' and p == '/api/assistant':
            res = assistant.answer(store, data.get('question', ''), data.get('assetId'), data.get('useModel', True), a['user_id'], data.get('contextAsset'), a['role'],
                                   actor={'user_id': a['user_id'], 'email': a['email']})
            store.audit(a['email'], 'assistant.ask', res.get('asset') or '', (data.get('question') or '')[:200])
            return self.send(200, res)
        if verb == 'POST' and p == '/api/quality/run':
            if not self.need('editor'):
                return
            res = sources.run_quality(store, ROOT, a['user_id'], data.get('rules'))
            store.audit(a['email'], 'quality.run', '', f'{res["ran"]} checks, {res["incidents"]} incident(s)')
            return self.send(200, dict(res, rev=store.rev()))
        if verb == 'POST' and p == '/api/quality/preview':
            custom_sql = isinstance(data.get('check'), dict) and data['check'].get('kind') == 'sql'
            if not self.need('steward' if custom_sql else 'editor'):  # custom SQL reads anything the source allows: stewards and admins only
                return
            if preview_limiter.blocked(a['user_id']):
                return self.err(429, 'Too many previews in a short time. Wait a few minutes, or save the check and run it.', {'Retry-After': '60'})
            preview_limiter.fail(a['user_id'])
            return self.preview_check(data, a)
        if p.startswith('/api/connections'):
            return self.connections(verb, p, a, data)
        if p.startswith('/api/accounts'):
            return self.accounts(verb, p, a, data)
        if p == '/api/backups':
            if not self.need('admin'):
                return
            if verb == 'POST':
                path = store.backup(BACKUP_DIR, keep=BACKUP_KEEP_MANUAL, label='manual', group='manual')
                store.audit(a['email'], 'backup.create', os.path.basename(path))
            return self.send(200, {'backups': [{k: b[k] for k in ('file', 'bytes', 'at', 'kind')} for b in store.backups(BACKUP_DIR)],
                                   'automatic': BACKUP_HOURS > 0, 'everyHours': BACKUP_HOURS, 'keep': BACKUP_KEEP})
        if verb == 'GET' and p == '/api/audit':
            if not self.need('admin'):
                return
            return self.send(200, {'audit': store.audit_log(self.qint(q, 'limit', 200, 1, 2000))})
        if verb == 'POST' and p == '/api/demo/pipeline':
            if not self.need('steward'):
                return
            import build_demo
            bad = bool(data.get('bad'))
            built = build_demo.run_pipeline(bad=bad)
            store.audit(a['email'], 'demo.bad_load' if bad else 'demo.pipeline', 'edw', f'{len(built)} models')
            conn = store.connection('cn_edw')
            summary = sources.scan(store, conn, ROOT, a['user_id']) if conn else None
            return self.send(200, {'built': built, 'scan': summary, 'rev': store.rev()})
        return self.err(404, 'Unknown API route')

    def safety_backup(self, kind, acct):
        """A copy of the workspace taken just before something replaces it. If it can't be made, nothing is replaced."""
        path = store.backup(BACKUP_DIR, keep=BACKUP_KEEP_SAFETY, label=kind, group=kind)
        store.audit(acct['email'], 'backup.create', os.path.basename(path), f'automatic, before {kind[4:]}')

    def login(self, data):
        email = str(data.get('email') or '').strip().lower()[:254]
        password = data.get('password')
        ip = self.client_ip()
        known = self.known_browser(email)
        wait, why = login_guard.wait(email, ip, known)
        if wait:
            store.audit(email, 'auth.blocked', f'{ip} ({why})')
            msg = (f'Too many failed sign-in attempts for {"this account" if why == "account" else "your network"}. '
                   f'Try again in {wait} second{"" if wait == 1 else "s"}.')
            return self.err(429, msg, {'Retry-After': str(wait)})
        acct = store.check_login(email, password if isinstance(password, str) else '')
        if not acct:
            login_guard.fail(email, ip, known)
            store.audit(email or '(blank)', 'auth.failed', ip)
            return self.err(401, 'That email and password don’t match an active account.')
        login_guard.success(email)
        tok = store.new_session(acct['id'])
        store.audit(email, 'auth.login', ip)
        return self.send(200, {'ok': True, 'role': acct['role']},
                         headers={'Set-Cookie': [self.cookie(tok), self.known_cookie(email)]})

    def sync(self, a, data):
        with store.client_write():
            return self._sync(a, data)

    def _sync(self, a, data):
        changes = data.get('changes') or {}
        base = data.get('baseRevs') or {}
        if (not isinstance(changes, dict) or not isinstance(base, dict)
                or not all(isinstance(ch, dict) and isinstance(ch.get('upsert', []), list)
                           and isinstance(ch.get('delete', []), list)
                           and all(isinstance(x, dict) for x in ch.get('upsert', []))
                           for ch in changes.values())):
            return self.err(400, 'Send changes as {collection: {upsert: [...], delete: [...]}}.')
        changes = dict(changes)
        if 'activity' in changes:  # the shared feed says only that access changed (see access.generic_activity)
            names = access.access_run_names(store.collections(['workflows'])['workflows'])
            changes['activity'] = dict(changes['activity'], upsert=[access.generic_activity(x, names) for x in changes['activity'].get('upsert', [])])
        if 'snapshots' in changes and not _role_ok(a, 'steward'):
            # the app records a KPI snapshot whenever anything changes, whoever made the change; only a steward's or admin's count
            changes.pop('snapshots')
            if not changes:
                return self.send(200, {'rev': store.rev(), 'applied': 0, 'conflicts': []})
        with store.lock, store.db() as c:
            current = {coll: store.item_revs(c, coll, [str(x.get('id')) for x in ch.get('upsert', [])] + [str(i) for i in ch.get('delete', [])])
                       for coll, ch in changes.items()}
            # optimistic concurrency first: items someone else changed after this client last saw them come back as
            # conflicts, not as refusals, and the rest of the batch is checked and applied
            conflicts = []
            for coll, ch in changes.items():
                if coll in ('activity', 'notifications', 'snapshots', 'views'):
                    continue
                cb = base.get(coll) or {}
                for item in ch.get('upsert', []):
                    iid = str(item.get('id'))
                    cur = current.get(coll, {}).get(iid)
                    seen = cb.get(iid)
                    if cur and seen is not None and cur[0] > seen and cur[2] != a['user_id']:
                        conflicts.append({'coll': coll, 'id': iid, 'by': cur[2]})
            skip = {(x['coll'], x['id']) for x in conflicts}
            # an access request upserted with nothing changed is left alone, so it can't be re-stamped or re-announced by someone else
            for coll, ch in changes.items():
                if coll == 'access':
                    skip |= {(coll, str(x.get('id'))) for x in ch.get('upsert', [])
                             if (current.get(coll, {}).get(str(x.get('id'))) or (None, None))[1] is not None and not _changed_keys(current[coll][str(x.get('id'))][1], x)}
            if skip:
                changes = {coll: {'upsert': [x for x in ch.get('upsert', []) if (coll, str(x.get('id'))) not in skip], 'delete': ch.get('delete', [])}
                           for coll, ch in changes.items()}
            try:
                check_changes(a, changes, current)
            except Denied as e:
                store.audit(a['email'], 'sync.denied', '', str(e))
                return self.err(403, str(e))
            rev = store.write(changes, a['user_id'], c)
        store.flush_hooks()
        n = sum(len(ch.get('upsert', [])) + len(ch.get('delete', [])) for ch in changes.values())
        if any(coll not in ('views', 'snapshots', 'notifications') for coll in changes):
            store.audit(a['email'], 'sync', '', {coll: len(ch.get('upsert', [])) + len(ch.get('delete', [])) for coll, ch in changes.items()})
        return self.send(200, {'rev': rev, 'applied': n, 'conflicts': conflicts})

    def preview_check(self, data, acct):
        rule = {'assetId': data.get('assetId'), 'check': data.get('check') or {}}
        assets = {x['id']: x for x in store.collections(['assets'])['assets']}
        cid, table, column = sources.rule_target(rule, assets)
        conn = store.connection(cid) if cid else None
        if not conn:
            return self.err(400, 'This asset is not linked to a connected source. Scan its source first.')
        spec = dict(rule['check'])
        if column and not spec.get('column') and spec.get('kind') not in ('sql', 'row_count'):
            spec['column'] = column
        try:
            a0 = assets.get(rule['assetId']) or {}
            col = spec.get('column') if isinstance(spec.get('column'), str) else None
            sens = _check_reads_personal(rule['assetId'], col) or bool(sources.SENSITIVE_NAME.search(col or ''))
            if sens and not _role_ok(acct, 'steward'):
                return self.err(403, 'This check looks at personal or sensitive data, and even counts can give values away. A steward or admin can preview it; you can still save it.')
            src = sources.open_source(conn, ROOT)
            try:
                res = sources.run_check(src, table, spec, sensitive=sens)
            finally:
                src.close()
        except Exception as e:
            return self.err(400, sources.check_error_message(e, spec.get('kind')))  # never the exception's own text: it can quote data
        return self.send(200, res)

    def connections(self, verb, p, a, data):
        parts = p.split('/')[3:]  # after /api/connections
        if verb == 'GET' and not parts:
            out = []
            for c in store.connections():
                c = dict(c)
                c['kindLabel'] = sources.KIND_LABEL.get(c['kind'], c['kind'])
                if c.get('last_summary') and not _role_ok(a, 'admin'):
                    c['last_summary'] = {k: v for k, v in c['last_summary'].items() if k != 'detail'}  # the driver's own words are for admins
                out.append(c)
            return self.send(200, {'connections': out, 'kinds': sources.KIND_LABEL, 'checks': sources.CHECK_KINDS})
        if verb == 'POST' and not parts:
            if not self.need('admin'):
                return
            kind = data.get('kind')
            if kind not in sources.KINDS:
                return self.err(400, 'Choose a connector type')
            cfg = {k: str(v).strip() for k, v in (data.get('config') or {}).items() if k in ('path', 'databaseName', 'modelsDir', 'host', 'port', 'database', 'user', 'passwordEnv', 'schemas', 'schedule') and str(v).strip()}
            if cfg.get('schedule') and cfg['schedule'] not in SCHEDULES:
                cfg.pop('schedule')
            for k in ('path', 'modelsDir'):
                if k in cfg:
                    full = os.path.realpath(cfg[k] if os.path.isabs(cfg[k]) else os.path.join(ROOT, cfg[k]))
                    if full.startswith(os.path.realpath(DATA_DIR)):
                        return self.err(400, 'Cairn’s own data folder can’t be used as a source')
            if kind == 'sqlite' and cfg.get('path'):
                try:
                    sources.open_source({'kind': kind, 'config': cfg}, ROOT).close()
                except sources.ConnectorError as e:
                    if 'Cairn workspace' in str(e):
                        return self.err(400, str(e))
            name = (data.get('name') or '').strip() or cfg.get('databaseName') or 'New source'
            conn = {'id': data.get('id') or new_id('cn'), 'name': name[:80], 'kind': kind, 'config': cfg, 'owner': a['user_id'], 'created_at': now()}
            old = store.connection(conn['id'])
            if old:
                conn = dict(old, name=conn['name'], kind=kind, config=cfg)
            store.save_connection(conn)
            store.audit(a['email'], 'connection.save', conn['id'], f'{kind} {name}')
            return self.send(200, {'connection': conn})
        if not parts:
            return self.err(404, 'Unknown API route')
        conn = store.connection(parts[0])
        if not conn:
            return self.err(404, 'No such connection')
        action = parts[1] if len(parts) > 1 else ''
        if verb == 'DELETE' and not action:
            if not self.need('admin'):
                return
            store.delete_connection(conn['id'])
            store.audit(a['email'], 'connection.delete', conn['id'], conn['name'])
            return self.send(200, {'ok': True})
        if verb == 'POST' and action == 'test':
            if not self.need('editor'):
                return
            try:
                src = sources.open_source(conn, ROOT)
                try:
                    n = len(src.tables())
                finally:
                    src.close()
            except Exception as e:
                return self.send(200, {'ok': False, 'error': sources.scan_error_message(e, admin=_role_ok(a, 'admin'))})
            return self.send(200, {'ok': True, 'tables': n})
        if verb == 'POST' and action == 'scan':
            if not self.need('editor'):
                return
            try:
                summary = sources.scan(store, conn, ROOT, a['user_id'])
            except Exception as e:
                msg = sources.scan_error_message(e)
                full = sources.scan_error_message(e, admin=True)
                conn.update(last_status='error', last_summary={'error': msg, 'detail': full}, last_scan=now())
                store.save_connection(conn)
                store.audit(a['email'], 'connection.scan_failed', conn['id'], full)
                return self.err(400, f'Scan failed: {full if _role_ok(a, "admin") else msg}')
            store.audit(a['email'], 'connection.scan', conn['id'], f'{summary["tables"]} tables, {summary["columnLineage"]} column links')
            return self.send(200, {'summary': summary, 'rev': store.rev()})
        return self.err(404, 'Unknown API route')

    def api_tokens(self, verb, p, a, data):
        if self.bearer():
            return self.err(403, 'Manage API tokens from the app, not with a token.')
        parts = p.split('/')[3:]
        if verb == 'GET' and not parts:
            return self.send(200, {'tokens': store.tokens(a['id'])})
        if verb == 'POST' and not parts:
            name = (data.get('name') or '').strip()
            if not name:
                return self.err(400, 'Give the token a name, such as the script that will use it.')
            tid, tok = store.create_token(a['id'], name)
            store.audit(a['email'], 'token.create', tid, name[:80])
            return self.send(200, {'id': tid, 'token': tok})
        if verb == 'DELETE' and len(parts) == 1:
            if not store.revoke_token(parts[0], a['id']):
                return self.err(404, 'No such token')
            store.audit(a['email'], 'token.revoke', parts[0])
            return self.send(200, {'ok': True})
        return self.err(404, 'Unknown API route')

    def sso_callback(self, q):
        clear = {'Set-Cookie': self.sso_cookie('', 0)}
        try:
            jar = cookies.SimpleCookie(self.headers.get('Cookie') or '')
            bound = jar[SSO_COOKIE].value if SSO_COOKIE in jar else ''
            if q.get('error'):
                raise sso.SSOError('The identity provider cancelled the sign-in.')
            if not bound or not hmac.compare_digest(bound.encode(), str(q.get('state') or '').encode()):
                raise sso.SSOError('That sign-in was not started in this browser. Please try again.')
            email, name = OIDC.finish(q.get('code'), q.get('state'))
        except sso.SSOError as e:
            store.audit('(sso)', 'auth.sso_failed', '', str(e))
            return self.redirect('/#sso-error=' + quote(str(e)), clear)
        except Exception:
            traceback.print_exc()
            store.audit('(sso)', 'auth.sso_failed', '', 'provider error')
            return self.redirect('/#sso-error=' + quote('Could not complete sign-in with the identity provider.'), clear)
        acct = store.account_by_email(email)
        if not acct and OIDC.new_user_role in ('viewer', 'editor') and store.seeded():
            uid = new_id('u')
            store.write({'users': {'upsert': [{'id': uid, 'name': name, 'role': 'Signed in with SSO'}]}}, 'system')
            store.create_account(uid, email, secrets.token_urlsafe(24), OIDC.new_user_role)
            store.audit(email, 'account.sso_created', email, OIDC.new_user_role)
            acct = store.account_by_email(email)
        if not acct or not acct['active']:
            store.audit(email, 'auth.sso_refused', '', 'no active sign-in')
            return self.redirect('/#sso-error=' + quote(f'{email} doesn’t have an active Cairn sign-in. Ask an admin to add you.'), clear)
        tok = store.new_session(acct['id'])
        store.audit(email, 'auth.sso_login', self.client_ip())
        return self.redirect('/', {'Set-Cookie': [self.cookie(tok), clear['Set-Cookie']]})

    def accounts(self, verb, p, a, data):
        if not self.need('admin'):
            return
        parts = p.split('/')[3:]
        if verb == 'GET' and not parts:
            return self.send(200, {'accounts': store.accounts(), 'roles': ROLE_LABEL})
        if verb == 'POST' and not parts:
            email, pw, role, uid = (data.get('email') or '').strip().lower(), data.get('password') or '', data.get('role'), data.get('user')
            if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
                return self.err(400, 'Enter a valid email')
            if len(pw) < 10:
                return self.err(400, 'Passwords need at least 10 characters')
            if role not in ROLES or not uid:
                return self.err(400, 'Choose a person and a role')
            if any(x['user_id'] == uid for x in store.accounts()):
                return self.err(400, 'That person already has a sign-in')
            try:
                aid = store.create_account(uid, email, pw, role)
            except Exception:
                return self.err(400, 'That email is already in use')
            store.audit(a['email'], 'account.create', email, role)
            return self.send(200, {'id': aid})
        if verb == 'POST' and len(parts) == 1:
            target = store.account(parts[0])
            if not target:
                return self.err(404, 'No such account')
            fields = {}
            if 'role' in data:
                if data['role'] not in ROLES:
                    return self.err(400, 'Unknown role')
                fields['role'] = data['role']
            if 'active' in data:
                fields['active'] = 1 if data['active'] else 0
            if data.get('password'):
                if len(data['password']) < 10:
                    return self.err(400, 'Passwords need at least 10 characters')
                fields['password'] = data['password']
            if target['id'] == a['id'] and (fields.get('role', 'admin') != 'admin' or fields.get('active', 1) == 0):
                return self.err(400, 'You can’t remove your own admin access')
            store.update_account(target['id'], **fields)
            if 'password' in fields:
                (DEMO_PW_IN_USE.add if fields['password'] == DEMO_PASSWORD else DEMO_PW_IN_USE.discard)(target['id'])
            store.audit(a['email'], 'account.update', target['email'], {k: v for k, v in fields.items() if k != 'password'} | ({'password': 'reset'} if 'password' in fields else {}))
            return self.send(200, {'ok': True})
        return self.err(404, 'Unknown API route')


class Httpd(ThreadingHTTPServer):
    """One thread per connection, with limits so that idle or silent clients can't starve real ones:
    - at most MAX_THREADS connections at once; when they are all in use a new connection waits up to QUEUE_WAIT seconds for one
      to free up (at most MAX_QUEUED wait) and then gets a 503;
    - at most MAX_FRESH_PER_IP connections per address that have connected but not yet sent a request (silent sockets): past
      that the oldest silent one is dropped to make room;
    - a connection idles for IDLE_TIMEOUT at most between requests (see Handler.handle_one_request).
    Behind a reverse proxy every client shares the proxy's address; see docs/DEPLOY.md."""
    daemon_threads = True

    def __init__(self, *a, **kw):
        self._slots = threading.BoundedSemaphore(MAX_THREADS)
        self._lock = threading.Lock()
        self._queued = 0
        self._fresh, self._fresh_ip = {}, {}  # socket -> address, address -> how many sockets haven't sent a request yet
        super().__init__(*a, **kw)

    def _refuse(self, request):
        try:
            request.settimeout(1)
            request.sendall(b'HTTP/1.1 503 Service Unavailable\r\nRetry-After: 2\r\nConnection: close\r\nContent-Length: 0\r\n\r\n')
        except OSError:
            pass
        self.shutdown_request(request)

    def started(self, request):
        """This connection has sent its first request: it no longer counts against its address's limit for new connections."""
        with self._lock:
            ip = self._fresh.pop(request, None)
            if ip is not None:
                self._fresh_ip[ip] -= 1
                if self._fresh_ip[ip] <= 0:
                    del self._fresh_ip[ip]

    def process_request(self, request, client_address):
        ip = client_address[0]
        victim = None
        with self._lock:
            if MAX_FRESH_PER_IP and self._fresh_ip.get(ip, 0) >= MAX_FRESH_PER_IP:
                # this address already has that many connections that haven't sent anything: the oldest of them makes room, so
                # silent sockets can never keep a real request (even from the same address) out
                victim = next((r for r, i in self._fresh.items() if i == ip), None)
                if victim is not None:
                    del self._fresh[victim]
                    self._fresh_ip[ip] -= 1
            self._fresh[request] = ip
            self._fresh_ip[ip] = self._fresh_ip.get(ip, 0) + 1
        if victim is not None:
            try:
                victim.shutdown(socket.SHUT_RDWR)  # its own thread notices and cleans up
            except OSError:
                pass
        if self._slots.acquire(blocking=False):
            return self._start(request, client_address)
        with self._lock:
            if self._queued >= MAX_QUEUED or QUEUE_WAIT <= 0:
                wait = False
            else:
                wait = True
                self._queued += 1
        if not wait:
            self.started(request)
            return self._refuse(request)
        threading.Thread(target=self._wait_for_slot, args=(request, client_address), daemon=True).start()

    def _wait_for_slot(self, request, client_address):
        got = self._slots.acquire(timeout=QUEUE_WAIT)
        with self._lock:
            self._queued -= 1
        if not got:
            self.started(request)
            return self._refuse(request)
        self._start(request, client_address)

    def _start(self, request, client_address):
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.started(request)
            self._slots.release()

    def handle_error(self, request, client_address):
        # a client that vanished, timed out or failed the TLS handshake is routine, not a traceback
        if isinstance(sys.exc_info()[1], (OSError, ssl.SSLError, ValueError)):
            return
        super().handle_error(request, client_address)


def main():
    global store, alert_service
    ap = argparse.ArgumentParser(description='Cairn data governance server')
    ap.add_argument('--port', type=int, default=int(os.environ.get('PORT', 8765)))
    ap.add_argument('--host', default=os.environ.get('HOST', '127.0.0.1'))
    ap.add_argument('--cert', default=os.environ.get('CAIRN_TLS_CERT'), help='TLS certificate (PEM) to serve HTTPS')
    ap.add_argument('--key', default=os.environ.get('CAIRN_TLS_KEY'), help='TLS private key (PEM)')
    args = ap.parse_args()
    global TLS, OIDC
    TLS = bool(args.cert) or os.environ.get('CAIRN_SECURE_COOKIES') == '1'  # the latter when a proxy terminates TLS
    OIDC = sso.OIDC()
    for msg in OIDC.problems():
        sys.exit('SSO configuration error: ' + msg)
    if build.build():
        print('Rebuilt app.js from src/')
    store = Store(os.path.join(DATA_DIR, 'cairn.db'))
    n_lost = ai_jobs.recover(store)
    if n_lost:
        print(f'Marked {n_lost} interrupted AI bulk run(s) as lost')
    alert_service = alerts.Alerts(store, DATA_DIR, args.port)
    if DEMO:
        ensure_demo_accounts()
        ensure_demo_connections()
    elif not store.accounts():
        print('No sign-ins yet. Create the first admin:  python3 server/manage.py create-admin --email you@company.com --name "Your Name"')
    if ensure_metamodel():
        print('Added the default data model and workflows')
    if DEMO:
        seed_demo()
    ensure_teams_and_access()
    access.generify_activity(store)
    alert_service.start()
    threading.Thread(target=scheduler_loop, daemon=True).start()
    httpd = Httpd((args.host, args.port), Handler)
    if args.cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(args.cert, args.key)
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True, do_handshake_on_connect=False)  # the handshake runs in the connection's own thread
    scheme = 'https' if args.cert else 'http'
    print(f'Cairn is running at {scheme}://{"localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host}:{args.port}'
          + (f' · single sign-on via {OIDC.issuer}' if OIDC.enabled else ''))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
