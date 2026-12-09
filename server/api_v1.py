"""Cairn public REST API, version 1 (documented in docs/API.md).

Every route runs as the signed-in account (cookie or API token) and follows the
same role rules as the app.
"""
import access
from store import new_id, now

SUMMARY_KEYS = ('id', 'name', 'type', 'status', 'tier', 'owner', 'steward', 'ownerTeam', 'classifications', 'description', 'updatedAt')
EDITABLE = {'description', 'owner', 'steward', 'ownerTeam', 'tier', 'classifications', 'attrs'}
BULK_MAX = 500
BULK_SET = {'owner', 'steward', 'ownerTeam', 'tier', 'classifications_add', 'classifications_remove'}
TYPES = {'Business Term', 'KPI', 'Policy', 'Code Set', 'Database', 'Table', 'Column', 'Report'}


class APIError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def summary(a, domains):
    out = {k: a.get(k) for k in SUMMARY_KEYS}
    out['domain'] = domains.get(a.get('domainId'))
    out['certified'] = bool(a.get('certified'))
    return out


def _bump(a, actor, changes):  # shared: server/suggestions.py builds its version entries with this too
    a['version'] = round((a.get('version') or 0.1) + 0.1, 1)
    a['versions'] = (a.get('versions') or []) + [{'v': a['version'], 'at': now(), 'user': actor, 'changes': changes}]
    a['versions'] = a['versions'][-50:]


