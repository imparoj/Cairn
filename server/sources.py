"""Data source connectors, schema scanning, column-level lineage from SQL, live
profiling and quality-check execution.

Connectors are read-only. SQLite files are opened with mode=ro and query_only;
custom SQL checks must be a single SELECT.
"""
import csv
import io
import math
import os
import re
import sqlite3
import statistics
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import access
from store import new_id, now

CHECK_TIMEOUT = float(os.environ.get('CAIRN_CHECK_TIMEOUT', 30))  # seconds one check may run, on every connector
REGEX_MAX_PATTERN = 500        # characters in a regular-expression check
REGEX_MAX_ROWS = 200_000       # values a regular-expression check looks at
REGEX_MAX_VALUE = 2000         # characters of each value a regular expression is run against


class ConnectorError(Exception):
    pass


class CheckError(ConnectorError):
    """A problem with a check that can be shown to anyone as it stands: its text is written here, never taken from the data."""


def qi(name):
    """Quote an identifier for SQL."""
    return '"' + str(name).replace('"', '""') + '"'


def _regexp(pattern, value):
    if value is None:
        return None
    try:
        return 1 if re.search(pattern, str(value)[:REGEX_MAX_VALUE]) else 0
    except re.error:
        return 0


def _open_ended(pattern, i):
    """True if an unbounded repeat (`*`, `+`, `{n,}`) starts at position i."""
    ch = pattern[i:i + 1]
    return ch in ('*', '+') or (ch == '{' and re.match(r'\{\d*,\}', pattern[i:]) is not None)


def risky_pattern(pattern):
    """True for the shapes of regular expression that can take exponential time: a repeated group that itself repeats
    (`(a+)+`) or offers alternatives (`(a|a)*`), and long chains of open-ended repeats. Python's `re` can't be
    interrupted once it is running, so these are refused up front. This is a screen, not a proof."""
    stack, i, repeats, in_class = [], 0, 0, False
    while i < len(pattern):
        ch = pattern[i]
        if ch == '\\':
            i += 2
            continue
        if in_class:
            in_class = ch != ']'
        elif ch == '[':
            in_class = True
        elif ch == '(':
            stack.append({'repeat': False, 'alt': False})
        elif ch == ')' and stack:
            g = stack.pop()
            if _open_ended(pattern, i + 1) and (g['repeat'] or g['alt']):
                return True
            if stack and g['repeat']:
                stack[-1]['repeat'] = True
        elif ch == '|' and stack:
            stack[-1]['alt'] = True
        elif _open_ended(pattern, i):
            repeats += 1
            if stack:
                stack[-1]['repeat'] = True
        i += 1
    return repeats > 8


