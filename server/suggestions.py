"""AI suggestions: changes a model proposed, waiting for a person to accept them.

Suggestions live in their own table, not in the workspace, so no sync, import or export route can write one. Only server code calls
`create()`. The only HTTP way to make one is the admin-only dev route (behind CAIRN_AI_DEV=1), which always stores model='dev'.

Accepting a suggestion applies the change the way a manual edit would be applied: the batch (asset upsert with a version entry, plus an
activity entry) goes through `check_changes` as the person who accepted, is written under the store lock, and the suggestion's status
changes on the same database connection. A suggestion whose target changed since it was made is set aside, never applied.

Python standard library only.
"""
import json
import math
import re
import threading
from datetime import datetime, timedelta, timezone

import ai
import api_v1
import sources
import validate
from store import ROLES, new_id, now

FIELDS = ('description', 'classifications', 'represents', 'rule')
CLASSIFICATIONS = ('PII', 'Sensitive', 'Confidential', 'Financial', 'Public')  # must equal CLASSIFICATIONS in src/10-constants.js (a test checks)
DIMENSIONS = ('Completeness', 'Validity', 'Uniqueness', 'Timeliness', 'Consistency', 'Accuracy')  # must equal DIMENSIONS in src/10-constants.js (a test checks)
RULE_KINDS = ('not_null', 'unique', 'regex', 'range', 'allowed', 'freshness', 'row_count')  # never 'sql'
RULE_NAME_MAX, RULE_PATTERN_MAX, RULE_VALUES_MAX, RULE_VALUE_MAX = 120, 200, 50, 64
REJECT_MEMORY_DAYS = 30  # description drafts only
RANGE_BOUND = re.compile(r'^-?\d+(\.\d+)?\Z|^\d{4}-\d{2}-\d{2}\Z|^today(?:[+-]\d{1,4}[dy])?\Z')  # \Z: no trailing newline
TRIVIAL_PATTERNS = ('.*', '.+', '^.*$')
STATUSES = ('pending', 'accepted', 'rejected', 'superseded')
DESCRIPTION_MAX, RATIONALE_MAX, REASON_MAX = 5000, 1000, 500
DECIDE_MAX = 100
LIST_MAX = 200
COUNT_MAX = 500
SCAN_MAX = 2000  # rows examined when counting or listing
COUNT_CACHE_MAX = 512  # remembered counts (person, role, feature); the badge asks every few seconds
SUMMARY_ACTIVITY_OVER = 5  # more accepts than this in one request: one summary activity entry instead of one each
FIELD_LABEL = {'description': 'description', 'classifications': 'classification', 'represents': 'business term', 'rule': 'quality rule'}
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
        return {'assets': {a['id']: a for a in store.load_items(c, 'assets')}, 'relations': store.load_items(c, 'relations'), 'types': store.load_items(c, 'types'),
                'rules': store.load_items(c, 'rules')}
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
    if field == 'rule':
        return _validate_rule(value, asset, ws)
    if not isinstance(value, str) or value not in ws['assets']:
        raise ValueError('That business term doesn’t exist')
    if value == asset['id']:
        raise ValueError('An asset can’t represent itself')
    if ws['assets'][value].get('type') not in _business_types(ws['types']):
        raise ValueError('That asset is not a business term')
    return value


def _finite(v):
    return validate.is_num(v)


def _contained_columns(aid, ws):
    """The column names (source.column) of the columns a table contains."""
    out = set()
    for r in ws['relations']:
        if r.get('type') == 'contains' and r.get('source') == aid:
            col = ((ws['assets'].get(r.get('target')) or {}).get('source') or {}).get('column')
            if col:
                out.add(col)
    return out


