  /* ================= server mode: shared workspace, sign-in, roles ================= */
  const SYNC_COLLS = ['users', 'communities', 'domains', 'assets', 'relations', 'rules', 'tasks', 'activity', 'announcements', 'products', 'kpis', 'notifications', 'snapshots', 'views', 'types', 'reltypes', 'workflows', 'teams', 'access'];
  const NO_DELETE = new Set(['activity', 'notifications', 'snapshots']);
  const RANK = { viewer: 0, editor: 1, steward: 2, admin: 3 };
  const ROLE_HELP = {
    viewer: 'Browse everything; follow, vote and comment; suggest changes; report incidents; ask Cairn.',
    editor: 'Everything a viewer can do, plus create and edit assets, relations, rules, announcements and products; run checks and scans.',
    steward: 'Everything an editor can do, plus certify and delete assets, manage contracts, KPIs, domains and communities.',
    admin: 'Full control, including people, sign-ins and roles, data sources, import/reset and the audit log.',
  };
  const API = { on: false, me: null, rev: 0, revs: {}, shadow: {}, timer: null, chain: Promise.resolve(), dirty: false, pendingRender: false };
  async function api(method, path, body) {
    const r = await fetch(path, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Cairn': '1' }, body: body === undefined ? undefined : JSON.stringify(body) });
    let j = {};
    try { j = await r.json(); } catch (e) { /* no body */ }
    if (r.status === 401 && API.on) showLogin('Your session has ended. Please sign in again.');
    if (!r.ok) { const e = new Error(j.error || `Request failed (${r.status})`); e.status = r.status; throw e; }
    return j;
  }
  const can = (need) => !API.on || RANK[API.me.role] >= RANK[need];

  function collItems(c) {
    if (c === 'views') return Object.entries(db.views || {}).map(([id, list]) => ({ id, list }));
    if (c === 'snapshots') return (db.snapshots || []).map((x) => { if (!x.id) x.id = x.date; return x; });
    return db[c] || [];
  }
  function takeShadow() {
    API.shadow = {};
    SYNC_COLLS.forEach((c) => { const m = new Map(); collItems(c).forEach((x) => m.set(String(x.id), JSON.stringify(x))); API.shadow[c] = m; });
  }
  function computeDiff() {
    const changes = {}, base = {}, next = {};
    SYNC_COLLS.forEach((c) => {
      const prev = API.shadow[c] || new Map(), m = new Map(), up = [];
      collItems(c).forEach((x) => { const id = String(x.id), js = JSON.stringify(x); m.set(id, js); if (prev.get(id) !== js) up.push(x); });
      const del = NO_DELETE.has(c) ? [] : [...prev.keys()].filter((id) => !m.has(id));
      if (NO_DELETE.has(c)) prev.forEach((js, id) => { if (!m.has(id)) m.set(id, js); });
      next[c] = m;
      if (up.length || del.length) {
        changes[c] = { upsert: up, delete: del };
        base[c] = {};
        up.forEach((x) => { const rv = (API.revs[c] || {})[x.id]; if (rv != null) base[c][x.id] = rv; });
      }
    });
    return { changes, base, next };
  }
  function setSaved(text, cls) { const el = $('#syncState'); if (el) { el.textContent = text; el.className = 'sync ' + (cls || ''); } }
  function queueSync() { API.dirty = true; setSaved('Saving…'); clearTimeout(API.timer); API.timer = setTimeout(runSync, 250); }
  function runSync() { clearTimeout(API.timer); API.chain = API.chain.then(doSync).catch(() => {}); return API.chain; }
  async function doSync() {
    if (!API.dirty) return;
    API.dirty = false;
    const { changes, base, next } = computeDiff();
    if (!Object.keys(changes).length) { API.lastSyncOk = true; setSaved('All changes saved'); return; }
    try {
      const res = await api('POST', '/api/sync', { changes, baseRevs: base });
      API.shadow = next;
      API.lastSyncOk = !(res.conflicts || []).length;
      const skip = new Set((res.conflicts || []).map((x) => x.coll + '|' + x.id));
      Object.entries(changes).forEach(([c, ch]) => ch.upsert.forEach((x) => { if (!skip.has(c + '|' + x.id)) (API.revs[c] = API.revs[c] || {})[x.id] = res.rev; }));
      setSaved('All changes saved');
      if (skip.size) {
        const by = [...new Set(res.conflicts.map((x) => uname(x.by)))].join(', ');
        toast(`${by} changed the same item a moment ago. Your edit to it wasn’t saved; showing their version.`);
        await reloadWorkspace();
      }
    } catch (e) {
      API.lastSyncOk = false;
      if (e.status === 403 || e.status === 400 || e.status === 409) { toast(e.message); await reloadWorkspace(); }
      else if (e.status !== 401) { API.dirty = true; setSaved('Offline — retrying…', 'bad'); setTimeout(runSync, 4000); }
    }
  }
  function poll() {
    if (!API.on || document.hidden) return Promise.resolve();
    runSync();
    API.chain = API.chain.then(async () => {
      let res;
      try { res = await api('GET', '/api/changes?since=' + API.rev); } catch (e) { if (e.status !== 401) setSaved('Offline — retrying…', 'bad'); return; }
      if (res.suggestions !== undefined && res.suggestions !== AIS.ver) { AIS.ver = res.suggestions; aiLoadCount(); }  // a suggestion was made or decided
      if (res.rev === API.rev) return;
      const got = mergeChanges(res.changes, res.revs || {});
      API.rev = res.rev;
      if (got) softRender(got);
    }).catch(() => {});
    return API.chain;
  }
  const refreshNow = () => poll();
  function mergeChanges(ch, revs) {
    let n = 0;
    const who = new Set();
    Object.entries(ch || {}).forEach(([c, b]) => {
      if (!SYNC_COLLS.includes(c)) return;
      const sh = API.shadow[c] || (API.shadow[c] = new Map());
      (b.upsert || []).forEach((x) => {
        const id = String(x.id), js = JSON.stringify(x);
        (API.revs[c] = API.revs[c] || {})[id] = (revs[c] || {})[id];
        if (sh.get(id) === js) return;
        sh.set(id, js); n++;
        const by = (b.by || {})[id];
        if (by && by !== db.currentUser && U(by)) who.add(by);
        if (c === 'views') { db.views[id] = x.list; return; }
        const arr = db[c] || (db[c] = []);
        const i = arr.findIndex((y) => String(y.id) === id);
        if (i >= 0) arr[i] = x; else if (c === 'activity' || c === 'notifications' || c === 'tasks') arr.unshift(x); else arr.push(x);
      });
      (b.delete || []).forEach((id) => {
        sh.delete(String(id)); n++;
        if (c === 'views') { delete db.views[id]; return; }
        if (db[c]) db[c] = db[c].filter((y) => String(y.id) !== String(id));
      });
    });
    if (!n) return null;
    db.activity.sort((x, y) => y.at.localeCompare(x.at));
    db.notifications.sort((x, y) => y.at.localeCompare(x.at));
    db.snapshots.sort((x, y) => x.date.localeCompare(y.date));
    if (ch.types || ch.reltypes) applyMetamodel();
    return { n, who: [...who] };
  }
  function softRender(got) {
    const busy = !$('#modal').classList.contains('hidden') || (document.activeElement && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && document.activeElement.closest('#main'));
    if (busy) { API.pendingRender = true; renderBell(); renderNav((parseHash().parts[0]) || 'home'); return; }
    const y = window.scrollY;
    render();
    window.scrollTo(0, y);
    if (got.who.length) toast(`Updated by ${got.who.map(uname).join(', ')}`);
  }
  function applyWorkspace(r) {
    db = migrate(r.workspace);
    ['announcements', 'products', 'kpis', 'notifications', 'snapshots', 'activity', 'tasks', 'types', 'reltypes', 'workflows', 'teams', 'access'].forEach((k) => { db[k] = db[k] || []; });
    db.views = db.views || {};
    db.currentUser = API.me.user;
    API.rev = r.rev;
    API.revs = r.revs || {};
    API.roles = r.roles || {};
    applyMetamodel();
    takeShadow();
    seedSnapshots();
  }
  async function reloadWorkspace() {
    const r = await api('GET', '/api/workspace');
    if (r.empty) { location.reload(); return; }
    applyWorkspace(r);
    queueSync();
    render();
  }
