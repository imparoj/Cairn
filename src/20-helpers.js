  /* ---------------- helpers ---------------- */
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const uid = (p) => p + '_' + Math.random().toString(36).slice(2, 9);
  const now = () => new Date().toISOString();
  const today = () => new Date().toISOString().slice(0, 10);
  const avg = (xs) => xs.reduce((s, x) => s + x, 0) / xs.length;
  const pct = (x) => (isFinite(x) ? Math.round(x * 100) : 0) + '%';
  const fmtDate = (iso) => new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  const fmtNum = (n) => Number(n).toLocaleString();
  const vfmt = (v) => 'v' + Number(v || 0.1).toFixed(1);
  function ago(iso) {
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 60) return 'just now';
    if (s < 3600) return Math.floor(s / 60) + 'm ago';
    if (s < 86400) return Math.floor(s / 3600) + 'h ago';
    if (s < 86400 * 30) return Math.floor(s / 86400) + 'd ago';
    return fmtDate(iso);
  }
  function hash(s) { let h = 2166136261; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619); return (h >>> 0) / 4294967296; }
  const A = (id) => db.assets.find((a) => a.id === id);
  const U = (id) => db.users.find((u) => u.id === id);
  const D = (id) => db.domains.find((d) => d.id === id);
  const C = (id) => db.communities.find((c) => c.id === id);
  const P = (id) => db.products.find((p) => p.id === id);
  const me = () => U(db.currentUser) || db.users[0];
  const uname = (id) => (U(id) || {}).name || (id === 'system' ? 'Cairn (automated)' : '—');
  const isBiz = (a) => BIZ.includes(a.type);
  const byName = (a, b) => a.name.localeCompare(b.name);
  const popularity = (a) => a.followers.length + a.votes.up.length - a.votes.down.length;

  const out = (id, type) => db.relations.filter((r) => r.source === id && (!type || r.type === type));
  const inc = (id, type) => db.relations.filter((r) => r.target === id && (!type || r.type === type));
  const childrenOf = (id) => out(id, 'contains').map((r) => A(r.target)).filter(Boolean);
  const parentOf = (id) => { const r = inc(id, 'contains')[0]; return r ? A(r.source) : null; };
  function descendants(id, acc = [], seen = new Set()) {
    for (const c of childrenOf(id)) { if (seen.has(c.id)) continue; seen.add(c.id); acc.push(c); descendants(c.id, acc, seen); }
    return acc;
  }
  const productsOf = (id) => db.products.filter((p) => p.assets.includes(id));

  /* quality */
  const lastRes = (r) => (r.results.length ? r.results[r.results.length - 1].pass : null);
  const rulePass = (r) => lastRes(r) != null && lastRes(r) >= r.threshold;
  function rulesFor(id) {
    const a = A(id);
    const ids = new Set([id, ...descendants(id).map((x) => x.id)]);
    if (a && isBiz(a)) inc(id, 'represents').forEach((r) => { ids.add(r.source); descendants(r.source).forEach((x) => ids.add(x.id)); });
    return db.rules.filter((r) => ids.has(r.assetId) && r.results.length);
  }
  function score(id) { const rs = rulesFor(id); return rs.length ? avg(rs.map(lastRes)) : null; }
  function overallScore() { const rs = db.rules.filter((r) => r.results.length); return rs.length ? avg(rs.map(lastRes)) : null; }
  const scoreCls = (v) => (v == null ? '' : v >= 98.5 ? 'ok' : v >= 95 ? 'warn' : 'bad');

  /* privacy */
  function sensitive(a) { return a.classifications.some((c) => c === 'PII' || c === 'Sensitive'); }
  function governingPolicies(a) {
    const direct = inc(a.id, 'governs').map((r) => r.source);
    const viaTerm = out(a.id, 'represents').flatMap((r) => inc(r.target, 'governs').map((g) => g.source));
    const p = parentOf(a.id);
    const viaParent = p ? inc(p.id, 'governs').map((r) => r.source) : [];
    return [...new Set([...direct, ...viaTerm, ...viaParent])];
  }

  /* insights */
  function metricValue(m) {
    const as = db.assets;
    const ratio = (xs, pred) => (xs.length ? (xs.filter(pred).length / xs.length) * 100 : 100);
    switch (m) {
      case 'description': return ratio(as, (a) => (a.description || '').trim().length >= 20);
      case 'owner': return ratio(as, (a) => a.owner);
      case 'tier': return ratio(as.filter((a) => a.type !== 'Column'), (a) => a.tier);
      case 'certified': return ratio(as.filter((a) => a.tier === 1), (a) => a.certified);
      case 'governed': return ratio(as.filter(sensitive), (a) => governingPolicies(a).length);
      case 'glossary': return ratio(as.filter(isBiz), (a) => a.status === 'Accepted');
      case 'quality': return overallScore() || 0;
      default: return 0;
    }
  }
  function touchSnapshot() {
    if (!db || !db.kpis || (API.on && !can('steward'))) return;
    const values = {};
    Object.keys(KPI_METRICS).forEach((m) => (values[m] = +metricValue(m).toFixed(1)));
    const last = db.snapshots[db.snapshots.length - 1];
    if (last && last.date === today()) last.values = values; else db.snapshots.push({ date: today(), values });
    if (db.snapshots.length > 90) db.snapshots.shift();
  }
  function seedSnapshots() {
    if (API.on && !can('steward')) return;  // on a server, KPI snapshots are recorded by stewards and admins (the server ignores anyone else's)
    if (db.snapshots.length) { touchSnapshot(); return; }
    const keys = Object.keys(KPI_METRICS);
    for (let w = 8; w >= 1; w--) {
      const values = {};
      keys.forEach((m, i) => {
        const step = m === 'quality' ? 0.12 : 0.5 + ((i * 7 + w * 3) % 5) * 0.4;
        values[m] = +Math.max(0, Math.min(100, metricValue(m) - w * step)).toFixed(1);
      });
      db.snapshots.push({ date: new Date(Date.now() - w * 7 * 864e5).toISOString().slice(0, 10), values });
    }
    touchSnapshot();
  }

  /* profiling (deterministic, simulated from metadata) */
  const rowCount = (t) => (t && t.live ? t.live.rows : parseInt(String((t && t.attrs['Row count']) || '0').replace(/\D/g, ''), 10) || 0);
  const parseTs = (v) => { if (!v) return null; const x = String(v).replace(' ', 'T'); const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(x) ? x : x + 'Z'); return isNaN(d) ? null : d; };
  function liveColumnProfile(a) {
    const L = a.live, masked = sensitive(a) || !!L.samplesWithheld;
    return { nullPct: L.nullPct, distinctPct: L.distinctPct, min: L.min == null ? '—' : L.min, max: L.max == null ? '—' : L.max, mean: L.mean,
      samples: masked ? ['•••• withheld ••••'] : (L.samples || []), masked, live: true, at: L.scannedAt };
  }
  function columnProfile(a) {
    if (a.live && a.live.nullPct != null) return liveColumnProfile(a);
    const r = (k) => hash(a.id + k);
    const dt = String(a.attrs['Data type'] || '').toUpperCase();
    const isNum = /INT|DEC|NUM|FLOAT|DOUBLE/.test(dt), isDate = /DATE|TIME/.test(dt);
    const unique = /(_id|_key|hash|email)$/.test(a.name);
    const nullPct = a.attrs.Nullable === 'No' ? 0 : +(r('n') * 3.5).toFixed(2);
    const distinctPct = unique ? +Math.min(100, 99.2 + r('d') * 0.8).toFixed(2) : isDate ? +(0.1 + r('d') * 0.8).toFixed(2) : +(5 + r('d') * 45).toFixed(2);
    let min = '—', max = '—', mean = null;
    if (isNum && /amount|revenue/.test(a.name)) { min = '0.00'; max = fmtNum((5000 + r('x') * 90000).toFixed(2)); mean = (40 + r('m') * 120).toFixed(2); }
    else if (isNum) { min = fmtNum(100000 + Math.floor(r('a') * 1000)); max = fmtNum(Math.floor(1300000 + r('b') * 900000)); }
    else if (isDate) { min = /birth/.test(a.name) ? '1931-04-12' : '2016-02-01'; max = /birth/.test(a.name) ? '2008-11-30' : today(); }
    else { min = 3 + Math.floor(r('a') * 4) + ' chars'; max = (dt.match(/\((\d+)\)/) || [0, 64])[1] + ' chars'; }
    const masked = sensitive(a);
    const samples = [0, 1, 2, 3].map((i) => {
      const x = hash(a.id + 's' + i);
      if (masked) return '•••• masked ••••';
      if (/hash/.test(a.name)) return Math.floor(x * 1e16).toString(16).padStart(14, 'a') + '…';
      if (isNum && /amount|revenue/.test(a.name)) return (x * 400).toFixed(2);
      if (isNum) return String(100000 + Math.floor(x * 1200000));
      if (isDate) return new Date(Date.now() - x * 400 * 864e5).toISOString().slice(0, 10);
      return 'value_' + Math.floor(x * 1000);
    });
    return { nullPct, distinctPct, min, max, mean, samples, masked };
  }
  function tableProfile(t) {
    if (t.live) {
      const L = t.live, cols = childrenOf(t.id).filter((c) => c.type === 'Column');
      const history = (L.history || []).map((h) => h.rows);
      const last = parseTs(L.lastLoaded);
      const hours = last ? Math.max(0, (Date.now() - last) / 36e5) : t.attrs.Refresh === 'Real-time' ? 0.1 : null;
      const freshness = hours == null ? 'Unknown' : hours < 1 ? 'Minutes ago' : hours < 48 ? Math.round(hours) + 'h ago' : Math.round(hours / 24) + 'd ago';
      return { rows: L.rows, cols, history, hours, freshness, growth: history.length > 1 ? history[history.length - 1] - history[0] : 0, live: true, at: L.scannedAt, freshCol: L.freshnessColumn };
    }
    const rows = rowCount(t), cols = childrenOf(t.id).filter((c) => c.type === 'Column');
    const history = Array.from({ length: 14 }, (_, i) => Math.round(rows * (1 - (13 - i) * (0.0015 + hash(t.id) * 0.003))));
    const hours = t.attrs.Refresh === 'Real-time' ? 0.1 : 3 + Math.floor(hash(t.id + 'f') * 8);
    return { rows, cols, history, hours, freshness: hours < 1 ? 'Minutes ago' : hours + 'h ago', growth: history[13] - history[0] };
  }

  /* data contracts */
  function contractEval(a) {
    const c = a.contract; if (!c) return null;
    const kids = childrenOf(a.id), kidIds = kids.map((x) => x.id);
    const missing = c.requiredColumns.filter((id) => !kidIds.includes(id));
    const pr = tableProfile(a), sc = score(a.id), failing = rulesFor(a.id).filter((r) => !rulePass(r));
    const ungoverned = kids.filter(sensitive).filter((x) => !governingPolicies(x).length);
    const scope = new Set([a.id, ...kidIds]);
    const openAnoms = db.tasks.filter((t) => t.anomaly && t.status === 'Open' && !t.recoveredAt && scope.has(t.assetId));
    const checks = [
      ['Schema', !missing.length, missing.length ? `Missing required column(s): ${missing.map((id) => (A(id) || { name: id }).name).join(', ')}` : `${c.requiredColumns.length} required column(s) present`],
      ['Freshness', pr.hours != null && pr.hours <= c.freshnessHours, pr.hours == null ? `No load timestamp found in the source · agreed within ${c.freshnessHours}h` : `Last loaded ${pr.freshness.toLowerCase()} · agreed within ${c.freshnessHours}h`],
      ['Quality', !failing.length && (sc == null || sc >= c.minQuality), sc == null ? 'No quality rules yet' : `Score ${sc.toFixed(1)}% · agreed ≥ ${c.minQuality}% · ${failing.length} failing rule(s)`],
      ['Volume and completeness', !openAnoms.length, openAnoms.length ? `${openAnoms.length} open anomal${openAnoms.length === 1 ? 'y' : 'ies'}: ${openAnoms.map((t) => (t.note || '').split('. Detected')[0]).join('; ')}` : 'No unusual changes in row counts or empty values'],
      ['Security', !ungoverned.length, ungoverned.length ? `${ungoverned.length} sensitive column(s) not covered by a policy` : 'All sensitive columns are covered by a policy'],
    ];
    return { checks, ok: checks.every((x) => x[1]) };
  }

  /* notifications & permissions */
  function notify(users, text, href, kind) {
    [...new Set(users)].filter((u) => u && u !== db.currentUser && U(u)).forEach((u) => db.notifications.unshift({ id: uid('nt'), user: u, at: now(), text, href: href || '#/home', read: false, kind: kind || 'activity' }));
    if (db.notifications.length > 300) db.notifications.length = 300;
  }
  /* columns whose values look like personal data but that aren't classified yet */
  const detectedUnclassified = () => db.assets.filter((a) => a.live && (a.live.detected || []).length && !sensitive(a)).map((a) => [a, a.live.detected[0]]);
  function canDecide(t) {
    if (t.assignee === db.currentUser) return true;
    if (t.run) return API.on && can('admin');
    const a = A(t.assetId); if (!a) return false;
    if (t.type === 'Approval') return (a.reviewers || []).includes(db.currentUser);
    return a.owner === db.currentUser || a.steward === db.currentUser;
  }
  const TASK_LABEL = { Issue: 'Incident', Approval: 'Approval', Suggestion: 'Suggestion', Access: 'Access request' };
  const TASK_CLS = { Issue: 'bad', Approval: 'info', Suggestion: 'warn', Access: 'info' };
  function trackView(id) {
    const v = db.views[db.currentUser] || [];
    if (v[0] === id) return;
    db.views[db.currentUser] = [id, ...v.filter((x) => x !== id)].slice(0, 8);
    save();
  }

  /* search with field filters, e.g. "revenue type:table tier:1 owner:marcus" */
  const SEARCH_KEYS = ['type', 'tier', 'owner', 'steward', 'cls', 'tag', 'status', 'domain', 'cert', 'product', 'team'];
  function parseQuery(s) {
    const filters = [];
    const text = String(s || '').replace(/(\w+):("([^"]*)"|\S+)/g, (m, k, v, qv) => {
      if (!SEARCH_KEYS.includes(k.toLowerCase())) return m;
      filters.push([k.toLowerCase(), (qv != null ? qv : v).toLowerCase()]); return ' ';
    }).trim();
    return { text, filters };
  }
  function tokenMatch(a, k, v) {
    const flat = (s) => String(s || '').toLowerCase().replace(/\s+/g, '');
    switch (k) {
      case 'type': return flat(a.type).includes(flat(v));
      case 'tier': return String(a.tier || '') === v.replace(/^t(ier)?/, '');
      case 'owner': return !!a.owner && uname(a.owner).toLowerCase().includes(v);
      case 'steward': return !!a.steward && uname(a.steward).toLowerCase().includes(v);
      case 'cls': case 'tag': return a.classifications.some((c) => c.toLowerCase() === v);
      case 'status': return flat(a.status) === flat(v);
      case 'domain': return ((D(a.domainId) || {}).name || '').toLowerCase().includes(v);
      case 'cert': return ['yes', 'true', '1'].includes(v) === !!a.certified;
      case 'product': return productsOf(a.id).some((p) => p.name.toLowerCase().includes(v));
      case 'team': return !!a.ownerTeam && teamName(a.ownerTeam).toLowerCase().includes(v);
      default: return true;
    }
  }
  function searchMatch(a, s) {
    const pq = parseQuery(s);
    return (!pq.text || matchText(a, pq.text)) && pq.filters.every(([k, v]) => tokenMatch(a, k, v));
  }
  function parseCSV(text) {
    const rows = []; let row = [], cell = '', q = false;
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (q) { if (ch === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += ch; }
      else if (ch === '"') q = true;
      else if (ch === ',') { row.push(cell); cell = ''; }
      else if (ch === '\n' || ch === '\r') { if (ch === '\r' && text[i + 1] === '\n') i++; row.push(cell); rows.push(row); row = []; cell = ''; }
      else cell += ch;
    }
    if (cell || row.length) { row.push(cell); rows.push(row); }
    return rows.filter((r) => r.some((c) => c.trim()));
  }

  /* lineage */
  function walk(id, dir, depth) {
    const level = new Map();
    let frontier = [id];
    for (let i = 1; i <= depth && frontier.length; i++) {
      const next = [];
      frontier.forEach((x) => (dir === 'up' ? inc(x, 'feeds').map((r) => r.source) : out(x, 'feeds').map((r) => r.target)).forEach((y) => {
        if (y !== id && !level.has(y)) { level.set(y, i); next.push(y); }
      }));
      frontier = next;
    }
    return level;
  }
  const impactOf = (id) => [...walk(id, 'down', 50).keys()].map(A).filter(Boolean);

  function log(asset, verb, detail) {
    db.activity.unshift({ id: uid('ev'), at: now(), user: db.currentUser, assetId: asset ? asset.id : null, assetName: asset ? asset.name : '', verb, detail: detail || '' });
    if (db.activity.length > 400) db.activity.length = 400;
  }
