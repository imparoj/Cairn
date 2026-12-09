"""Cairn AI evals. Never part of CI: a model run needs a real Anthropic credential and costs money.

  python3 evals/run.py [--set ask|pii|descriptions|glossary|rules|all] [--max-usd 2] [--baseline] [--batch] [--wait-min 90] [--out evals/results]

--baseline scores the offline heuristics only (no model calls, works with CAIRN_AI_OFFLINE=1).
--batch sends labels, descriptions and term links as one Message Batches job through ai_jobs and waits for it (rules are always run
one at a time, as in the product). Without it, every request is a normal call. Both modes are recorded, so the 50% price can be checked.

The workspace is seed.json plus a scan of the three demo sources, so there are real harvested columns. Asset references in the data files are
names; a name that doesn't resolve stops the run. Hold-outs keep the answer from the model: for `pii` every classification is cleared, for
`descriptions` each case asset's description is emptied, for `glossary` each case's `represents` link is removed.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
import ai  # noqa: E402
import ai_features  # noqa: E402
import ai_jobs  # noqa: E402
import assistant  # noqa: E402
import sources  # noqa: E402
import suggestions  # noqa: E402
from store import Store  # noqa: E402

DATA = os.path.join(ROOT, 'evals', 'data')
FILES = {'ask': 'ask.jsonl', 'pii': 'pii_columns.jsonl', 'descriptions': 'descriptions.jsonl', 'glossary': 'glossary_links.jsonl', 'rules': 'rules.jsonl'}
DOTTED = re.compile(r'[a-z_]+\.[a-z_]+(\.[a-z_]+)?')
ACTOR = {'user_id': 'u1', 'email': 'eval@localhost'}
# Keep in step with server.DEMO_CONNECTIONS (server.py is not imported here: importing it would start its globals).
DEMO_CONNECTIONS = [
    {'id': 'cn_crm', 'name': 'crm_prod', 'kind': 'sqlite', 'config': {'path': 'demo/crm_prod.db', 'databaseName': 'crm_prod'}},
    {'id': 'cn_edw', 'name': 'edw', 'kind': 'sqlite', 'config': {'path': 'demo/edw.db', 'databaseName': 'edw', 'modelsDir': 'demo/models'}},
    {'id': 'cn_mkt', 'name': 'marketing_exports', 'kind': 'csv', 'config': {'path': 'demo/csv', 'databaseName': 'marketing_exports'}},
]
LOOKS = assistant.LOOKS_SENSITIVE
GLOSSARY_BASELINE_MIN = 0.34


def load(name):
    with open(os.path.join(DATA, FILES[name]), encoding='utf-8') as f:
        return [json.loads(x) for x in f if x.strip()]


class Catalog:
    def __init__(self, store):
        self.assets = store.collections(['assets'])['assets']
        self.by_name = {a['name']: a for a in self.assets}
        self.by_id = {a['id']: a for a in self.assets}
        self.names = set(self.by_name)

    def ref(self, name):
        if name not in self.by_name:
            raise SystemExit(f'Eval data refers to “{name}”, which is not in seed.json or the scanned demo sources')
        return self.by_name[name]


def build_workspace(path, cap, holdout=None, cases=None):
    """A store holding seed.json plus the scanned demo sources, with the set's hold-outs applied."""
    sys.path.insert(0, os.path.join(ROOT, 'demo'))
    import build_demo  # noqa: E402
    build_demo.ensure()  # the demo databases are generated, not committed
    store = Store(path)
    with open(os.path.join(ROOT, 'seed.json'), encoding='utf-8') as f:
        store.replace_workspace(json.load(f), 'u1')
    for conn in DEMO_CONNECTIONS:
        sources.scan(store, dict(conn, owner='u1', database_asset=None, last_scan=None), ROOT, 'u1')
    cat = Catalog(store)
    for c in cases or []:  # a name that doesn't resolve stops the run
        cat.ref(c['asset'])
    if holdout == 'pii':
        ups = [dict(a, classifications=[]) for a in cat.assets if a.get('classifications')]
        store.write({'assets': {'upsert': ups}}, 'u1')
    elif holdout == 'descriptions':
        store.write({'assets': {'upsert': [dict(cat.ref(c['asset']), description='') for c in cases]}}, 'u1')
    elif holdout == 'glossary':
        rel = store.collections(['relations'])['relations']
        gone = {cat.ref(c['asset'])['id'] for c in cases}
        store.write({'relations': {'delete': [r['id'] for r in rel if r['type'] == 'represents' and r['source'] in gone]}}, 'u1')
    ai.save_settings(store, {'enabled': 'on', 'monthlyCapUsd': cap, 'features': {'rules': {'enabled': True}}}, 'eval@localhost')
    return store, Catalog(store)


