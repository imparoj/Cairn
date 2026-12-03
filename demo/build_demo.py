"""Builds Cairn's demo data sources for the fictional company Harbor Outfitters.

  crm_prod.db  - the operational CRM (customers, orders, order items), with a few
                 realistic defects so quality checks have something to find.
  edw.db       - the warehouse, built by running the SQL models in demo/models/
                 against the CRM (the same SQL Cairn later parses for lineage).

Run directly to rebuild everything:  python3 demo/build_demo.py
"""
import hashlib
import os
import random
import re
import sqlite3
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CRM = os.path.join(HERE, 'crm_prod.db')
EDW = os.path.join(HERE, 'edw.db')
MODELS = os.path.join(HERE, 'models')

FIRST = ['Ava', 'Liam', 'Noah', 'Mia', 'Zoe', 'Ethan', 'Ivy', 'Omar', 'Lena', 'Kai', 'Nora', 'Ravi', 'Sara', 'Theo', 'Yuki', 'Ines']
LAST = ['Hart', 'Novak', 'Chen', 'Silva', 'Okoye', 'Berg', 'Moreau', 'Patel', 'Reyes', 'Kowal', 'Dunn', 'Ahmed', 'Lund', 'Costa']
COUNTRIES = ['us', 'us', 'us', 'ca', 'gb', 'de', 'fr', 'au', 'nl', 'se']
CHANNELS = ['web', 'web', 'web', 'app', 'app', 'store', 'phone']


def build_crm(path=CRM, customers=5000, orders=18000):
    rnd = random.Random(20261202)
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.executescript('''
      CREATE TABLE "crm.customers" (customer_id INTEGER NOT NULL, email VARCHAR(320), full_name VARCHAR(200),
        date_of_birth DATE, country_code CHAR(2), created_at TIMESTAMP, marketing_opt_in BOOLEAN);
      CREATE TABLE "crm.orders" (order_id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, order_date DATE,
        channel VARCHAR(20), currency CHAR(3), status VARCHAR(20));
      CREATE TABLE "crm.order_items" (order_item_id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, sku VARCHAR(40),
        quantity INTEGER, unit_price DECIMAL(10,2), discount_amount DECIMAL(10,2), returned_amount DECIMAL(10,2));
    ''')
    today = datetime.now(timezone.utc).date()
    rows = []
    for cid in range(1, customers + 1):
        fn, ln = rnd.choice(FIRST), rnd.choice(LAST)
        email = f'{fn}.{ln}{cid}@example.com'.lower()
        r = rnd.random()
        if r < 0.025:  # defect: malformed email
            email = rnd.choice([f'{fn}{ln}{cid}example.com', f'{fn}.{ln}@', f'{fn} {ln}@example'])
        dob = today - timedelta(days=rnd.randint(18 * 365, 80 * 365))
        if rnd.random() < 0.013:  # defect: implausible date of birth
            dob = rnd.choice([datetime(1889, 1, 1).date(), today + timedelta(days=rnd.randint(1, 900))])
        created = datetime.now(timezone.utc) - timedelta(days=rnd.randint(1, 1500), minutes=rnd.randint(0, 1440))
        rows.append((cid, email, f'{fn} {ln}', dob.isoformat(), rnd.choice(COUNTRIES), created.strftime('%Y-%m-%d %H:%M:%S'), rnd.random() < 0.4))
    for cid in rnd.sample(range(1, customers + 1), 3):  # defect: duplicate customer_id rows
        dup = list(rows[cid - 1])
        rows.append(tuple(dup))
    db.executemany('INSERT INTO "crm.customers" VALUES (?,?,?,?,?,?,?)', rows)

    item_id = 0
    orows, irows = [], []
    for oid in range(1, orders + 1):
        d = today - timedelta(days=int(rnd.random() ** 1.4 * 420))
        if rnd.random() < 0.0002:  # defect: order dated in the future
            d = today + timedelta(days=rnd.randint(2, 30))
        orows.append((oid, rnd.randint(1, customers), d.isoformat(), rnd.choice(CHANNELS), 'USD', rnd.choice(['complete'] * 9 + ['returned'])))
        for _ in range(rnd.choice([1, 1, 2, 2, 3, 4])):
            item_id += 1
            price = round(rnd.uniform(8, 240), 2)
            if rnd.random() < 0.004:  # defect: missing price -> null net amount downstream
                price = None
            qty = rnd.choice([1, 1, 1, 2, 3])
            disc = round((price or 0) * qty * rnd.choice([0, 0, 0, 0.1, 0.2]), 2)
            ret = round((price or 0) * qty, 2) if rnd.random() < 0.04 else 0
            irows.append((item_id, oid, f'SKU-{rnd.randint(1000, 1999)}', qty, price, disc, ret))
    db.executemany('INSERT INTO "crm.orders" VALUES (?,?,?,?,?,?)', orows)
    db.executemany('INSERT INTO "crm.order_items" VALUES (?,?,?,?,?,?,?)', irows)
    db.commit()
    db.close()


def model_files(models_dir=MODELS):
    out = []
    for f in sorted(os.listdir(models_dir)):
        if not f.endswith('.sql'):
            continue
        sql = open(os.path.join(models_dir, f), encoding='utf-8').read()
        m = re.search(r'--\s*model:\s*([\w.]+)', sql)
        target = m.group(1) if m else re.sub(r'^\d+_', '', f[:-4])
        out.append((target, sql, f))
    return out


def run_pipeline(crm=CRM, edw=EDW, models_dir=MODELS, bad=False):
    """Rebuild every warehouse table from its model SQL. Returns the list of built tables.
    bad=True simulates a broken load: after the build, 45% of analytics.fact_sales goes missing and
    region is blank on a third of what's left, which Cairn's next scan should flag as anomalies."""
    tmp = edw + '.building'
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.create_function('sha256', 1, lambda s: hashlib.sha256(s.encode()).hexdigest() if s is not None else None, deterministic=True)
    db.execute('ATTACH DATABASE ? AS src', (crm,))
    for (name,) in db.execute("SELECT name FROM src.sqlite_master WHERE type='table'").fetchall():
        q = name.replace('"', '""')
        db.execute(f'CREATE TEMP VIEW "{q}" AS SELECT * FROM src."{q}"')
    built = []
    for target, sql, _ in model_files(models_dir):
        q = target.replace('"', '""')
        body = '\n'.join(l for l in sql.splitlines() if not l.strip().startswith('--'))
        db.execute(f'CREATE TABLE "{q}" AS {body}')
        built.append(target)
    if bad:
        db.execute('DELETE FROM "analytics.fact_sales" WHERE sales_line_id % 20 < 9')
        db.execute('UPDATE "analytics.fact_sales" SET region = NULL WHERE sales_line_id % 3 = 0')
    db.commit()
    db.execute('DETACH DATABASE src')
    db.close()
    os.replace(tmp, edw)
    return built


def ensure(force=False):
    if force or not os.path.exists(CRM):
        build_crm()
    if force or not os.path.exists(EDW):
        run_pipeline()


if __name__ == '__main__':
    ensure(force=True)
    for p in (CRM, EDW):
        c = sqlite3.connect(p)
        for (n,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            cnt = c.execute('SELECT COUNT(*) FROM "%s"' % n).fetchone()[0]
            print(f'{os.path.basename(p)}  {n}: {cnt:,} rows')
        c.close()
