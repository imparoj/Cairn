"""Column-level lineage: the SQL reader that powers Lineage → Columns."""
import os
import re
import unittest

import helpers  # noqa: F401  (sets sys.path)
from sources import parse_select

KNOWN = {
    'crm.customers': {'customer_id', 'email', 'full_name', 'country_code', 'created_at'},
    'crm.orders': {'order_id', 'customer_id', 'order_date'},
    'crm.order_items': {'order_item_id', 'order_id', 'quantity', 'unit_price'},
}


def col(parsed, name):
    return next(c for c in parsed['columns'] if c['name'] == name)


class SimpleSelects(unittest.TestCase):
    def test_aliases_and_direct_columns(self):
        p = parse_select('SELECT c.customer_id AS id, c.email FROM "crm.customers" c', KNOWN)
        self.assertEqual(p['sources'], ['crm.customers'])
        self.assertEqual(col(p, 'id')['inputs'], [('crm.customers', 'customer_id')])
        self.assertEqual(col(p, 'id')['kind'], 'direct')
        self.assertEqual(col(p, 'email')['inputs'], [('crm.customers', 'email')])

    def test_derived_and_aggregate(self):
        p = parse_select('SELECT i.order_id, ROUND(i.quantity * i.unit_price, 2) AS gross, SUM(i.quantity) AS units FROM "crm.order_items" i GROUP BY 1', KNOWN)
        self.assertEqual(col(p, 'gross')['kind'], 'derived')
        self.assertEqual(set(col(p, 'gross')['inputs']), {('crm.order_items', 'quantity'), ('crm.order_items', 'unit_price')})
        self.assertEqual(col(p, 'units')['kind'], 'aggregate')

    def test_join_and_unqualified_columns(self):
        p = parse_select('SELECT o.order_id, email FROM "crm.orders" o JOIN "crm.customers" c ON c.customer_id = o.customer_id', KNOWN)
        self.assertEqual(p['sources'], ['crm.orders', 'crm.customers'])
        self.assertEqual(col(p, 'email')['inputs'], [('crm.customers', 'email')])

    def test_ambiguous_unqualified_column_is_not_guessed(self):
        p = parse_select('SELECT customer_id FROM "crm.orders" o JOIN "crm.customers" c ON 1=1', KNOWN)
        self.assertEqual(col(p, 'customer_id')['inputs'], [])

    def test_implicit_alias_and_constants(self):
        p = parse_select("SELECT COUNT(*) n, 'x' AS label, CURRENT_TIMESTAMP AS loaded_at FROM \"crm.orders\"", KNOWN)
        self.assertEqual(col(p, 'n')['kind'], 'aggregate')
        self.assertEqual(col(p, 'label')['kind'], 'constant')
        self.assertEqual(col(p, 'loaded_at')['inputs'], [])

    def test_create_view_and_star(self):
        p = parse_select('CREATE VIEW v AS SELECT * FROM "crm.orders"', KNOWN)
        self.assertEqual({c['name'] for c in p['columns']}, KNOWN['crm.orders'])

    def test_strings_and_comments_are_ignored(self):
        p = parse_select("-- note: FROM nowhere\nSELECT c.email AS e /* c.full_name */ FROM \"crm.customers\" c WHERE c.email <> 'a.b'", KNOWN)
        self.assertEqual(col(p, 'e')['inputs'], [('crm.customers', 'email')])

    def test_rejects_non_select(self):
        with self.assertRaises(ValueError):
            parse_select('DELETE FROM x', KNOWN)


class CommonTableExpressions(unittest.TestCase):
    SQL = '''WITH per_customer AS (
                SELECT o.customer_id AS customer_id, COUNT(o.order_id) AS orders, MIN(o.order_date) AS first_date
                FROM "crm.orders" o GROUP BY o.customer_id),
             loyal AS (SELECT p.customer_id, p.orders AS n FROM per_customer p WHERE p.orders > 3)
             SELECT c.customer_id, p.first_date AS first_order, l.n AS loyal_orders
             FROM "crm.customers" c JOIN per_customer p ON p.customer_id = c.customer_id LEFT JOIN loyal l ON l.customer_id = c.customer_id'''

    def test_sources_resolve_through_ctes(self):
        p = parse_select(self.SQL, KNOWN)
        self.assertEqual(set(p['sources']), {'crm.customers', 'crm.orders'})

    def test_columns_resolve_through_chained_ctes(self):
        p = parse_select(self.SQL, KNOWN)
        self.assertEqual(col(p, 'first_order')['inputs'], [('crm.orders', 'order_date')])
        self.assertEqual(col(p, 'first_order')['kind'], 'aggregate')
        self.assertEqual(col(p, 'loyal_orders')['inputs'], [('crm.orders', 'order_id')])
        self.assertEqual(col(p, 'loyal_orders')['kind'], 'aggregate')
        self.assertIn('COUNT(o.order_id)', col(p, 'loyal_orders')['expr'])


class DemoModels(unittest.TestCase):
    def test_every_demo_model_parses_with_lineage(self):
        d = os.path.join(helpers.ROOT, 'demo', 'models')
        known = dict(KNOWN)
        known['crm.order_items'] = known['crm.order_items'] | {'sku', 'discount_amount', 'returned_amount'}
        known['crm.orders'] = known['crm.orders'] | {'channel', 'currency'}
        known['crm.customers'] = known['crm.customers'] | {'date_of_birth'}
        for f in sorted(os.listdir(d)):
            with open(os.path.join(d, f)) as fh:
                sql = fh.read()
            p = parse_select(sql, known)
            target = re.search(r'model:\s*([\w.]+)', sql).group(1)
            known[target] = {c['name'] for c in p['columns']}
            with self.subTest(model=f):
                self.assertTrue(p['sources'])
                self.assertTrue(any(c['inputs'] for c in p['columns']))


if __name__ == '__main__':
    unittest.main()