def handle(store, check_changes, sources, root, acct, verb, parts, q, data):
    """parts: path segments after /api/v1. Returns (status, body)."""
    me = acct['user_id']
    if not parts:
        return 200, {'name': 'Cairn API', 'version': 1, 'docs': 'docs/API.md',
                     'routes': ['GET /api/v1/assets', 'GET /api/v1/assets/{id}', 'POST /api/v1/assets', 'POST /api/v1/assets/{id}',
                                'GET /api/v1/assets/{id}/lineage', 'GET /api/v1/search', 'GET /api/v1/quality/rules', 'POST /api/v1/quality/run',
                                'GET /api/v1/incidents', 'GET /api/v1/glossary', 'POST /api/v1/assets/bulk',
                                'GET /api/v1/access', 'POST /api/v1/access/{id}']}
    ws = store.collections(['assets', 'domains', 'relations', 'rules', 'tasks'])
    assets = {a['id']: a for a in ws['assets']}
    domains = {d['id']: d['name'] for d in ws['domains']}
    head = parts[0]

    if head == 'search' and verb == 'GET':
        hits = store.search(q.get('q', ''), min(int(q.get('limit') or 20), 100))
        return 200, {'results': [dict(summary(assets[h['id']], domains), score=h['score'], snippet=h['snippet']) for h in hits if h['id'] in assets]}

    if head == 'glossary' and verb == 'GET':
        terms = [a for a in ws['assets'] if a['type'] in ('Business Term', 'KPI')]
        return 200, {'terms': [summary(a, domains) for a in sorted(terms, key=lambda a: a['name'].lower())]}

    if head == 'incidents' and verb == 'GET':
        st = q.get('status', 'Open')
        inc = [t for t in ws['tasks'] if t.get('type') == 'Issue' and (st == 'all' or t.get('status') == st)]
        return 200, {'incidents': [{k: t.get(k) for k in ('id', 'title', 'assetId', 'severity', 'stage', 'status', 'assignee', 'createdAt', 'note', 'ruleId')} for t in inc]}

    if head == 'quality':
        if len(parts) > 1 and parts[1] == 'rules' and verb == 'GET':
            out = []
            for r in ws['rules']:
                last = r['results'][-1] if r.get('results') else None
                out.append({'id': r['id'], 'name': r['name'], 'assetId': r['assetId'], 'dimension': r.get('dimension'), 'threshold': r['threshold'],
                            'check': r.get('check'), 'latest': last and {k: last.get(k) for k in ('at', 'date', 'pass', 'rows', 'failed', 'detail')},
                            'passing': bool(last and last['pass'] >= r['threshold'])})
            return 200, {'rules': out}
        if len(parts) > 1 and parts[1] == 'run' and verb == 'POST':
            if acct['role'] == 'viewer':
                raise APIError(403, 'Running checks needs the Editor role or higher.')
            res = sources.run_quality(store, root, me, data.get('rules'))
            store.audit(acct['email'], 'quality.run', 'api', f'{res["ran"]} checks')
            return 200, res
        raise APIError(404, 'Unknown quality route')

    if head == 'access':
        return access_routes(store, check_changes, acct, verb, parts, q, data)

    if head != 'assets':
        raise APIError(404, 'Unknown API route')

    if parts == ['assets', 'bulk'] and verb == 'POST':
        return bulk_update(store, check_changes, acct, assets, data)

    # /assets
    if len(parts) == 1 and verb == 'GET':
        lst = ws['assets']
        if q.get('type'):
            lst = [a for a in lst if a['type'].lower() == q['type'].lower()]
        if q.get('domain'):
            lst = [a for a in lst if (domains.get(a.get('domainId')) or '').lower() == q['domain'].lower() or a.get('domainId') == q['domain']]
        if q.get('tier'):
            lst = [a for a in lst if str(a.get('tier') or '') == q['tier']]
        if q.get('classification'):
            lst = [a for a in lst if q['classification'] in (a.get('classifications') or [])]
        if q.get('q'):
            t = q['q'].lower()
            lst = [a for a in lst if t in a['name'].lower() or t in (a.get('description') or '').lower()]
        total = len(lst)
        off, lim = max(0, int(q.get('offset') or 0)), min(max(1, int(q.get('limit') or 50)), 500)
        return 200, {'total': total, 'offset': off, 'limit': lim, 'assets': [summary(a, domains) for a in sorted(lst, key=lambda a: a['name'].lower())[off:off + lim]]}

    if len(parts) == 1 and verb == 'POST':
        name, typ = (data.get('name') or '').strip(), data.get('type')
        types = {t['name'] for t in store.collections(['types'])['types']} or TYPES
        if not name or typ not in types:
            raise APIError(400, f'Give a name and a type ({", ".join(sorted(types))}).')
        dom = data.get('domainId')
        if dom not in domains:
            raise APIError(400, 'Give a valid domainId (see GET /api/v1/assets to find domains in use).')
        ts = now()
        biz = {t['name'] for t in store.collections(['types'])['types'] if t.get('business')} or {'Business Term', 'KPI'}
        a = {'id': new_id('as'), 'name': name[:200], 'type': typ, 'domainId': dom, 'status': 'Candidate', 'description': (data.get('description') or '')[:5000],
             'owner': data.get('owner') or me, 'steward': data.get('steward'), 'classifications': [], 'attrs': {}, 'tier': None, 'certified': None,
             'reviewers': [me] if typ in biz else [], 'followers': [me], 'votes': {'up': [], 'down': []}, 'versions': [],
             'version': 0.1, 'comments': [], 'createdAt': ts, 'updatedAt': ts}
        changes = {'assets': {'upsert': [a]}, 'activity': {'upsert': [{'id': new_id('ev'), 'at': ts, 'user': me, 'assetId': a['id'], 'assetName': a['name'], 'verb': 'created', 'detail': 'via the API'}]}}
        check_changes(acct, changes, {'assets': {}})
        with store.client_write():
            store.write(changes, me)
        return 201, {'asset': a}

    a = assets.get(parts[1]) if len(parts) > 1 else None
    if not a:
        raise APIError(404, 'No asset with that id')

    if len(parts) == 2 and verb == 'GET':
        rels = [r for r in ws['relations'] if a['id'] in (r['source'], r['target'])]
        return 200, {'asset': a, 'domain': domains.get(a.get('domainId')), 'relations': rels,
                     'rules': [r['id'] for r in ws['rules'] if r.get('assetId') == a['id']]}

    if len(parts) == 2 and verb == 'POST':
        bad = set(data) - EDITABLE
        if bad:
            raise APIError(400, f'These fields can’t be changed through the API: {", ".join(sorted(bad))}. Editable: {", ".join(sorted(EDITABLE))}.')
        for k, v in data.items():
            if k == 'tier' and v not in (None, 1, 2, 3, 4):
                raise APIError(400, 'tier must be 1, 2, 3, 4 or null')
            if k == 'classifications' and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
                raise APIError(400, 'classifications must be a list of strings')
            if k == 'ownerTeam' and v is not None and not store.get('teams', v):
                raise APIError(400, 'ownerTeam must be the id of an existing team, or null')
            if k == 'attrs' and not isinstance(v, dict):
                raise APIError(400, 'attrs must be an object')
        with store.client_write():
            with store.lock, store.db() as c:  # read, check and write as one step, so a change made in between is not overwritten
                fresh = (store.item_revs(c, 'assets', [a['id']]).get(a['id']) or (0, None, None))[1]
                if not fresh:
                    raise APIError(404, 'No asset with that id')
                new, changes = dict(fresh), []
                for k, v in data.items():
                    if k == 'attrs':
                        v = dict(fresh.get('attrs') or {}, **{str(x): str(y) for x, y in v.items()})
                    if new.get(k) != v:
                        changes.append({'field': k, 'from': new.get(k), 'to': v})
                        new[k] = v
                if not changes:
                    return 200, {'asset': fresh, 'changed': []}
                new['updatedAt'] = now()
                _bump(new, me, changes)
                batch = {'assets': {'upsert': [new]}, 'activity': {'upsert': [{'id': new_id('ev'), 'at': new['updatedAt'], 'user': me, 'assetId': a['id'],
                         'assetName': fresh['name'], 'verb': 'edited', 'detail': 'via the API: ' + ', '.join(x['field'] for x in changes)}]}}
                check_changes(acct, batch, {'assets': store.item_revs(c, 'assets', [a['id']])})
                store.write(batch, me, c)
            store.flush_hooks()
        return 200, {'asset': new, 'changed': [x['field'] for x in changes]}

    if len(parts) == 3 and parts[2] == 'lineage' and verb == 'GET':
        direction = q.get('direction', 'both')
        depth = min(int(q.get('depth') or 5), 50)
        feeds = [r for r in ws['relations'] if r['type'] == 'feeds']

        def walk(dirn):
            seen, frontier, out = {a['id']}, [a['id']], []
            for d in range(1, depth + 1):
                nxt = []
                for x in frontier:
                    for r in feeds:
                        y = r['target'] if dirn == 'down' and r['source'] == x else r['source'] if dirn == 'up' and r['target'] == x else None
                        if y and y not in seen and y in assets:
                            seen.add(y)
                            nxt.append(y)
                            out.append({'id': y, 'name': assets[y]['name'], 'type': assets[y]['type'], 'hops': d,
                                        'expression': r.get('expr'), 'transform': r.get('transform')})
                frontier = nxt
            return out
        res = {'asset': summary(a, domains)}
        if direction in ('up', 'both'):
            res['upstream'] = walk('up')
        if direction in ('down', 'both'):
            res['downstream'] = walk('down')
        return 200, res

    raise APIError(404, 'Unknown API route')