# ------------------------------------------------------------------ connectors
class SQLiteSource:
    kind = 'sqlite'

    def __init__(self, config, base_dir):
        path = config.get('path') or ''
        self.path = path if os.path.isabs(path) else os.path.join(base_dir, path)
        if not os.path.isfile(self.path):
            raise ConnectorError(f'Database file not found: {path}')
        self.c = sqlite3.connect(f'file:{self.path}?mode=ro', uri=True, timeout=10)
        self.c.execute('PRAGMA query_only = 1')
        names = {r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if {'accounts', 'sessions', 'items'} <= names:  # never expose a Cairn workspace (password hashes, sessions)
            self.c.close()
            raise ConnectorError('That file is a Cairn workspace database and can’t be used as a data source.')
        self._limits()

    def _limits(self):
        """Every statement stops once the current check's time budget is spent (see budget())."""
        self.deadline = None
        self.c.create_function('REGEXP', 2, self._regexp, deterministic=True)
        self.c.set_progress_handler(lambda: 1 if self.deadline is not None and time.monotonic() > self.deadline else 0, 2000)

    def _regexp(self, pattern, value):
        if self.deadline is not None and time.monotonic() > self.deadline:
            self.c.interrupt()
            return 0
        return _regexp(pattern, value)

    @contextmanager
    def budget(self, seconds):
        self.deadline = time.monotonic() + seconds
        try:
            yield self
        finally:
            self.deadline = None

    def close(self):
        self.c.close()

    def tables(self):
        return [{'name': n, 'kind': 'view' if t == 'view' else 'table', 'sql': s}
                for n, t, s in self.c.execute("SELECT name, type, sql FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]

    def columns(self, table):
        out = []
        for r in self.c.execute(f'PRAGMA table_info({qi(table)})').fetchall():
            ty = (r[2] or '').upper()
            if ty in ('', 'NUM', 'NUMERIC'):  # CREATE TABLE AS leaves computed columns untyped: infer from the data
                s = self.c.execute(f'SELECT typeof({qi(r[1])}), {qi(r[1])} FROM {qi(table)} WHERE {qi(r[1])} IS NOT NULL LIMIT 1').fetchone()
                if not s:
                    ty = ty or 'TEXT'
                elif s[0] == 'integer':
                    ty = 'INTEGER'
                elif s[0] == 'real':
                    ty = 'DECIMAL'
                elif re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(s[1])):
                    ty = 'DATE'
                elif re.fullmatch(r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}.*', str(s[1])):
                    ty = 'TIMESTAMP'
                else:
                    ty = 'TEXT'
            out.append({'name': r[1], 'type': ty, 'nullable': not r[3], 'pk': bool(r[5])})
        return out

    def query(self, sql, params=(), limit=None):
        cur = self.c.execute(sql, params)
        return cur.fetchall() if limit is None else cur.fetchmany(limit)


class CSVSource(SQLiteSource):
    """A folder of CSV files; each file becomes a table (loaded into memory, read-only)."""
    kind = 'csv'

    def __init__(self, config, base_dir):
        folder = config.get('path') or ''
        folder = folder if os.path.isabs(folder) else os.path.join(base_dir, folder)
        if not os.path.isdir(folder):
            raise ConnectorError(f'Folder not found: {config.get("path")}')
        self.c = sqlite3.connect(':memory:')
        self._limits()
        files = [f for f in sorted(os.listdir(folder)) if f.lower().endswith('.csv')]
        if not files:
            raise ConnectorError('No .csv files in that folder')
        for f in files:
            with open(os.path.join(folder, f), newline='', encoding='utf-8-sig') as fh:
                rows = list(csv.reader(fh))
            if not rows:
                continue
            head, body = rows[0], rows[1:]
            types = []
            for i in range(len(head)):
                vals = [r[i] for r in body[:500] if i < len(r) and r[i] != '']
                if vals and all(re.fullmatch(r'-?\d+', v) for v in vals):
                    types.append('INTEGER')
                elif vals and all(re.fullmatch(r'-?\d*\.?\d+', v) for v in vals):
                    types.append('DECIMAL')
                elif vals and all(re.fullmatch(r'\d{4}-\d{2}-\d{2}.*', v) for v in vals):
                    types.append('DATE')
                else:
                    types.append('TEXT')
            t = f[:-4]
            self.c.execute(f'CREATE TABLE {qi(t)} ({", ".join(f"{qi(h)} {ty}" for h, ty in zip(head, types))})')
            self.c.executemany(f'INSERT INTO {qi(t)} VALUES ({",".join("?" * len(head))})',
                               [[(r[i] if i < len(r) and r[i] != '' else None) for i in range(len(head))] for r in body])
        self.c.execute('PRAGMA query_only = 1')


class PostgresSource:
    """PostgreSQL via psycopg2. The password is read from an environment variable,
    never stored in Cairn."""
    kind = 'postgres'

    def __init__(self, config, base_dir):
        try:
            import psycopg2  # noqa: F401
        except ImportError:
            raise ConnectorError('The PostgreSQL driver is not installed on the Cairn server. Run: pip install psycopg2-binary')
        import psycopg2
        pw = os.environ.get(config.get('passwordEnv') or '', '')
        self._args = (config, base_dir)
        self.c = psycopg2.connect(host=config.get('host', 'localhost'), port=int(config.get('port') or 5432),
                                  dbname=config.get('database'), user=config.get('user'), password=pw, connect_timeout=8,
                                  options='-c default_transaction_read_only=on')
        # not autocommit: every statement runs in a READ ONLY transaction that Cairn always rolls back
        self.c.set_session(readonly=True, autocommit=False)
        self._in_check = False
        self.schemas = [s.strip() for s in (config.get('schemas') or 'public').split(',') if s.strip()]

    def close(self):
        self.c.close()

    def isolated(self):
        """A second connection for one custom-SQL check, so nothing the query changes in its session can reach later checks."""
        return PostgresSource(*self._args)

    @contextmanager
    def budget(self, seconds):
        """One check: a read-only transaction with its own statement_timeout, rolled back whatever happens."""
        self.c.rollback()
        self._in_check = True
        try:
            cur = self.c.cursor()
            cur.execute("SELECT set_config('statement_timeout', %s, true)", (str(int(seconds * 1000)),))
            cur.close()
            yield self
        finally:
            self._in_check = False
            try:
                self.c.rollback()
            except Exception:
                pass

    def _q(self, sql, params=(), limit=None):
        cur = self.c.cursor()
        try:
            cur.execute(sql, params)
            return cur.fetchall() if limit is None else cur.fetchmany(limit)
        finally:
            cur.close()
            if not self._in_check:
                self.c.rollback()

    def tables(self):
        rows = self._q('''SELECT table_schema, table_name, table_type FROM information_schema.tables
                          WHERE table_schema = ANY(%s) ORDER BY 1, 2''', (self.schemas,))
        out = []
        for s, n, t in rows:
            sql = None
            if t == 'VIEW':
                sql = self._q('SELECT view_definition FROM information_schema.views WHERE table_schema=%s AND table_name=%s', (s, n))[0][0]
            out.append({'name': f'{s}.{n}', 'kind': 'view' if t == 'VIEW' else 'table', 'sql': sql})
        return out

    def columns(self, table):
        s, n = table.split('.', 1)
        return [{'name': c, 'type': t.upper(), 'nullable': nl == 'YES', 'pk': False} for c, t, nl in self._q(
            'SELECT column_name, data_type, is_nullable FROM information_schema.columns WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position', (s, n))]

    def query(self, sql, params=(), limit=None):
        # Cairn writes checks in one dialect; PostgreSQL spells two things differently.
        return self._q(sql.replace(' REGEXP ', ' ~ ').replace('%', '%%').replace('?', '%s'), params, limit)


KINDS = {'sqlite': SQLiteSource, 'csv': CSVSource, 'postgres': PostgresSource}
KIND_LABEL = {'sqlite': 'SQLite database', 'csv': 'CSV folder', 'postgres': 'PostgreSQL'}


def open_source(conn, base_dir):
    cls = KINDS.get(conn['kind'])
    if not cls:
        raise ConnectorError('Unknown connector type')
    try:
        return cls(conn.get('config') or {}, base_dir)
    except ConnectorError:
        raise
    except Exception as e:  # driver errors, bad credentials, unreachable host
        raise ConnectorError(str(e).strip().splitlines()[0][:300])


def tref(src, table):
    """SQL reference to a table: Postgres uses schema.table, SQLite one quoted name."""
    if isinstance(src, PostgresSource):
        s, n = table.split('.', 1)
        return f'{qi(s)}.{qi(n)}'
    return qi(table)


# ------------------------------------------------------------------ lineage from SQL
KEYWORDS = set('''select from where join left right inner outer full cross on and or not as group by order having limit union all
distinct case when then else end is null in like between exists asc desc current_timestamp current_date true false interval cast
over partition with using natural'''.split())
AGG = re.compile(r'\b(sum|count|avg|min|max|group_concat|string_agg)\s*\(', re.I)


def _strip(sql):
    sql = re.sub(r'--[^\n]*', ' ', sql)
    return re.sub(r'/\*.*?\*/', ' ', sql, flags=re.S)


def _split_top(s, sep=','):
    parts, depth, cur, q = [], 0, '', None
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in '"\'':
            q = ch
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == sep and depth == 0:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    return [p.strip() for p in parts]


def _find_top(sql, word, start=0):
    depth, q, i, w = 0, None, start, word.lower()
    low = sql.lower()
    while i < len(sql):
        ch = sql[i]
        if q:
            if ch == q:
                q = None
        elif ch in '"\'':
            q = ch
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        elif depth == 0 and low.startswith(w, i) and (i == 0 or not (low[i - 1].isalnum() or low[i - 1] == '_')) \
                and (i + len(w) >= len(low) or not (low[i + len(w)].isalnum() or low[i + len(w)] == '_')):
            return i
        i += 1
    return -1


def _unq(name):
    name = name.strip()
    return name[1:-1].replace('""', '"') if name.startswith('"') and name.endswith('"') else name


def _split_ctes(sql):
    """Split 'WITH a AS (...), b AS (...) SELECT ...' into ([(name, query)], final_select)."""
    i = re.match(r'\s*with\s+(recursive\s+)?', sql, re.I).end()
    ctes = []
    while True:
        m = re.match(r'\s*("(?:[^"]|"")+"|\w+)\s*(\([^)]*\))?\s*as\s*\(', sql[i:], re.I)
        if not m:
            raise ValueError('Could not read the WITH clause')
        name = _unq(m.group(1))
        j = i + m.end()
        depth, k, q = 1, j, None
        while k < len(sql) and depth:
            ch = sql[k]
            if q:
                if ch == q:
                    q = None
            elif ch in '"\'':
                q = ch
            elif ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            k += 1
        ctes.append((name, sql[j:k - 1]))
        rest = sql[k:]
        c = re.match(r'\s*,', rest)
        if c:
            i = k + c.end()
            continue
        return ctes, rest


def parse_select(sql, known_columns):
    """Column-level lineage for a SELECT (optionally CREATE … AS, optionally with WITH/CTEs).
    CTE columns are resolved through to the real source columns."""
    sql = _strip(sql).strip().rstrip(';')
    m = re.search(r'\bas\s*\(?\s*(select|with)\b', sql, re.I) if re.match(r'\s*create\b', sql, re.I) else None
    if m:
        sql = sql[m.start(1):].strip()
    if not re.match(r'\s*with\b', sql, re.I):
        return _parse_simple(sql, known_columns)
    ctes, body = _split_ctes(sql)
    known = dict(known_columns)
    resolved = {}  # cte name (lower) -> {column: (inputs, kind, expr)}
    cte_sources = {}

    def expand(inputs):
        out, srcs = [], []
        for t, c in inputs:
            r = resolved.get(t.lower())
            if r is None:
                out.append((t, c))
                srcs.append(t)
            elif c in r:
                out.extend(r[c][0])
        return list(dict.fromkeys(out))

    def propagate(c):
        via = [resolved[t.lower()][col] for t, col in c['inputs'] if t.lower() in resolved and col in resolved[t.lower()]]
        kind, expr = c['kind'], c['expr']
        if via:
            kinds = {v[1] for v in via}
            kind = 'aggregate' if 'aggregate' in kinds or kind == 'aggregate' else 'derived' if (kind == 'derived' or 'derived' in kinds) else 'direct'
            deeper = [v[2] for v in via if v[1] != 'direct']
            if deeper:
                expr = f'{expr}  ⟵  {deeper[0]}'
        return dict(c, inputs=expand(c['inputs']), kind=kind, expr=expr)

    for name, q in ctes:
        p = parse_select(q, known)
        known[name] = {c['name'] for c in p['columns']}
        done = [propagate(c) for c in p['columns']]
        resolved[name.lower()] = {c['name']: (c['inputs'], c['kind'], c['expr']) for c in done}
        cte_sources[name.lower()] = [x for s_ in p['sources'] for x in (cte_sources.get(s_.lower()) or [s_])]
    p = _parse_simple(body, known)
    sources = []
    for s_ in p['sources']:
        sources.extend(cte_sources.get(s_.lower()) or [s_])
    cols = [propagate(c) for c in p['columns']]
    return {'sources': list(dict.fromkeys(sources)), 'columns': cols}


def _parse_simple(sql, known_columns):
    """Parse a single SELECT statement into column-level lineage.

    known_columns: {table_name: set(column_names)} for resolving unqualified columns.
    Returns {'sources': [tables], 'columns': [{'name', 'expr', 'kind', 'inputs': [(table, column)]}]}.
    """
    s = _find_top(sql, 'select')
    f = _find_top(sql, 'from', s + 6)
    if s < 0 or f < 0:
        raise ValueError('Not a SELECT … FROM statement')
    select_list = sql[s + 6:f]
    select_list = re.sub(r'^\s*distinct\s+', '', select_list, flags=re.I)
    rest = sql[f + 4:]
    end = min([x for x in (_find_top(rest, k) for k in ('where', 'group', 'order', 'having', 'limit', 'union')) if x >= 0] or [len(rest)])
    from_clause = re.sub(r'[()]', ' ', rest[:end])  # PostgreSQL stores joins as FROM ((a JOIN b ...) JOIN c ...)
    aliases, sources = {}, []
    for mm in re.finditer(r'(?:^|\bjoin\b|,)\s*("(?:[^"]|"")+"|[\w.]+)(?:\s+(?:as\s+)?([A-Za-z_]\w*))?', from_clause, re.I):
        tname = _unq(mm.group(1))
        if tname.lower() in KEYWORDS:
            continue
        alias = mm.group(2)
        if alias and alias.lower() in KEYWORDS:
            alias = None
        sources.append(tname)
        aliases[(alias or tname).lower()] = tname
        aliases[tname.lower()] = tname
    sources = list(dict.fromkeys(sources))
    cols = []
    for item in _split_top(select_list):
        am = re.search(r'\s+as\s+("(?:[^"]|"")+"|\w+)\s*$', item, re.I)
        im = None if am else re.search(r'^(.*[\w)"])\s+("(?:[^"]|"")+"|[A-Za-z_]\w*)\s*$', item, re.S)
        if im and _unq(im.group(2)).lower() in KEYWORDS:
            im = None
        if am:
            expr, name = item[:am.start()].strip(), _unq(am.group(1))
        elif im:
            expr, name = im.group(1).strip(), _unq(im.group(2))
        else:
            expr = item
            name = _unq(re.split(r'\.', item)[-1])
        if expr.strip() == '*':
            for t in sources:
                for col in sorted(known_columns.get(t, [])):
                    cols.append({'name': col, 'expr': f'{t}.{col}', 'kind': 'direct', 'inputs': [(t, col)]})
            continue
        clean = re.sub(r"'(?:[^']|'')*'", "''", expr)
        inputs = []
        for qm in re.finditer(r'("(?:[^"]|"")+"|[A-Za-z_]\w*)\.("(?:[^"]|"")+"|[A-Za-z_]\w*)', clean):
            t = aliases.get(_unq(qm.group(1)).lower())
            if t:
                inputs.append((t, _unq(qm.group(2))))
        bare = re.sub(r'("(?:[^"]|"")+"|[A-Za-z_]\w*)\.("(?:[^"]|"")+"|[A-Za-z_]\w*)', ' ', clean)
        for bm in re.finditer(r'\b([A-Za-z_]\w*)\b(?!\s*\()', bare):
            w = bm.group(1)
            if w.lower() in KEYWORDS or w.lower() in aliases:
                continue
            owners = [t for t in sources if w in known_columns.get(t, set())]
            if len(owners) == 1:
                inputs.append((owners[0], w))
        inputs = list(dict.fromkeys(inputs))
        direct = len(inputs) == 1 and re.fullmatch(r'\s*(?:[\w"]+\.)?[\w"]+\s*', expr) is not None
        kind = 'direct' if direct else 'aggregate' if AGG.search(expr) else 'derived' if inputs else 'constant'
        cols.append({'name': name, 'expr': ' '.join(expr.split()), 'kind': kind, 'inputs': inputs})
    return {'sources': sources, 'columns': cols}


# ------------------------------------------------------------------ profiling
NUMERIC = re.compile(r'INT|DEC|NUM|REAL|FLOAT|DOUBLE|MONEY', re.I)
DATEISH = re.compile(r'DATE|TIME', re.I)
SENSITIVE_NAME = re.compile(r'email|name|birth|dob|phone|address|ssn|passport|iban|card', re.I)
FRESH_COLS = ('loaded_at', 'updated_at', '_loaded_at', 'etl_loaded_at', 'ingested_at')


# ---- personal-data detection from the values themselves (sampled in memory, never stored)
def _luhn(d):
    total, alt = 0, False
    for ch in reversed(d):
        n = int(ch)
        if alt:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
        alt = not alt
    return total % 10 == 0


def _iban_ok(v):
    v = v.replace(' ', '').upper()
    if not re.fullmatch(r'[A-Z]{2}\d{2}[A-Z0-9]{11,30}', v):
        return False
    num = ''.join(str(int(ch, 36)) for ch in v[4:] + v[:4])
    return int(num) % 97 == 1


DETECTORS = [  # (label, classification to suggest, test)
    ('Email address', 'PII', lambda v: re.fullmatch(r'[^@\s]+@[^@\s]+\.[A-Za-z]{2,}', v) is not None),
    ('Payment card number', 'Sensitive', lambda v: re.fullmatch(r'(?:\d[ -]?){13,19}', v) is not None and _luhn(re.sub(r'\D', '', v))),
    ('IBAN', 'Sensitive', _iban_ok),
    ('US Social Security number', 'PII', lambda v: re.fullmatch(r'(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}', v) is not None),
    ('Phone number', 'PII', lambda v: re.fullmatch(r'\+?[\d\s().-]{7,20}', v) is not None and re.search(r'[\s().+-]', v) is not None
                                       and 8 <= len(re.sub(r'\D', '', v)) <= 15 and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v)),
    ('IP address', 'PII', lambda v: re.fullmatch(r'(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)', v) is not None),
]
DETECT_SHARE = 60.0  # percent of sampled values that must match


def detect_personal(values, column_name=''):
    """What personal or sensitive data a sample of values looks like. Returns [{type, share, suggest}]."""
    vals = [str(v).strip() for v in values if v is not None and str(v).strip()]
    out = []
    if len(vals) >= 5:
        for label, cls, test in DETECTORS:
            hits = sum(1 for v in vals if test(v))
            share = round(100 * hits / len(vals), 1)
            if share >= DETECT_SHARE:
                out.append({'type': label, 'share': share, 'suggest': cls})
                break  # the first (most specific) match is the answer
    if not out and re.search(r'birth|dob', column_name, re.I) and vals and sum(1 for v in vals if re.match(r'\d{4}-\d{2}-\d{2}', v)) / len(vals) > .6:
        out.append({'type': 'Date of birth', 'share': 100.0, 'suggest': 'PII'})
    return out


def profile_table(src, table, cols, sensitive_cols):
    ref = tref(src, table)
    rows = src.query(f'SELECT COUNT(*) FROM {ref}')[0][0]
    out = {}
    for col in cols:
        n, ty = col['name'], col['type']
        c = qi(n)
        if re.search(r'BOOL', ty, re.I):
            r = src.query(f'SELECT COUNT({c}), COUNT(DISTINCT {c}) FROM {ref}')[0]
            r = (r[0], r[1], None, None)
            mn = mx = mean = None
        elif NUMERIC.search(ty):
            r = src.query(f'SELECT COUNT({c}), COUNT(DISTINCT {c}), MIN({c}), MAX({c}), AVG({c}) FROM {ref}')[0]
            mn, mx, mean = r[2], r[3], (round(float(r[4]), 2) if r[4] is not None else None)
        else:
            r = src.query(f'SELECT COUNT({c}), COUNT(DISTINCT {c}), MIN({c}), MAX({c}) FROM {ref}')[0]
            mn, mx, mean = r[2], r[3], None
            if not DATEISH.search(ty):
                lr = src.query(f'SELECT MIN(LENGTH({c})), MAX(LENGTH({c})) FROM {ref}')[0]
                mn = f'{lr[0]} chars' if lr[0] is not None else None
                mx = f'{lr[1]} chars' if lr[1] is not None else None
        nonnull, distinct = r[0], r[1]
        hide = n in sensitive_cols or SENSITIVE_NAME.search(n)
        samples = [] if hide else [str(x[0])[:60] for x in src.query(f'SELECT DISTINCT {c} FROM {ref} WHERE {c} IS NOT NULL LIMIT 4')]
        detected = [] if re.search(r'BOOL', ty, re.I) else detect_personal([x[0] for x in src.query(f'SELECT {c} FROM {ref} WHERE {c} IS NOT NULL LIMIT 200')], n)
        out[n] = {
            'nullPct': round(100 * (rows - nonnull) / rows, 2) if rows else 0,
            'distinctPct': round(100 * distinct / nonnull, 2) if nonnull else 0,
            'min': None if mn is None else str(mn), 'max': None if mx is None else str(mx),
            'mean': mean, 'samples': [] if detected else samples, 'samplesWithheld': bool(hide or detected), 'detected': detected,
        }
    last = None
    names = [c['name'] for c in cols]
    fc = next((x for x in FRESH_COLS if x in names), None)
    if fc:
        last = src.query(f'SELECT MAX({qi(fc)}) FROM {ref}')[0][0]
    return rows, out, (str(last) if last is not None else None), fc


# ------------------------------------------------------------------ scanning
def _asset(name, type_, domain, owner, desc='', attrs=None):
    ts = now()
    return {'id': new_id('as'), 'name': name, 'type': type_, 'domainId': domain, 'status': 'Accepted', 'description': desc,
            'owner': owner, 'steward': None, 'classifications': [], 'attrs': attrs or {}, 'tier': None, 'certified': None,
            'reviewers': [], 'followers': [], 'votes': {'up': [], 'down': []}, 'versions': [], 'version': 1.0,
            'comments': [], 'createdAt': ts, 'updatedAt': ts}


def fmt_int(n):
    return f'{int(n):,}'


ROW_DROP, ROW_JUMP, NULL_RISE = 0.30, 0.50, 10.0  # anomaly thresholds: -30% rows, +50% rows, +10 points of nulls


def scan(store, conn, base_dir, actor):
    """Harvest schema, row counts, profiles and lineage from one connection into the workspace."""
    ws = store.collections(['assets', 'relations', 'domains', 'users', 'tasks'])
    assets = {a['id']: a for a in ws['assets']}
    by_name = {a['name'].lower(): a for a in ws['assets'] if a['type'] in ('Database', 'Table', 'Column')}
    rels = ws['relations']
    rel_key = {(r['type'], r['source'], r['target']): r for r in rels}
    up_assets, up_rels, del_rels, notes = {}, {}, [], []
    anomalies, seen_kinds = [], {}
    owner = conn.get('owner') or 'u1'
    t0 = datetime.now(timezone.utc)

    def put(a):
        assets[a['id']] = a
        up_assets[a['id']] = a
        by_name[a['name'].lower()] = a

    def link(type_, s, t, **extra):
        k = (type_, s, t)
        r = rel_key.get(k)
        if r is None:
            r = {'id': new_id('r'), 'type': type_, 'source': s, 'target': t}
            rel_key[k] = r
        changed = False
        for kk, vv in extra.items():
            if r.get(kk) != vv:
                r[kk] = vv
                changed = True
        if changed or r['id'] not in {x['id'] for x in rels}:
            up_rels[r['id']] = r
        return r

    src = open_source(conn, base_dir)
    try:
        dbname = conn['config'].get('databaseName') or conn['name']
        dba = assets.get(conn.get('database_asset') or '') or by_name.get(dbname.lower())
        if not dba:
            dom = next((d['id'] for d in ws['domains'] if d.get('type') == 'Physical Data Dictionary'), ws['domains'][0]['id'] if ws['domains'] else None)
            dba = _asset(dbname, 'Database', dom, owner, f'Harvested from the {conn["name"]} connection.', {'Platform': KIND_LABEL.get(conn['kind'], conn['kind'])})
            put(dba)
        conn['database_asset'] = dba['id']
        domain = dba.get('domainId')
        tables = src.tables()

        # A table name another source already owns gets this database's name in front, so two
        # sources with a "crm.customers" never overwrite each other's catalog entries.
        def owned_elsewhere(a):
            o = (a.get('source') or {}).get('conn')
            return bool(o) and o != conn['id']
        catname = {}
        for t in tables:
            q = f'{dbname}.{t["name"]}'
            hit = by_name.get(t['name'].lower())
            catname[t['name']] = q if q.lower() in by_name or (hit and owned_elsewhere(hit)) else t['name']
        resolve = lambda n: by_name.get(catname.get(n, n).lower())
        seen_tables, added_cols, missing_cols, new_tables = set(), [], [], []
        known = {}
        stamp = now()
        for t in tables:
            cols = src.columns(t['name'])
            known[t['name']] = {c['name'] for c in cols}
            tname = catname[t['name']]
            ta = by_name.get(tname.lower())
            if not ta:
                ta = _asset(tname, 'Table', domain, owner, f'{"View" if t["kind"] == "view" else "Table"} harvested from {conn["name"]}.')
                new_tables.append(tname)
            else:
                ta = dict(ta)
            seen_tables.add(ta['id'])
            col_assets = {}
            cur_kids = {r['target'] for r in rels if r['type'] == 'contains' and r['source'] == ta['id']}
            sensitive = {a['name'].split('.')[-1] for a in assets.values() if a['id'] in cur_kids and set(a.get('classifications') or []) & {'PII', 'Sensitive'}}
            rows, prof, last_loaded, fresh_col = profile_table(src, t['name'], cols, sensitive)
            prev_rows = [h['rows'] for h in ((ta.get('live') or {}).get('history') or []) if not h.get('anomalous')][-7:]  # baseline = recent normal scans
            found = []
            if prev_rows:  # compare with the recent normal, not just the last scan, so a recovery isn't flagged
                base = statistics.median(prev_rows)
                if base > 0 and rows < base * (1 - ROW_DROP):
                    found.append(('rows-drop', f'Row count fell {100 * (base - rows) / base:.0f}% to {rows:,} (usually about {base:,.0f})'))
                elif base >= 50 and rows > base * (1 + ROW_JUMP):
                    found.append(('rows-jump', f'Row count jumped {100 * (rows - base) / base:.0f}% to {rows:,} (usually about {base:,.0f})'))
            for f in found:
                anomalies.append((ta, f[0], f[1]))
            seen_kinds[ta['id']] = {f[0] for f in found}
            hist = list((ta.get('live') or {}).get('history') or [])
            hist.append(dict({'at': stamp, 'rows': rows}, **({'anomalous': True} if found else {})))
            ta['attrs'] = dict(ta.get('attrs') or {}, **{'Row count': fmt_int(rows), 'Source': conn['name']})
            ta['live'] = {'rows': rows, 'scannedAt': stamp, 'lastLoaded': last_loaded, 'freshnessColumn': fresh_col,
                          'columns': len(cols), 'kind': t['kind'], 'history': hist[-30:], 'anomalies': [f[1] for f in found]}
            ta['source'] = {'conn': conn['id'], 'table': t['name']}
            put(ta)
            link('contains', dba['id'], ta['id'])
            for c in cols:
                cname = f'{tname}.{c["name"]}'
                ca = by_name.get(cname.lower())
                if not ca:
                    ca = _asset(cname, 'Column', domain, owner, '', {})
                    added_cols.append(cname)
                else:
                    ca = dict(ca)
                attrs = dict(ca.get('attrs') or {})
                attrs['Data type'] = c['type']
                attrs['Nullable'] = 'Yes' if c['nullable'] else 'No'
                attrs.pop('Source status', None)
                ca['attrs'] = attrs
                old_live = ca.get('live') or {}
                new_null = (prof.get(c['name']) or {}).get('nullPct')
                null_hist = (old_live.get('nullHistory') or ([old_live['nullPct']] if old_live.get('nullPct') is not None else []))[-7:]
                col_found = []
                if null_hist and new_null is not None:
                    base_null = statistics.median(null_hist)
                    if new_null - base_null >= NULL_RISE and new_null >= 5:
                        col_found.append(('nulls', f'Empty values in {c["name"]} rose from {base_null:.1f}% to {new_null:.1f}%'))
                for f in col_found:
                    anomalies.append((ca, f[0], f[1]))
                seen_kinds[ca['id']] = {f[0] for f in col_found}
                ca['live'] = dict(prof.get(c['name'], {}), scannedAt=stamp, rows=rows, nullHistory=(null_hist + [new_null])[-30:] if new_null is not None and not col_found else null_hist,
                                  anomalies=[f[1] for f in col_found])
                ca['source'] = {'conn': conn['id'], 'table': t['name'], 'column': c['name']}
                put(ca)
                col_assets[c['name']] = ca
                link('contains', ta['id'], ca['id'])
            for kid in cur_kids:
                k = assets.get(kid)
                if k and k['type'] == 'Column' and k['name'].split('.')[-1] not in known[t['name']]:
                    k = dict(k)
                    if (k.get('attrs') or {}).get('Source status') != 'Missing in source':
                        missing_cols.append(k['name'])
                    k['attrs'] = dict(k.get('attrs') or {}, **{'Source status': 'Missing in source'})
                    put(k)
        # tables that disappeared from the source
        missing_tables = []
        for r in rels:
            if r['type'] == 'contains' and r['source'] == dba['id'] and r['target'] not in seen_tables:
                k = assets.get(r['target'])
                if k and (k.get('source') or {}).get('conn') == conn['id']:
                    k = dict(k)
                    if (k.get('attrs') or {}).get('Source status') != 'Missing in source':
                        missing_tables.append(k['name'])
                    k['attrs'] = dict(k.get('attrs') or {}, **{'Source status': 'Missing in source'})
                    put(k)

        # lineage: SQL models folder and view definitions
        all_known = dict(known)
        for a in assets.values():
            if a['type'] == 'Column' and '.' in a['name']:
                tbl, col = a['name'].rsplit('.', 1)
                all_known.setdefault(tbl, set()).add(col)
        models = []
        mdir = conn['config'].get('modelsDir')
        if mdir:
            mpath = mdir if os.path.isabs(mdir) else os.path.join(base_dir, mdir)
            if os.path.isdir(mpath):
                for f in sorted(os.listdir(mpath)):
                    if f.endswith('.sql'):
                        text = open(os.path.join(mpath, f), encoding='utf-8').read()
                        m = re.search(r'--\s*model:\s*([\w.]+)', text)
                        models.append((m.group(1) if m else re.sub(r'^\d+_', '', f[:-4]), text, f'model {f}'))
            else:
                notes.append(f'Models folder not found: {mdir}')
        for t in tables:
            if t['kind'] == 'view' and t.get('sql'):
                models.append((t['name'], t['sql'], f'view {t["name"]}'))
        if not models:
            notes.append('No views or SQL models here, so lineage starts at this source. Downstream links come from the sources that read it.')
        origin = f'scan:{conn["id"]}'
        produced = set()
        col_edges = tab_edges = 0
        for target, text, label in models:
            ta = resolve(target)
            if not ta:
                notes.append(f'{label}: target {target} is not in the catalog')
                continue
            try:
                parsed = parse_select(text, all_known)
            except Exception as e:
                notes.append(f'{label}: could not parse ({e})')
                continue
            for s in parsed['sources']:
                sa = resolve(s)
                if sa:
                    r = link('feeds', sa['id'], ta['id'], origin=origin, via=label)
                    produced.add(r['id'])
                    tab_edges += 1
            for col in parsed['columns']:
                tc = by_name.get(f'{catname.get(target, target)}.{col["name"]}'.lower())
                if not tc:
                    continue
                for (st, sc) in col['inputs']:
                    sca = by_name.get(f'{catname.get(st, st)}.{sc}'.lower())
                    if sca:
                        r = link('feeds', sca['id'], tc['id'], origin=origin, via=label, expr=col['expr'], transform=col['kind'])
                        produced.add(r['id'])
                        col_edges += 1
        for r in rels:
            if r.get('origin') == origin and r['id'] not in produced:
                del_rels.append(r['id'])
    finally:
        src.close()

    notifs, activity = [], []

    # anomalies: open an incident for each new one; note recoveries on open ones
    open_anom = {(t.get('assetId'), t.get('anomaly')): t for t in ws['tasks'] if t.get('status') == 'Open' and t.get('anomaly')}
    new_tasks, upd_tasks = [], []
    for a, kind, detail in anomalies:
        if (a['id'], kind) in open_anom:
            continue
        sev = 'Critical' if a.get('tier') == 1 else 'High' if a.get('tier') == 2 else 'Medium'
        who = a.get('steward') or a.get('owner') or actor
        new_tasks.append({'id': new_id('tk'), 'type': 'Issue', 'title': f'Anomaly on {a["name"]}', 'anomaly': kind, 'assetId': a['id'], 'assignee': who,
                          'severity': sev, 'stage': 'New', 'status': 'Open', 'createdAt': stamp, 'createdBy': actor,
                          'note': f'{detail}. Detected by the {conn["name"]} scan.'})
        for u in {who, *(a.get('followers') or [])}:
            if u and u != actor:
                notifs.append({'id': new_id('nt'), 'user': u, 'at': stamp, 'read': False, 'kind': 'incident', 'href': '#/quality?tab=incidents', 'text': f'{sev} anomaly on {a["name"]}: {detail}'})
        activity.append({'id': new_id('ev'), 'at': stamp, 'user': actor, 'assetId': a['id'], 'assetName': a['name'], 'verb': 'detected an anomaly on', 'detail': detail})
    for (aid, kind), t in open_anom.items():
        if aid in seen_kinds and kind not in seen_kinds[aid] and not t.get('recoveredAt'):
            upd_tasks.append(dict(t, recoveredAt=stamp, note=(t.get('note') or '') + f' Back to normal at the {stamp[:10]} scan.'))
            if t.get('assignee') and t['assignee'] != actor:
                notifs.append({'id': new_id('nt'), 'user': t['assignee'], 'at': stamp, 'read': False, 'kind': 'incident', 'href': '#/quality?tab=incidents',
                               'text': f'{assets[aid]["name"] if aid in assets else "An asset"} is back to normal. You can resolve the anomaly incident.'})

    # schema drift notifications
    first_scan = not conn.get('last_scan')
    drift = {'added': [] if first_scan else [c for c in added_cols if c.rsplit('.', 1)[0] not in new_tables],
             'missing': missing_cols, 'missingTables': missing_tables, 'newTables': [] if first_scan else new_tables}
    if missing_cols or missing_tables:
        dropped = missing_tables + missing_cols
        for name in dropped:
            a = by_name.get(name.lower())
            parent = by_name.get(name.rsplit('.', 1)[0].lower()) if a and a['type'] == 'Column' else a
            who = {x for x in [(parent or {}).get('owner'), (parent or {}).get('steward'), *((parent or {}).get('followers') or [])] if x}
            for u in who:
                notifs.append({'id': new_id('nt'), 'user': u, 'at': stamp, 'read': False, 'kind': 'schema', 'href': f'#/asset/{(parent or a)["id"]}',
                               'text': f'Schema change in {conn["name"]}: {name} is no longer in the source'})
        activity.append({'id': new_id('ev'), 'at': stamp, 'user': actor, 'assetId': dba['id'], 'assetName': dba['name'],
                         'verb': 'detected a schema change in', 'detail': f'{len(dropped)} object(s) missing from the source'})
    activity.append({'id': new_id('ev'), 'at': stamp, 'user': actor, 'assetId': dba['id'], 'assetName': dba['name'], 'verb': 'scanned',
                     'detail': f'{len(tables)} tables, {sum(len(v) for v in known.values())} columns, {col_edges} column lineage links'})
    store.write({'assets': {'upsert': list(up_assets.values())}, 'relations': {'upsert': list(up_rels.values()), 'delete': del_rels},
                 'notifications': {'upsert': notifs}, 'activity': {'upsert': activity}, 'tasks': {'upsert': new_tasks + upd_tasks}}, actor)
    secs = round((datetime.now(timezone.utc) - t0).total_seconds(), 2)
    summary = {'tables': len(tables), 'columns': sum(len(v) for v in known.values()), 'newColumns': len(added_cols),
               'newTables': len(new_tables), 'missing': len(missing_cols) + len(missing_tables), 'tableLineage': tab_edges,
               'columnLineage': col_edges, 'removedLineage': len(del_rels), 'anomalies': len(new_tasks), 'recovered': len(upd_tasks),
               'detected': sum(1 for a in up_assets.values() if (a.get('live') or {}).get('detected') and not set(a.get('classifications') or []) & {'PII', 'Sensitive'}), 'seconds': secs, 'notes': notes, 'drift': drift}
    conn.update(last_scan=stamp, last_status='ok', last_summary=summary)
    store.save_connection(conn)
    return summary


# ------------------------------------------------------------------ quality checks
CHECK_KINDS = {
    'not_null': 'Column is populated',
    'unique': 'Values are unique',
    'regex': 'Values match a pattern',
    'range': 'Values within a range',
    'allowed': 'Values from an allowed list',
    'freshness': 'Data loaded recently',
    'row_count': 'Row count at least',
    'sql': 'Custom SQL (returns a % score)',
}


def _bound(v):
    """Allow relative dates like 'today', 'today-13y', 'today+0d' in range checks."""
    if v is None or v == '':
        return None
    s = str(v).strip()
    m = re.fullmatch(r'today(?:([+-])(\d+)([dy]))?', s, re.I)
    if not m:
        try:
            return float(s) if re.fullmatch(r'-?\d+(\.\d+)?', s) else s
        except ValueError:
            return s
    d = datetime.now(timezone.utc).date()
    if m.group(1):
        n = int(m.group(2)) * (365 if m.group(3).lower() == 'y' else 1)
        d = d + timedelta(days=n if m.group(1) == '+' else -n)
    return d.isoformat()


def _parse_ts(v):
    s = str(v).strip().replace('Z', '+00:00').replace(' ', 'T', 1)
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


TIMEOUT_MESSAGE = 'The check took too long and was stopped.'


def check_error_message(e, kind=None):
    """What anyone may be told about a check that failed. The text is chosen by the kind of error and never copies the
    exception's own message, because that message can quote values from the data (`could not convert string to float: 'a@b.c'`)."""
    if isinstance(e, CheckError):
        return str(e)
    if isinstance(e, ConnectorError):
        return 'The source could not be opened.'
    msg = str(e)
    code = getattr(e, 'pgcode', None)
    if isinstance(e, sqlite3.Error) and 'interrupted' in msg.lower() or code == '57014':
        return TIMEOUT_MESSAGE
    if re.match(r'(?i)no such (table|column)', msg) or code in ('42P01', '42703'):
        return 'The table or column was not found in the source. Scan the source again.'
    if kind == 'sql':
        m = re.match(r'near "([^"\n]{1,40})": syntax error$', msg)
        if m:
            return f'The query failed: syntax error near "{m.group(1)}"'
        if code == '42601' or msg.lower().startswith(('incomplete input', 'unrecognized token')):
            return 'The query failed: syntax error.'
        return 'The query failed.'
    return 'The check could not be run.'


def scan_error_message(e, admin=False):
    """What to say about a source that could not be opened or scanned. An admin, who set the source up, sees what the driver said
    (host, path, user, reason); everyone else is told only that it failed, because that text names the connection's details."""
    if isinstance(e, ConnectorError):
        return str(e)[:300] if admin else 'The source could not be opened. Ask an admin to check the connection.'
    return f'The source returned an error ({type(e).__name__}).'


def run_check(src, table, check, sensitive=False, timeout=None):
    """Execute one check inside a time budget. Returns dict(pass=%, rows=n, failed=n, sql=str, detail=str, samples=[...]).
    Custom SQL gets a connection of its own where the connector supports it (PostgreSQL)."""
    timeout = CHECK_TIMEOUT if timeout is None else timeout
    own = src.isolated() if check.get('kind') == 'sql' and hasattr(src, 'isolated') else None
    try:
        with (own or src).budget(timeout) as s:
            res = _run_check(s, table, check)
            sample_sql = res.pop('_sample', None)
            if sample_sql and res.get('failed'):
                if sensitive:
                    res['samplesWithheld'] = True
                else:
                    try:
                        res['samples'] = [str(r[0])[:60] for r in s.query(*sample_sql)][:5]
                    except Exception:
                        pass
    finally:
        if own:
            own.close()
    return res


def _run_check(src, table, check):
    kind = check.get('kind')
    ref = tref(src, table)
    col = qi(check['column']) if check.get('column') else None
    if kind in ('not_null', 'unique', 'regex', 'range', 'allowed') and not col:
        raise CheckError('This check needs a column')
    sample = None
    if kind == 'not_null':
        sql = f'SELECT COUNT(*), COUNT(*) - COUNT({col}) FROM {ref}'
        total, bad = src.query(sql)[0]
    elif kind == 'unique':
        sql = f'SELECT COUNT({col}), COUNT({col}) - COUNT(DISTINCT {col}) FROM {ref}'
        total, bad = src.query(sql)[0]
        sample = (f'SELECT {col} FROM {ref} WHERE {col} IS NOT NULL GROUP BY {col} HAVING COUNT(*) > 1 LIMIT 5', ())
    elif kind == 'regex':
        pattern = check.get('pattern') or '.*'
        if not isinstance(pattern, str) or len(pattern) > REGEX_MAX_PATTERN:
            raise CheckError(f'A pattern can be at most {REGEX_MAX_PATTERN} characters long')
        try:
            re.compile(pattern)
        except re.error:
            raise CheckError('That pattern is not a valid regular expression')
        if risky_pattern(pattern):
            raise CheckError('That pattern could take too long to run (a repeat inside a repeat, or many open-ended repeats). Simplify it.')
        look = f'SELECT {col} AS v FROM {ref} WHERE {col} IS NOT NULL LIMIT {REGEX_MAX_ROWS}'  # a cap on the rows a pattern is run against
        sql = f'SELECT COUNT(v), SUM(CASE WHEN v REGEXP ? THEN 0 ELSE 1 END) FROM ({look}) AS t'
        total, bad = src.query(sql, (pattern,))[0]
        sample = (f'SELECT DISTINCT v FROM ({look}) AS t WHERE NOT (v REGEXP ?) LIMIT 5', (pattern,))
        capped = int(total or 0) >= REGEX_MAX_ROWS
    elif kind == 'range':
        lo, hi = _bound(check.get('min')), _bound(check.get('max'))
        cond, params = [], []
        if lo is not None:
            cond.append(f'{col} < ?')
            params.append(lo)
        if hi is not None:
            cond.append(f'{col} > ?')
            params.append(hi)
        if not cond:
            raise CheckError('Set a minimum or maximum')
        sql = f'SELECT COUNT({col}), SUM(CASE WHEN {" OR ".join(cond)} THEN 1 ELSE 0 END) FROM {ref} WHERE {col} IS NOT NULL'
        total, bad = src.query(sql, tuple(params))[0]
        sample = (f'SELECT DISTINCT {col} FROM {ref} WHERE {" OR ".join(cond)} LIMIT 5', tuple(params))
    elif kind == 'allowed':
        vals = [v.strip() for v in str(check.get('values') or '').split(',') if v.strip()]
        if not vals:
            raise CheckError('List the allowed values')
        sql = f'SELECT COUNT({col}), SUM(CASE WHEN {col} IN ({",".join("?" * len(vals))}) THEN 0 ELSE 1 END) FROM {ref} WHERE {col} IS NOT NULL'
        total, bad = src.query(sql, tuple(vals))[0]
        sample = (f'SELECT DISTINCT {col} FROM {ref} WHERE {col} IS NOT NULL AND {col} NOT IN ({",".join("?" * len(vals))}) LIMIT 5', tuple(vals))
    elif kind == 'freshness':
        fcol = col or qi('loaded_at')
        sql = f'SELECT COUNT(*), MAX({fcol}) FROM {ref}'
        total, last = src.query(sql)[0]
        hours = float(check.get('hours') or 24)
        ts = _parse_ts(last) if last else None
        age = (datetime.now(timezone.utc) - ts).total_seconds() / 3600 if ts else None
        ok = age is not None and age <= hours
        return {'pass': 100.0 if ok else 0.0, 'rows': total, 'failed': 0 if ok else total, 'sql': sql,
                'detail': f'Last load {age:.1f}h ago (allowed {hours:g}h)' if age is not None else 'No load timestamp found'}
    elif kind == 'row_count':
        sql = f'SELECT COUNT(*) FROM {ref}'
        total = src.query(sql)[0][0]
        need = float(check.get('min') or 1)
        return {'pass': 100.0 if total >= need else round(100 * total / need, 2), 'rows': total, 'failed': 0, 'sql': sql,
                'detail': f'{total:,} rows (expected at least {need:,.0f})'}
    elif kind == 'sql':
        sql = (check.get('sql') or '').strip().rstrip(';')
        if not re.match(r'(?is)^\s*(select|with)\b', sql) or ';' in sql:
            raise CheckError('Custom checks must be a single SELECT statement')
        rows = src.query(sql, limit=1)
        try:
            val = float(rows[0][0]) if rows and rows[0] and rows[0][0] is not None else 0.0
            if not math.isfinite(val):
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            raise CheckError('The query must return a single number between 0 and 100')
        return {'pass': round(max(0.0, min(100.0, val)), 2), 'rows': None, 'failed': None, 'sql': sql, 'detail': 'Custom SQL score'}
    else:
        raise CheckError('Unknown check type')
    total, bad = int(total or 0), int(bad or 0)
    pct = 100.0 if total == 0 else round(100 * (total - bad) / total, 2)
    detail = f'{bad:,} of {total:,} rows fail' + (f' (checked the first {REGEX_MAX_ROWS:,} rows)' if locals().get('capped') else '')
    return {'pass': pct, 'rows': total, 'failed': bad, 'sql': sql, 'detail': detail, '_sample': locals().get('sample')}


def rule_target(rule, assets):
    """Find (connection id, table, column) for a rule from its asset's harvested source."""
    a = assets.get(rule.get('assetId'))
    if not a:
        return None, None, None
    s = a.get('source') or {}
    return s.get('conn'), s.get('table'), s.get('column') or None


def run_quality(store, base_dir, actor, rule_ids=None):
    ws = store.collections(['assets', 'rules', 'tasks', 'relations'])
    assets = {a['id']: a for a in ws['assets']}
    contains = {}
    for rel in ws['relations']:
        if rel.get('type') == 'contains':
            contains.setdefault(rel.get('source'), []).append(rel.get('target'))
    conns = {c['id']: c for c in store.connections()}
    open_srcs, results = {}, []
    up_rules, new_tasks, notifs, activity, rec_tasks = [], [], [], [], []
    stamp = now()
    open_by_rule = {t.get('ruleId') for t in ws['tasks'] if t.get('status') == 'Open' and t.get('ruleId')}
    try:
        for r in ws['rules']:
            if rule_ids and r['id'] not in rule_ids:
                continue
            chk = r.get('check')
            if not chk:
                results.append({'rule': r['id'], 'name': r['name'], 'status': 'manual'})
                continue
            cid, table, column = rule_target(r, assets)
            if not cid or cid not in conns:
                results.append({'rule': r['id'], 'name': r['name'], 'status': 'error', 'error': 'The asset is not linked to a connected source. Scan its source first.'})
                continue
            spec = dict(chk)
            if column and not spec.get('column') and spec.get('kind') not in ('sql', 'row_count'):
                spec['column'] = column
            try:
                if cid not in open_srcs:
                    open_srcs[cid] = open_source(conns[cid], base_dir)
                a0 = assets.get(r['assetId']) or {}
                col = spec.get('column') if isinstance(spec.get('column'), str) else None
                sens = access.check_reads_personal(r['assetId'], col, assets, contains) or bool(SENSITIVE_NAME.search(col or ''))  # no samples of personal data
                res = run_check(open_srcs[cid], table, spec, sensitive=sens)
            except Exception as e:
                msg = check_error_message(e, spec.get('kind'))  # never the exception's own text: it can quote values from the data
                results.append({'rule': r['id'], 'name': r['name'], 'status': 'error', 'error': msg})
                r = dict(r, lastError={'at': stamp, 'message': msg})
                up_rules.append(r)
                continue
            was_passing = (r['results'][-1]['pass'] >= r['threshold']) if r.get('results') else True
            r = dict(r)
            r.pop('lastError', None)
            entry = {'date': stamp[:10], 'at': stamp, 'pass': res['pass'], 'rows': res['rows'], 'failed': res['failed'], 'detail': res['detail'], 'live': True}
            if res.get('samples'):
                entry['samples'] = res['samples']
            if res.get('samplesWithheld'):
                entry['samplesWithheld'] = True
            r['results'] = (r.get('results') or []) + [entry]
            r['results'] = r['results'][-30:]
            r['lastSql'] = res['sql']
            up_rules.append(r)
            passing = res['pass'] >= r['threshold']
            results.append({'rule': r['id'], 'name': r['name'], 'status': 'pass' if passing else 'fail', 'pass': res['pass'], 'detail': res['detail']})
            a = assets.get(r['assetId'])
            if passing and not was_passing and r['id'] in open_by_rule and a:
                for t in ws['tasks']:
                    if t.get('ruleId') == r['id'] and t.get('status') == 'Open' and not t.get('recoveredAt'):
                        t2 = dict(t, recoveredAt=stamp, note=(t.get('note') or '') + f' Passing again since {stamp[:10]} ({res["pass"]:.2f}%).')
                        rec_tasks.append(t2)
                        if t.get('assignee') and t['assignee'] != actor:
                            notifs.append({'id': new_id('nt'), 'user': t['assignee'], 'at': stamp, 'read': False, 'kind': 'incident', 'href': '#/quality?tab=incidents',
                                           'text': f'“{r["name"]}” is passing again on {a["name"]}. You can resolve the incident.'})
            if was_passing and not passing and r['id'] not in open_by_rule and a:
                sev = 'Critical' if a.get('tier') == 1 else 'High' if a.get('tier') == 2 else 'Medium'
                who = a.get('steward') or a.get('owner') or actor
                new_tasks.append({'id': new_id('tk'), 'type': 'Issue', 'title': f'Rule failing: {r["name"]}', 'ruleId': r['id'], 'assetId': a['id'],
                                  'assignee': who, 'severity': sev, 'stage': 'New', 'status': 'Open', 'createdAt': stamp, 'createdBy': actor,
                                  'note': f'Latest run scored {res["pass"]:.2f}% against a {r["threshold"]}% threshold. {res["detail"]}.'})
                open_by_rule.add(r['id'])
                for u in {who, *(a.get('followers') or [])}:
                    if u and u != actor:
                        notifs.append({'id': new_id('nt'), 'user': u, 'at': stamp, 'read': False, 'kind': 'incident', 'href': '#/quality?tab=incidents',
                                       'text': f'{sev} incident: “{r["name"]}” is failing on {a["name"]}'})
                activity.append({'id': new_id('ev'), 'at': stamp, 'user': actor, 'assetId': a['id'], 'assetName': a['name'],
                                 'verb': 'opened an incident on', 'detail': f'rule “{r["name"]}” started failing'})
    finally:
        for s in open_srcs.values():
            s.close()
    store.write({'rules': {'upsert': up_rules}, 'tasks': {'upsert': new_tasks + rec_tasks}, 'notifications': {'upsert': notifs},
                 'activity': {'upsert': activity}}, actor)
    return {'results': results, 'incidents': len(new_tasks), 'recovered': len(rec_tasks), 'ran': sum(1 for x in results if x['status'] in ('pass', 'fail'))}
