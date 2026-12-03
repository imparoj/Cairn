"""Live PostgreSQL connector test. Runs only when CAIRN_TEST_PG=host:port:database:user points at a
PostgreSQL database loaded with the demo CRM under schema `crm` (see docs/DEPLOY.md, "Testing the PostgreSQL connector")."""
import os
import unittest

from helpers import Client, bootstrapped_server

PG = os.environ.get('CAIRN_TEST_PG')


@unittest.skipUnless(PG, 'set CAIRN_TEST_PG=host:port:database:user to run against a live PostgreSQL')
class LivePostgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        host, port, db, user = PG.split(':')
        cls.srv = bootstrapped_server()
        cls.c = Client(cls.srv)
        cls.c.login('priya')
        cls.cid = cls.c.call('POST', '/api/connections', {'name': 'pg_test', 'kind': 'postgres', 'config': {
            'host': host, 'port': port, 'database': db, 'user': user, 'schemas': 'crm, analytics', 'databaseName': 'pg_test'}})[1]['connection']['id']
        st, cls.scan = cls.c.call('POST', f'/api/connections/{cls.cid}/scan', {})
        assert st == 200, cls.scan
        cls.A = {a['name']: a for a in cls.c.call('GET', '/api/workspace')[1]['workspace']['assets']}

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def test_scan_keeps_same_named_tables_apart(self):
        self.assertEqual(self.A['crm.customers']['source']['conn'], 'cn_crm')
        self.assertEqual(self.A['pg_test.crm.customers']['source']['conn'], self.cid)

    def test_profiles_and_booleans(self):
        self.assertEqual(self.A['pg_test.crm.customers']['live']['rows'], 5003)
        self.assertIsNone(self.A['pg_test.crm.customers.marketing_opt_in']['live']['min'])

    def test_checks_run_in_postgres(self):
        for chk, name, failed in [({'kind': 'regex', 'pattern': r'^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$'}, 'pg_test.crm.customers.email', 142),
                                  ({'kind': 'unique'}, 'pg_test.crm.customers.customer_id', 3)]:
            st, r = self.c.call('POST', '/api/quality/preview', {'assetId': self.A[name]['id'], 'check': chk})
            self.assertEqual((st, r['failed']), (200, failed), r)
