"""Production features: personal-data detection, anomaly detection, backups and restore,
and starting Cairn for real use without the demo."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import helpers
from helpers import Client, Server
import sources
from sources import detect_personal
from store import Store

MANAGE = os.path.join(helpers.ROOT, 'server', 'manage.py')


class Detection(unittest.TestCase):
    def kind(self, values, name=''):
        found = detect_personal(values, name)
        return found[0]['type'] if found else None

    def test_detects_each_kind(self):
        self.assertEqual(self.kind(['a@b.com', 'c.d@e.org', 'x_y@z.co', 'p@q.io', 'm@n.net']), 'Email address')
        self.assertEqual(self.kind(['4111 1111 1111 1111', '5500-0000-0000-0004', '4012888888881881', '378282246310005', '6011111111111117']), 'Payment card number')
        self.assertEqual(self.kind(['GB82WEST12345698765432', 'DE89370400440532013000', 'NL91ABNA0417164300', 'GB33BUKB20201555555555', 'DE89370400440532013000']), 'IBAN')
        self.assertEqual(self.kind(['123-45-6789', '234-56-7890', '345-67-8901', '456-78-9012', '567-89-0123']), 'US Social Security number')
        self.assertEqual(self.kind(['+1 (415) 555-0172', '415-555-0199', '+44 20 7946 0958', '(212) 555-0100', '020 7946 0000']), 'Phone number')
        self.assertEqual(self.kind(['10.0.0.1', '192.168.1.20', '8.8.8.8', '172.16.0.5', '255.255.255.0']), 'IP address')
        self.assertEqual(self.kind(['1980-02-01'] * 6, 'date_of_birth'), 'Date of birth')

    def test_no_false_alarms(self):
        for values in (['web', 'app', 'store', 'web', 'app'], ['4111111111111112'] * 6, ['1234567890', '2345678901', '3456789012', '4567890123', '5678901234'],
                       ['2026-01-01'] * 6, ['SKU-1001', 'SKU-1002', 'SKU-1003', 'SKU-1004', 'SKU-1005'], ['a@b.com', 'x', 'y', 'z', 'w', 'v']):
            with self.subTest(values=values[:2]):
                self.assertIsNone(self.kind(values))


class Anomalies(unittest.TestCase):
    """Scan a small database three times: normal, broken (rows missing, a column emptied), fixed."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = os.path.join(self.dir, 'src.db')
        self.store = Store(os.path.join(self.dir, 'cairn.db'))
        self.store.replace_workspace({'version': 3, 'users': [{'id': 'u1', 'name': 'Ana'}],
                                      'domains': [{'id': 'd1', 'name': 'Data Dictionary', 'type': 'Physical Data Dictionary'}],
                                      'assets': [], 'relations': [], 'tasks': []}, 'test')
        self.conn = {'id': 'cn_t', 'name': 'shop', 'kind': 'sqlite', 'config': {'path': self.db, 'databaseName': 'shop'}, 'owner': 'u1'}
        self.load(1000, blank_every=0)

    def load(self, n, blank_every):
        c = sqlite3.connect(self.db)
        c.execute('DROP TABLE IF EXISTS "sales.orders"')
        c.execute('CREATE TABLE "sales.orders" (id INTEGER, region TEXT, contact TEXT)')
        c.executemany('INSERT INTO "sales.orders" VALUES (?,?,?)',
                      [(i, None if blank_every and i % blank_every == 0 else 'north', f'user{i}@shop.example') for i in range(n)])
        c.commit()
        c.close()

    def scan(self):
        return sources.scan(self.store, self.conn, self.dir, 'system')

    def incidents(self):
        return [t for t in self.store.collections(['tasks'])['tasks'] if t.get('anomaly')]

    def test_drop_and_null_spike_open_incidents_then_recover(self):
        first = self.scan()
        self.assertEqual(first['anomalies'], 0)  # nothing to compare with yet
        self.assertEqual(first['detected'], 1)   # the contact column holds email addresses
        self.load(500, blank_every=3)            # half the rows gone, a third of region empty
        second = self.scan()
        kinds = sorted(t['anomaly'] for t in self.incidents())
        self.assertEqual((second['anomalies'], kinds), (2, ['nulls', 'rows-drop']))
        self.assertEqual(self.scan()['anomalies'], 0)  # the same problem doesn't open duplicates
        self.load(1000, blank_every=0)
        third = self.scan()
        self.assertEqual((third['anomalies'], third['recovered']), (0, 2))  # coming back to normal is not a "jump"
        self.assertTrue(all(t.get('recoveredAt') for t in self.incidents()))


class Backups(unittest.TestCase):
    def test_backup_keeps_newest_and_restores(self):
        d = tempfile.mkdtemp()
        st = Store(os.path.join(d, 'cairn.db'))
        st.write({'assets': {'upsert': [{'id': 'a1', 'name': 'one', 'type': 'Table'}]}}, 'test')
        paths = [st.backup(os.path.join(d, 'b'), keep=2, label=f'n{i}') for i in range(3)]
        self.assertEqual(len(st.backups(os.path.join(d, 'b'))), 2)
        with sqlite3.connect(paths[-1]) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM items WHERE coll='assets'").fetchone()[0], 1)
        st.write({'assets': {'delete': ['a1']}}, 'test')
        env = dict(os.environ, CAIRN_DATA_DIR=d, CAIRN_BACKUP_DIR=os.path.join(d, 'b'))
        r = subprocess.run([sys.executable, MANAGE, 'restore', paths[-1], '--yes', '--port', str(helpers.free_port())], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([a['id'] for a in Store(os.path.join(d, 'cairn.db')).collections(['assets'])['assets']], ['a1'])


class RealUse(unittest.TestCase):
    """CAIRN_DEMO=0: no demo sign-ins or sources; the first admin comes from manage.py."""

    def test_start_without_demo(self):
        srv = Server(env={'CAIRN_DEMO': '0'})
        try:
            self.assertEqual(Client(srv).login('priya'), 401)  # no demo sign-ins
            env = dict(os.environ, CAIRN_DATA_DIR=os.path.join(srv.dir, 'data'), ADMIN_PW='a-long-admin-password')
            r = subprocess.run([sys.executable, MANAGE, 'create-admin', '--email', 'ada@company.example', '--name', 'Ada Admin', '--password-env', 'ADMIN_PW'],
                               env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            c = Client(srv)
            st, _ = c.call('POST', '/api/login', {'email': 'ada@company.example', 'password': 'a-long-admin-password'})
            self.assertEqual(st, 200)
            st, me = c.call('GET', '/api/me')
            self.assertEqual((me['role'], me['demo']), ('admin', False))
            w = c.call('GET', '/api/workspace')[1]['workspace']
            self.assertEqual(w['assets'], [])
            self.assertEqual(len(w['domains']), 4)
            self.assertIn('Pipeline', {t['name'] for t in w['types']})
            self.assertEqual(c.call('GET', '/api/connections')[1]['connections'], [])
            self.assertEqual(c.call('POST', '/api/reset', {})[0], 400)  # reset is demo-only
            st, b = c.call('POST', '/api/backups', {})
            self.assertEqual((st, len(b['backups'])), (200, 1))
        finally:
            srv.stop()


if __name__ == '__main__':
    unittest.main()
