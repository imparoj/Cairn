"""Cairn public REST API, version 1 (documented in docs/API.md).

Every route runs as the signed-in account (cookie or API token) and follows the
same role rules as the app.
"""
from store import new_id, now

SUMMARY_KEYS = ('id', 'name', 'type', 'status', 'tier', 'owner', 'steward', 'classifications', 'description', 'updatedAt')
EDITABLE = {'description', 'owner', 'steward', 'tier', 'classifications', 'attrs'}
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


def _bump(a, actor, changes):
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
                                'GET /api/v1/incidents', 'GET /api/v1/glossary']}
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

    if head != 'assets':
        raise APIError(404, 'Unknown API route')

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
        new = dict(a)
        changes = []
        for k, v in data.items():
            if k == 'tier' and v not in (None, 1, 2, 3, 4):
                raise APIError(400, 'tier must be 1, 2, 3, 4 or null')
            if k == 'classifications' and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
                raise APIError(400, 'classifications must be a list of strings')
            if k == 'attrs':
                if not isinstance(v, dict):
                    raise APIError(400, 'attrs must be an object')
                v = dict(a.get('attrs') or {}, **{str(x): str(y) for x, y in v.items()})
            if new.get(k) != v:
                changes.append({'field': k, 'from': new.get(k), 'to': v})
                new[k] = v
        if not changes:
            return 200, {'asset': a, 'changed': []}
        new['updatedAt'] = now()
        _bump(new, me, changes)
        with store.db() as c:
            cur = {'assets': store.item_revs(c, 'assets', [a['id']])}
        check_changes(acct, {'assets': {'upsert': [new]}}, cur)
        store.write({'assets': {'upsert': [new]}, 'activity': {'upsert': [{'id': new_id('ev'), 'at': new['updatedAt'], 'user': me, 'assetId': a['id'],
                     'assetName': a['name'], 'verb': 'edited', 'detail': 'via the API: ' + ', '.join(c['field'] for c in changes)}]}}, me)
        return 200, {'asset': new, 'changed': [c['field'] for c in changes]}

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
