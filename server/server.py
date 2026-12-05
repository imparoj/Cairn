"""Cairn server: serves the app and a JSON API backed by SQLite.

  python3 server/server.py [--port 8765] [--host 127.0.0.1]

Python 3.9+ standard library only. Optional: `pip install anthropic` (Ask Cairn
answers written by Claude), `pip install psycopg2-binary` (PostgreSQL connector).
"""
import argparse
import json
import os
import re
import sys
import secrets
import ssl
import threading
import time
import traceback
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
import alerts  # noqa: E402
import api_v1  # noqa: E402
import assistant  # noqa: E402
import build  # noqa: E402
import sources  # noqa: E402
import sso  # noqa: E402
from store import ROLES, ROLE_LABEL, RateLimiter, Store, new_id, now  # noqa: E402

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
login_limiter = RateLimiter(5, 300)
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
        memo[key] = fn()
    return memo[key]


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
ID_PATTERN = re.compile(r'^[A-Za-z0-9_.:-]{1,80}$')
FREE_ID_COLLECTIONS = ('types', 'reltypes')  # built-in model ids are names such as "Business Term"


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


def check_changes(acct, changes, current):
    """Raise Denied if this account's role does not allow every change in the batch."""
    me, role = acct['user_id'], acct['role']
    label = ROLE_LABEL[role]
    memo = {}  # whatever a batch needs from the store is read once, however many items it has
    team_ids = lambda: _memo(memo, 'team_ids', lambda: {x['id'] for x in store.collections(['teams'])['teams']} | set(_batch_index(memo, changes, 'teams')))
    for coll, ch in changes.items():
        if coll not in FREE_ID_COLLECTIONS:
            for iid in [x.get('id') for x in ch.get('upsert', [])] + list(ch.get('delete', [])):
                if not isinstance(iid, str) or not ID_PATTERN.match(iid):
                    raise Denied('Item ids may only use letters, numbers and _ . : - and be at most 80 characters')
        olds = current.get(coll, {})
        for item in ch.get('upsert', []):
            old = (olds.get(str(item.get('id'))) or (None, None, None))[1]
            if coll == 'views':
                if item['id'] != me:
                    raise Denied('You can only change your own recently-viewed list')
            elif coll == 'snapshots':
                pass
            elif coll == 'notifications':
                if old is not None and old.get('user') != me:
                    raise Denied('You can only change your own notifications')
            elif coll == 'activity':
                if old is None and item.get('user') not in (me, None):
                    raise Denied('Activity must be recorded as yourself')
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
            elif coll == 'tasks':
                step_approver = item.get('run') and _workflow_approver(me, item.get('assetId'), memo)
                if old is None:
                    if role == 'viewer' and item.get('type') not in ('Suggestion', 'Issue') and not step_approver:
                        raise Denied('Viewers can suggest changes and report incidents only')
                elif not (_role_ok(acct, 'editor') or old.get('assignee') == me or (step_approver and old.get('run') == item.get('run'))):
                    raise Denied('Only the assignee or an editor can update this task')
            elif coll == 'assets':
                if old is None:
                    if not _role_ok(acct, 'editor'):
                        raise Denied('Viewers cannot create assets')
                    if item.get('ownerTeam') and item['ownerTeam'] not in team_ids():
                        raise Denied('That team no longer exists')
                    continue
                keys = _changed_keys(old, item) - SYSTEM_KEYS
                if 'ownerTeam' in keys and item.get('ownerTeam') and item['ownerTeam'] not in team_ids():
                    raise Denied('That team no longer exists')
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
                if 'certified' in keys and not _role_ok(acct, 'steward') and not _workflow_approver(me, old['id'], memo):
                    raise Denied('Only stewards, admins or the assigned workflow approver can certify assets')
                if 'contract' in keys and not _role_ok(acct, 'steward') and old.get('owner') != me:
                    raise Denied('Only the owner, a steward or an admin can change a data contract')
                if 'status' in keys and item.get('status') == 'Accepted':
                    if not _role_ok(acct, 'steward') and not _workflow_approver(me, old['id'], memo):
                        raise Denied('Only a steward, an admin or the assigned approver can mark an asset Accepted')
            else:  # relations, rules, announcements, products
                if not _role_ok(acct, 'editor'):
                    raise Denied(f'Viewers cannot change {coll}')
                if coll == 'relations' and old is None:
                    _check_relation(item, memo)
        for iid in ch.get('delete', []):
            if coll in ('activity', 'notifications', 'snapshots'):
                continue
            if coll in METAMODEL:
                if not _role_ok(acct, 'admin'):
                    raise Denied('Only admins can change the data model and workflows')
                old = (olds.get(str(iid)) or (None, None, None))[1]
                if old and old.get('builtin') and coll != 'workflows':
                    raise Denied('Built-in types can’t be deleted')
                if coll == 'types' and old and any(a.get('type') == old.get('name') for a in store.collections(['assets'])['assets']):
                    raise Denied(f'Assets still use the type “{old.get("name")}”. Change or delete them first.')
                continue
            if coll == 'assets' and not _role_ok(acct, 'steward'):
                raise Denied('Only stewards and admins can delete assets')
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
    if BACKUP_HOURS <= 0 or store.is_empty():
        return
    newest = store.backups(BACKUP_DIR)
    if newest:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(newest[0]['at'])).total_seconds() / 3600
        if age < BACKUP_HOURS:
            return
    path = store.backup(BACKUP_DIR, keep=BACKUP_KEEP, label='auto')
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
    store.audit(user_id, 'workspace.start', '', 'empty starter workspace')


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
        alert_service.tick()
        try:
            if store.is_empty():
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
                    c.update(last_status='error', last_summary={'error': str(e)[:300]}, last_scan=now())
                    store.save_connection(c)
                    store.audit('system', 'schedule.scan_failed', c['id'], str(e)[:200])
        except Exception:
            traceback.print_exc()