def bulk_update(store, check_changes, acct, assets, data):
    """POST /api/v1/assets/bulk: one change applied to many assets, versioned like a single edit. Returns a result per id."""
    me = acct['user_id']
    if acct['role'] == 'viewer':
        raise APIError(403, 'Bulk edits need the Editor role or higher.')
    ids, change = data.get('ids'), data.get('set')
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        raise APIError(400, 'ids must be a list of asset ids')
    if len(ids) > BULK_MAX:
        raise APIError(400, f'Send at most {BULK_MAX} ids at a time.')
    if not isinstance(change, dict) or not change:
        raise APIError(400, f'set must say what to change. Allowed: {", ".join(sorted(BULK_SET))}.')
    bad = set(change) - BULK_SET
    if bad:
        raise APIError(400, f'These fields can’t be changed in bulk: {", ".join(sorted(bad))}. Allowed: {", ".join(sorted(BULK_SET))}.')
    ws = store.collections(['users', 'teams'])
    users, teams = {u['id'] for u in ws['users']}, {t['id'] for t in ws['teams']}
    for k in ('owner', 'steward'):
        if k in change and change[k] is not None and change[k] not in users:
            raise APIError(400, f'{k} must be the id of a person in the workspace, or null')
    if 'ownerTeam' in change and change['ownerTeam'] is not None and change['ownerTeam'] not in teams:
        raise APIError(400, 'ownerTeam must be the id of an existing team, or null')
    if 'tier' in change and change['tier'] not in (None, 1, 2, 3, 4):
        raise APIError(400, 'tier must be 1, 2, 3, 4 or null')
    for k in ('classifications_add', 'classifications_remove'):
        if k in change and not (isinstance(change[k], list) and all(isinstance(x, str) for x in change[k])):
            raise APIError(400, f'{k} must be a list of strings')
    add, remove = change.get('classifications_add') or [], set(change.get('classifications_remove') or [])
    with store.client_write():
        with store.lock, store.db() as c:  # read, check and write as one step, on one connection
            have = store.item_revs(c, 'assets', list(dict.fromkeys(ids)))
            results, upsert, fields = [], [], set()
            ts = now()
            for aid in dict.fromkeys(ids):
                a = (have.get(aid) or (0, None, None))[1]
                if not a:
                    results.append({'id': aid, 'result': 'not_found'})
                    continue
                new, changes = dict(a), []
                for k in ('owner', 'steward', 'ownerTeam', 'tier'):
                    if k in change and new.get(k) != change[k]:
                        changes.append({'field': k, 'from': new.get(k), 'to': change[k]})
                        new[k] = change[k]
                if add or remove:
                    cls = [x for x in (a.get('classifications') or []) if x not in remove]
                    cls += [x for x in add if x not in cls]
                    if cls != (a.get('classifications') or []):
                        changes.append({'field': 'classifications', 'from': a.get('classifications') or [], 'to': cls})
                        new['classifications'] = cls
                if not changes:
                    results.append({'id': aid, 'result': 'unchanged'})
                    continue
                new['updatedAt'] = ts
                _bump(new, me, changes)
                upsert.append(new)
                fields.update(x['field'] for x in changes)
                results.append({'id': aid, 'result': 'updated', 'changed': [x['field'] for x in changes]})
            if upsert:
                batch = {'assets': {'upsert': upsert}, 'activity': {'upsert': [{'id': new_id('ev'), 'at': ts, 'user': me, 'assetId': None, 'assetName': '', 'verb': 'bulk updated',
                         'detail': f'{len(upsert)} asset{"" if len(upsert) == 1 else "s"} via the API: {", ".join(sorted(fields))}'}]}}
                check_changes(acct, batch, {'assets': have})
                store.write(batch, me, c)
        store.flush_hooks()
    return 200, {'updated': sum(1 for r in results if r['result'] == 'updated'), 'unchanged': sum(1 for r in results if r['result'] == 'unchanged'),
                 'notFound': sum(1 for r in results if r['result'] == 'not_found'), 'results': results}


