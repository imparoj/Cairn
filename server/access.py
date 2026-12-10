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
    if not store.seeded() and not allow_empty:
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
    if not store.seeded() or not teams or not is_demo(store):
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
    if not store.seeded():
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
                                 'verb': GENERIC_ACCESS_VERB, 'detail': ''})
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


def pick_workflow(workflows, asset, trigger='access'):
    """The active workflow for this trigger ('access', 'approval' or 'certification') and asset type (an exact type wins
    over a catch-all), as the app's findWorkflow does."""
    lst = [w for w in workflows if w.get('active') and w.get('trigger') == trigger and (w.get('steps') or [])
           and (not (w.get('types') or []) or asset.get('type') in w['types'])]
    return next((w for w in lst if w.get('types')), lst[0] if lst else None)


def expected_steps(workflows, asset, trigger='access'):
    """The steps a new run of this trigger must start with. Access has a built-in fallback; approval and certification
    have none (without a workflow, a review is one task to a reviewer, and stewards certify directly), so None."""
    wf = pick_workflow(workflows, asset, trigger)
    return wf['steps'] if wf else (BUILTIN_STEPS if trigger == 'access' else None)


def same_steps(a, b):
    norm = lambda steps: [tuple([s.get(k) for k in STEP_KEYS] + [bool(s.get('onlyIfSensitive'))]) for s in steps or []]
    return norm(a) == norm(b)


def detected_personal(asset):
    """A scan found values that look like personal data in this asset (the server writes `live.detected`)."""
    return bool(((asset or {}).get('live') or {}).get('detected'))


def is_sensitive(asset_id, assets, contains):
    """The asset, or any column or table inside it, is classified PII or Sensitive, or a scan found personal data in it
    (so taking the classification off does not take the privacy review off the route)."""
    seen, stack = set(), [asset_id]
    while stack:
        x = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        a = assets.get(x) or {}
        if set(a.get('classifications') or []) & SENSITIVE or detected_personal(a):
            return True
        stack.extend(contains.get(x, []))
    return False


def target_sensitive(asset_id, assets, contains):
    """For quality previews, whose counts can reveal values: the asset or anything it contains is classified PII or Sensitive or
    has personal data detected in it (is_sensitive), and so is anything it sits inside (a column of a personal-data table)."""
    if is_sensitive(asset_id, assets, contains):
        return True
    parents = {}
    for p, kids in contains.items():
        for k in kids:
            parents.setdefault(k, []).append(p)
    seen, stack = set(), list(parents.get(asset_id, []))
    while stack:
        x = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        a = assets.get(x) or {}
        if set(a.get('classifications') or []) & SENSITIVE or detected_personal(a):
            return True
        stack.extend(parents.get(x, []))
    return False


def columns_read(asset_id, column, assets, contains, parents=None):
    """The catalogued assets whose values a quality check on this asset reads (see sources.rule_target). With no column named, a
    column's check reads that column, and a table's reads none (freshness then reads its load time). A named column is read from the
    asset's table: the table itself, or for a column the tables that contain it. It is looked for among their columns by source column
    or name; when the catalog knows none of that name, the tables as a whole stand for it."""
    a = assets.get(asset_id) or {}
    is_column = a.get('type') == 'Column' or bool((a.get('source') or {}).get('column'))
    if not isinstance(column, str) or not column:
        return [asset_id] if is_column else []
    if is_column:
        if parents is None:
            parents = {}
            for p, kids in contains.items():
                for k in kids:
                    parents.setdefault(k, []).append(p)
        tables = parents.get(asset_id) or [asset_id]
    else:
        tables = [asset_id]
    leaf = lambda x: ((x.get('source') or {}).get('column'), (x.get('name') or '').rsplit('.', 1)[-1])
    found = [x for x in dict.fromkeys([asset_id] + [k for t in tables for k in contains.get(t, [])])
             if (assets.get(x) or {}).get('type') == 'Column' and column in leaf(assets[x])]
    return found or list(tables)


