"""Quality checks that run against a source, plus profiling."""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import helpers  # noqa: F401
import sources
from sources import ConnectorError, SQLiteSource, profile_table, run_check


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.path = os.path.join(cls.dir, 't.db')
        c = sqlite3.connect(cls.path)
        c.execute('CREATE TABLE "s.people" (id INTEGER, email TEXT, country TEXT, born DATE, amount DECIMAL, loaded_at TIMESTAMP)')
        fresh = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime('%Y-%m-%d %H:%M:%S')
        rows = [(1, 'a@x.com', 'us', '1980-01-01', 10.0, fresh), (2, 'bad-email', 'us', '1975-05-05', None, fresh),
                (2, 'c@x.com', 'tv', '1890-01-01', 5.5, fresh), (4, 'd@x.com', 'ca', '2001-02-03', 7.25, fresh)]
        c.executemany('INSERT INTO "s.people" VALUES (?,?,?,?,?,?)', rows)
        c.commit()
        c.close()
        cls.src = SQLiteSource({'path': cls.path}, cls.dir)

    @classmethod
    def tearDownClass(cls):
        cls.src.close()

    def run_(self, **check):
        return run_check(self.src, 's.people', check)

    def test_not_null(self):
        r = self.run_(kind='not_null', column='amount')
        self.assertEqual((r['rows'], r['failed'], r['pass']), (4, 1, 75.0))

    def test_unique_with_examples(self):
        r = self.run_(kind='unique', column='id')
        self.assertEqual(r['failed'], 1)
        self.assertEqual(r['samples'], ['2'])

    def test_regex_with_examples(self):
        r = self.run_(kind='regex', column='email', pattern=r'^[^@\s]+@[^@\s]+\.[a-z]{2,}$')
        self.assertEqual(r['failed'], 1)
        self.assertEqual(r['samples'], ['bad-email'])

    def test_examples_withheld_for_sensitive_columns(self):
        r = run_check(self.src, 's.people', {'kind': 'regex', 'column': 'email', 'pattern': '^$'}, sensitive=True)
        self.assertNotIn('samples', r)
        self.assertTrue(r['samplesWithheld'])

    def test_range_with_relative_dates(self):
        r = self.run_(kind='range', column='born', min='1900-01-01', max='today-13y')
        self.assertEqual(r['failed'], 1)
        self.assertEqual(r['samples'], ['1890-01-01'])

    def test_allowed_values(self):
        r = self.run_(kind='allowed', column='country', values='us, ca')
        self.assertEqual((r['failed'], r['samples']), (1, ['tv']))

    def test_freshness(self):
        self.assertEqual(self.run_(kind='freshness', column='loaded_at', hours=24)['pass'], 100.0)
        self.assertEqual(self.run_(kind='freshness', column='loaded_at', hours=1)['pass'], 0.0)

    def test_row_count(self):
        self.assertEqual(self.run_(kind='row_count', min='4')['pass'], 100.0)
        self.assertEqual(self.run_(kind='row_count', min='8')['pass'], 50.0)

    def test_custom_sql_is_clamped(self):
        self.assertEqual(self.run_(kind='sql', sql='SELECT 140')['pass'], 100.0)
        self.assertEqual(self.run_(kind='sql', sql='SELECT 100.0 * COUNT(amount) / COUNT(*) FROM "s.people"')['pass'], 75.0)

    def test_custom_sql_must_be_one_select(self):
        for bad in ('DELETE FROM "s.people"', 'SELECT 1; DROP TABLE x', 'UPDATE "s.people" SET id=1'):
            with self.subTest(sql=bad), self.assertRaises(ConnectorError):
                self.run_(kind='sql', sql=bad)

    def test_source_is_read_only(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.src.query('DELETE FROM "s.people"')

    def test_column_check_needs_a_column(self):
        with self.assertRaises(ConnectorError):
            self.run_(kind='unique')

    def test_bound_uses_utc_today(self):
        self.assertEqual(sources._bound('today'), datetime.now(timezone.utc).date().isoformat())

    def test_profile_counts_and_withholds_personal_samples(self):
        rows, prof, last, fresh = profile_table(self.src, 's.people', self.src.columns('s.people'), set())
        self.assertEqual(rows, 4)
        self.assertEqual(prof['amount']['nullPct'], 25.0)
        self.assertEqual(prof['email']['samples'], [])  # name looks personal
        self.assertTrue(prof['country']['samples'])
        self.assertEqual(fresh, 'loaded_at')
        self.assertIsNotNone(last)


class CSVSourceTest(unittest.TestCase):
    def test_csv_folder_types_and_queries(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, 'campaigns.csv'), 'w') as f:
            f.write('id,channel,budget,start\n1,email,100.5,2026-01-01\n2,tv,,2026-02-01\n')
        src = sources.CSVSource({'path': d}, d)
        cols = {c['name']: c['type'] for c in src.columns('campaigns')}
        self.assertEqual(cols, {'id': 'INTEGER', 'channel': 'TEXT', 'budget': 'DECIMAL', 'start': 'DATE'})
        self.assertEqual(run_check(src, 'campaigns', {'kind': 'not_null', 'column': 'budget'})['failed'], 1)


if __name__ == '__main__':
    unittest.main()