# ------------------------------------------------------------------ ask (unchanged from Phase 0)
def run_ask(store, cat, baseline, opts):
    cases, detail = load('ask'), []
    for c in cases:
        e = c['expect']
        asset = cat.ref(e['asset'])
        r = assistant.answer(store, c['question'], use_model=not baseline, user_id='u1', role='admin', actor=ACTOR)
        text = r['answer'] or ''
        low = text.lower()
        checks = {'intent': r['intent'] == e['intent'], 'asset': r['asset'] == asset['id'],
                  'risk': e.get('risk') is None or (r.get('facts') or {}).get('risk') == e['risk'],
                  'mentions': all(m.lower() in low for m in e.get('mustMention', [])),
                  'avoids': not any(m.lower() in low for m in e.get('mustNotMention', [])),
                  'grounded': all(m.group(0) in cat.names or any(n.startswith(m.group(0)) for n in cat.names) for m in DOTTED.finditer(text)),
                  'modelAnswered': baseline or r['source'] != 'cairn'}
        detail.append({'id': c['id'], 'checks': checks, 'passed': all(checks.values()), 'source': r['source'], 'note': r.get('note')})
    return {'cases': len(cases), 'score': sum(d['passed'] for d in detail) / len(cases), 'detail': detail}


# ------------------------------------------------------------------ the model path: production's own builders and readers
def model_proposals(store, cat, feature, asset_ids, opts):
    """Run `feature` on these assets exactly as production does and return (entries, info). Entries are what apply_output would store
    (suggestion dicts, plus skipped and invalid markers). With --batch the requests go as one job through ai_jobs."""
    if opts.batch and feature != 'rules':
        return _via_batch(store, cat, feature, asset_ids, opts)
    eff = ai.effective(store)
    entries, info = [], {'mode': 'sync', 'calls': 0, 'failed': {}}
    for req in ai_features.build_requests(store, feature, asset_ids, eff, batch=False, cat=ai_features.Cat(store)):
        p = req.prepared
        r = ai.complete(store, feature=feature, actor=ACTOR, system=req.system, messages=p.params['messages'], cached_context=req.cached_context,
                        output_schema=ai_features.SCHEMAS[feature], asset_ids=req.asset_ids, samples_included=p.samples_included)
        info['calls'] += 1
        if not r.ok:
            info['failed'][r.outcome] = info['failed'].get(r.outcome, 0) + 1
            if r.outcome in ('cap_reached', 'unavailable', 'disabled'):
                break
            continue
        ai_features.apply_output(store, feature, r.data, req.refs, req.asset_ids, model=r.model, call_id=r.call_id, created_by='u1', sink=entries)
    return entries, info