def ensure_demo_connections():
    have = {c['id'] for c in store.connections()}
    for c in DEMO_CONNECTIONS:
        if c['id'] not in have:
            store.save_connection(dict(c, owner='u4', created_at=now()))


def ensure_metamodel(actor='system'):
    """Load the default data model, workflows and their demo assets into a workspace that has none yet."""
    if store.is_empty() or store.collections(['types'])['types']:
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
            c.update(last_status='error', last_summary={'error': str(e)})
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
class Handler(BaseHTTPRequestHandler):
    server_version = 'Cairn/1.0'
    protocol_version = 'HTTP/1.1'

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
        if TLS:
            self.send_header('Strict-Transport-Security', 'max-age=31536000')
        if ctype.startswith('text/html'):
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                                        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def err(self, code, msg):
        self.send(code, {'error': msg})

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > MAX_BODY:
            raise ValueError('Request too large')
        raw = self.rfile.read(n) if n else b''
        return json.loads(raw or b'{}')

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
    def cookie(tok, max_age=7 * 86400):
        return f'{COOKIE}={tok}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict' + ('; Secure' if TLS else '')

    def base_url(self):
        return f'{"https" if TLS else "http"}://{self.headers.get("Host") or "localhost"}'

    def redirect(self, url, headers=None):
        self.send(302, b'', 'text/plain', dict({'Location': url}, **(headers or {})))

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
                return self.err(403, 'Missing X-Cairn header')
            try:
                data = self.body()
            except ValueError as e:
                return self.err(400, str(e) or 'Bad JSON')
            return self.route(verb, u.path, {}, data)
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
                return self.redirect(OIDC.start(self.base_url()))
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
        me = {'account': a['id'], 'user': a['user_id'], 'email': a['email'], 'role': a['role'], 'roleLabel': ROLE_LABEL[a['role']]}
        if verb == 'GET' and p == '/api/me':
            extra = {'demoPassword': a['id'] in DEMO_PW_IN_USE}
            if a['role'] == 'admin':
                extra['demoPasswordAccounts'] = len(DEMO_PW_IN_USE)
            return self.send(200, dict(me, empty=store.is_empty(), demo=DEMO, assistantModel=assistant.MODEL, viaToken=bool(self.bearer()), **extra))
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
            if store.is_empty() and not DEMO:
                with store.lock:
                    if store.is_empty() and not store.meta_value('started'):
                        starter_workspace(a['user_id'])
            if store.is_empty() and DEMO:
                return self.send(200, {'empty': True})
            ws, rev, revs = store.workspace(a['user_id'])
            if not _role_ok(a, 'steward'):  # one rule for who sees which access requests
                keep = access.visible(ws['access'], a['user_id'], a['role'], {x['id']: x for x in ws['assets']}, {x['id']: x for x in ws['teams']}, ws['tasks'])
                ws['access'] = keep
                revs['access'] = {x['id']: revs['access'][x['id']] for x in keep if x['id'] in revs['access']}
            return self.send(200, {'workspace': ws, 'rev': rev, 'revs': revs, 'roles': roles_by_user()})
        if verb == 'GET' and p == '/api/changes':
            ch, rev, revs = store.changes_since(int(q.get('since') or 0), a['user_id'])
            if not _role_ok(a, 'steward') and ch.get('access', {}).get('upsert'):
                ws = store.collections(['assets', 'teams', 'tasks'])
                keep = access.visible(ch['access']['upsert'], a['user_id'], a['role'], {x['id']: x for x in ws['assets']}, {x['id']: x for x in ws['teams']}, ws['tasks'])
                ids = {x['id'] for x in keep}
                ch['access']['upsert'] = keep
                ch['access']['by'] = {i: v for i, v in ch['access'].get('by', {}).items() if i in ids}
                revs['access'] = {i: v for i, v in revs.get('access', {}).items() if i in ids}
            return self.send(200, {'changes': ch, 'rev': rev, 'revs': revs})
        if verb == 'POST' and p == '/api/sync':
            return self.sync(a, data)
        if verb == 'POST' and p == '/api/bootstrap':
            if not store.is_empty():
                return self.err(409, 'The workspace already has data')
            if not isinstance(data.get('workspace'), dict):
                return self.err(400, 'Missing workspace')
            store.replace_workspace(data['workspace'], a['user_id'])
            summary = after_bootstrap(a['email'])
            return self.send(200, {'ok': True, 'rev': store.rev(), 'summary': summary})
        if verb == 'POST' and p in ('/api/reset', '/api/import'):
            if not self.need('admin'):
                return
            if p == '/api/reset' and not DEMO:
                return self.err(400, 'Reset only applies to the demo workspace. Restore a backup instead.')
            if p == '/api/import':
                ws = data.get('workspace')
                if not isinstance(ws, dict) or not isinstance(ws.get('assets'), list):
                    return self.err(400, 'That file is not a valid Cairn export')
                rev = store.replace_workspace(ws, a['user_id'])
                access.reset_flags(store)  # an imported workspace is seeded as if it were new
                ensure_metamodel()
                ensure_teams_and_access()
                rev = store.rev()
                store.audit(a['email'], 'workspace.import', '', f'{len(ws["assets"])} assets')
                return self.send(200, {'ok': True, 'rev': rev})
            with store.lock:
                with store.db() as c:
                    c.execute('DELETE FROM items')
                    c.execute('DELETE FROM search')
                    c.execute("DELETE FROM meta WHERE k IN ('rev','seq')")
                access.reset_flags(store)
            store.audit(a['email'], 'workspace.reset')
            return self.send(200, {'ok': True, 'empty': True})
        if verb == 'GET' and p == '/api/search':
            return self.send(200, {'hits': store.search(q.get('q', ''), int(q.get('limit') or 40))})
        if verb == 'POST' and p == '/api/assistant':
            res = assistant.answer(store, data.get('question', ''), data.get('assetId'), data.get('useModel', True), a['user_id'], data.get('contextAsset'), a['role'])
            store.audit(a['email'], 'assistant.ask', res.get('asset') or '', (data.get('question') or '')[:200])
            return self.send(200, res)
        if verb == 'POST' and p == '/api/quality/run':
            if not self.need('editor'):
                return
            res = sources.run_quality(store, ROOT, a['user_id'], data.get('rules'))
            store.audit(a['email'], 'quality.run', '', f'{res["ran"]} checks, {res["incidents"]} incident(s)')
            return self.send(200, dict(res, rev=store.rev()))
        if verb == 'POST' and p == '/api/quality/preview':
            if not self.need('editor'):
                return
            return self.preview_check(data)
        if p.startswith('/api/connections'):
            return self.connections(verb, p, a, data)
        if p.startswith('/api/accounts'):
            return self.accounts(verb, p, a, data)
        if p == '/api/backups':
            if not self.need('admin'):
                return
            if verb == 'POST':
                path = store.backup(BACKUP_DIR, keep=BACKUP_KEEP, label='manual')
                store.audit(a['email'], 'backup.create', os.path.basename(path))
            return self.send(200, {'backups': [{k: b[k] for k in ('file', 'bytes', 'at')} for b in store.backups(BACKUP_DIR)],
                                   'automatic': BACKUP_HOURS > 0, 'everyHours': BACKUP_HOURS, 'keep': BACKUP_KEEP})
        if verb == 'GET' and p == '/api/audit':
            if not self.need('admin'):
                return
            return self.send(200, {'audit': store.audit_log(int(q.get('limit') or 200))})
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

    def login(self, data):
        email = (data.get('email') or '').strip().lower()
        ip = self.client_address[0]
        key = f'{email}|{ip}'
        if login_limiter.blocked(key):
            store.audit(email, 'auth.blocked', ip)
            return self.err(429, 'Too many failed attempts. Wait five minutes and try again.')
        acct = store.check_login(email, data.get('password') or '')
        if not acct:
            login_limiter.fail(key)
            store.audit(email or '(blank)', 'auth.failed', ip)
            return self.err(401, 'That email and password don’t match an active account.')
        login_limiter.clear(key)
        tok = store.new_session(acct['id'])
        store.audit(email, 'auth.login', ip)
        return self.send(200, {'ok': True, 'role': acct['role']},
                         headers={'Set-Cookie': self.cookie(tok)})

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

    def preview_check(self, data):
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
            sens = bool(set(a0.get('classifications') or []) & {'PII', 'Sensitive'}) or bool(sources.SENSITIVE_NAME.search(spec.get('column') or ''))
            src = sources.open_source(conn, ROOT)
            try:
                res = sources.run_check(src, table, spec, sensitive=sens)
            finally:
                src.close()
        except Exception as e:
            return self.err(400, str(e)[:300])
        return self.send(200, res)

    def connections(self, verb, p, a, data):
        parts = p.split('/')[3:]  # after /api/connections
        if verb == 'GET' and not parts:
            out = []
            for c in store.connections():
                c = dict(c)
                c['kindLabel'] = sources.KIND_LABEL.get(c['kind'], c['kind'])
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
                return self.send(200, {'ok': False, 'error': str(e)[:300]})
            return self.send(200, {'ok': True, 'tables': n})
        if verb == 'POST' and action == 'scan':
            if not self.need('editor'):
                return
            try:
                summary = sources.scan(store, conn, ROOT, a['user_id'])
            except Exception as e:
                conn.update(last_status='error', last_summary={'error': str(e)[:300]}, last_scan=now())
                store.save_connection(conn)
                store.audit(a['email'], 'connection.scan_failed', conn['id'], str(e)[:200])
                return self.err(400, f'Scan failed: {str(e)[:300]}')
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
        try:
            if q.get('error'):
                raise sso.SSOError('The identity provider cancelled the sign-in.')
            email, name = OIDC.finish(q.get('code'), q.get('state'))
        except sso.SSOError as e:
            store.audit('(sso)', 'auth.sso_failed', '', str(e))
            return self.redirect('/#sso-error=' + quote(str(e)))
        except Exception:
            traceback.print_exc()
            store.audit('(sso)', 'auth.sso_failed', '', 'provider error')
            return self.redirect('/#sso-error=' + quote('Could not complete sign-in with the identity provider.'))
        acct = store.account_by_email(email)
        if not acct and OIDC.new_user_role in ('viewer', 'editor') and not store.is_empty():
            uid = new_id('u')
            store.write({'users': {'upsert': [{'id': uid, 'name': name, 'role': 'Signed in with SSO'}]}}, 'system')
            store.create_account(uid, email, secrets.token_urlsafe(24), OIDC.new_user_role)
            store.audit(email, 'account.sso_created', email, OIDC.new_user_role)
            acct = store.account_by_email(email)
        if not acct or not acct['active']:
            store.audit(email, 'auth.sso_refused', '', 'no active sign-in')
            return self.redirect('/#sso-error=' + quote(f'{email} doesn’t have an active Cairn sign-in. Ask an admin to add you.'))
        tok = store.new_session(acct['id'])
        store.audit(email, 'auth.sso_login', self.client_address[0])
        return self.redirect('/', {'Set-Cookie': self.cookie(tok)})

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
    alert_service = alerts.Alerts(store, DATA_DIR, args.port)
    if DEMO:
        ensure_demo_accounts()
        ensure_demo_connections()
    elif not store.accounts():
        print('No sign-ins yet. Create the first admin:  python3 server/manage.py create-admin --email you@company.com --name "Your Name"')
    if ensure_metamodel():
        print('Added the default data model and workflows')
    ensure_teams_and_access()
    alert_service.start()
    threading.Thread(target=scheduler_loop, daemon=True).start()
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    httpd.daemon_threads = True
    if args.cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(args.cert, args.key)
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    scheme = 'https' if args.cert else 'http'
    print(f'Cairn is running at {scheme}://{"localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host}:{args.port}'
          + (f' · single sign-on via {OIDC.issuer}' if OIDC.enabled else ''))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
