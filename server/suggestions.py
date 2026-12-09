"""AI suggestions: changes a model proposed, waiting for a person to accept them.

Suggestions live in their own table, not in the workspace, so no sync, import or export route can write one. Only server code calls
`create()`. The only HTTP way to make one is the admin-only dev route (behind CAIRN_AI_DEV=1), which always stores model='dev'.

Accepting a suggestion applies the change the way a manual edit would be applied: the batch (asset upsert with a version entry, plus an
activity entry) goes through `check_changes` as the person who accepted, is written under the store lock, and the suggestion's status
changes on the same database connection. A suggestion whose target changed since it was made is set aside, never applied.

Python standard library only.
"""
import json
import re

import api_v1
from store import ROLES, new_id, now

FIELDS = ('description', 'classifications', 'represents')
CLASSIFICATIONS = ('PII', 'Sensitive', 'Confidential', 'Financial', 'Public')  # must equal CLASSIFICATIONS in src/10-constants.js (a test checks)
STATUSES = ('pending', 'accepted', 'rejected', 'superseded')
DESCRIPTION_MAX, RATIONALE_MAX, REASON_MAX = 5000, 1000, 500
DECIDE_MAX = 100
LIST_MAX = 200
COUNT_MAX = 500
SCAN_MAX = 2000  # rows examined when counting or listing
SUMMARY_ACTIVITY_OVER = 5  # more accepts than this in one request: one summary activity entry instead of one each
FIELD_LABEL = {'description': 'description', 'classifications': 'classification', 'represents': 'business term'}
CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


class _Stale(Exception):
    pass


# ------------------------------------------------------------------ helpers
def _rank(acct):
    return ROLES.index(acct['role'])


def _business_types(types):
    return {t['name'] for t in types if t.get('business')} or {'Business Term', 'KPI'}


def _load(store, c=None):
    """A snapshot of what suggestions need to look at."""
    def read(c):
        return {'assets': {a['id']: a for a in store.load_items(c, 'assets')}, 'relations': store.load_items(c, 'relations'), 'types': store.load_items(c, 'types')}
    if c is not None:
        return read(c)
    with store.db() as c2:
        return read(c2)


def _validate(field, value, asset, ws):
    """The normalised proposed value, or ValueError with a message for people."""
    if field not in FIELDS:
        raise ValueError(f'Suggestions can’t change “{str(field)[:40]}”')
    if field == 'description':
        if not isinstance(value, str):
            raise ValueError('A description must be text')
        v = CONTROL.sub('', value.replace('\r\n', '\n')).strip()
        if not v:
            raise ValueError('A description can’t be empty')
        if len(v) > DESCRIPTION_MAX:
            raise ValueError(f'A description can be at most {DESCRIPTION_MAX} characters')
        return v
    if field == 'classifications':
        if value not in CLASSIFICATIONS:
            raise ValueError('Choose one of: ' + ', '.join(CLASSIFICATIONS))
        return value
    if not isinstance(value, str) or value not in ws['assets']:
        raise ValueError('That business term doesn’t exist')
    if value == asset['id']:
        raise ValueError('An asset can’t represent itself')
    if ws['assets'][value].get('type') not in _business_types(ws['types']):
        raise ValueError('That asset is not a business term')
    return value


def _represents(aid, relations):
    return [r['target'] for r in relations if r.get('type') == 'represents' and r.get('source') == aid]


def _base_of(field, asset, ws):
    if field == 'description':
        return asset.get('description') or ''
    if field == 'classifications':
        return list(asset.get('classifications') or [])
    return None


def _dedupe(aid, field, value):
    return f'{aid}|{field}' if field == 'description' else f'{aid}|{field}|{value}'