def _validate_rule(value, asset, ws):
    """The normalised rule {name, dimension, threshold, check}, or ValueError. Only these kinds, only these keys: nothing else is copied."""
    if not isinstance(value, dict):
        raise ValueError('A rule suggestion must be an object')
    name = value.get('name')
    if not isinstance(name, str):
        raise ValueError('A rule needs a name')
    name = re.sub(r'\s+', ' ', CONTROL.sub('', name)).strip()
    if not 1 <= len(name) <= RULE_NAME_MAX:
        raise ValueError(f'A rule’s name must be 1 to {RULE_NAME_MAX} characters')
    if value.get('dimension') not in DIMENSIONS:
        raise ValueError('Choose a dimension: ' + ', '.join(DIMENSIONS))
    th = value.get('threshold')
    if not _finite(th) or not 50 <= th <= 100:
        raise ValueError('The pass threshold must be a number from 50 to 100')
    if isinstance(th, float) and th.is_integer():
        th = int(th)
    chk = value.get('check')
    if not isinstance(chk, dict):
        raise ValueError('A rule needs a check')
    kind = chk.get('kind')
    if kind == 'sql':
        raise ValueError('Suggested rules can’t use custom SQL')
    if kind not in RULE_KINDS:
        raise ValueError('Choose a check kind: ' + ', '.join(RULE_KINDS))
    typ = asset.get('type') if isinstance(asset, dict) else None
    if typ is not None:  # a deleted asset is reported as stale, not invalid
        if not (asset.get('source') or {}).get('conn'):
            raise ValueError('Rule ideas need an asset scanned from a connected source')
        if typ == 'Column':
            if kind == 'row_count':
                raise ValueError('A row count check belongs on a table, not a column')
            if chk.get('column') is not None:
                raise ValueError('A rule on a column checks that column; leave “column” out')
        elif typ == 'Table':
            if kind not in ('row_count', 'freshness'):
                raise ValueError('A table can only have row count and freshness checks')
        else:
            raise ValueError('Rules can only be suggested for columns and tables')
    out = {'kind': kind}
    if kind == 'regex':
        pat = chk.get('pattern')
        if not isinstance(pat, str) or not 1 <= len(pat) <= RULE_PATTERN_MAX:
            raise ValueError(f'A pattern must be 1 to {RULE_PATTERN_MAX} characters')
        try:
            re.compile(pat)
        except re.error:
            raise ValueError('That pattern is not a valid regular expression')
        if sources.risky_pattern(pat):
            raise ValueError('That pattern could take too long to run (a repeat inside a repeat, or many open-ended repeats)')
        if pat in TRIVIAL_PATTERNS:
            raise ValueError('That pattern matches everything')
        out['pattern'] = pat
    elif kind == 'range':
        for k in ('min', 'max'):
            v = chk.get(k)
            if v is None:
                continue
            if not (_finite(v) or (isinstance(v, str) and RANGE_BOUND.match(v))):
                raise ValueError(f'A range’s {k} must be a number, a date like 2020-01-31, or today, today-7d, today+1y')
            out[k] = v
        if 'min' not in out and 'max' not in out:
            raise ValueError('A range needs a minimum or a maximum')
    elif kind == 'allowed':
        vals = chk.get('values')
        if isinstance(vals, str):  # the stored form is one comma-separated string; an edited rule may come back that way
            vals = [x.strip() for x in vals.split(',')]
        if not isinstance(vals, list) or not 1 <= len(vals) <= RULE_VALUES_MAX:
            raise ValueError(f'Give 1 to {RULE_VALUES_MAX} allowed values')
        clean = []
        for v in vals:
            if not isinstance(v, str):
                raise ValueError('Allowed values must be text')
            v = CONTROL.sub('', v).strip()
            if not 1 <= len(v) <= RULE_VALUE_MAX or ',' in v:
                raise ValueError(f'Each allowed value must be 1 to {RULE_VALUE_MAX} characters with no comma')
            clean.append(v)
        if len(set(clean)) != len(clean):
            raise ValueError('Allowed values must be different from each other')
        out['values'] = ', '.join(clean)
    elif kind == 'freshness':
        hours = chk.get('hours')
        if not _finite(hours) or not 1 <= hours <= 8760:
            raise ValueError('Freshness hours must be a number from 1 to 8760')
        out['hours'] = int(hours) if float(hours).is_integer() else hours
        col = chk.get('column')
        if typ == 'Table' and col is not None:
            if not isinstance(col, str) or col not in _contained_columns(asset['id'], ws):
                raise ValueError('The freshness column must be a column of this table')
            out['column'] = col
    elif kind == 'row_count':
        n = chk.get('min_rows', chk.get('min'))
        if not _finite(n) or not float(n).is_integer() or not 1 <= n <= 10 ** 12:
            raise ValueError('The minimum row count must be a whole number from 1 to 1,000,000,000,000')
        out['min'] = int(n)
    return {'name': name, 'dimension': value['dimension'], 'threshold': th, 'check': out}


