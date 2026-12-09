"""Cairn persistence: one SQLite database holding the shared workspace, accounts,
sessions, connections and the audit log, plus an FTS5 search index over assets.

The workspace is stored item by item (collection + id -> JSON) with a global
revision counter, so clients can fetch only what changed since their last sync.
"""
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import threading
import traceback
from contextlib import contextmanager
import time
from datetime import datetime, timedelta, timezone

COLLECTIONS = ['users', 'communities', 'domains', 'assets', 'relations', 'rules', 'tasks', 'activity',
               'announcements', 'products', 'kpis', 'notifications', 'snapshots', 'views', 'types', 'reltypes', 'workflows', 'teams', 'access']
CAPS = {'activity': 400, 'notifications': 600, 'snapshots': 90}
ROLES = ['viewer', 'editor', 'steward', 'admin']
ROLE_LABEL = {'viewer': 'Viewer', 'editor': 'Editor', 'steward': 'Steward', 'admin': 'Admin'}
PBKDF2_ROUNDS = 240_000
SESSION_DAYS = 7
SEEDED_FLAG = 'workspaceSeeded'

SCHEMA = '''
CREATE TABLE IF NOT EXISTS items (coll TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, rev INTEGER NOT NULL,
  deleted INTEGER NOT NULL DEFAULT 0, seq INTEGER NOT NULL, updated_by TEXT, updated_at TEXT, PRIMARY KEY (coll, id));
CREATE INDEX IF NOT EXISTS items_rev ON items(rev);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, user_id TEXT UNIQUE, email TEXT UNIQUE COLLATE NOCASE,
  salt TEXT, pw TEXT, role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT, last_login TEXT);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL, created_at TEXT, expires_at TEXT);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, actor TEXT, action TEXT, target TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS connections (id TEXT PRIMARY KEY, name TEXT, kind TEXT, config TEXT, database_asset TEXT,
  owner TEXT, created_at TEXT, last_scan TEXT, last_status TEXT, last_summary TEXT);
CREATE TABLE IF NOT EXISTS api_tokens (id TEXT PRIMARY KEY, account_id TEXT NOT NULL, name TEXT, token_hash TEXT UNIQUE, prefix TEXT,
  created_at TEXT, last_used TEXT, revoked INTEGER NOT NULL DEFAULT 0);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(id UNINDEXED, name, path, type, body, tokenize='porter unicode61');

CREATE TABLE IF NOT EXISTS ai_calls (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, actor_email TEXT,
  feature TEXT NOT NULL, model TEXT NOT NULL, served_model TEXT, egress TEXT NOT NULL DEFAULT 'metadata',
  input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0, cache_read_tokens INTEGER NOT NULL DEFAULT 0,
  cache_write_tokens INTEGER NOT NULL DEFAULT 0, cost_usd REAL NOT NULL DEFAULT 0, asset_ids TEXT NOT NULL DEFAULT '[]',
  outcome TEXT NOT NULL, detail TEXT, duration_ms INTEGER, prompt_chars INTEGER);
CREATE INDEX IF NOT EXISTS ai_calls_at ON ai_calls(at);
CREATE TRIGGER IF NOT EXISTS ai_calls_no_update BEFORE UPDATE ON ai_calls BEGIN SELECT RAISE(ABORT, 'ai_calls is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ai_calls_no_delete BEFORE DELETE ON ai_calls BEGIN SELECT RAISE(ABORT, 'ai_calls is append-only'); END;

CREATE TABLE IF NOT EXISTS suggestions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, feature TEXT NOT NULL, created_by TEXT NOT NULL,
  call_id INTEGER, model TEXT NOT NULL, asset_id TEXT NOT NULL, field TEXT NOT NULL, proposed TEXT NOT NULL, base TEXT NOT NULL,
  rationale TEXT NOT NULL DEFAULT '', confidence REAL, dedupe TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','rejected','superseded')),
  decided_by TEXT, decided_at TEXT, applied TEXT, reason TEXT);
CREATE INDEX IF NOT EXISTS suggestions_status ON suggestions(status, created_at);
CREATE INDEX IF NOT EXISTS suggestions_asset ON suggestions(asset_id);
CREATE UNIQUE INDEX IF NOT EXISTS suggestions_one_pending ON suggestions(dedupe) WHERE status = 'pending';
CREATE TRIGGER IF NOT EXISTS suggestions_final BEFORE UPDATE ON suggestions WHEN OLD.status != 'pending'
  BEGIN SELECT RAISE(ABORT, 'a decided suggestion is final'); END;
CREATE TRIGGER IF NOT EXISTS suggestions_content BEFORE UPDATE OF id, created_at, feature, created_by, call_id, model, asset_id, field, proposed,
  base, rationale, confidence, dedupe ON suggestions BEGIN SELECT RAISE(ABORT, 'a suggestion’s content can’t change'); END;
CREATE TRIGGER IF NOT EXISTS suggestions_no_delete BEFORE DELETE ON suggestions BEGIN SELECT RAISE(ABORT, 'suggestions are kept'); END;

CREATE TABLE IF NOT EXISTS ai_jobs (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, created_by TEXT NOT NULL, created_email TEXT,
  feature TEXT NOT NULL, model TEXT NOT NULL, egress TEXT NOT NULL DEFAULT 'metadata', scope TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL CHECK (status IN ('submitting','running','canceling','collecting','done','failed','canceled','lost')),
  remote_id TEXT, items INTEGER NOT NULL, requests INTEGER NOT NULL, reserved_usd REAL NOT NULL, cost_usd REAL NOT NULL DEFAULT 0,
  counts TEXT NOT NULL DEFAULT '{}', suggestions INTEGER NOT NULL DEFAULT 0, invalid INTEGER NOT NULL DEFAULT 0,
  expires_at TEXT, ended_at TEXT, last_polled_at TEXT, poll_errors INTEGER NOT NULL DEFAULT 0, cancel_requested INTEGER NOT NULL DEFAULT 0,
  discard INTEGER NOT NULL DEFAULT 0, note TEXT);
CREATE INDEX IF NOT EXISTS ai_jobs_status ON ai_jobs(status);
CREATE INDEX IF NOT EXISTS ai_jobs_creator ON ai_jobs(created_by, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS ai_jobs_one_open ON ai_jobs(feature) WHERE status IN ('submitting','running','canceling','collecting');
CREATE TRIGGER IF NOT EXISTS ai_jobs_no_delete BEFORE DELETE ON ai_jobs BEGIN SELECT RAISE(ABORT, 'ai_jobs are kept'); END;

CREATE TABLE IF NOT EXISTS ai_job_requests (job_id TEXT NOT NULL, custom_id TEXT NOT NULL, asset_ids TEXT NOT NULL, refs TEXT NOT NULL,
  prompt_chars INTEGER NOT NULL, est_usd REAL NOT NULL, samples INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','done')), outcome TEXT, call_id INTEGER,
  PRIMARY KEY (job_id, custom_id));
CREATE TRIGGER IF NOT EXISTS ai_job_requests_final BEFORE UPDATE ON ai_job_requests WHEN OLD.state = 'done'
  BEGIN SELECT RAISE(ABORT, 'a settled request is final'); END;
CREATE TRIGGER IF NOT EXISTS ai_job_requests_no_delete BEFORE DELETE ON ai_job_requests BEGIN SELECT RAISE(ABORT, 'ai_job_requests are kept'); END;
'''