def check_reads_personal(asset_id, column, assets, contains, parents=None):
    """Does a value check on this asset (reading `column`, if named) look at personal or sensitive data?"""
    return target_sensitive(asset_id, assets, contains) or any(target_sensitive(x, assets, contains) for x in columns_read(asset_id, column, assets, contains, parents))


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


def eligible_for_run(step, asset, submitter, teams, users, roles):
    """Who may be given this step of an approval or certification run. Never the submitter: if only they are on the route,
    the owner or steward, then any steward or admin other than them (the same rule as an access request)."""
    return eligible(step, asset, submitter, teams, users, roles)


def eligible_reviewers(asset, submitter, users, roles=None):
    """Who the single approval task goes to when no approval workflow is set up: the asset's reviewers (or its owner), never the
    submitter. With only the submitter on that list: any steward or admin other than them, and failing that anyone else."""
    pool = [u for u in (asset.get('reviewers') or [asset.get('owner')]) if u and u in users and u != submitter]
    if pool:
        return set(pool)
    staff = {u for u in users if (roles or {}).get(u) in ('steward', 'admin') and u != submitter}
    return staff or {u for u in users if u != submitter}


# ---------------------------------------------------------------- what the activity feed may say about access
ACCESS_VERBS = {'requested access to', 'granted access to', 'denied access to', 'withdrew a request for access to',
                'provisioned access to', 'revoked access to', 'ended access to'}
GENERIC_ACCESS_VERB = 'changed access on'


STEP_VERB = 'approved a step of'  # also used by asset reviews; an access run's step says so only in the name of its workflow


def access_run_names(workflows):
    """The names the workflow engine gives access runs: an entry 'approved a step of ... (Data access)' is about access."""
    return {w.get('name') for w in workflows or [] if w.get('trigger') == 'access' and w.get('name')} | {'Data access'}


def generic_activity(ev, names=None):
    """The activity feed is shared with everyone, so an entry about an access request says only that access changed on
    an asset: not who asked, what they asked for, why, or why it was revoked, nor who a step is waiting on. Those stay on the
    request itself, which only the people involved can see."""
    if not isinstance(ev, dict):
        return ev
    if ev.get('verb') in ACCESS_VERBS:
        return dict(ev, verb=GENERIC_ACCESS_VERB, detail='')
    if ev.get('verb') == STEP_VERB and any(f'({n})' in (ev.get('detail') or '') for n in (names if names is not None else {'Data access'})):
        return dict(ev, verb=GENERIC_ACCESS_VERB, detail='')
    return ev


GENERIC_ACTIVITY_FLAG = 'activity_generic_v1'


def generify_activity(store):
    """One time: rewrite activity entries stored before access activity was made generic (the purpose and the people on a request
    were in them). Returns how many were rewritten."""
    with store.db() as c:
        if store.meta(c, GENERIC_ACTIVITY_FLAG):
            return 0
    ws = store.collections(['activity', 'workflows'])
    names = access_run_names(ws['workflows'])
    fixed = [g for g, e in ((generic_activity(e, names), e) for e in ws['activity']) if g != e]
    if fixed:
        store.write({'activity': {'upsert': fixed}}, 'system')
    with store.db() as c:
        store.set_meta(c, GENERIC_ACTIVITY_FLAG, now())
    return len(fixed)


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


def visible_tasks(subset, all_tasks, access_items, user, role, assets, teams):
    """A task that routes an access request (it carries accessId) is visible to exactly the people who can see the request,
    and to whoever it is assigned to. Every other task is untouched. `subset` is the tasks to filter (everything, or just what
    changed); `all_tasks` and `access_items` are every task and every request, which the rule needs to work out who holds what."""
    if RANK.get(role, 0) >= RANK['steward']:
        return list(subset)
    ids = {x['id'] for x in visible(access_items, user, role, assets, teams, all_tasks)}
    return [t for t in subset if not t.get('accessId') or t['accessId'] in ids or t.get('assignee') == user]