def _rule_kinds(aid, ws):
    return sorted({(r.get('check') or {}).get('kind') for r in ws['rules'] if r.get('assetId') == aid and (r.get('check') or {}).get('kind')})


def rule_summary(p):
    """A plain-text line for a proposed rule, built here so the page never builds it from parts. No HTML."""
    c = p.get('check') or {}
    k = c.get('kind')
    if k == 'regex':
        what = f'regex {c.get("pattern")}'
    elif k == 'range':
        what = 'range ' + ' '.join(f'{x} {c[x]}' for x in ('min', 'max') if c.get(x) is not None)
    elif k == 'allowed':
        what = 'allowed ' + str(c.get('values'))
    elif k == 'freshness':
        what = f'freshness within {c.get("hours")} h' + (f' on {c["column"]}' if c.get('column') else '')
    elif k == 'row_count':
        what = f'at least {c.get("min")} rows'
    else:
        what = str(k).replace('_', ' ')
    return f'{what} · threshold {p.get("threshold")}% · {p.get("dimension")}'


def _represents(aid, relations):
    return [r['target'] for r in relations if r.get('type') == 'represents' and r.get('source') == aid]


def _base_of(field, asset, ws):
    if field == 'description':
        return asset.get('description') or ''
    if field == 'classifications':
        return list(asset.get('classifications') or [])
    if field == 'rule':
        return _rule_kinds(asset['id'], ws)
    return None


def _dedupe(aid, field, value):
    if field == 'rule':
        return f'{aid}|rule|{value["check"]["kind"]}'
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
    elif field == 'rule':
        if value['check']['kind'] in _rule_kinds(fresh['id'], ws):
            return 'already applied'
        if not (fresh.get('source') or {}).get('conn'):
            return 'the asset is no longer linked to a source'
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


def _plan(row, fresh_asset, value, me, ts, ws, ignore_stale=False):
    """(batch, current) for check() and store.write(). Raises _Stale when the suggestion no longer applies (unless ignore_stale, which
    only asks what the change would be, for deciding who may see it)."""
    field = row['field']
    reason = None if ignore_stale else _stale_reason(field, json.loads(row['base']), value, fresh_asset, ws)
    if reason:
        raise _Stale(reason)
    aid = fresh_asset['id']
    if field == 'rule':
        rule = {'id': new_id('q'), 'name': value['name'], 'assetId': aid, 'dimension': value['dimension'], 'threshold': value['threshold'], 'expr': '',
                'results': [], 'check': value['check'], 'suggestion': row['id']}
        return {'rules': {'upsert': [rule]}}, {'rules': {}}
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
    if row['field'] == 'rule':
        verb, detail = 'added a quality rule to', f'{value["name"]} (AI suggestion)'
    elif row['field'] == 'represents':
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
        if field == 'rule':
            current = [{'name': r.get('name'), 'kind': (r.get('check') or {}).get('kind')} for r in ws['rules'] if r.get('assetId') == asset['id']]
        else:
            current = asset.get('description') or '' if field == 'description' else list(asset.get('classifications') or []) if field == 'classifications' \
                else _represents(asset['id'], ws['relations'])
    return {'id': row['id'], 'assetId': row['asset_id'], 'assetName': asset.get('name') if asset else None, 'assetType': asset.get('type') if asset else None,
            'field': field, 'proposed': value, 'current': current, 'rationale': row['rationale'], 'model': row['model'], 'confidence': row['confidence'],
            'feature': row['feature'], 'createdAt': row['created_at'], 'status': row['status'], 'stale': bool(stale), 'staleReason': reason,
            'decidedBy': row['decided_by'], 'decidedAt': row['decided_at'], 'applied': json.loads(row['applied']) if row['applied'] else None,
            'reason': row['reason'], 'termName': _term_name(value, ws) if field == 'represents' else None,
            'ruleSummary': rule_summary(value) if field == 'rule' else None}


