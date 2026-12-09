"""Cairn AI evals. Never part of CI: they need a real Anthropic credential and cost money.

  python3 evals/run.py [--set ask|pii|descriptions|glossary|all] [--max-usd 2] [--baseline] [--out evals/results]

Asset references in the data files are names from seed.json; a name that doesn't resolve stops the run.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
import ai  # noqa: E402
import assistant  # noqa: E402
from store import Store  # noqa: E402

DATA = os.path.join(ROOT, 'evals', 'data')
FILES = {'ask': 'ask.jsonl', 'pii': 'pii_columns.jsonl', 'descriptions': 'descriptions.jsonl', 'glossary': 'glossary_links.jsonl'}
DOTTED = re.compile(r'[a-z_]+\.[a-z_]+(\.[a-z_]+)?')
ACTOR = {'user_id': 'u1', 'email': 'eval@localhost'}


def load(name):
    with open(os.path.join(DATA, FILES[name]), encoding='utf-8') as f:
        return [json.loads(x) for x in f if x.strip()]


class Catalog:
    def __init__(self, store):
        self.assets = store.collections(['assets'])['assets']
        self.by_name = {a['name']: a for a in self.assets}
        self.names = set(self.by_name)

    def ref(self, name):
        if name not in self.by_name:
            raise SystemExit(f'Eval data refers to “{name}”, which is not in seed.json')
        return self.by_name[name]


def run_ask(store, cat, baseline):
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


def run_pii_baseline(store, cat):
    tp = fp = fn = 0
    detail = []
    for c in load('pii'):
        a = cat.ref(c['asset'])
        want = bool(set(c['labels']) & {'PII', 'Sensitive'})
        got = bool(assistant.LOOKS_SENSITIVE.search(a['name'])) or bool((a.get('live') or {}).get('detected'))
        tp, fp, fn = tp + (want and got), fp + (got and not want), fn + (want and not got)
        detail.append({'id': c['id'], 'asset': c['asset'], 'want': want, 'got': got})
    prec, rec = (tp / (tp + fp) if tp + fp else 0.0), (tp / (tp + fn) if tp + fn else 0.0)
    return {'cases': len(detail), 'score': round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0, 'precision': round(prec, 3), 'recall': round(rec, 3), 'detail': detail}


def not_yet(name):
    return lambda store, cat, baseline: {'cases': len(load(name)), 'score': None, 'note': 'not implemented until Phase 1'}


# Phase 1 adds a function per set here.
RUNNERS = {'ask': run_ask, 'pii': lambda s, c, b: run_pii_baseline(s, c) if b else not_yet('pii')(s, c, b),
           'descriptions': not_yet('descriptions'), 'glossary': not_yet('glossary')}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--set', default='all', choices=['all'] + list(RUNNERS))
    p.add_argument('--max-usd', type=float, default=2.0)
    p.add_argument('--baseline', action='store_true', help='score the offline heuristics only; no model calls')
    p.add_argument('--out', default=os.path.join(ROOT, 'evals', 'results'))
    a = p.parse_args()
    if not a.baseline and (os.environ.get('CAIRN_AI_OFFLINE') or not ai.status()['available']):
        print('Evals need a real Anthropic credential (set ANTHROPIC_API_KEY, or run `ant auth login`), and CAIRN_AI_OFFLINE must not be set. '
              'Use --baseline to score the offline heuristics.', file=sys.stderr)
        return 2
    tmp = tempfile.mkdtemp(prefix='cairn-eval-')
    try:
        store = Store(os.path.join(tmp, 'cairn.db'))
        with open(os.path.join(ROOT, 'seed.json'), encoding='utf-8') as f:
            store.replace_workspace(json.load(f), 'u1')
        ai.save_settings(store, {'enabled': 'on', 'monthlyCapUsd': a.max_usd}, 'eval@localhost')
        cat = Catalog(store)
        os.makedirs(a.out, exist_ok=True)
        day = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        rows = []
        for name in (list(RUNNERS) if a.set == 'all' else [a.set]):
            before = ai.month_usage(store)['spentUsd']
            res = RUNNERS[name](store, cat, a.baseline)
            usage = ai.month_usage(store)
            res['costUsd'] = round(usage['spentUsd'] - before, 6)
            rows.append((name, res))
            with open(os.path.join(a.out, f'{day}-{name}.json'), 'w', encoding='utf-8') as f:
                json.dump(dict(res, set=name, baseline=a.baseline, usage=usage), f, indent=2)
        print(f'{"set":14}{"cases":>6}{"score":>8}{"cost":>10}')
        for name, r in rows:
            print(f'{name:14}{r["cases"]:>6}{"-" if r["score"] is None else format(r["score"], ".2f"):>8}{"$" + format(r["costUsd"], ".4f"):>10}' + (f'  {r["note"]}' if r.get('note') else ''))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