def _stale_reason(field, base, value, fresh, ws):
    """Why this suggestion can no longer be applied, or None."""
    if fresh is None:
        return 'the asset was deleted'
    if field == 'description':
        if (fresh.get('description') or '') != base:
            return 'the description changed since this was suggested'
    elif field == 'classifications':
        if value in (fresh.get('classifications') or []):
            return 'already applied'
    else:
        term = ws['assets'].get(value)
        if term is None or term.get('type') not in _business_types(ws['types']):
            return 'the term no longer exists'
        if value in _represents(fresh['id'], ws['relations']):
            return 'already applied'
    return None


def _term_name(row_value, ws):
    t = ws['assets'].get(row_value)
    return t.get('name') if t else None


def _plan(row, fresh_asset, value, me, ts, ws):
    """(batch, current) for check() and store.write(). Raises _Stale when the suggestion no longer applies."""
    field = row['field']
    reason = _stale_reason(field, json.loads(row['base']), value, fresh_asset, ws)
    if reason:
        raise _Stale(reason)
    aid = fresh_asset['id']
    if field == 'represents':
        rel = {'id': new_id('rl'), 'type': 'represents', 'source': aid, 'target': value}
        return {'relations': {'upsert': [rel]}}, {'relations': {}}
    new = dict(fresh_asset)
    old = fresh_asset.get(field)
    if field == 'description':
        new['description'] = value
        change = {'field': 'description', 'from': old or '', 'to': value}
    else:
        new['classifications'] = list(fresh_asset.get('classifications') or []) + [value]
        change = {'field': 'classifications', 'from': list(old or []), 'to': new['classifications']}
    new['updatedAt'] = ts
    api_v1._bump(new, me, [change])
    new['versions'][-1]['suggestion'] = row['id']
    return {'assets': {'upsert': [new]}}, {'assets': {aid: (None, fresh_asset, None)}}


def _activity(row, fresh_asset, value, me, ts, ws):
    aid = fresh_asset['id']
    if row['field'] == 'represents':
        verb, detail = 'linked', f'to the term {_term_name(value, ws) or value} (AI suggestion)'
    else:
        verb = 'edited'
        detail = 'accepted an AI suggestion: ' + ('description' if row['field'] == 'description' else f'classification {value}')
    return {'id': new_id('ev'), 'at': ts, 'user': me, 'assetId': aid, 'assetName': fresh_asset['name'], 'verb': verb, 'detail': detail}


def _view(row, ws):
    value = json.loads(row['proposed'])
    base = json.loads(row['base'])
    asset = ws['assets'].get(row['asset_id'])
    field = row['field']
    stale = reason = None
    if row['status'] == 'pending':
        reason = _stale_reason(field, base, value, asset, ws)
        stale = bool(reason)
    current = None
    if asset is not None:
        current = asset.get('description') or '' if field == 'description' else list(asset.get('classifications') or []) if field == 'classifications' \
            else _represents(asset['id'], ws['relations'])
    return {'id': row['id'], 'assetId': row['asset_id'], 'assetName': asset.get('name') if asset else None, 'assetType': asset.get('type') if asset else None,
            'field': field, 'proposed': value, 'current': current, 'rationale': row['rationale'], 'model': row['model'], 'confidence': row['confidence'],
            'feature': row['feature'], 'createdAt': row['created_at'], 'status': row['status'], 'stale': bool(stale), 'staleReason': reason,
            'decidedBy': row['decided_by'], 'decidedAt': row['decided_at'], 'applied': json.loads(row['applied']) if row['applied'] else None,
            'reason': row['reason'], 'termName': _term_name(value, ws) if field == 'represents' else None}