def _migrate(c):
    """Additive, idempotent changes that CREATE ... IF NOT EXISTS can't express. Never drops or rewrites data."""
    cols = {r[1] for r in c.execute('PRAGMA table_info(ai_calls)')}
    if 'job_id' not in cols:
        c.execute('ALTER TABLE ai_calls ADD COLUMN job_id TEXT')  # ALTER is not an UPDATE: the append-only triggers don't fire
    c.execute('CREATE INDEX IF NOT EXISTS ai_calls_job ON ai_calls(job_id)')


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def new_id(prefix):
    return prefix + '_' + secrets.token_hex(4)


class Store:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.on_write = []  # listeners fn(changes, actor, new_ids_by_coll), called after a write commits
        self._deferred = threading.local()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with self.db() as c:
            cols = [r[1] for r in c.execute('PRAGMA table_info(search)')]
            if cols and 'path' not in cols:  # index layout from an older version: rebuild it
                c.execute('DROP TABLE search')
            c.executescript(SCHEMA)
            _migrate(c)
            if not c.execute('SELECT 1 FROM search LIMIT 1').fetchone():
                self._index(c, self.load_items(c, 'assets'))
        self.seeded()  # installs from before the flag: a workspace that already holds assets is marked as set up

    def raw(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA journal_mode=WAL')
        return c

    @contextmanager
    def db(self):
        c = self.raw()
        try:
            yield c
            c.commit()
        finally:
            c.close()

    # ---------- meta ----------
    def meta(self, c, k, default=None):
        r = c.execute('SELECT v FROM meta WHERE k=?', (k,)).fetchone()
        return r[0] if r else default

    def set_meta(self, c, k, v):
        c.execute('INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (k, str(v)))

    def secret(self, name):
        """A random secret kept in the workspace database (made on first use), for signing cookies."""
        k = 'secret_' + name
        with self.db() as c:
            v = self.meta(c, k)
            if not v:
                v = secrets.token_hex(32)
                self.set_meta(c, k, v)
            return v

    def meta_value(self, k):
        with self.db() as c:
            return self.meta(c, k)

    def rev(self, c=None):
        if c is None:
            with self.db() as c2:
                return int(self.meta(c2, 'rev', 0))
        return int(self.meta(c, 'rev', 0))

    # ---------- workspace ----------
    def is_empty(self):
        """No assets right now. Use seeded() to ask whether the workspace has been set up: a workspace that starts
        with no assets by design (CAIRN_DEMO=0) is empty but seeded."""
        with self.db() as c:
            return not c.execute('SELECT 1 FROM items WHERE coll="assets" AND deleted=0 LIMIT 1').fetchone()

    def seeded(self):
        """The workspace has been set up: loaded (first run or import) or started empty. Once true it stays true, even if
        every asset is deleted, until an admin resets the demo. A database that already holds assets counts as seeded
        (and is marked, for installs from before this flag)."""
        with self.db() as c:
            if self.meta(c, SEEDED_FLAG):
                return True
            if self.meta(c, 'started') or c.execute('SELECT 1 FROM items WHERE coll="assets" AND deleted=0 LIMIT 1').fetchone():
                self.set_meta(c, SEEDED_FLAG, '1')  # 'started': a workspace begun empty by an earlier version
                return True
            return False

    def mark_seeded(self):
        with self.db() as c:
            self.set_meta(c, SEEDED_FLAG, '1')

    def clear_seeded(self):
        with self.db() as c:
            c.execute('DELETE FROM meta WHERE k=?', (SEEDED_FLAG,))

    def load_items(self, c, coll):
        return [json.loads(r['data']) for r in c.execute('SELECT data FROM items WHERE coll=? AND deleted=0 ORDER BY seq', (coll,))]

    def _hide_access_details(self, c, user_id, role, out, revs):
        """Everyone below a steward sees only the access requests they are part of, the tasks that route them, and an
        activity feed that says only that access changed (never who asked, why, or why it ended)."""
        import access
        if role is not None and access.RANK.get(role, 0) < access.RANK['steward']:
            assets = {a['id']: a for a in out['assets']}
            teams = {t['id']: t for t in out['teams']}
            everyone, all_tasks = out['access'], out['tasks']
            keep = access.visible(everyone, user_id, role, assets, teams, all_tasks)
            out['access'] = keep
            revs['access'] = {x['id']: revs['access'][x['id']] for x in keep if x['id'] in revs['access']}
            out['tasks'] = access.visible_tasks(all_tasks, all_tasks, everyone, user_id, role, assets, teams)
            revs['tasks'] = {t['id']: revs['tasks'][t['id']] for t in out['tasks'] if t['id'] in revs['tasks']}
        names = access.access_run_names(out.get('workflows'))
        out['activity'] = [access.generic_activity(e, names) for e in out['activity']]

    def workspace(self, user_id=None, role=None):
        """The whole workspace as the client expects it (notifications filtered to the user, and with `role`, access
        requests, their tasks and the activity feed filtered to what that person may see),
        plus the revision of every item for optimistic concurrency."""
        with self.db() as c:
            out = {'version': int(self.meta(c, 'schema', 3) or 3)}
            revs = {}
            for coll in COLLECTIONS:
                items, rv = [], {}
                for r in c.execute('SELECT id, data, rev FROM items WHERE coll=? AND deleted=0 ORDER BY seq', (coll,)):
                    d = json.loads(r['data'])
                    if coll == 'notifications' and user_id and d.get('user') != user_id:
                        continue
                    items.append(d)
                    rv[r['id']] = r['rev']
                out[coll] = items
                revs[coll] = rv
            out['views'] = {v['id']: v.get('list', []) for v in out['views']}
            if role is not None:
                self._hide_access_details(c, user_id, role, out, revs)
            return out, self.rev(c), revs

    def collections(self, names):
        """Read-only snapshot of some collections as lists (server-side logic)."""
        with self.db() as c:
            return {n: self.load_items(c, n) for n in names}

    def changes_since(self, since, user_id=None, role=None):
        with self.db() as c:
            rows = c.execute('SELECT coll, id, data, deleted, rev, updated_by FROM items WHERE rev>? ORDER BY seq', (since,)).fetchall()
            out, revs = {}, {}
            for r in rows:
                d = json.loads(r['data'])
                if r['coll'] == 'notifications' and user_id and d.get('user') != user_id:
                    continue
                bucket = out.setdefault(r['coll'], {'upsert': [], 'delete': [], 'by': {}})
                if r['deleted']:
                    bucket['delete'].append(r['id'])
                else:
                    bucket['upsert'].append(d)
                    bucket['by'][r['id']] = r['updated_by']
                    revs.setdefault(r['coll'], {})[r['id']] = r['rev']
            if role is not None:
                self._hide_access_changes(c, user_id, role, out, revs)
            return out, self.rev(c), revs

    def _hide_access_changes(self, c, user_id, role, out, revs):
        """The same rule as workspace(), applied to what changed since a revision."""
        import access
        if 'activity' in out:
            names = access.access_run_names(self.load_items(c, 'workflows'))
            out['activity']['upsert'] = [access.generic_activity(e, names) for e in out['activity']['upsert']]
        if access.RANK.get(role, 0) >= access.RANK['steward'] or not ({'access', 'tasks'} & set(out)):
            return
        everyone, all_tasks = self.load_items(c, 'access'), self.load_items(c, 'tasks')
        assets = {a['id']: a for a in self.load_items(c, 'assets')}
        teams = {t['id']: t for t in self.load_items(c, 'teams')}
        if 'access' in out:
            keep = access.visible(out['access']['upsert'], user_id, role, assets, teams, all_tasks)
            ids = {x['id'] for x in keep}
            out['access']['upsert'] = keep
            out['access']['by'] = {i: v for i, v in out['access']['by'].items() if i in ids}
            revs['access'] = {i: v for i, v in revs.get('access', {}).items() if i in ids}
        if 'tasks' in out:
            tasks = access.visible_tasks(out['tasks']['upsert'], all_tasks, everyone, user_id, role, assets, teams)
            ids = {t['id'] for t in tasks}
            out['tasks']['upsert'] = tasks
            out['tasks']['by'] = {i: v for i, v in out['tasks']['by'].items() if i in ids}
            revs['tasks'] = {i: v for i, v in revs.get('tasks', {}).items() if i in ids}

    def item_revs(self, c, coll, ids):
        out = {}
        for k in range(0, len(ids), 500):  # chunked: a large bulk edit stays under SQLite's variable limit
            part = ids[k:k + 500]
            q = ','.join('?' * len(part))
            for r in c.execute(f'SELECT id, rev, data, deleted, updated_by FROM items WHERE coll=? AND id IN ({q})', (coll, *part)):
                out[r['id']] = (r['rev'], json.loads(r['data']) if not r['deleted'] else None, r['updated_by'])
        return out

    def get(self, coll, item_id):
        with self.db() as c:
            r = c.execute('SELECT data FROM items WHERE coll=? AND id=? AND deleted=0', (coll, item_id)).fetchone()
            return json.loads(r['data']) if r else None

    def _new_ids(self, c, changes):
        """Ids in this batch that have never existed (not even as a deleted row)."""
        out = {}
        for coll, ch in changes.items():
            ids = [str(i['id']) for i in ch.get('upsert', [])]
            if coll in COLLECTIONS and ids:
                have = set()
                for k in range(0, len(ids), 500):
                    part = ids[k:k + 500]
                    have |= {r[0] for r in c.execute(f'SELECT id FROM items WHERE coll=? AND id IN ({",".join("?" * len(part))})', (coll, *part))}
                out[coll] = {i for i in ids if i not in have}
        return out

    def _fire(self, changes, actor, new):
        for fn in list(self.on_write):
            try:
                fn(changes, actor, new)
            except Exception:
                traceback.print_exc()

    @contextmanager
    def client_write(self):
        """Mark writes made in this block as coming from a person's browser or API client (content not made by the server)."""
        prev = getattr(self._deferred, 'client', False)
        self._deferred.client = True
        try:
            yield
        finally:
            self._deferred.client = prev

    def is_client_write(self):
        return bool(getattr(self._deferred, 'client', False))

    def flush_hooks(self):
        """Run listeners for writes made on a caller-owned connection, once that caller has committed."""
        pending, self._deferred.items = getattr(self._deferred, 'items', []), []
        for changes, actor, new in pending:
            self._fire(changes, actor, new)

    def write(self, changes, actor, c=None, hook=True):
        """Apply {coll: {'upsert': [items], 'delete': [ids]}} atomically. Returns the new revision.
        Listeners in self.on_write hear about the batch after it commits (for a caller-owned
        connection: when the caller calls flush_hooks()). hook=False skips them (bulk loads)."""
        own = c is None
        new = fire = None
        with self.lock:
            if own:
                c = self.raw()
            try:
                if hook and self.on_write:
                    new = self._new_ids(c, changes)
                    # what each access request looked like before this write, so listeners can tell a decision from an edit
                    new['access_prev'] = self.item_revs(c, 'access', [str(i['id']) for i in (changes.get('access') or {}).get('upsert', [])])
                    new['access_prev'] = {i: v[1] for i, v in new['access_prev'].items() if v[1] is not None}
                rev = self.rev(c) + 1
                seq = int(self.meta(c, 'seq', 0))
                ts = now()
                touched_assets = []
                for coll, ch in changes.items():
                    if coll not in COLLECTIONS:
                        continue
                    for item in ch.get('upsert', []):
                        iid = str(item['id'])
                        data = json.dumps(item, separators=(',', ':'), ensure_ascii=False)
                        cur = c.execute('UPDATE items SET data=?, rev=?, deleted=0, updated_by=?, updated_at=? WHERE coll=? AND id=?',
                                        (data, rev, actor, ts, coll, iid))
                        if not cur.rowcount:
                            seq += 1
                            c.execute('INSERT INTO items(coll,id,data,rev,seq,updated_by,updated_at) VALUES(?,?,?,?,?,?,?)',
                                      (coll, iid, data, rev, seq, actor, ts))
                        if coll == 'assets':
                            touched_assets.append(item)
                    for iid in ch.get('delete', []):
                        c.execute('UPDATE items SET deleted=1, rev=?, updated_by=?, updated_at=? WHERE coll=? AND id=?',
                                  (rev, actor, ts, coll, str(iid)))
                        if coll == 'assets':
                            c.execute('DELETE FROM search WHERE id=?', (str(iid),))
                    if coll in CAPS:
                        self._cap(c, coll, rev, actor, ts)
                if touched_assets:
                    self._index(c, touched_assets)
                self.set_meta(c, 'rev', rev)
                self.set_meta(c, 'seq', seq)
                if own:
                    c.commit()
                if new is not None:
                    if own:
                        fire = (changes, actor, new)  # listeners run once the lock is released
                    else:
                        self._deferred.items = getattr(self._deferred, 'items', []) + [(changes, actor, new)]
            finally:
                if own and c is not None:
                    c.close()
        if fire:
            self._fire(*fire)
        return rev

    def _cap(self, c, coll, rev, actor, ts):
        cap = CAPS[coll]
        order = 'json_extract(data,"$.date")' if coll == 'snapshots' else 'json_extract(data,"$.at")'
        extra = c.execute(f'SELECT id FROM items WHERE coll=? AND deleted=0 ORDER BY {order} DESC LIMIT -1 OFFSET ?', (coll, cap)).fetchall()
        for r in extra:
            c.execute('UPDATE items SET deleted=1, rev=?, updated_by=?, updated_at=? WHERE coll=? AND id=?', (rev, actor, ts, coll, r['id']))

    def replace_workspace(self, doc, actor):
        """Load a complete workspace document (bootstrap, reset or import)."""
        with self.lock, self.db() as c:
            c.execute('UPDATE items SET deleted=1, rev=? WHERE deleted=0', (self.rev(c) + 1,))
            c.execute('DELETE FROM search')
            changes = {}
            for coll in COLLECTIONS:
                val = doc.get(coll) or ([] if coll != 'views' else {})
                if coll == 'views':
                    val = [{'id': k, 'list': v} for k, v in val.items()]
                if coll == 'snapshots':
                    val = [dict(s, id=s.get('id') or s['date']) for s in val]
                changes[coll] = {'upsert': [x for x in val if isinstance(x, dict) and x.get('id') is not None]}
            self.set_meta(c, 'schema', doc.get('version', 3))
            rev = self.write(changes, actor, c, hook=False)
            c.commit()
            return rev

    # ---------- search ----------
    def _index(self, c, assets):
        doms = {d['id']: d.get('name', '') for d in self.load_items(c, 'domains')}
        for a in assets:
            c.execute('DELETE FROM search WHERE id=?', (a['id'],))
            name = a.get('name', '')
            leaf = name.rsplit('.', 1)[-1] if a.get('type') == 'Column' else name
            attrs = a.get('attrs') or {}
            own = f'{leaf} {leaf.replace("_", " ").replace(".", " ")} {attrs.get("Synonyms", "")}'
            path = name.replace('.', ' ').replace('_', ' ')
            body = ' '.join([a.get('description') or '', ' '.join(f'{k} {v}' for k, v in attrs.items()), ' '.join(a.get('classifications') or []), doms.get(a.get('domainId'), '')])
            c.execute('INSERT INTO search(id, name, path, type, body) VALUES(?,?,?,?,?)', (a['id'], own, path, a.get('type', ''), body))

    def reindex(self):
        with self.lock, self.db() as c:
            c.execute('DELETE FROM search')
            self._index(c, self.load_items(c, 'assets'))
            c.commit()

    def search(self, text, limit=40):
        words = [w for w in ''.join(ch if ch.isalnum() else ' ' for ch in text.lower()).split() if w]
        if not words:
            return []
        q = ' '.join(f'"{w}"*' for w in words)
        with self.db() as c:
            try:
                rows = c.execute('''SELECT id, name, bm25(search, 0, 8.0, 1.2, 1.0, 1.0) AS score,
                    snippet(search, 4, '[', ']', '…', 12) AS snip FROM search WHERE search MATCH ? ORDER BY score LIMIT ?''', (q, max(limit, 200))).fetchall()
            except sqlite3.OperationalError:
                return []
            want = ' '.join(words)
            exact = lambda r: 0 if (r['name'].lower().replace('_', ' ') + ' ').startswith(f'{want} {want} ') else 1  # the asset's own name equals the query
            rows = sorted(rows, key=lambda r: (exact(r), r['score']))[:limit]
            return [{'id': r['id'], 'score': round(-r['score'], 3), 'snippet': r['snip']} for r in rows]

    # ---------- accounts & sessions ----------
    @staticmethod
    def hash_pw(pw, salt):
        return hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()

    def create_account(self, user_id, email, password, role, c=None):
        if role not in ROLES:
            raise ValueError('Unknown role')
        salt = secrets.token_hex(16)
        own = c is None
        c = c or self.raw()
        try:
            aid = new_id('ac')
            c.execute('INSERT INTO accounts(id,user_id,email,salt,pw,role,active,created_at) VALUES(?,?,?,?,?,?,1,?)',
                      (aid, user_id, email.strip().lower(), salt, self.hash_pw(password, salt), role, now()))
            if own:
                c.commit()
            return aid
        finally:
            if own:
                c.close()

    def accounts(self):
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT id, user_id, email, role, active, created_at, last_login FROM accounts ORDER BY created_at')]

    def account(self, account_id):
        with self.db() as c:
            r = c.execute('SELECT id, user_id, email, role, active FROM accounts WHERE id=?', (account_id,)).fetchone()
            return dict(r) if r else None

    def update_account(self, account_id, **fields):
        allowed = {k: v for k, v in fields.items() if k in ('role', 'active')}
        with self.db() as c:
            for k, v in allowed.items():
                c.execute(f'UPDATE accounts SET {k}=? WHERE id=?', (v, account_id))
            if 'password' in fields:
                salt = secrets.token_hex(16)
                c.execute('UPDATE accounts SET salt=?, pw=? WHERE id=?', (salt, self.hash_pw(fields['password'], salt), account_id))
            if allowed.get('active') == 0 or 'password' in fields:
                c.execute('DELETE FROM sessions WHERE account_id=?', (account_id,))
            c.commit()

    def check_login(self, email, password):
        with self.db() as c:
            r = c.execute('SELECT * FROM accounts WHERE email=?', ((email or '').strip().lower(),)).fetchone()
            if not r:
                self.hash_pw(password or '', '00' * 16)  # equalize timing for unknown emails
                return None
            ok = hmac.compare_digest(self.hash_pw(password or '', r['salt']), r['pw'])
            if not ok or not r['active']:
                return None
            c.execute('UPDATE accounts SET last_login=? WHERE id=?', (now(), r['id']))
            c.commit()
            return dict(r)

    def new_session(self, account_id):
        token = secrets.token_urlsafe(32)
        exp = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat()
        with self.db() as c:
            c.execute('DELETE FROM sessions WHERE expires_at < ?', (datetime.now(timezone.utc).isoformat(),))
            c.execute('INSERT INTO sessions VALUES(?,?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), account_id, now(), exp))
            c.commit()
        return token

    def session_account(self, token):
        if not token:
            return None
        with self.db() as c:
            r = c.execute('''SELECT a.id, a.user_id, a.email, a.role, a.active, s.expires_at FROM sessions s JOIN accounts a ON a.id=s.account_id
                             WHERE s.token_hash=?''', (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
            if not r or not r['active'] or r['expires_at'] < datetime.now(timezone.utc).isoformat():
                return None
            return dict(r)

    def end_session(self, token):
        with self.db() as c:
            c.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256((token or '').encode()).hexdigest(),))
            c.commit()

    # ---------- backups ----------
    def backup(self, dest_dir, keep=14, label='manual', group=None):
        """Copy the live database with SQLite's online-backup API (safe while Cairn runs). Keeps the newest `keep`.
        With group='auto' (or 'manual', 'pre-import'...) only backups of that kind are counted and removed, so one kind of
        backup never pushes another out. Without a group, every backup in the folder counts."""
        os.makedirs(dest_dir, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
        path = os.path.join(dest_dir, f'cairn-{stamp}-{label}.db')
        src, dst = sqlite3.connect(self.path), sqlite3.connect(path)
        try:
            with self.lock:
                src.backup(dst)
        finally:
            src.close()
            dst.close()
        mine = [b for b in self.backups(dest_dir) if group is None or b['kind'] == group]
        for old in mine[keep:]:
            try:
                os.remove(old['path'])
            except OSError:
                pass
        return path

    @staticmethod
    def backups(dest_dir):
        if not os.path.isdir(dest_dir):
            return []
        out = []
        for f in os.listdir(dest_dir):
            if f.startswith('cairn-') and f.endswith('.db'):
                p = os.path.join(dest_dir, f)
                kind = re.sub(r'^cairn-\d{8}-\d{6}-', '', f)[:-3]  # the label: auto, manual, pre-import...
                out.append({'file': f, 'path': p, 'bytes': os.path.getsize(p), 'kind': kind,
                            'at': datetime.fromtimestamp(os.path.getmtime(p), timezone.utc).isoformat()})
        return sorted(out, key=lambda b: b['file'], reverse=True)

    # ---------- API tokens (for scripts and integrations) ----------
    def create_token(self, account_id, name):
        token = 'cairn_' + secrets.token_urlsafe(32)
        tid = new_id('tok')
        with self.db() as c:
            c.execute('INSERT INTO api_tokens(id,account_id,name,token_hash,prefix,created_at) VALUES(?,?,?,?,?,?)',
                      (tid, account_id, name[:80], hashlib.sha256(token.encode()).hexdigest(), token[:12], now()))
        return tid, token

    def tokens(self, account_id):
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT id, name, prefix, created_at, last_used FROM api_tokens WHERE account_id=? AND revoked=0 ORDER BY created_at DESC', (account_id,))]

    def revoke_token(self, token_id, account_id):
        with self.db() as c:
            return c.execute('UPDATE api_tokens SET revoked=1 WHERE id=? AND account_id=?', (token_id, account_id)).rowcount

    def token_account(self, token):
        if not token or not token.startswith('cairn_'):
            return None
        with self.db() as c:
            r = c.execute('''SELECT a.id, a.user_id, a.email, a.role, a.active, t.id AS token_id FROM api_tokens t JOIN accounts a ON a.id=t.account_id
                             WHERE t.token_hash=? AND t.revoked=0''', (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
            if not r or not r['active']:
                return None
            c.execute('UPDATE api_tokens SET last_used=? WHERE id=?', (now(), r['token_id']))
            return dict(r)

    def account_by_email(self, email):
        with self.db() as c:
            r = c.execute('SELECT id, user_id, email, role, active FROM accounts WHERE email=?', ((email or '').strip().lower(),)).fetchone()
            return dict(r) if r else None

    # ---------- audit ----------
    def audit(self, actor, action, target='', detail=''):
        with self.db() as c:
            c.execute('INSERT INTO audit(at,actor,action,target,detail) VALUES(?,?,?,?,?)',
                      (now(), actor, action, target, detail if isinstance(detail, str) else json.dumps(detail)))
            c.commit()

    def audit_log(self, limit=200):
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT ?', (limit,))]

    # ---------- connections ----------
    def connections(self):
        with self.db() as c:
            out = []
            for r in c.execute('SELECT * FROM connections ORDER BY created_at'):
                d = dict(r)
                d['config'] = json.loads(d['config'] or '{}')
                d['last_summary'] = json.loads(d['last_summary'] or 'null')
                out.append(d)
            return out

    def connection(self, cid):
        return next((x for x in self.connections() if x['id'] == cid), None)

    def save_connection(self, conn):
        with self.db() as c:
            c.execute('''INSERT INTO connections(id,name,kind,config,database_asset,owner,created_at,last_scan,last_status,last_summary)
                         VALUES(:id,:name,:kind,:config,:database_asset,:owner,:created_at,:last_scan,:last_status,:last_summary)
                         ON CONFLICT(id) DO UPDATE SET name=excluded.name, kind=excluded.kind, config=excluded.config,
                         database_asset=excluded.database_asset, owner=excluded.owner, last_scan=excluded.last_scan,
                         last_status=excluded.last_status, last_summary=excluded.last_summary''',
                      dict(conn, config=json.dumps(conn.get('config') or {}), last_summary=json.dumps(conn.get('last_summary')),
                           created_at=conn.get('created_at') or now(), last_scan=conn.get('last_scan'), last_status=conn.get('last_status'),
                           database_asset=conn.get('database_asset'), owner=conn.get('owner')))
            c.commit()

    def delete_connection(self, cid):
        with self.db() as c:
            c.execute('DELETE FROM connections WHERE id=?', (cid,))
            c.commit()


class RateLimiter:
    """Allows `n` failures per key per `window` seconds. Keys with no recent failures are dropped, and the table is capped."""
    MAX_KEYS = 10_000

    def __init__(self, n=5, window=300):
        self.n, self.window, self.hits, self.lock = n, window, {}, threading.Lock()

    def _prune(self, t):
        for k in [k for k, v in self.hits.items() if not v or t - v[-1] >= self.window]:
            del self.hits[k]
        while len(self.hits) > self.MAX_KEYS:
            del self.hits[next(iter(self.hits))]

    def blocked(self, key):
        with self.lock:
            t = time.time()
            self.hits[key] = [x for x in self.hits.get(key, []) if t - x < self.window]
            hit = len(self.hits[key]) >= self.n
            if not self.hits[key]:
                del self.hits[key]
            return hit

    def fail(self, key):
        with self.lock:
            t = time.time()
            if len(self.hits) >= self.MAX_KEYS:
                self._prune(t)
            self.hits.setdefault(key, []).append(t)

    def clear(self, key):
        with self.lock:
            self.hits.pop(key, None)


class LoginGuard:
    """Slows down password guessing without letting one person lock another out for long.

    Per account: the first `free` wrong passwords cost nothing; after that each further failure doubles the wait before the
    next try (1 s, 2 s, 4 s ... up to `max_wait`), and a correct password resets it. Tries made during a wait are refused
    without making the wait longer.
    Per address: past `ip_limit` failures in `ip_window` seconds, across all accounts, each further failure doubles a pause for that
    address (a slowdown rather than a block, so one bad actor behind a shared address doesn't lock everyone else out for long).
    Whatever has gone quiet is forgotten, and both tables are capped, so an attacker can't grow them without limit."""
    MAX_KEYS = 10_000

    def __init__(self, free=5, max_wait=60, forget=3600, ip_limit=30, ip_window=600, clock=time.time):
        self.free, self.max_wait, self.forget, self.ip_limit, self.ip_window, self.clock = free, max_wait, forget, ip_limit, ip_window, clock
        self.accounts, self.ips, self.lock = {}, {}, threading.Lock()  # accounts: key -> [failures, blocked_until, last_failure]; ips: ip -> [times]

    def _prune(self, t):
        for k in [k for k, v in self.accounts.items() if t - v[2] > self.forget]:
            del self.accounts[k]
        for k in [k for k, v in self.ips.items() if not v or t - v[-1] > self.ip_window]:
            del self.ips[k]
        for table in (self.accounts, self.ips):
            while len(table) > self.MAX_KEYS:
                del table[next(iter(table))]

    def wait(self, email, ip, known=False):
        """Seconds until this sign-in may be tried, with the reason ('account' or 'address'); (0, None) if it may be tried now.
        A browser that has signed in to this account before (known) skips the account's wait: someone guessing passwords can't lock
        the real person out of their usual browser. It is still slowed by the address limit."""
        key = (email or '').strip().lower()
        with self.lock:
            t = self.clock()
            recent = [x for x in self.ips.get(ip, []) if t - x < self.ip_window]
            if recent:
                self.ips[ip] = recent
            else:
                self.ips.pop(ip, None)
            if len(recent) > self.ip_limit:  # a slowdown, not a block: each failure past the limit doubles the pause (up to max_wait)
                rem = recent[-1] + min(self.max_wait, 2 ** (len(recent) - self.ip_limit - 1)) - t
                if rem > 0:
                    return max(1, math.ceil(rem)), 'address'
            acc = None if known else self.accounts.get(key)
            if acc and acc[1] > t:
                return max(1, math.ceil(acc[1] - t)), 'account'
            return 0, None

    def fail(self, email, ip, known=False):
        key = (email or '').strip().lower()
        with self.lock:
            t = self.clock()
            if len(self.accounts) >= self.MAX_KEYS or len(self.ips) >= self.MAX_KEYS:
                self._prune(t)
            if known:  # a known browser's mistakes slow its address down but never lock the account for anyone else
                self.ips.setdefault(ip, []).append(t)
                return
            acc = self.accounts.get(key)
            if not acc or t - acc[2] > self.forget:
                acc = self.accounts[key] = [0, 0.0, t]
            acc[0] += 1
            acc[2] = t
            if acc[0] >= self.free:
                acc[1] = t + min(self.max_wait, 2 ** (acc[0] - self.free))
            self.ips.setdefault(ip, []).append(t)

    def success(self, email):
        with self.lock:
            self.accounts.pop((email or '').strip().lower(), None)