def access_routes(store, check_changes, acct, verb, parts, q, data):
    """GET /api/v1/access lists requests for provisioning scripts; POST /api/v1/access/{id} records that access was provisioned."""
    me = acct['user_id']
    if len(parts) == 1 and verb == 'GET':
        if acct['role'] not in ('steward', 'admin'):
            raise APIError(403, 'Listing access requests needs the Steward role or higher.')
        ws = store.collections(['access', 'assets', 'users'])
        assets, users = {a['id']: a for a in ws['assets']}, {u['id']: u for u in ws['users']}
        lst = ws['access']
        if q.get('status'):
            lst = [x for x in lst if (x.get('status') or '').lower() == q['status'].lower()]
        if q.get('provisioned') in ('true', 'false'):
            want = q['provisioned'] == 'true'
            lst = [x for x in lst if bool(x.get('provisioned')) == want]
        if q.get('asset'):
            lst = [x for x in lst if x.get('assetId') == q['asset']]
        lst = sorted(lst, key=lambda x: x.get('createdAt') or '')
        off, lim = max(0, int(q.get('offset') or 0)), min(max(1, int(q.get('limit') or 100)), 500)
        return 200, {'total': len(lst), 'offset': off, 'limit': lim, 'access': [access.describe(x, assets, users) for x in lst[off:off + lim]]}
    if len(parts) == 2 and verb == 'POST':
        if set(data) - {'provisioned'} or data.get('provisioned') is not True:
            raise APIError(400, 'Send {"provisioned": true} to record that the database permission has been granted.')
        ts = now()
        with store.client_write():
            with store.lock, store.db() as c:  # read, check and write as one step
                item = (store.item_revs(c, 'access', [parts[1]]).get(parts[1]) or (0, None, None))[1]
                if not item:
                    raise APIError(404, 'No access request with that id')
                if item.get('status') != 'Approved':
                    raise APIError(400, 'Only approved access can be marked as provisioned.')
                changed = not item.get('provisioned')
                new = dict(item, provisioned=True, provisionedBy=me, provisionedAt=ts) if changed else item
                if changed:
                    asset = store.get('assets', item.get('assetId')) or {}
                    batch = {'access': {'upsert': [new]},
                             'notifications': {'upsert': [{'id': new_id('nt'), 'user': item['requester'], 'at': ts, 'read': False, 'kind': 'outcome', 'href': f'#/asset/{item.get("assetId")}/access',
                                                           'text': f'Your access to {asset.get("name") or "an asset"} is set up'}]},
                             'activity': {'upsert': [{'id': new_id('ev'), 'at': ts, 'user': me, 'assetId': item.get('assetId'), 'assetName': asset.get('name') or '',
                                                      'verb': access.GENERIC_ACCESS_VERB, 'detail': ''}]}}
                    check_changes(acct, batch, {'access': store.item_revs(c, 'access', [item['id']])})
                    store.write(batch, me, c)
            store.flush_hooks()
        ws = store.collections(['assets', 'users'])
        return 200, {'access': access.describe(new, {a['id']: a for a in ws['assets']}, {u['id']: u for u in ws['users']}), 'changed': changed}
    raise APIError(404, 'Unknown API route')