# ------------------------------------------------------------------ create
def create(store, *, feature, asset_id, field, proposed, rationale='', confidence=None, model, call_id=None, created_by='system'):
    """Record a suggestion. Returns its view, or None when the asset already is as proposed."""
    with store.lock, store.db() as c:
        asset = (store.item_revs(c, 'assets', [asset_id]).get(asset_id) or (0, None, None))[1]
        if asset is None:
            raise ValueError('No asset with that id')
        ws = _load(store, c)
        value = _validate(field, proposed, asset, ws)
        if (field == 'description' and (asset.get('description') or '') == value) or (field == 'classifications' and value in (asset.get('classifications') or [])) \
                or (field == 'represents' and value in _represents(asset_id, ws['relations'])):
            return None
        key, ts = _dedupe(asset_id, field, value), now()
        c.execute("UPDATE suggestions SET status='superseded', decided_by='system', decided_at=?, reason='replaced by a newer suggestion' WHERE dedupe=? AND status='pending'", (ts, key))
        conf = None if confidence is None else max(0.0, min(1.0, float(confidence)))
        sid = new_id('sg')
        c.execute('''INSERT INTO suggestions(id, created_at, feature, created_by, call_id, model, asset_id, field, proposed, base, rationale, confidence, dedupe)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                  (sid, ts, feature, created_by, call_id, model, asset_id, field, json.dumps(value, ensure_ascii=False),
                   json.dumps(_base_of(field, asset, ws), ensure_ascii=False), str(rationale or '')[:RATIONALE_MAX], conf, key))
        row = c.execute('SELECT * FROM suggestions WHERE id=?', (sid,)).fetchone()
        return _view(dict(row), ws)


def supersede_all_pending(store, reason):
    with store.lock, store.db() as c:
        cur = c.execute("UPDATE suggestions SET status='superseded', decided_by='system', decided_at=?, reason=? WHERE status='pending'", (now(), reason[:REASON_MAX]))
        return cur.rowcount


# ------------------------------------------------------------------ visibility
def _dry_run(check, acct, row, ws):
    """True if this person could accept the suggestion now (or it is stale, which they may dismiss)."""
    value = json.loads(row['proposed'])
    fresh = ws['assets'].get(row['asset_id'])
    try:
        batch, current = _plan(row, fresh, value, acct['user_id'], now(), ws)
    except _Stale:
        return True
    return check(acct, batch, current) is None


def visible(store, check, acct, rows, ws=None):
    """Views of the rows this person may see. Pending: only if they could accept it. Decided: stewards, admins and whoever decided."""
    ws = ws or _load(store)
    out = []
    senior = _rank(acct) >= ROLES.index('steward')
    for row in rows:
        if row['status'] == 'pending':
            if not _dry_run(check, acct, row, ws):
                continue
        elif not (senior or row['decided_by'] == acct['user_id']):
            continue
        out.append(_view(row, ws))
    return out


def _select(store, status, asset=None, limit=SCAN_MAX):
    q, args = 'SELECT * FROM suggestions', []
    where = []
    if status != 'all':
        where.append('status=?')
        args.append(status)
    if asset:
        where.append('asset_id=?')
        args.append(asset)
    if where:
        q += ' WHERE ' + ' AND '.join(where)
    q += ' ORDER BY created_at DESC, id DESC LIMIT ?'
    args.append(limit)
    with store.db() as c:
        return [dict(r) for r in c.execute(q, args)]


def count_pending(store, check, acct):
    if _rank(acct) < ROLES.index('editor'):
        return 0, False
    ws = _load(store)
    n = 0
    for row in _select(store, 'pending'):
        if _dry_run(check, acct, row, ws):
            n += 1
            if n >= COUNT_MAX:
                return n, True
    return n, False


# ------------------------------------------------------------------ deciding
def _decide_one(store, check, acct, d, summary_mode):
    """One decision, in one transaction. Returns (result dict, applied field label or None)."""
    me, ts = acct['user_id'], now()
    sid = d['id']
    res = {'id': sid}
    with store.lock, store.db() as c:
        row = c.execute('SELECT * FROM suggestions WHERE id=?', (sid,)).fetchone()
        if row is None:
            return dict(res, result='not_found'), None
        row = dict(row)
        res['assetId'] = row['asset_id']
        if row['status'] != 'pending':
            return dict(res, result='already_decided'), None
        if d['action'] == 'reject':
            # Only someone who could accept it may dismiss it, so an editor can't quietly bury a steward-level suggestion.
            ws = _load(store, c)
            fresh = (store.item_revs(c, 'assets', [row['asset_id']]).get(row['asset_id']) or (0, None, None))[1]
            try:
                proposed = _validate(row['field'], json.loads(row['proposed']), fresh or {'id': row['asset_id']}, ws)
                batch, current = _plan(row, fresh, proposed, me, ts, ws)
            except (ValueError, _Stale):
                batch = None  # no longer applicable: anyone who can see it may clear it
            if batch is not None:
                err = check(acct, batch, current)
                if err:
                    return dict(res, result='denied', error=err), None
            c.execute("UPDATE suggestions SET status='rejected', decided_by=?, decided_at=?, reason=? WHERE id=? AND status='pending'", (me, ts, d.get('reason'), sid))
            return dict(res, result='rejected'), None
        edited = 'value' in d
        ws = _load(store, c)
        fresh = (store.item_revs(c, 'assets', [row['asset_id']]).get(row['asset_id']) or (0, None, None))[1]
        value = d['value'] if edited else json.loads(row['proposed'])
        try:
            value = _validate(row['field'], value, fresh or {'id': row['asset_id']}, ws)
        except ValueError as e:
            return dict(res, result='invalid', error=str(e)), None
        try:
            batch, current = _plan(row, fresh, value, me, ts, ws)
        except _Stale as s:
            c.execute("UPDATE suggestions SET status='superseded', decided_by='system', decided_at=?, reason=? WHERE id=? AND status='pending'", (ts, str(s), sid))
            return dict(res, result='stale', error=str(s)), None
        if not summary_mode:
            batch['activity'] = {'upsert': [_activity(row, fresh, value, me, ts, ws)]}
        err = check(acct, batch, current)
        if err:
            return dict(res, result='denied', error=err), None
        if row['field'] == 'description' and value == (fresh.get('description') or ''):
            c.execute("UPDATE suggestions SET status='accepted', decided_by=?, decided_at=?, applied=?, reason=? WHERE id=? AND status='pending'",
                      (me, ts, json.dumps(value, ensure_ascii=False), d.get('reason'), sid))
            return dict(res, result='unchanged'), None
        store.write(batch, me, c)
        c.execute("UPDATE suggestions SET status='accepted', decided_by=?, decided_at=?, applied=?, reason=? WHERE id=? AND status='pending'",
                  (me, ts, json.dumps(value, ensure_ascii=False), d.get('reason'), sid))
        return dict(res, result='accepted'), row['field'] + ('' if row['field'] == 'description' else f' {value}')


def decide(store, check, acct, decisions):
    """Apply accept or reject decisions, each independently. See the module notes for what accepting does."""
    me = acct['user_id']
    summary_mode = sum(1 for d in decisions if d['action'] == 'accept') > SUMMARY_ACTIVITY_OVER
    results, fields, edited_ids = [], [], set()
    with store.client_write():
        for d in decisions:
            r, label = _decide_one(store, check, acct, d, summary_mode)
            store.flush_hooks()
            results.append(r)
            if label:
                fields.append(label.split(' ')[0])
            store.audit(acct['email'], 'suggestion.' + r['result'], str(d['id'])[:80], {'asset': r.get('assetId'), 'edited': 'value' in d})
        n = sum(1 for r in results if r['result'] == 'accepted')
        if summary_mode and n:
            ev = {'id': new_id('ev'), 'at': now(), 'user': me, 'assetId': None, 'assetName': '', 'verb': 'bulk updated',
                  'detail': f'{n} asset{"" if n == 1 else "s"}: accepted AI suggestions ({", ".join(sorted(set(fields)))})'}
            batch = {'activity': {'upsert': [ev]}}
            if check(acct, batch, {}) is None:
                store.write(batch, me)
    return results


# ------------------------------------------------------------------ routes
def _int(q, name, default, lo, hi):
    raw = q.get(name)
    if raw in (None, ''):
        return default
    try:
        n = int(raw)
    except ValueError:
        raise ValueError(f'“{name}” must be a whole number')
    return max(lo, min(hi, n))


def handle(store, check, acct, verb, parts, q, data, dev=False):
    """/api/suggestions/*. Returns (status, body)."""
    rank = _rank(acct)
    editor = rank >= ROLES.index('editor')
    route = (verb, tuple(parts))
    if route == ('GET', ('count',)):
        n, capped = count_pending(store, check, acct)
        return 200, {'pending': n, 'capped': capped}
    if route == ('POST', ('dev',)) and not dev:
        return 404, {'error': 'Unknown API route'}
    if not editor:
        return 403, {'error': 'Suggestions need the Editor role or higher.'}
    if route == ('GET', ()):
        status = q.get('status') or 'pending'
        if status != 'all' and status not in STATUSES:
            return 400, {'error': 'status must be pending, accepted, rejected, superseded or all'}
        try:
            limit, offset = _int(q, 'limit', 50, 1, LIST_MAX), _int(q, 'offset', 0, 0, 10 ** 9)
        except ValueError as e:
            return 400, {'error': str(e)}
        rows = visible(store, check, acct, _select(store, status, q.get('asset') or None))
        return 200, {'total': len(rows), 'offset': offset, 'limit': limit, 'suggestions': rows[offset:offset + limit]}
    if route == ('POST', ('decide',)):
        ds = data.get('decisions')
        if not isinstance(ds, list) or not ds or len(ds) > DECIDE_MAX:
            return 400, {'error': f'Send between 1 and {DECIDE_MAX} decisions'}
        clean = []
        for d in ds:
            if not isinstance(d, dict) or not isinstance(d.get('id'), str):
                return 400, {'error': 'Each decision needs the id of a suggestion'}
            if d.get('action') not in ('accept', 'reject'):
                return 400, {'error': 'action must be accept or reject'}
            if 'reason' in d and d['reason'] is not None and not (isinstance(d['reason'], str) and len(d['reason']) <= REASON_MAX):
                return 400, {'error': f'reason must be text of at most {REASON_MAX} characters'}
            item = {'id': d['id'], 'action': d['action']}
            if d.get('reason'):
                item['reason'] = d['reason']
            if 'value' in d and d['action'] == 'accept':
                item['value'] = d['value']
            clean.append(item)
        results = decide(store, check, acct, clean)
        tally = lambda k: sum(1 for r in results if r['result'] == k)
        return 200, {'results': results, 'accepted': tally('accepted') + tally('unchanged'), 'rejected': tally('rejected'), 'stale': tally('stale'),
                     'denied': tally('denied'), 'rev': store.rev()}
    if route == ('POST', ('dev',)):
        if rank < ROLES.index('admin'):
            return 403, {'error': 'Test suggestions need the Admin role.'}
        try:
            conf = data.get('confidence')
            if conf is not None and (isinstance(conf, bool) or not isinstance(conf, (int, float))):
                raise ValueError('confidence must be a number')
            if not isinstance(data.get('assetId'), str):
                raise ValueError('Send the id of an asset')
            v = create(store, feature='dev', asset_id=data['assetId'], field=data.get('field'), proposed=data.get('proposed'),
                       rationale=data.get('rationale') if isinstance(data.get('rationale'), str) else '', confidence=conf, model='dev', created_by=acct['user_id'])
        except ValueError as e:
            return 400, {'error': str(e)}
        if v is None:
            return 200, {'suggestion': None, 'note': 'Already so'}
        store.audit(acct['email'], 'suggestion.dev_create', v['id'], {'asset': v['assetId'], 'field': v['field']})
        return 201, {'suggestion': v}
    return 404, {'error': 'Unknown API route'}
