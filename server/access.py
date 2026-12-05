"""Data access requests and teams: server-side helpers.

The browser records requests, routes them through the workflow engine and enforces nothing by itself;
the permission rules live in server.check_changes. This module holds the parts that run on the server
without a browser: seeding the default "Data access" workflow and the demo teams, and the expiry tick
that ends grants and warns people before they end.

Python standard library only.
"""
import copy
from datetime import datetime, timedelta, timezone

from store import ROLES, new_id, now

WARN_DAYS = 7
FLAG_WORKFLOW = 'access_wf_seeded'
FLAG_TEAMS = 'demo_teams_seeded'
RESET_FLAGS = (FLAG_WORKFLOW, FLAG_TEAMS)


def parse_time(s):
    """An ISO timestamp as an aware datetime, or None."""
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def is_demo(store):
    return bool(store.get('assets', 'tb_fact'))


def _patch_workflow(wf, patch):
    """Apply defaults.js "demoWorkflowPatch" to a copy of a workflow: {step id: {field: value}}."""
    wf = copy.deepcopy(wf)
    for step in wf.get('steps', []):
        step.update((patch or {}).get(step.get('id'), {}))
    return wf


def seed_workflow(store, defaults, allow_empty=False):
    """Add the default "Data access" workflow to a workspace that predates it. Runs once per workspace
    (an admin who deletes the workflow later does not get it back). Returns True if it added one.
    An empty demo workspace is left for its first-run seeding; allow_empty is for workspaces that start empty by design."""
    if store.is_empty() and not allow_empty:
        return False
    with store.lock:
        if store.meta_value(FLAG_WORKFLOW):
            return False
        have = store.collections(['workflows'])['workflows']
        wf = next((w for w in defaults.get('workflows', []) if w.get('trigger') == 'access'), None)
        if any(w.get('trigger') == 'access' for w in have) or not wf:
            _flag(store, FLAG_WORKFLOW)
            return False
        patch = (defaults.get('demoWorkflowPatch') or {}).get(wf['id'])
        if patch and is_demo(store) and store.get('teams', 'tm_priv'):
            wf = _patch_workflow(wf, patch)
        store.write({'workflows': {'upsert': [wf]}}, 'system')
        _flag(store, FLAG_WORKFLOW)  # only once the write has succeeded
    return True


def _flag(store, name):
    with store.db() as c:
        store.set_meta(c, name, '1')


def seed_demo_teams(store, defaults):
    """The four demo teams, the owning team of the demo assets, and the privacy step of the access workflow.
    Runs once, only for the demo workspace, and only while it has no teams. Returns True if it added them."""
    teams = defaults.get('demoTeams') or []
    if store.is_empty() or not teams or not is_demo(store):
        return False
    with store.lock:
        if store.meta_value(FLAG_TEAMS) or store.collections(['teams'])['teams']:
            return False
        ts = now()
        changes = {'teams': {'upsert': [dict(t, createdAt=ts) for t in teams]}}
        owners = {aid: tid for tid, ids in (defaults.get('demoTeamOwners') or {}).items() for aid in ids}
        assets = [dict(a, ownerTeam=owners[a['id']]) for a in store.collections(['assets'])['assets'] if a['id'] in owners and not a.get('ownerTeam')]
        if assets:
            changes['assets'] = {'upsert': assets}
        for wf in store.collections(['workflows'])['workflows']:
            patch = (defaults.get('demoWorkflowPatch') or {}).get(wf.get('id'))
            if patch and wf.get('trigger') == 'access':
                patched = _patch_workflow(wf, patch)
                if patched != wf:
                    changes.setdefault('workflows', {'upsert': []})['upsert'].append(patched)
        store.write(changes, 'system')
        _flag(store, FLAG_TEAMS)
    return True