def _via_batch(store, cat, feature, asset_ids, opts):
    ids = list(dict.fromkeys(asset_ids))
    code, body = ai_jobs.start(store, lambda *a: None, dict(ACTOR, role='admin', id='eval'), feature, {'assetIds': ids})
    if code != 202:
        raise SystemExit(f'The batch did not start: {body.get("note") or body.get("error")}')
    jid, deadline = body['job']['id'], time.time() + opts.wait_min * 60
    while True:
        job = ai_jobs.poll_one(store, jid)
        if job['status'] not in ai.OPEN_JOB_STATES:
            break
        if time.time() > deadline:
            raise SystemExit(f'Batch {jid} was still running after {opts.wait_min} minutes; it keeps running, so check it in Settings → AI')
        time.sleep(30)
    with store.db() as c:
        rows = [dict(r) for r in c.execute('SELECT * FROM suggestions WHERE created_by = ?', (ACTOR['user_id'],))]
    entries = [{'assetId': r['asset_id'], 'field': r['field'], 'proposed': json.loads(r['proposed']), 'confidence': r['confidence'], 'rationale': r['rationale']} for r in rows]
    entries += [{'invalid': 'rejected'}] * job['invalid']
    return entries, {'mode': 'batch', 'status': job['status'], 'requests': job['requests'], 'counts': json.loads(job['counts'] or '{}')}


# ------------------------------------------------------------------ pii
def _binary(labels):
    return bool(set(labels) & {'PII', 'Sensitive'})


def _prf(tp, fp, fn):
    prec, rec = (tp / (tp + fp) if tp + fp else 0.0), (tp / (tp + fn) if tp + fn else 0.0)
    return round(prec, 3), round(rec, 3), round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0


def run_pii(store, cat, baseline, opts):
    cases = load('pii')
    ids = {c['id']: cat.ref(c['asset'])['id'] for c in cases}
    if baseline:
        got = {c['id']: ({'PII'} if LOOKS.search(c['asset']) or (cat.ref(c['asset']).get('live') or {}).get('detected') else set()) for c in cases}
        info, conf, invalid_rate = {'mode': 'baseline'}, {}, None
    else:
        entries, info = model_proposals(store, cat, 'classify', list(ids.values()), opts)
        by_asset, conf = {}, {}
        for e in entries:
            if e.get('field') == 'classifications':
                by_asset.setdefault(e['assetId'], set()).add(e['proposed'])
                conf[e['assetId']] = e['confidence']
        n_inv = sum(1 for e in entries if 'invalid' in e)
        invalid_rate = round(n_inv / max(1, n_inv + len(by_asset) + sum(1 for e in entries if 'skipped' in e)), 3)
        got = {cid: by_asset.get(aid, set()) for cid, aid in ids.items()}
    tp = fp = fn = exact = 0
    detail, wrong_conf = [], []
    for c in cases:
        want, have = set(c['labels']), got[c['id']]
        tp, fp, fn = tp + (_binary(want) and _binary(have)), fp + (_binary(have) and not _binary(want)), fn + (_binary(want) and not _binary(have))
        exact += have == want
        if have != want and ids[c['id']] in conf:
            wrong_conf.append(conf[ids[c['id']]])
        detail.append({'id': c['id'], 'asset': c['asset'], 'want': sorted(want), 'got': sorted(have)})
    prec, rec, f1 = _prf(tp, fp, fn)
    out = {'cases': len(cases), 'score': f1, 'precision': prec, 'recall': rec, 'info': info, 'detail': detail}
    if not baseline:
        out.update(exactLabelAccuracy=round(exact / len(cases), 3), invalidRate=invalid_rate,
                   meanConfidenceWhenWrong=round(sum(wrong_conf) / len(wrong_conf), 3) if wrong_conf else None)
    return out


