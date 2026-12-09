"""Shared setup for the Phase 1 AI tests: a seeded in-process store with the sources and accounts the features need."""
import shutil
import unittest

import helpers
from helpers import seed_workspace, temp_store

import ai  # noqa: E402
import server  # noqa: E402

TOM = {'id': 'ac_tom', 'user_id': 'u4', 'email': 'tom@harbor.example', 'role': 'editor'}
MARCUS = {'id': 'ac_marcus', 'user_id': 'u2', 'email': 'marcus@harbor.example', 'role': 'steward'}
PRIYA = {'id': 'ac_priya', 'user_id': 'u1', 'email': 'priya@harbor.example', 'role': 'admin'}
GRACE = {'id': 'ac_grace', 'user_id': 'u5', 'email': 'grace@harbor.example', 'role': 'viewer'}
SOURCES = {'c_cid': ('customers', 'customer_id'), 'c_dob': ('customers', 'date_of_birth'), 'c_odate': ('orders', 'order_date'), 'c_net': ('orders', 'net_amount'),
           'tb_cust': ('customers', None), 'tb_fact': ('orders', None), 'tb_ord': ('orders', None), 'c_ckey': ('dim', 'customer_key')}


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class AiBase(unittest.TestCase):
    """A store holding the demo workspace, with a few assets marked as scanned from a source."""

    def setUp(self):
        self.store, clean = temp_store()
        self.addCleanup(clean)
        self.store.replace_workspace(seed_workspace(), 'u1')
        ai._reset_for_tests()
        self.addCleanup(ai._reset_for_tests)
        self._old, server.store = getattr(server, 'store', None), self.store
        self.addCleanup(setattr, server, 'store', self._old)
        ups = []
        for aid, (table, col) in SOURCES.items():
            a = self.store.get('assets', aid)
            a['source'] = {'conn': 'cn_demo', 'table': table, **({'column': col} if col else {})}
            ups.append(a)
        self.store.write({'assets': {'upsert': ups}}, 'u1')

    def patch(self, aid, **kw):
        a = self.store.get('assets', aid)
        a.update(kw)
        self.store.write({'assets': {'upsert': [a]}}, 'u1')

    def suggs(self, **where):
        with self.store.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM suggestions ORDER BY created_at, id')]

    def audited(self, action):
        return [r for r in self.store.audit_log(500) if r['action'] == action]

    def calls(self):
        with self.store.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM ai_calls ORDER BY id')]

    def enable(self, **features):
        ai.save_settings(self.store, {'features': {k: {'enabled': v} for k, v in features.items()}}, 'a@x')

    def settings(self, **kw):
        ai.save_settings(self.store, kw, 'a@x')


def classify_answer(*items, **kw):
    return helpers.json_answer({'columns': [dict({'confidence': 0.9, 'rationale': 'because'}, **i) for i in items]}, model=kw.pop('model', 'claude-haiku-5-5'), **kw)
