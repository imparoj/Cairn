"""The eval runners and data files must not rot: the baselines run offline and every asset name in the data resolves."""
import glob
import json
import os
import subprocess
import sys
import tempfile
import unittest

import helpers
from helpers import ROOT

SETS = ('ask', 'pii', 'descriptions', 'glossary', 'rules')


class Evals(unittest.TestCase):
    def test_eval_baselines_run_offline(self):
        out = tempfile.mkdtemp(prefix='cairn-eval-out-')
        env = dict(os.environ, CAIRN_AI_OFFLINE='1')
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'evals', 'run.py'), '--baseline', '--set', 'all', '--out', out], env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        files = sorted(os.path.basename(f).split('-', 3)[-1][:-5] for f in glob.glob(os.path.join(out, '*.json')))
        self.assertEqual(files, sorted(SETS))
        for f in glob.glob(os.path.join(out, '*.json')):
            with open(f) as fh:
                res = json.load(fh)
            self.assertTrue(res['baseline'])
            self.assertEqual(res['costUsd'], 0)

    def test_eval_data_resolves(self):
        sys.path.insert(0, os.path.join(ROOT, 'evals'))
        import run
        tmp = tempfile.mkdtemp(prefix='cairn-eval-')
        store, cat = run.build_workspace(os.path.join(tmp, 'c.db'), 1.0)
        for name in SETS:
            for case in run.load(name):
                if name == 'ask':
                    cat.ref(case['expect']['asset'])
                    continue
                cat.ref(case['asset'])
                for k in ('term',):
                    if k in case:
                        cat.ref(case[k])
                for n in case.get('candidates', []):
                    cat.ref(n)
        pii = run.load('pii')
        cols = [c for c in pii if cat.ref(c['asset'])['type'] == 'Column']
        self.assertEqual(len(cols), len(pii))
        self.assertGreaterEqual(len(pii), 40)
        positive = [c for c in pii if set(c['labels']) & {'PII', 'Sensitive'}]
        self.assertGreaterEqual(len(positive), 15)
        self.assertGreaterEqual(len(pii) - len(positive), 15)
        self.assertEqual(len(run.load('rules')), 10)
        self.assertTrue(all(cat.ref(c['asset'])['type'] in ('Table', 'Column') for c in run.load('descriptions')))
        self.assertEqual(len(run.load('descriptions')), 12)

    def test_model_runners_use_the_production_path_with_the_fake_client(self):
        import re
        import types
        sys.path.insert(0, os.path.join(ROOT, 'evals'))
        import run
        from helpers import fake_ai
        from fixtures_ai import classify_answer

        def answer(params):
            content = params['messages'][0]['content']
            return classify_answer(*[{'ref': r, 'labels': ['PII']} for r in re.findall(r'"ref": "(c\d+)"', content)])
        tmp = tempfile.mkdtemp(prefix='cairn-eval-')
        opts = types.SimpleNamespace(batch=False, wait_min=1)
        with fake_ai(answer) as fake:
            store, cat = run.build_workspace(os.path.join(tmp, 'c.db'), 5.0, 'pii', run.load('pii'))
            res = run.run_pii(store, cat, False, opts)
        self.assertEqual(res['cases'], 45)
        self.assertEqual(res['recall'], 1.0)  # everything was labelled PII
        self.assertGreater(len(fake.calls), 0)
        self.assertTrue(all(k['model'] == 'claude-haiku-5-5' for k in fake.calls))


if __name__ == '__main__':
    unittest.main()