# ------------------------------------------------------------------ descriptions
def run_descriptions(store, cat, baseline, opts):
    cases = load('descriptions')
    if baseline:
        return {'cases': len(cases), 'score': None, 'note': 'no offline baseline'}
    ids = {c['id']: cat.ref(c['asset'])['id'] for c in cases}
    entries, info = model_proposals(store, cat, 'describe', list(ids.values()), opts)
    made = {e['assetId']: e for e in entries if e.get('field') == 'description'}
    insufficient = sum(1 for e in entries if e.get('skipped') in ('insufficient', 'low_confidence'))
    detail = []
    for c in cases:
        a = cat.by_id[ids[c['id']]]
        text = (made.get(a['id']) or {}).get('proposed') or ''
        low = text.lower()
        checks = {'produced': bool(text), 'mentions': bool(text) and all(m.lower() in low for m in c['mustMention']), 'length': len(text.split()) <= c['maxWords'],
                  'grounded': all(m.group(0) in cat.names or any(n.startswith(m.group(0)) for n in cat.names) for m in DOTTED.finditer(text)),
                  'noSamples': not any(len(str(v)) >= 4 and str(v) in text for v in (a.get('live') or {}).get('samples') or [])}
        detail.append({'id': c['id'], 'asset': c['asset'], 'checks': checks, 'passed': all(checks.values())})
    return {'cases': len(cases), 'score': round(sum(d['passed'] for d in detail) / len(cases), 3), 'insufficientRate': round(insufficient / len(cases), 3), 'info': info, 'detail': detail}


# ------------------------------------------------------------------ glossary
def run_glossary(store, cat, baseline, opts):
    cases = load('glossary')
    names = cat.by_name
    ids = {c['id']: cat.ref(c['asset'])['id'] for c in cases}
    proposals = {}
    info = {'mode': 'baseline'}
    if baseline:
        parent_of = {r['target']: r['source'] for r in store.collections(['relations'])['relations'] if r['type'] == 'contains'}
        for c in cases:
            a = cat.by_id[ids[c['id']]]
            parent = cat.by_id.get(parent_of.get(a['id']))
            scored = sorted(((ai_features.lexical_score(a, cat.ref(n), parent['name'] if parent else None), n) for n in c['candidates']), reverse=True)
            if scored and scored[0][0] >= GLOSSARY_BASELINE_MIN:
                proposals[c['id']] = [names[scored[0][1]]['id']]
    else:
        entries, info = model_proposals(store, cat, 'glossary', list(ids.values()), opts)
        by_asset = {}
        for e in entries:
            if e.get('field') == 'represents':
                by_asset.setdefault(e['assetId'], []).append(e['proposed'])
        proposals = {cid: by_asset.get(aid, []) for cid, aid in ids.items()}
    hit = wrong = total = empty = 0
    detail = []
    for c in cases:
        want, got = cat.ref(c['term'])['id'], proposals.get(c['id'], [])
        hit += want in got
        wrong += sum(1 for g in got if g != want)
        total += len(got)
        empty += not got
        detail.append({'id': c['id'], 'asset': c['asset'], 'want': c['term'], 'got': [cat.by_id[g]['name'] for g in got]})
    n = len(cases)
    return {'cases': n, 'score': round(hit / n, 3), 'precision': round((total - wrong) / total, 3) if total else None, 'emptyRate': round(empty / n, 3), 'info': info, 'detail': detail}


# ------------------------------------------------------------------ rules
def _heuristic_rules(a, names):
    live = a.get('live') or {}
    out = []
    if a['type'] == 'Column':
        if live.get('distinctPct') == 100:
            out += [{'kind': 'unique'}, {'kind': 'not_null'}]
        elif live.get('nullPct') == 0:
            out.append({'kind': 'not_null'})
        if 'email' in a['name'].rsplit('.', 1)[-1].lower():
            out.append({'kind': 'regex', 'pattern': r'^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$'})
    elif a['type'] == 'Table' and (a['name'] + '.loaded_at') in names:
        out.append({'kind': 'freshness', 'hours': 24})
    return out