def tick(store, warn_days=WARN_DAYS, at=None):
    """End grants whose time has run out and warn people a week before. Safe to run as often as you like:
    each grant is ended once and warned once. Returns (expired, warned)."""
    if store.is_empty():
        return 0, 0
    ref = at or datetime.now(timezone.utc)
    soon = ref + timedelta(days=warn_days)

    def due(x):
        if not x or x.get('status') != 'Approved':
            return None
        end = parse_time(x.get('expiresAt'))
        if not end:
            return None
        if end <= ref:
            return 'expired'
        if end <= soon and not x.get('expiryWarnedAt'):
            return 'warn'
        return None

    ids = [x['id'] for x in store.collections(['access'])['access'] if due(x)]
    if not ids:
        return 0, 0
    ts, notes, upd, activity = now(), [], [], []
    expired = warned = 0
    with store.lock:  # read, decide and write as one step, so a change made in between is not reverted
        for aid in ids:
            x = store.get('access', aid)
            what = due(x)
            if not what:
                continue
            asset = store.get('assets', x.get('assetId')) or {}
            name = asset.get('name') or 'an asset'
            end = parse_time(x['expiresAt'])
            href = f'#/asset/{x.get("assetId")}/access'
            if what == 'expired':
                expired += 1
                upd.append(dict(x, status='Expired', expiredAt=ts))
                notes.append({'id': new_id('nt'), 'user': x.get('requester'), 'at': ts, 'read': False, 'kind': 'activity', 'href': href,
                              'text': f'Your access to {name} ended on {end.date().isoformat()}'})
                owner = asset.get('owner')
                if owner and owner != x.get('requester'):
                    who = (store.get('users', x.get('requester')) or {}).get('name') or 'Someone'
                    notes.append({'id': new_id('nt'), 'user': owner, 'at': ts, 'read': False, 'kind': 'activity', 'href': href,
                                  'text': f'{who}’s access to {name} has ended. Remove the database permission if it is still in place.'})
                activity.append({'id': new_id('ev'), 'at': ts, 'user': 'system', 'assetId': x.get('assetId'), 'assetName': name,
                                 'verb': 'ended access to', 'detail': (store.get('users', x.get('requester')) or {}).get('name') or ''})
            else:
                warned += 1
                days = max(1, -(-int((end - ref).total_seconds()) // 86400))
                upd.append(dict(x, expiryWarnedAt=ts))
                notes.append({'id': new_id('nt'), 'user': x.get('requester'), 'at': ts, 'read': False, 'kind': 'activity', 'href': href,
                              'text': f'Your access to {name} ends in {days} day{"" if days == 1 else "s"}. Request it again if you still need it.'})
        notes = [n for n in notes if n['user']]
        changes = {'access': {'upsert': upd}}
        if notes:
            changes['notifications'] = {'upsert': notes}
        if activity:
            changes['activity'] = {'upsert': activity}
        if upd:
            store.write(changes, 'system', hook=False)
    if upd:  # listeners run after the lock is released
        store._fire(changes, 'system', {coll: {str(i['id']) for i in ch['upsert']} for coll, ch in changes.items() if coll in ('notifications', 'activity')})
    return expired, warned


def reset_flags(store):
    """Forget what was seeded, so a reset demo workspace is seeded again."""
    with store.db() as c:
        c.execute('DELETE FROM meta WHERE k IN (%s)' % ','.join('?' * len(RESET_FLAGS)), RESET_FLAGS)


def describe(x, assets, users):
    """An access item shaped for the public API."""
    a = assets.get(x.get('assetId')) or {}
    return {'id': x['id'], 'assetId': x.get('assetId'), 'asset': a.get('name'), 'requester': x.get('requester'),
            'requesterName': (users.get(x.get('requester')) or {}).get('name'), 'level': x.get('level'), 'purpose': x.get('purpose'),
            'durationDays': x.get('durationDays'), 'status': x.get('status'), 'createdAt': x.get('createdAt'), 'decidedAt': x.get('decidedAt'),
            'decidedBy': x.get('decidedBy'), 'expiresAt': x.get('expiresAt'), 'provisioned': bool(x.get('provisioned')),
            'provisionedBy': x.get('provisionedBy'), 'provisionedAt': x.get('provisionedAt'),
            'revokedAt': x.get('revokedAt'), 'revokedBy': x.get('revokedBy'), 'revokeReason': x.get('revokeReason')}



# ---------------------------------------------------------------- routing, ported from the app's workflow engine
# The browser decides who an access request goes to; the server checks it, using the stored workflow, asset,
# teams and roles, so nobody can route their own request to themselves or to a friend.
SENSITIVE = {'PII', 'Sensitive'}
RANK = {r: i for i, r in enumerate(ROLES)}
BUILTIN_STEPS = [{'id': 's1', 'name': 'Owner approval', 'assignee': 'owner', 'mode': 'any', 'dueDays': 2}]
STEP_KEYS = ('name', 'assignee', 'mode')


def pick_workflow(workflows, asset):
    """The active access workflow for this asset type (an exact type wins over a catch-all), as the app's findWorkflow does."""
    lst = [w for w in workflows if w.get('active') and w.get('trigger') == 'access' and (w.get('steps') or [])
           and (not (w.get('types') or []) or asset.get('type') in w['types'])]
    return next((w for w in lst if w.get('types')), lst[0] if lst else None)


def expected_steps(workflows, asset):
    wf = pick_workflow(workflows, asset)
    return wf['steps'] if wf else BUILTIN_STEPS


def same_steps(a, b):
    norm = lambda steps: [tuple([s.get(k) for k in STEP_KEYS] + [bool(s.get('onlyIfSensitive'))]) for s in steps or []]
    return norm(a) == norm(b)


def is_sensitive(asset_id, assets, contains):
    """The asset, or any column or table inside it, is classified PII or Sensitive."""
    seen, stack = set(), [asset_id]
    while stack:
        x = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        if set((assets.get(x) or {}).get('classifications') or []) & SENSITIVE:
            return True
        stack.extend(contains.get(x, []))
    return False


def active_steps(steps, sensitive):
    """Indexes of the steps that run. A step for personal data only is skipped without any; at least the first step always runs."""
    act = [i for i, s in enumerate(steps) if not (s.get('onlyIfSensitive') and not sensitive)]
    return act or [0]


def _people(team):
    return list(team.get('members') or team.get('leads') or []) if team else []


def candidates(step, asset, teams, users, roles):
    v = step.get('assignee') or 'owner'
    if v == 'reviewers':
        lst = asset.get('reviewers') or [asset.get('owner')]
    elif v == 'owner':
        lst = [asset.get('owner')]
    elif v == 'steward':
        lst = [asset.get('steward') or asset.get('owner')]
    elif v == 'owner-team':
        lst = _people(teams.get(asset.get('ownerTeam'))) or [asset.get('owner')]
    elif v.startswith('team:'):
        lst = _people(teams.get(v[5:]))
    elif v.startswith('role:'):
        need = RANK.get(v[5:], 99)
        lst = [u for u in users if RANK.get(roles.get(u), -1) >= need]
    elif v.startswith('user:'):
        lst = [v[5:]]
    else:
        lst = []
    return [u for u in dict.fromkeys(lst) if u and u in users]


def eligible(step, asset, requester, teams, users, roles):
    """Who may be given this step. Never the requester: if only they are on the route, the owner or steward, then any steward or admin."""
    others = [u for u in candidates(step, asset, teams, users, roles) if u != requester]
    if others:
        return set(others)
    fallback = {u for u in (asset.get('owner'), asset.get('steward')) if u and u in users and u != requester}
    if fallback:
        return fallback
    return {u for u in users if roles.get(u) in ('steward', 'admin') and u != requester}


# ---------------------------------------------------------------- who sees which requests
def visible(items, user, role, assets, teams, tasks):
    """Stewards and admins see every request. Everyone else sees their own, those on assets they own or steward or whose
    owning team they lead or belong to, and those they hold a task for."""
    if RANK.get(role, 0) >= RANK['steward']:
        return list(items)
    held = {t.get('accessId') for t in tasks if t.get('type') == 'Access' and t.get('assignee') == user}
    out = []
    for x in items:
        a = assets.get(x.get('assetId')) or {}
        team = teams.get(a.get('ownerTeam')) or {}
        if (x.get('requester') == user or x.get('id') in held or user in (a.get('owner'), a.get('steward'))
                or user in (team.get('leads') or []) or user in (team.get('members') or [])):
            out.append(x)
    return out