# ------------------------------------------------------------------ create
def _same(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def _already_so(field, asset, value, ws):
    if field == 'description':
        return (asset.get('description') or '') == value
    if field == 'classifications':
        return value in (asset.get('classifications') or [])
    if field == 'rule':
        return value['check']['kind'] in _rule_kinds(asset['id'], ws)
    return value in _represents(asset['id'], ws['relations'])


def _create(store, c, feature, asset_id, field, proposed, rationale, confidence, model, call_id, created_by, ws, respect_rejections):
    asset = (store.item_revs(c, 'assets', [asset_id]).get(asset_id) or (0, None, None))[1]
    if asset is None:
        raise ValueError('No asset with that id')
    ws = ws or _load(store, c)
    if asset_id not in ws['assets']:  # a snapshot taken before the asset existed
        ws = dict(ws, assets=dict(ws['assets'], **{asset_id: asset}))
    value = _validate(field, proposed, asset, ws)
    if _already_so(field, asset, value, ws):
        return None
    key, ts = _dedupe(asset_id, field, value), now()
    base = _base_of(field, asset, ws)
    # an identical proposal is already waiting, or a person already turned this one down: change nothing (P1-D10)
    for r in c.execute("SELECT proposed, base, status, created_at FROM suggestions WHERE dedupe=? AND status IN ('pending','rejected')", (key,)):
        same_value = _same(json.loads(r['proposed']), value)
        if r['status'] == 'pending' and same_value:
            return None
        if r['status'] == 'rejected' and respect_rejections:
            if field == 'description':
                cutoff = (datetime.now(timezone.utc) - timedelta(days=REJECT_MEMORY_DAYS)).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
                if _same(json.loads(r['base']), base) and r['created_at'] >= cutoff:
                    return None
            elif same_value:
                return None
    c.execute("UPDATE suggestions SET status='superseded', decided_by='system', decided_at=?, reason='replaced by a newer suggestion' WHERE dedupe=? AND status='pending'", (ts, key))
    conf = None if confidence is None else max(0.0, min(1.0, float(confidence)))
    sid = new_id('sg')
    c.execute('''INSERT INTO suggestions(id, created_at, feature, created_by, call_id, model, asset_id, field, proposed, base, rationale, confidence, dedupe)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
              (sid, ts, feature, created_by, call_id, model, asset_id, field, json.dumps(value, ensure_ascii=False),
               json.dumps(base, ensure_ascii=False), str(rationale or '')[:RATIONALE_MAX], conf, key))
    row = c.execute('SELECT * FROM suggestions WHERE id=?', (sid,)).fetchone()
    return _view(dict(row), ws)


def create(store, *, feature, asset_id, field, proposed, rationale='', confidence=None, model, call_id=None, created_by='system', c=None, ws=None,
           respect_rejections=True):
    """Record a suggestion. Returns its view, or None when nothing was written: the asset already is as proposed, an identical proposal is
    pending, or a person already rejected it. `c`: the caller holds store.lock and the insert joins its transaction. `ws`: a snapshot to
    use instead of loading one (the asset itself is still read fresh)."""
    args = (feature, asset_id, field, proposed, rationale, confidence, model, call_id, created_by, ws, respect_rejections)
    if c is not None:
        return _create(store, c, *args)
    with store.lock, store.db() as c2:
        return _create(store, c2, *args)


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
        if row['field'] != 'rule' or fresh is None:
            return True
        # A stale rule idea still shows its pattern, range or list of values. Show it only to someone who could add that rule, so a
        # value check on personal data stays hidden from editors once it is stale, as it was while pending.
        batch, current = _plan(row, fresh, value, acct['user_id'], now(), ws, ignore_stale=True)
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


def _select(store, status, asset=None, feature=None, limit=SCAN_MAX):
    q, args = 'SELECT * FROM suggestions', []
    where = []
    if status != 'all':
        where.append('status=?')
        args.append(status)
    if asset:
        where.append('asset_id=?')
        args.append(asset)
    if feature:
        where.append('feature=?')
        args.append(feature)
    if where:
        q += ' WHERE ' + ' AND '.join(where)
    q += ' ORDER BY created_at DESC, id DESC LIMIT ?'
    args.append(limit)
    with store.db() as c:
        return [dict(r) for r in c.execute(q, args)]


def _version(c):
    total, pending = c.execute("SELECT COUNT(*), COALESCE(SUM(status = 'pending'), 0) FROM suggestions").fetchone()
    return f'{total}.{pending}'


def version(store):
    """A cheap stamp that changes whenever a suggestion is made or decided: (all rows, pending rows). Rows are only ever added and a
    pending row only ever leaves pending, so the pair never comes back to an earlier value. The page's poll compares it."""
    with store.db() as c:
        return _version(c)


_COUNT_LOCK = threading.Lock()


def count_pending(store, check, acct, feature=None):
    """(pending suggestions this person could decide, capped). Remembered per person, role and feature until a suggestion or the
    workspace changes, so asking again is one small query, not a dry run over every row."""
    if _rank(acct) < ROLES.index('editor'):
        return 0, False
    with store.db() as c:
        stamp = (store.rev(c), _version(c))  # read before the rows: an answer is never older than the stamp it is kept under
    key = (acct['user_id'], acct['role'], feature, check)
    with _COUNT_LOCK:
        cache = store.__dict__.setdefault('_suggestion_counts', {})
        hit = cache.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    out = _count_pending(store, check, acct, feature)
    with _COUNT_LOCK:
        if len(cache) >= COUNT_CACHE_MAX:
            cache.clear()
        cache[key] = (stamp, out)
    return out


def _count_pending(store, check, acct, feature):
    ws = _load(store)
    n = 0
    for row in _select(store, 'pending', feature=feature):
        if _dry_run(check, acct, row, ws):
            n += 1
            if n >= COUNT_MAX:
                return n, True
    return n, False


# ------------------------------------------------------------------ deciding
def _snapshot(store, c, snap):
    """The workspace snapshot for one decision of a bulk decide: loaded once, and loaded again only when someone else wrote in between
    (this request's own writes are folded in by _fold)."""
    rev = store.rev(c)
    if snap.get('ws') is None or snap.get('rev') != rev:
        snap['ws'], snap['rev'] = _load(store, c), rev
    return snap['ws']


def _fold(snap, batch, rev):
    """Bring the snapshot up to date with a batch this request just wrote: only the items it changed."""
    ws = snap['ws']
    for a in (batch.get('assets') or {}).get('upsert', []):
        ws['assets'][a['id']] = a
    for coll in ('relations', 'rules'):
        ups = (batch.get(coll) or {}).get('upsert', [])
        if ups:
            ids = {x['id'] for x in ups}
            ws[coll] = [x for x in ws[coll] if x.get('id') not in ids] + list(ups)
    snap['rev'] = rev


def _decide_one(store, check, acct, d, summary_mode, snap=None):
    """One decision, in one transaction. Returns (result dict, applied field label or None)."""
    snap = {} if snap is None else snap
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
            ws = _snapshot(store, c, snap)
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
        ws = _snapshot(store, c, snap)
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
        _fold(snap, batch, store.write(batch, me, c))
        c.execute("UPDATE suggestions SET status='accepted', decided_by=?, decided_at=?, applied=?, reason=? WHERE id=? AND status='pending'",
                  (me, ts, json.dumps(value, ensure_ascii=False), d.get('reason'), sid))
        return dict(res, result='accepted'), row['field'] + ('' if row['field'] in ('description', 'rule') else f' {value}')


def decide(store, check, acct, decisions):
    """Apply accept or reject decisions, each independently. See the module notes for what accepting does."""
    me = acct['user_id']
    summary_mode = sum(1 for d in decisions if d['action'] == 'accept') > SUMMARY_ACTIVITY_OVER
    results, fields, edited_ids = [], [], set()
    snap = {}  # one workspace snapshot for the whole request, refreshed only where this request changed it
    with store.client_write():
        for d in decisions:
            r, label = _decide_one(store, check, acct, d, summary_mode, snap)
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
    feature = q.get('feature') or None
    if feature is not None and feature not in ai.FEATURES and feature != 'dev':
        return 400, {'error': 'feature must be one of: ' + ', '.join(list(ai.FEATURES) + ['dev'])}
    if route == ('GET', ('count',)):
        n, capped = count_pending(store, check, acct, feature)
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
        rows = visible(store, check, acct, _select(store, status, q.get('asset') or None, feature))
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
                       rationale=data.get('rationale') if isinstance(data.get('rationale'), str) else '', confidence=conf, model='dev', created_by=acct['user_id'],
                       respect_rejections=False)
        except ValueError as e:
            return 400, {'error': str(e)}
        if v is None:
            return 200, {'suggestion': None, 'note': 'Already so'}
        store.audit(acct['email'], 'suggestion.dev_create', v['id'], {'asset': v['assetId'], 'field': v['field']})
        return 201, {'suggestion': v}
    return 404, {'error': 'Unknown API route'}