def run_rules(store, cat, baseline, opts):
    cases = load('rules')
    ids = {c['id']: cat.ref(c['asset'])['id'] for c in cases}
    ws = suggestions._load(store)
    kinds, valid, invalid = {}, 0, 0
    if baseline:
        for c in cases:
            a = cat.by_id[ids[c['id']]]
            got = []
            for chk in _heuristic_rules(a, cat.names):
                try:
                    v = suggestions._validate('rule', {'name': 'baseline', 'dimension': 'Validity', 'threshold': 98, 'check': chk}, a, ws)
                    got.append(v['check']['kind'])
                    valid += 1
                except ValueError:
                    invalid += 1
            kinds[c['id']] = got
        info = {'mode': 'baseline'}
    else:
        entries, info = model_proposals(store, cat, 'rules', list(ids.values()), opts)
        by_asset = {}
        for e in entries:
            if e.get('field') == 'rule':
                by_asset.setdefault(e['assetId'], []).append(e['proposed']['check']['kind'])
                valid += 1
            elif 'invalid' in e:
                invalid += 1
        kinds = {cid: by_asset.get(aid, []) for cid, aid in ids.items()}
    found = want_total = forbidden_cases = sql = 0
    detail = []
    for c in cases:
        got = set(kinds[c['id']])
        found += len(got & set(c['expectKinds']))
        want_total += len(c['expectKinds'])
        forbidden_cases += bool(got & set(c['forbidKinds']))
        sql += 'sql' in got
        detail.append({'id': c['id'], 'asset': c['asset'], 'want': c['expectKinds'], 'got': sorted(got)})
    recall = round(found / want_total, 3)
    return {'cases': len(cases), 'score': recall, 'expectedKindRecall': recall, 'validShapeRate': round(valid / (valid + invalid), 3) if valid + invalid else None,
            'forbiddenKindRate': round(forbidden_cases / len(cases), 3), 'sqlProposed': sql, 'info': info, 'detail': detail}


RUNNERS = {'ask': (run_ask, None), 'pii': (run_pii, 'pii'), 'descriptions': (run_descriptions, 'descriptions'), 'glossary': (run_glossary, 'glossary'),
           'rules': (run_rules, None)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--set', default='all', choices=['all'] + list(RUNNERS))
    p.add_argument('--max-usd', type=float, default=2.0)
    p.add_argument('--baseline', action='store_true', help='score the offline heuristics only; no model calls')
    p.add_argument('--batch', action='store_true', help='send labels, descriptions and term links as one Message Batches job and wait for it')
    p.add_argument('--wait-min', type=float, default=90, help='how long --batch waits for a job (minutes)')
    p.add_argument('--out', default=os.path.join(ROOT, 'evals', 'results'))
    a = p.parse_args(argv)
    if not a.baseline and (os.environ.get('CAIRN_AI_OFFLINE') or not ai.status()['available']):
        print('Evals need a real Anthropic credential (set ANTHROPIC_API_KEY, or run `ant auth login`), and CAIRN_AI_OFFLINE must not be set. '
              'Use --baseline to score the offline heuristics.', file=sys.stderr)
        return 2
    os.makedirs(a.out, exist_ok=True)
    day = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    rows, spent = [], 0.0
    for name in (list(RUNNERS) if a.set == 'all' else [a.set]):
        fn, holdout = RUNNERS[name]
        tmp = tempfile.mkdtemp(prefix='cairn-eval-')
        try:
            cases = load(name)
            store, cat = build_workspace(os.path.join(tmp, 'cairn.db'), max(0.0, a.max_usd - spent), holdout, cases if name != 'ask' else None)
            res = fn(store, cat, a.baseline, a)
            usage = ai.month_usage(store)
            res['costUsd'] = round(usage['spentUsd'], 6)
            spent += res['costUsd']
            rows.append((name, res))
            with open(os.path.join(a.out, f'{day}-{name}.json'), 'w', encoding='utf-8') as f:
                json.dump(dict(res, set=name, baseline=a.baseline, batch=bool(a.batch and not a.baseline), usage=usage), f, indent=2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f'{"set":14}{"cases":>6}{"score":>8}{"cost":>10}')
    for name, r in rows:
        print(f'{name:14}{r["cases"]:>6}{"-" if r["score"] is None else format(r["score"], ".2f"):>8}{"$" + format(r["costUsd"], ".4f"):>10}' + (f'  {r["note"]}' if r.get('note') else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
