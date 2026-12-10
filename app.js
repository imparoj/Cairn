/* Cairn — an open data catalog & governance workbench. Single-page app, no dependencies.
   GENERATED FILE: built from src/*.js by tools/build.py. Edit the files in src/. */
(function () {
  'use strict';

  /* ---------------- storage ---------------- */
  const KEY = 'cairn-governance-v1'; // storage key kept stable; schema version lives in db.version
  let db;
  function load() {
    try { const d = JSON.parse(localStorage.getItem(KEY)); if (d && d.version >= 1) return migrate(d); } catch (e) { /* ignore */ }
    return migrate(window.CairnSeed());
  }
  function save() {
    touchSnapshot();
    if (API.on) { queueSync(); return; }
    try { localStorage.setItem(KEY, JSON.stringify(db)); } catch (e) { /* ignore */ }
  }

  /* Upgrade older workspaces in place so user data is never lost. */
  function migrate(d) {
    if (d) ['teams', 'access'].forEach((k) => { d[k] = d[k] || []; });  // collections added after the first release
    if (!d || d.version >= 3) return d;
    const iso = (days) => new Date(Date.now() + days * 864e5).toISOString();
    if (d.version < 2) migrateV2(d, iso);
    if (d.version < 3) {
      const fact = d.assets.find((a) => a.id === 'tb_fact'), mart = d.assets.find((a) => a.id === 'tb_mart');
      if (fact && !fact.contract) fact.contract = { requiredColumns: ['c_net', 'c_odate'].filter((id) => d.assets.some((a) => a.id === id)), freshnessHours: 24, minQuality: 99, terms: 'Internal analytics and financial reporting only. Not for external sharing.', owner: 'u2', since: iso(-30).slice(0, 10) };
      if (mart && !mart.contract) mart.contract = { requiredColumns: ['c_rev'].filter((id) => d.assets.some((a) => a.id === id)), freshnessHours: 6, minQuality: 99.5, terms: 'Source of record for monthly revenue in leadership reporting.', owner: 'u2', since: iso(-30).slice(0, 10) };
      d.notifications = d.notifications || (d.assets.some((a) => a.id === 't_active') ? [
        { id: 'nt1', user: 'u1', at: iso(-0.2), text: 'Elena Ortiz asked you to approve “Active Customer”', href: '#/asset/t_active', read: false },
        { id: 'nt2', user: 'u1', at: iso(-2), text: 'Notice on Executive Revenue Dashboard: Prior-month revenue restated', href: '#/asset/rp_exec', read: false },
        { id: 'nt3', user: 'u1', at: iso(-3), text: 'Incident on crm.customers.customer_id moved to Investigating', href: '#/quality?tab=incidents', read: true },
      ] : []);
      d.views = d.views || {};
      d.version = 3;
    }
    return d;
  }
  function migrateV2(d, iso) {
    const has = (id) => d.assets.some((a) => a.id === id);
    const tiers = { db_crm: 1, db_edw: 1, tb_fact: 1, tb_mart: 1, rp_exec: 1, t_netrev: 1, c_rev: 1, tb_dimc: 2, tb_cust: 2, tb_ord: 2, rp_churn: 2, k_churn: 2, c_net: 2, c_email: 2, c_cid: 2, t_customer: 2, t_active: 2, tb_stgc: 3, tb_stgo: 3, tb_items: 3, p_pii: 1, p_ret: 2 };
    const certified = ['tb_fact', 'tb_mart', 'rp_exec', 't_netrev', 't_customer', 'tb_dimc', 'db_edw'];
    const follows = { u1: ['tb_fact', 'rp_exec', 't_active', 'p_pii'], u2: ['tb_mart', 't_gm', 't_netrev'], u3: ['tb_cust', 't_active', 'c_email'], u4: ['tb_stgo', 'tb_fact'], u5: ['rp_exec', 'rp_churn', 'k_churn'], u6: ['p_pii', 'c_dob'] };
    const up = { tb_fact: ['u2', 'u4', 'u5'], rp_exec: ['u1', 'u2', 'u5'], t_netrev: ['u1', 'u2'], t_active: ['u5'], k_churn: ['u3', 'u5'], tb_dimc: ['u5'] };
    const biz = ['Business Term', 'KPI'];
    d.assets.forEach((a) => {
      if (a.tier === undefined) a.tier = tiers[a.id] || (a.type === 'Column' ? 3 : null);
      if (a.certified === undefined) a.certified = certified.includes(a.id) ? { by: 'u1', at: iso(-20) } : null;
      a.followers = a.followers || Object.keys(follows).filter((u) => follows[u].includes(a.id));
      a.votes = a.votes || { up: up[a.id] || [], down: a.id === 't_gm' ? ['u5'] : [] };
      a.versions = a.versions || [];
      a.version = a.version || (a.status === 'Accepted' ? 1 : 0.1);
      if (biz.includes(a.type) && !a.reviewers) a.reviewers = a.domainId === 'dm_fg' ? ['u2', 'u1'] : a.domainId === 'dm_cg' ? ['u3', 'u1'] : ['u5', 'u1'];
    });
    const act = d.assets.find((a) => a.id === 't_active');
    if (act && !act.versions.length) {
      act.version = 0.2;
      act.versions.push({ v: 0.2, at: iso(-1), user: 'u3', changes: [{ field: 'description', from: 'A Customer who has placed an order in the last 6 months.', to: act.description }] });
    }
    [['t_customer', 't_active'], ['t_customer', 't_clv']].forEach(([s, t], i) => {
      if (has(s) && has(t) && !d.relations.some((r) => r.type === 'contains' && r.target === t)) d.relations.push({ id: 'rm' + i, type: 'contains', source: s, target: t });
    });
    d.tasks.forEach((t) => {
      if (t.type !== 'Issue' || t.stage) return;
      t.stage = t.status === 'Done' ? 'Resolved' : t.id === 'tk3' ? 'Investigating' : t.id === 'tk5' ? 'Acknowledged' : 'New';
      t.severity = t.id === 'tk3' ? 'High' : 'Medium';
    });
    d.announcements = d.announcements || (has('tb_ord') ? [
      { id: 'an1', assetId: 'tb_ord', kind: 'Change', title: 'Status column gains a new value', body: 'crm.orders.status will add "partially_shipped" on the next release. Downstream filters on status should be reviewed.', start: iso(-1).slice(0, 10), end: iso(10).slice(0, 10), by: 'u4', at: iso(-1) },
      { id: 'an2', assetId: 'rp_exec', kind: 'Notice', title: 'Prior-month revenue restated', body: 'Last month\'s figures were restated after the returns backfill. Expect a 0.4% decrease versus earlier exports.', start: iso(-2).slice(0, 10), end: iso(5).slice(0, 10), by: 'u2', at: iso(-2) },
    ] : []);
    d.products = d.products || (has('tb_fact') ? [
      { id: 'dp_rev', name: 'Revenue Analytics', communityId: 'cm_fin', owner: 'u2', stage: 'Production', consumers: 'Finance leadership, FP&A', description: 'Trusted revenue facts, monthly aggregates and the executive dashboard built on them.', assets: ['tb_fact', 'tb_mart', 'c_rev', 'rp_exec', 't_netrev'] },
      { id: 'dp_c360', name: 'Customer 360', communityId: 'cm_cus', owner: 'u3', stage: 'Beta', consumers: 'Customer success, Marketing', description: 'A governed, privacy-safe view of every customer and their engagement.', assets: ['tb_dimc', 'c_ehash', 'rp_churn', 'k_churn', 't_customer', 't_active'] },
    ] : []);
    d.kpis = d.kpis || [
      { id: 'kp1', metric: 'description', target: 95 }, { id: 'kp2', metric: 'owner', target: 100 }, { id: 'kp3', metric: 'tier', target: 90 },
      { id: 'kp4', metric: 'certified', target: 80 }, { id: 'kp5', metric: 'governed', target: 100 }, { id: 'kp6', metric: 'glossary', target: 85 }, { id: 'kp7', metric: 'quality', target: 98.5 },
    ];
    d.snapshots = d.snapshots || [];
    d.version = 2;
  }

  /* ---------------- constants ---------------- */
  const TYPE_META = {
    'Business Term': { color: '#7c4dce', abbr: 'BT', group: 'Business' },
    'KPI': { color: '#c2457f', abbr: 'KPI', group: 'Business' },
    'Policy': { color: '#b06f12', abbr: 'PO', group: 'Governance' },
    'Code Set': { color: '#7d6440', abbr: 'CS', group: 'Governance' },
    'Database': { color: '#2f63b0', abbr: 'DB', group: 'Technical' },
    'Table': { color: '#22809f', abbr: 'TB', group: 'Technical' },
    'Column': { color: '#2f8a76', abbr: 'CO', group: 'Technical' },
    'Report': { color: '#c75b25', abbr: 'RP', group: 'Analytics' },
  };
  const BIZ = ['Business Term', 'KPI'];
  const LINEAGE_TYPES = ['Database', 'Table', 'Column', 'Report'];
  const STATUSES = ['Candidate', 'Under Review', 'Accepted', 'Rejected', 'Deprecated'];
  const STATUS_CLS = { Candidate: 'grey', 'Under Review': 'warn', Accepted: 'ok', Rejected: 'bad', Deprecated: 'muted' };
  const REL = {
    contains: { fwd: 'contains', rev: 'is part of' },
    feeds: { fwd: 'feeds data to', rev: 'receives data from' },
    represents: { fwd: 'represents', rev: 'is represented by' },
    governs: { fwd: 'governs', rev: 'is governed by' },
    related: { fwd: 'relates to', rev: 'is related to' },
  };
  const CLASSIFICATIONS = ['PII', 'Sensitive', 'Confidential', 'Financial', 'Public'];
  const DIMENSIONS = ['Completeness', 'Validity', 'Uniqueness', 'Timeliness', 'Consistency', 'Accuracy'];
  const DOMAIN_TYPES = ['Glossary', 'Physical Data Dictionary', 'Report Catalog', 'Policy Set', 'Reference Data'];
  const TIERS = { 1: 'Critical', 2: 'High', 3: 'Medium', 4: 'Low' };
  const INC_STAGES = ['New', 'Acknowledged', 'Investigating', 'Resolved'];
  const SEVERITIES = ['Critical', 'High', 'Medium', 'Low'];
  const SEV_CLS = { Critical: 'bad', High: 'warn', Medium: 'info', Low: 'grey' };
  const RESOLUTIONS = ['Fixed at source', 'Fixed in pipeline', 'Threshold adjusted', 'False positive', 'Duplicate'];
  const PRODUCT_STAGES = ['Ideation', 'Design', 'Beta', 'Production', 'Retired'];
  const PRODUCT_CLS = { Ideation: 'grey', Design: 'info', Beta: 'warn', Production: 'ok', Retired: 'muted' };
  const ANN_KINDS = ['Notice', 'Change', 'Outage'];
  const AVATAR_COLORS = ['#0f6e6a', '#7c4dce', '#2f63b0', '#c75b25', '#c2457f', '#2f8a76', '#b06f12'];
  const KPI_METRICS = {
    description: ['Description coverage', 'Assets with a meaningful description (20+ characters)'],
    owner: ['Ownership coverage', 'Assets with an accountable owner'],
    tier: ['Criticality assigned', 'Non-column assets with a criticality tier'],
    certified: ['Critical assets certified', 'Tier 1 assets that carry certification'],
    governed: ['Sensitive data governed', 'PII / sensitive assets covered by a policy'],
    glossary: ['Glossary accepted', 'Business terms & KPIs in Accepted status'],
    quality: ['Data quality score', 'Average of the latest result of every rule'],
  };

  const ICONS = {
    home: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z',
    catalog: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5M3 17.5l9 5 9-5',
    glossary: 'M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11',
    domains: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
    lineage: 'M3 5h5v4H3zM16 15h5v4h-5zM16 5h5v4h-5zM8 7h8M8 7c4 0 4 10 8 10',
    quality: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM8.5 12l2.5 2.5 4.5-5',
    policies: 'M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3M12 15v2',
    insights: 'M4 20V11M10 20V5M16 20v-6M21 20H3',
    tasks: 'M10 6h10M10 12h10M10 18h10M4 6l1.2 1.2L7.5 5M4 12l1.2 1.2L7.5 11M4 18l1.2 1.2L7.5 17',
    settings: 'M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4',
    plus: 'M12 5v14M5 12h14',
    search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4',
    download: 'M12 4v11M7 10l5 5 5-5M5 20h14',
    play: 'M7 5l12 7-12 7z',
    star: 'M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z',
    up: 'M12 5l6 7h-4v7h-4v-7H6z',
    down: 'M12 19l-6-7h4V5h4v7h4z',
    megaphone: 'M3 10v4h4l6 4V6L7 10zM16 9a4 4 0 0 1 0 6',
    cert: 'M12 3l2.3 1.7 2.8-.2.9 2.7 2.3 1.6-.9 2.7.9 2.7-2.3 1.6-.9 2.7-2.8-.2L12 21l-2.3-1.7-2.8.2-.9-2.7-2.3-1.6.9-2.7-.9-2.7 2.3-1.6.9-2.7 2.8.2zM8.8 12l2.2 2.2 4.2-4.4',
    product: 'M12 3l8 4.5v9L12 21l-8-4.5v-9zM12 12l8-4.5M12 12v9M12 12L4 7.5',
    bell: 'M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0',
    contract: 'M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5',
    sources: 'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
    ask: 'M4 5h16v11H10l-5 4v-4H4zM8 9h8M8 12.5h5',
    logout: 'M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10',
    model: 'M4 4h6v5H4zM14 4h6v5h-6zM9 15h6v5H9zM7 9v3h10V9M12 12v3',
    history: 'M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4M12 8v4l3 2',
    send: 'M12 19V5M6 11l6-6 6 6',
    overview: 'M4 18a8 8 0 1 1 16 0M12 18l4-5M4 21h16',
    teams: 'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 19c0-3 2.7-5 6-5s6 2 6 5M16.5 11a2.5 2.5 0 1 0 0-5M17 14c2.4.3 4 2 4 5',
    access: 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5zM12 15v2',
    sparkle: 'M12 3l1.8 5.7L19.5 10.5l-5.7 1.8L12 18l-1.8-5.7L4.5 10.5l5.7-1.8zM19 16l.7 2.3L22 19l-2.3.7L19 22l-.7-2.3L16 19l2.3-.7z',
  };
  const ic = (n) => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[n]}"/></svg>`;

  /* ---------------- data model: asset types, attributes, relation types ---------------- */
  // TYPE_META, BIZ, LINEAGE_TYPES and REL start with Cairn's built-ins and are rebuilt from the
  // workspace's data model (db.types, db.reltypes) whenever it loads or changes.
  const BUILTIN_TYPE_META = JSON.parse(JSON.stringify(TYPE_META));
  const ATTR_KINDS = { text: 'Short text', longtext: 'Long text', number: 'Number', date: 'Date', choice: 'Single choice', multichoice: 'Multiple choice', boolean: 'Yes / no', url: 'Link', user: 'Person' };
  const TYPE_GROUPS = ['Business', 'Technical', 'Governance', 'Analytics'];
  const DEFAULTS = window.CairnDefaults || { types: [], reltypes: [], workflows: [], demoAssets: [], demoTeams: [], demoTeamOwners: {}, demoWorkflowPatch: {} };
  const typeDefs = () => (db && db.types && db.types.length ? db.types : DEFAULTS.types);
  const relDefs = () => (db && db.reltypes && db.reltypes.length ? db.reltypes : DEFAULTS.reltypes);
  const typeDef = (name) => typeDefs().find((t) => t.name === name);
  const attrDefs = (typeName) => ((typeDef(typeName) || {}).attributes || []);

  function applyMetamodel() {
    const defs = typeDefs();
    Object.keys(TYPE_META).forEach((k) => delete TYPE_META[k]);
    defs.forEach((t) => { TYPE_META[t.name] = { color: t.color || '#777777', abbr: t.abbr || t.name.slice(0, 2).toUpperCase(), group: t.group || 'Technical' }; });
    if (!defs.length) Object.assign(TYPE_META, BUILTIN_TYPE_META);
    (db ? db.assets : []).forEach((a) => { if (!TYPE_META[a.type]) TYPE_META[a.type] = BUILTIN_TYPE_META[a.type] || { color: '#777777', abbr: '?', group: 'Technical' }; });
    BIZ.length = 0;
    BIZ.push(...(defs.length ? defs.filter((t) => t.business).map((t) => t.name) : ['Business Term', 'KPI']));
    LINEAGE_TYPES.length = 0;
    LINEAGE_TYPES.push(...(defs.length ? defs.filter((t) => t.lineage).map((t) => t.name) : ['Database', 'Table', 'Column', 'Report']));
    Object.keys(REL).forEach((k) => delete REL[k]);
    relDefs().forEach((r) => { REL[r.id] = { fwd: r.fwd, rev: r.rev, from: r.from || [], to: r.to || [] }; });
    (db ? db.relations : []).forEach((r) => { if (!REL[r.type]) REL[r.type] = { fwd: r.type, rev: r.type, from: [], to: [] }; });
  }
  // A relation type may be used from asset a in this direction ("out" = a is the source).
  const relAllowed = (rt, a, dir) => { const side = dir === 'out' ? rt.from : rt.to; return !side || !side.length || side.includes(a.type); };
  const relTargetOk = (rt, x, dir) => { const side = dir === 'out' ? rt.to : rt.from; return !side || !side.length || side.includes(x.type); };

  /* Load the default data model into a browser-only workspace (the server does this for shared workspaces). */
  function seedMetamodelLocal(d) {
    seedMetamodelCore(d);
    seedLocalExtras(d);
  }
  /* What later versions add to a browser-only workspace that already exists: the "Data access" workflow, and the demo teams. Each is added once. */
  function seedLocalExtras(d) {
    const copy = (x) => JSON.parse(JSON.stringify(x));
    d.teams = d.teams || []; d.access = d.access || []; d.workflows = d.workflows || [];
    const demo = d.assets.some((a) => a.id === 'tb_fact');
    if (demo && !d.teamsSeeded && !d.teams.length) {
      d.teams = copy(DEFAULTS.demoTeams || []).map((t) => Object.assign(t, { createdAt: new Date().toISOString() }));
      Object.entries(DEFAULTS.demoTeamOwners || {}).forEach(([tid, ids]) => ids.forEach((id) => { const a = d.assets.find((x) => x.id === id); if (a && !a.ownerTeam) a.ownerTeam = tid; }));
    }
    if (demo) d.teamsSeeded = true;
    if (!d.accessWfSeeded) {
      if (!d.workflows.some((w) => w.trigger === 'access')) {
        const wf = (DEFAULTS.workflows || []).find((w) => w.trigger === 'access');
        if (wf) d.workflows.push(copy(wf));
      }
      d.accessWfSeeded = true;
    }
    if (demo && d.teams.some((t) => t.id === 'tm_priv')) {  // the privacy review of the access workflow goes to the Privacy Office
      Object.entries(DEFAULTS.demoWorkflowPatch || {}).forEach(([wid, steps]) => {
        const w = d.workflows.find((x) => x.id === wid);
        if (w) w.steps.forEach((s) => { if (steps[s.id] && s.assignee === 'role:steward') Object.assign(s, steps[s.id]); });
      });
    }
  }
  function seedMetamodelCore(d) {
    if (d.types && d.types.length) return;
    const copy = (x) => JSON.parse(JSON.stringify(x));
    d.types = copy(DEFAULTS.types); d.reltypes = copy(DEFAULTS.reltypes); d.workflows = copy(DEFAULTS.workflows);
    const have = new Set(d.assets.map((a) => a.id)), ts = new Date().toISOString();
    if (!have.has('tb_fact')) return;
    DEFAULTS.demoAssets.forEach((x) => {
      if (have.has(x.id)) return;
      d.assets.push({ id: x.id, name: x.name, type: x.type, domainId: x.domainId, status: x.status, owner: x.owner, steward: x.steward, tier: x.tier, description: x.description,
        attrs: copy(x.attrs), classifications: [], certified: null, reviewers: [x.owner], followers: [x.owner], votes: { up: [], down: [] }, versions: [], version: x.status === 'Accepted' ? 1 : 0.1, comments: [], createdAt: ts, updatedAt: ts });
      ['produces', 'trainedOn', 'usedBy'].forEach((rt) => (x[rt] || []).forEach((t) => { if (have.has(t)) d.relations.push({ id: 'r_' + Math.random().toString(36).slice(2, 9), type: rt, source: x.id, target: t }); }));
    });
  }

  /* attribute fields on the asset form */
  function attrInput(d, v, i) {
    const n = 'attr__' + i, req = d.required ? ' required' : '', val = v == null ? '' : String(v);
    const lab = `${esc(d.label)}${d.required ? ' <span class="req" title="Required">*</span>' : ''}`;
    const options = d.options || [];
    switch (d.kind) {
      case 'longtext': return `<label>${lab}<textarea name="${n}" rows="3"${req}>${esc(val)}</textarea></label>`;
      case 'number': return `<label>${lab}<input name="${n}" type="number" step="any" value="${esc(val)}"${req}></label>`;
      case 'date': return `<label>${lab}<input name="${n}" type="date" value="${esc(val)}"${req}></label>`;
      case 'url': return `<label>${lab}<input name="${n}" type="url" placeholder="https://" value="${esc(val)}"${req}></label>`;
      case 'choice': return `<label>${lab}<select name="${n}"${req}><option value="">— Not set —</option>${opts(options.includes(val) || !val ? options : [...options, val], val)}</select></label>`;
      case 'boolean': return `<label>${lab}<select name="${n}"${req}><option value="">— Not set —</option>${opts(['Yes', 'No'], val)}</select></label>`;
      case 'user': return `<label>${lab}<select name="${n}"${req}>${userOpts(val, true)}</select></label>`;
      case 'multichoice': { const on = val.split(',').map((x) => x.trim()); return `<fieldset class="mchoice" data-required="${d.required ? 1 : ''}"><legend>${lab}</legend>${options.map((o) => `<label class="chk"><input type="checkbox" name="${n}" value="${esc(o)}" ${on.includes(o) ? 'checked' : ''}> ${esc(o)}</label>`).join('')}</fieldset>`; }
      default: return `<label>${lab}<input name="${n}" value="${esc(val)}"${req}></label>`;
    }
  }
  function attrFieldsHtml(typeName, attrs) {
    const defs = attrDefs(typeName);
    if (!defs.length) return '';
    return `<fieldset class="attr-fields"><legend>${esc(typeName)} details</legend><div class="attr-grid">${defs.map((d, i) => attrInput(d, (attrs || {})[d.label], i)).join('')}</div></fieldset>`;
  }
  function readAttrFields(f, typeName) {
    const fd = new FormData(f), out = {}, missing = [];
    attrDefs(typeName).forEach((d, i) => {
      const v = d.kind === 'multichoice' ? fd.getAll('attr__' + i).join(', ') : String(fd.get('attr__' + i) || '').trim();
      if (v) out[d.label] = v; else if (d.required) missing.push(d.label);
    });
    return { attrs: out, missing };
  }
  /* attribute values on the asset page */
  function attrValueHtml(d, v) {
    if (!d) return esc(v);
    switch (d.kind) {
      case 'url': return /^https?:\/\//i.test(v) ? `<a href="${esc(v)}" target="_blank" rel="noopener noreferrer">${esc(v.replace(/^https?:\/\//, ''))}</a>` : esc(v);
      case 'user': return U(v) ? person(v, true) : esc(v);
      case 'date': return /^\d{4}-\d{2}-\d{2}$/.test(v) ? fmtDate(v + 'T12:00:00') : esc(v);
      case 'number': return isFinite(+v) && v !== '' ? fmtNum(+v) : esc(v);
      case 'multichoice': return `<span class="chips">${String(v).split(',').map((x) => x.trim()).filter(Boolean).map((x) => `<span class="chip">${esc(x)}</span>`).join('')}</span>`;
      default: return `<span class="pre">${esc(v)}</span>`;
    }
  }
  function attrsHtml(a) {
    const defs = attrDefs(a.type), attrs = a.attrs || {}, labels = new Set(defs.map((d) => d.label));
    const rows = defs.map((d) => [d.label, attrs[d.label], d]).filter(([, v, d]) => v || d.required)
      .concat(Object.entries(attrs).filter(([k]) => !labels.has(k)).map(([k, v]) => [k, v, null]));
    if (!rows.length) return empty(defs.length ? `No ${a.type.toLowerCase()} details recorded yet.` : 'No attributes recorded.');
    return `<dl class="kv">${rows.map(([k, v, d]) => `<dt>${esc(k)}</dt><dd>${v ? attrValueHtml(d, v) : '<span class="pill bad">Missing — required</span>'}</dd>`).join('')}</dl>`;
  }
  const missingRequired = (a) => attrDefs(a.type).filter((d) => d.required && !(a.attrs || {})[d.label]).map((d) => d.label);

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

  /* ---------------- small renderers ---------------- */
  const typeBadge = (t, lg) => { const m = TYPE_META[t] || { color: '#777', abbr: '?' }; return `<span class="tb${lg ? ' lg' : ''}" style="--t:${esc(m.color)}" title="${esc(t)}">${esc(m.abbr)}</span>`; };
  const pill = (s, cls) => `<span class="pill ${esc(cls || STATUS_CLS[s] || 'grey')}">${esc(s)}</span>`;
  const chip = (c) => `<span class="chip ${esc(c)}">${esc(c)}</span>`;
  const tierBadge = (t) => { const n = [1, 2, 3, 4].includes(Number(t)) ? Number(t) : 0; return n ? `<span class="tier t${n}" title="Criticality tier ${n}">T${n} · ${esc(TIERS[n])}</span>` : ''; };
  const certBadge = (a) => (a.certified ? `<span class="cert" title="Certified by ${esc(uname(a.certified.by))} on ${fmtDate(a.certified.at)}">${ic('cert')}Certified</span>` : '');
  const scoreChip = (v) => (v == null ? '<span class="faint">—</span>' : `<span class="score ${scoreCls(v)}">${v.toFixed(1)}%</span>`);
  const initials = (n) => n.split(/\s+/).map((p) => p[0]).slice(0, 2).join('').toUpperCase();
  function avatar(uidv, sm) {
    const u = U(uidv); if (!u) return '';
    const idx = db.users.indexOf(u) % AVATAR_COLORS.length;
    return `<span class="avatar${sm ? ' sm' : ''}" style="--a:${AVATAR_COLORS[idx]}" title="${esc(u.name)}">${esc(initials(u.name))}</span>`;
  }
  const person = (uidv, sm) => { const u = U(uidv); return u ? `<span class="person">${avatar(uidv, sm)}<span>${esc(u.name)}</span></span>` : '<span class="faint">Unassigned</span>'; };
  const alink = (a) => (a ? `<a class="alink" href="#/asset/${esc(a.id)}">${typeBadge(a.type)}<span class="ellipsis">${esc(a.name)}</span>${a.certified ? `<span class="cert-dot" title="Certified">${ic('cert')}</span>` : ''}</a>` : '<span class="faint">(deleted)</span>');
  const empty = (t) => `<div class="empty">${esc(t)}</div>`;
  function spark(vals, thr, w = 110, h = 28, color) {
    if (vals.length < 2) return '';
    const hasThr = thr != null;
    const lo = Math.min(...vals, hasThr ? thr : Infinity), hi = Math.max(...vals, hasThr ? thr : -Infinity);
    const pad = (hi - lo) * 0.08 || 0.3;
    const x = (i) => (i / (vals.length - 1)) * (w - 4) + 2, y = (v) => h - 3 - ((v - lo + pad) / (hi - lo + pad * 2)) * (h - 6);
    const d = vals.map((v, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1)).join('');
    const last = vals[vals.length - 1], col = !hasThr ? 'var(--accent)' : last >= thr ? 'var(--ok)' : 'var(--bad)';
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="max-width:100%;height:auto" aria-hidden="true">${hasThr ? `<line x1="0" x2="${w}" y1="${y(thr)}" y2="${y(thr)}" stroke="var(--border-strong)" stroke-dasharray="3 3"/>` : ''}<path d="${d}" fill="none" stroke="${color || 'var(--accent)'}" stroke-width="1.6"/><circle cx="${x(vals.length - 1)}" cy="${y(last)}" r="3" fill="${col}"/></svg>`;
  }
  function barRows(rows, fmt) {
    const max = Math.max(...rows.map((r) => r[1]), 1);
    return rows.map(([l, v, color]) => `<div class="barrow"><span class="ellipsis">${esc(l)}</span><span class="bar"><i style="width:${(v / max) * 100}%;${color ? 'background:' + color : ''}"></i></span><span class="v">${fmt ? fmt(v) : v}</span></div>`).join('');
  }
  const opts = (list, sel) => list.map((o) => { const [v, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(v)}"${String(v) === String(sel) ? ' selected' : ''}>${esc(l)}</option>`; }).join('');
  const userOpts = (sel, allowNone) => (allowNone ? `<option value="">— Unassigned —</option>` : '') + opts(db.users.map((u) => [u.id, `${u.name} · ${u.role}`]), sel);
  const domainOpts = (sel) => db.communities.map((c) => `<optgroup label="${esc(c.name)}">${opts(db.domains.filter((d) => d.communityId === c.id).map((d) => [d.id, d.name]), sel)}</optgroup>`).join('');
  const tierOpts = (sel) => `<option value="">— Not set —</option>` + opts(Object.entries(TIERS).map(([k, v]) => [k, `Tier ${k} · ${v}`]), sel);
  function assetOpts(excludeId, sel, filter) {
    return Object.keys(TYPE_META).map((t) => {
      const list = db.assets.filter((a) => a.type === t && a.id !== excludeId && (!filter || filter(a))).sort(byName);
      return list.length ? `<optgroup label="${esc(t)}">${opts(list.map((a) => [a.id, a.name]), sel)}</optgroup>` : '';
    }).join('');
  }
  function wordDiff(a, b) {
    const x = String(a || '').split(/(\s+)/), y = String(b || '').split(/(\s+)/);
    if (x.length * y.length > 200000) return `<del>${esc(a)}</del> <ins>${esc(b)}</ins>`;
    const n = x.length, m = y.length, L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    let i = 0, j = 0, o = '';
    while (i < n && j < m) {
      if (x[i] === y[j]) { o += esc(x[i]); i++; j++; }
      else if (L[i + 1][j] >= L[i][j + 1]) o += `<del>${esc(x[i++])}</del>`;
      else o += `<ins>${esc(y[j++])}</ins>`;
    }
    while (i < n) o += `<del>${esc(x[i++])}</del>`;
    while (j < m) o += `<ins>${esc(y[j++])}</ins>`;
    return o;
  }
  const activeAnnouncements = (assetId) => db.announcements.filter((n) => (!assetId || n.assetId === assetId) && n.start <= today() && n.end >= today());

  /* ---------------- brand: the animated Cairn mark and the ambient background ---------------- */
  // Three stones that stack in on arrival, breathe slightly, and catch a passing light.
  // Pure SVG + CSS (see styles.css "v9"); all motion stops under prefers-reduced-motion.
  let markSeq = 0;
  function cairnMark(size) {
    const n = ++markSeq, id = (k) => `cm${n}${k}`;
    return `<svg class="cairn-mark" viewBox="0 0 64 64" width="${size}" height="${size}" aria-hidden="true">
      <defs>
        <linearGradient id="${id('a')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0b5f5b"/><stop offset=".55" stop-color="#1e9a92"/><stop offset="1" stop-color="#4f63c9"/></linearGradient>
        <linearGradient id="${id('b')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#17867f"/><stop offset=".6" stop-color="#36b9b0"/><stop offset="1" stop-color="#6b7fe3"/></linearGradient>
        <linearGradient id="${id('c')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5cc9c1"/><stop offset=".6" stop-color="#a6e6e0"/><stop offset="1" stop-color="#b9c2ff"/></linearGradient>
        <linearGradient id="${id('s')}" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".7"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
        <clipPath id="${id('k')}"><ellipse cx="32" cy="51" rx="24" ry="8"/><ellipse cx="32" cy="34.5" rx="16.5" ry="7"/><ellipse cx="32" cy="20" rx="10" ry="6"/></clipPath>
      </defs>
      <ellipse class="mark-shadow" cx="32" cy="58" rx="20" ry="3"/>
      <g class="stone s1"><ellipse cx="32" cy="51" rx="24" ry="8" fill="url(#${id('a')})"/></g>
      <g class="stone s2"><ellipse cx="32" cy="34.5" rx="16.5" ry="7" fill="url(#${id('b')})"/></g>
      <g class="stone s3"><ellipse cx="32" cy="20" rx="10" ry="6" fill="url(#${id('c')})"/></g>
      <g clip-path="url(#${id('k')})"><rect class="mark-sheen" x="-34" y="0" width="22" height="64" fill="url(#${id('s')})"/></g>
    </svg>`;
  }
  const aurora = () => '<div class="aurora" aria-hidden="true"><span></span><span></span><span></span></div>';

  /* ---------------- shell ---------------- */
  const NAV = [
    ['home', 'Ask', 'ask'], ['overview', 'Overview', 'overview'], ['catalog', 'Catalog'], ['glossary', 'Glossary'], ['domains', 'Domains & Products'], null,
    ['lineage', 'Lineage'], ['quality', 'Data Quality'], ['policies', 'Policies & Privacy'], ['insights', 'Insights'], null,
    ['sources', 'Sources'], ['tasks', 'Tasks'], ['suggestions', 'AI suggestions', 'sparkle'], ['teams', 'Teams'], ['model', 'Data model'], ['settings', 'Settings'],
  ];
  function renderNav(active) {
    const myOpen = db.tasks.filter((t) => t.status === 'Open' && t.assignee === db.currentUser).length;
    $('#nav').innerHTML = NAV.map((n) => {
      if (!n) return '<div class="sep"></div>';
      const [k, l, icn] = n;
      if (k === 'suggestions' && !(API.on && can('editor'))) return '';
      const badge = k === 'tasks' && myOpen ? `<span class="badge">${myOpen}</span>` : k === 'suggestions' && AIS.pending ? `<span class="badge">${AIS.capped ? '500+' : AIS.pending}</span>` : '';
      return `<a href="#/${k}" class="${k === active ? 'on' : ''}">${ic(icn || k)}<span>${l}</span>${badge}</a>`;
    }).join('');
  }
  function renderUser() {
    if (API.on) { renderServerUser(); renderBell(); return; }
    $('#userSel').innerHTML = opts(db.users.map((u) => [u.id, u.name]), db.currentUser);
    $('#userAvatar').outerHTML = avatar(db.currentUser).replace('class="avatar"', 'id="userAvatar" class="avatar"');
    renderBell();
  }
  function renderBell() {
    const mine = db.notifications.filter((n) => n.user === db.currentUser);
    const unread = mine.filter((n) => !n.read).length;
    const c = $('#bellCount'); c.textContent = unread > 9 ? '9+' : unread; c.classList.toggle('hidden', !unread);
    $('#bellMenu').innerHTML = `<div class="card-h" style="padding:6px 8px 4px;margin:0"><b>Notifications</b>${unread ? '<button class="btn sm ghost" data-act="notif-all">Mark all read</button>' : ''}</div>
      ${mine.slice(0, 12).map((n) => `<a href="${esc(n.href)}" class="notif ${n.read ? '' : 'unread'}" data-act="notif-open" data-id="${esc(n.id)}"><span class="ndot"></span><span class="grow">${esc(n.text)}<span class="faint small" style="display:block">${ago(n.at)}</span></span></a>`).join('') || '<div class="empty">You’re all caught up.</div>'}`;
  }

  function parseHash() {
    const h = location.hash.slice(1) || '/home';
    const [path, qs] = h.split('?');
    return { parts: path.split('/').filter(Boolean).map(decodeURIComponent), q: new URLSearchParams(qs || '') };
  }
  let lastPath = '';
  function render() {
    clearTimeout(AIR.timer);
    const { parts, q } = parseHash();
    const r = parts[0] || 'home';
    let html;
    switch (r) {
      case 'home': html = vFront(q); break;
      case 'overview': html = vHome(); break;
      case 'catalog': html = vCatalog(q); break;
      case 'asset': html = vAsset(parts[1], parts[2] || 'overview', q); break;
      case 'glossary': html = vGlossary(q); break;
      case 'domains': html = vDomains(); break;
      case 'product': html = vProduct(parts[1]); break;
      case 'lineage': html = vLineage(parts[1], q); break;
      case 'quality': html = vQuality(q); break;
      case 'policies': html = vPolicies(); break;
      case 'insights': html = vInsights(); break;
      case 'tasks': html = vTasks(q); break;
      case 'suggestions': html = API.on && can('editor') ? vSuggestions(q) : vNotFound('AI suggestions need the Cairn server and the Editor role.'); break;
      case 'teams': html = parts[1] ? vTeam(parts[1]) : vTeams(); break;
      case 'settings': html = vSettings(); break;
      case 'model': html = vModel(q); break;
      case 'sources': html = vSources(); break;
      case 'ask': html = vAsk(q); break;
      default: html = vNotFound();
    }
    API.pendingRender = false;
    $('#main').innerHTML = html;
    renderNav(r === 'asset' ? 'catalog' : r === 'product' ? 'domains' : r === 'ask' ? 'home' : r);
    document.body.classList.toggle('front-page', r === 'home' || r === 'ask');
    renderUser();
    if (r === 'catalog') renderCat();
    if (r === 'glossary') renderGloss();
    if (r === 'sources') loadSources();
    if (r === 'settings' && API.on) loadSettingsExtras();
    if (r === 'suggestions' && API.on) { suggLoad(); aiLoadCount(); aiJobsLoad(); }
    if (r === 'asset' && API.on && can('editor')) aiLoadAssetNotice(parts[1]);
    if (r === 'ask' || r === 'home') autoAsk(q);
    applyGates($('#main'));
    document.querySelectorAll('.lin-wrap').forEach((w) => {
      const f = w.querySelector('.ln-node.focus');
      if (!f) return;
      const m = /translate\(([\d.]+),([\d.]+)\)/.exec(f.getAttribute('transform'));
      if (m) { w.scrollLeft = +m[1] + 105 - w.clientWidth / 2; w.scrollTop = +m[2] + 26 - w.clientHeight / 2; }
    });
    const path = parts.join('/');
    if (path !== lastPath) { window.scrollTo(0, 0); lastPath = path; }
    const titleEl = $('#main h1');
    document.title = (titleEl ? titleEl.textContent.trim() + ' · ' : '') + 'Cairn';
  }
  const go = (h) => { if (location.hash === h) render(); else location.hash = h; };

  function toast(msg) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), 2400);
  }
  function openModal(html) { $('#modalCard').innerHTML = html; $('#modal').classList.remove('hidden'); const f = $('#modalCard input:not([type=checkbox]), #modalCard select, #modalCard textarea'); if (f) f.focus(); }
  function closeModal() { $('#modal').classList.add('hidden'); $('#modalCard').innerHTML = ''; if (API.pendingRender) render(); }

  /* ---------------- views: home ---------------- */
  function stat(lbl, val, hint, cls) { return `<div class="stat"><div class="lbl">${lbl}</div><div class="val ${cls || ''}">${val}</div><div class="hint">${hint}</div></div>`; }
  function actRow(e) {
    const a = e.assetId && A(e.assetId);
    const target = a ? `<a href="#/asset/${esc(a.id)}">${esc(a.name)}</a>` : `<b>${esc(e.assetName)}</b>`;
    return `<div class="row">${avatar(e.user, true)}<div class="grow"><div><b>${esc(uname(e.user))}</b> ${esc(e.verb)} ${target}${e.detail ? ` <span class="faint">— ${esc(e.detail)}</span>` : ''}</div><div class="faint small">${ago(e.at)}</div></div></div>`;
  }
  function taskRowCompact(t) {
    const a = A(t.assetId);
    return `<div class="row"><span class="pill ${TASK_CLS[t.type] || 'info'}">${esc(TASK_LABEL[t.type] || t.type)}</span><div class="grow"><a href="#/tasks" class="ellipsis" style="display:block;color:var(--text);font-weight:500">${esc(t.title)}</a><div class="faint small">${a ? esc(a.name) + ' · ' : ''}${ago(t.createdAt)}</div></div>${t.severity ? pill(t.severity, SEV_CLS[t.severity]) : dueLabel(t)}</div>`;
  }
  function annCard(n, withAsset) {
    const a = A(n.assetId);
    return `<div class="ann k-${esc(n.kind.toLowerCase())}"><div class="ann-h">${ic('megaphone')}<b>${esc(n.title)}</b><span class="pill ${n.kind === 'Outage' ? 'bad' : n.kind === 'Change' ? 'warn' : 'info'}">${esc(n.kind)}</span></div>
      <div class="small">${esc(n.body)}</div><div class="faint small" style="margin-top:4px">${withAsset && a ? alink(a) + ' · ' : ''}${esc(uname(n.by))} · until ${fmtDate(n.end + 'T12:00:00')}</div></div>`;
  }
  function vHome() {
    const terms = db.assets.filter(isBiz);
    const acc = terms.filter((a) => a.status === 'Accepted').length;
    const os = overallScore();
    const mine = db.tasks.filter((t) => t.status === 'Open' && t.assignee === db.currentUser);
    const failing = db.rules.filter((r) => r.results.length && !rulePass(r));
    const byType = Object.keys(TYPE_META).map((t) => [t, db.assets.filter((a) => a.type === t).length, TYPE_META[t].color]).filter((x) => x[1]);
    const dims = DIMENSIONS.map((d) => { const rs = db.rules.filter((r) => r.dimension === d && r.results.length); return rs.length ? [d, avg(rs.map(lastRes))] : null; }).filter(Boolean);
    const following = db.assets.filter((a) => a.followers.includes(db.currentUser)).sort((x, y) => y.updatedAt.localeCompare(x.updatedAt));
    const anns = activeAnnouncements();
    const offTrack = db.kpis.filter((k) => metricValue(k.metric) < k.target).length;
    const h = new Date().getHours();
    const greet = h < 12 ? 'morning' : h < 18 ? 'afternoon' : 'evening';
    return `
    <div class="page-head"><div><h1>Workspace overview</h1><p class="sub">Governance health across ${db.domains.length} domains, ${db.products.length} data products and ${db.communities.length} communities.</p></div></div>
    ${(db.views[db.currentUser] || []).filter(A).length ? `<div class="recent"><span class="faint small">Recently viewed</span>${db.views[db.currentUser].map(A).filter(Boolean).slice(0, 6).map((a) => `<a class="rchip" href="#/asset/${esc(a.id)}">${typeBadge(a.type)}<span class="ellipsis">${esc(a.name)}</span></a>`).join('')}</div>` : ''}
    <div class="stats">
      ${stat('Assets cataloged', db.assets.length, `${db.assets.filter((a) => a.certified).length} certified · ${db.relations.length} relations`)}
      ${stat('Glossary accepted', pct(acc / terms.length), `${acc} of ${terms.length} terms & KPIs`)}
      ${stat('Data quality score', os == null ? '—' : os.toFixed(1) + '%', `${db.rules.length - failing.length} of ${db.rules.length} rules passing`, scoreCls(os))}
      ${stat('Governance KPIs', `${db.kpis.length - offTrack}/${db.kpis.length}`, offTrack ? `<a href="#/insights">${offTrack} below target</a>` : 'All on target', offTrack ? 'warn' : 'ok')}
    </div>
    <div class="grid-2">
      <section class="card"><div class="card-h"><h2>Your open tasks</h2><a href="#/tasks">View all</a></div>${mine.length ? mine.slice(0, 5).map(taskRowCompact).join('') : empty('Nothing assigned to you right now.')}</section>
      <section class="card"><div class="card-h"><h2>Following</h2><span class="cnt">${following.length}</span></div>${following.length ? following.slice(0, 6).map((a) => `<div class="row">${alink(a)}<span class="grow"></span>${tierBadge(a.tier)}${scoreChip(score(a.id))}<span class="faint small" style="width:64px;text-align:right">${ago(a.updatedAt)}</span></div>`).join('') : empty('Follow assets to see their changes here.')}</section>
    </div>
    <div class="grid-2">
      <section class="card"><div class="card-h"><h2>Announcements</h2><span class="cnt">${anns.length}</span></div>${anns.length ? anns.map((n) => annCard(n, true)).join('') : empty('No active announcements.')}</section>
      <section class="card"><div class="card-h"><h2>Recent activity</h2></div>${db.activity.slice(0, 6).map(actRow).join('') || empty('No activity yet.')}</section>
    </div>
    <div class="grid-3">
      <section class="card"><div class="card-h"><h2>Assets by type</h2><a href="#/catalog">Catalog</a></div>${barRows(byType)}</section>
      <section class="card"><div class="card-h"><h2>Quality by dimension</h2><a href="#/quality">Details</a></div>${barRows(dims.map(([d, v]) => [d, v, `var(--${scoreCls(v)})`]), (v) => v.toFixed(1) + '%')}</section>
      <section class="card"><div class="card-h"><h2>Failing rules</h2><span class="cnt">${failing.length}</span></div>${failing.length ? failing.map((r) => `<div class="row"><div class="grow"><div class="ellipsis" style="font-weight:500">${esc(r.name)}</div><div class="faint small ellipsis">${esc((A(r.assetId) || {}).name || '')}</div></div>${scoreChip(lastRes(r))}</div>`).join('') : empty('All rules are passing.')}</section>
    </div>`;
  }

  /* ---------------- views: catalog ---------------- */
  let cat = {};
  const CAT_KEYS = ['q', 'type', 'status', 'domain', 'cls', 'tier', 'cert', 'team', 'sort'];
  const CAT_FACETS = ['type', 'status', 'domain', 'cls', 'tier', 'cert', 'team'];
  function vCatalog(q) {
    cat = {}; CAT_KEYS.forEach((k) => (cat[k] = q.get(k) || ''));
    BULK.limit = 100;
    return `<div class="page-head"><div><h1>Catalog</h1><p class="sub">Every governed asset — business, technical and analytical — in one place.</p></div>
      <div class="actions"><button class="btn" data-act="export-csv">${ic('download')} Export CSV</button><button class="btn primary" data-act="new-asset">${ic('plus')} New asset</button></div></div>
      <div class="cat-search">${ic('search')}<input id="catq" value="${esc(cat.q)}" placeholder="Search text, or filter with type:table tier:1 owner:marcus cls:pii cert:yes…"></div>
      <div class="faint small search-tip">Field filters: ${['type:', 'tier:', 'owner:', 'steward:', 'team:', 'cls:', 'status:', 'domain:', 'cert:', 'product:'].map((k) => `<code>${k}</code>`).join(' ')} — combine them with free text, e.g. <code>revenue tier:1 cert:yes</code>.</div>
      <div id="cat-body" class="cat-layout"></div>`;
  }
  function matchText(a, t) {
    t = t.toLowerCase();
    return a.name.toLowerCase().includes(t) || (a.description || '').toLowerCase().includes(t) || Object.values(a.attrs || {}).some((v) => String(v).toLowerCase().includes(t));
  }
  function facetMatch(a, key, v) {
    if (key === 'cls') return a.classifications.includes(v);
    if (key === 'domain') return a.domainId === v;
    if (key === 'tier') return String(a.tier || '') === v;
    if (key === 'cert') return (v === 'yes') === !!a.certified;
    if (key === 'team') return a.ownerTeam === v;
    return a[key] === v;
  }
  const CATRANK = { q: null, rank: null };
  function catRank() {
    const t = parseQuery(cat.q).text;
    if (!API.on || !t) return null;
    if (CATRANK.q === t) return CATRANK.rank;
    CATRANK.q = t; CATRANK.rank = null;
    api('GET', '/api/search?limit=200&q=' + encodeURIComponent(t)).then((r) => { if (CATRANK.q !== t) return; CATRANK.rank = new Map(r.hits.map((h, i) => [h.id, i])); renderCat(); }).catch(() => {});
    return null;
  }
  const rankOf = (a) => (CATRANK.rank && CATRANK.rank.has(a.id) ? CATRANK.rank.get(a.id) : 9999);
  function catFiltered(skip) {
    const rk = cat.q ? catRank() : null, pq = cat.q ? parseQuery(cat.q) : null;
    return db.assets.filter((a) => {
      if (cat.q && !((!pq.text || matchText(a, pq.text) || (rk && rk.has(a.id))) && pq.filters.every(([k, v]) => tokenMatch(a, k, v)))) return false;
      return CAT_FACETS.every((k) => k === skip || !cat[k] || facetMatch(a, k, cat[k]));
    });
  }
  function catHash(ch) {
    const s = Object.assign({}, cat, ch), p = new URLSearchParams();
    CAT_KEYS.forEach((k) => { if (s[k]) p.set(k, s[k]); });
    const qs = p.toString();
    return '#/catalog' + (qs ? '?' + qs : '');
  }
  function facet(title, key, values) {
    const base = catFiltered(key);
    const rows = values.map(([v, l]) => {
      const n = base.filter((a) => facetMatch(a, key, v)).length;
      const on = cat[key] === v;
      return n || on ? `<a class="facet ${on ? 'on' : ''}" href="${catHash({ [key]: on ? '' : v })}"><span>${esc(l)}</span><span class="n">${n}</span></a>` : '';
    }).join('');
    return `<div class="facet-g"><h4>${title}</h4>${rows || '<div class="faint small" style="padding:0 8px">None</div>'}</div>`;
  }
  const SORTS = { relevance: ['Best match', (a, b) => rankOf(a) - rankOf(b) || byName(a, b)], name: ['Name', byName], updated: ['Recently updated', (a, b) => b.updatedAt.localeCompare(a.updatedAt)], popular: ['Most popular', (a, b) => popularity(b) - popularity(a) || byName(a, b)], quality: ['Lowest quality', (a, b) => (score(a.id) ?? 999) - (score(b.id) ?? 999)], tier: ['Criticality', (a, b) => (a.tier || 9) - (b.tier || 9) || byName(a, b)] };
  function catSorted() {
    const hasText = API.on && !!parseQuery(cat.q).text;
    const sortKey = SORTS[cat.sort] && (cat.sort !== 'relevance' || hasText) ? cat.sort : hasText ? 'relevance' : 'name';
    return { list: catFiltered().sort(SORTS[sortKey][1]), sortKey, hasText };
  }
  function renderCat() {
    const body = $('#cat-body'); if (!body) return;
    bulkPrune();
    const { list, sortKey, hasText } = catSorted();
    const shown = list.slice(0, BULK.limit), editing = can('editor');
    const active = CAT_FACETS.some((k) => cat[k]);
    const allShown = shown.length > 0 && shown.every((a) => BULK.sel.has(a.id));
    body.innerHTML = `<aside class="facets">${active ? `<a class="clear" href="${catHash(Object.fromEntries(CAT_FACETS.map((k) => [k, ''])))}">✕ Clear filters</a>` : ''}
      ${facet('Asset type', 'type', Object.keys(TYPE_META).map((t) => [t, t]))}
      ${facet('Criticality', 'tier', Object.entries(TIERS).map(([k, v]) => [k, `Tier ${k} · ${v}`]))}
      ${facet('Certification', 'cert', [['yes', 'Certified'], ['no', 'Not certified']])}
      ${facet('Status', 'status', STATUSES.map((s) => [s, s]))}
      ${facet('Domain', 'domain', db.domains.map((d) => [d.id, d.name]))}
      ${(db.teams || []).length ? facet('Team', 'team', db.teams.map((t) => [t.id, t.name])) : ''}
      ${facet('Classification', 'cls', CLASSIFICATIONS.map((c) => [c, c]))}</aside>
      <section class="card flush"><div class="card-h pad"><h2>${list.length} asset${list.length === 1 ? '' : 's'}</h2><label class="faint small" style="display:flex;gap:6px;align-items:center">Sort <select class="inp sm" id="cat-sort">${opts(Object.entries(SORTS).filter(([k]) => k !== 'relevance' || hasText).map(([k, v]) => [k, v[0]]), sortKey)}</select></label></div>
      ${editing ? bulkBanner(list, shown) : ''}
      ${list.length ? `<div class="table-wrap"><table class="tbl"><thead><tr>${editing ? `<th class="sel"><input type="checkbox" id="bulkPage" data-act-change="bulk-page" aria-label="Select all ${shown.length} shown" ${allShown ? 'checked' : ''}></th>` : ''}<th>Name</th><th>Domain</th><th>Tier</th><th>Status</th><th>Steward</th><th class="r">Quality</th></tr></thead><tbody>${shown.map((a) => {
        const p = parentOf(a.id);
        return `<tr data-href="#/asset/${esc(a.id)}" class="${BULK.sel.has(a.id) ? 'picked' : ''}">${editing ? `<td class="sel"><input type="checkbox" data-act-change="bulk-toggle" data-id="${esc(a.id)}" aria-label="Select ${esc(a.name)}" ${BULK.sel.has(a.id) ? 'checked' : ''}></td>` : ''}<td><div class="nm">${typeBadge(a.type)}<div style="min-width:0"><a href="#/asset/${esc(a.id)}">${esc(a.name)}</a> ${a.certified ? `<span class="cert-dot" title="Certified">${ic('cert')}</span>` : ''}<div class="faint small">${esc(a.type)}${p ? ' · in ' + esc(p.name) : ''}${a.classifications.length ? ' · ' + a.classifications.map(esc).join(', ') : ''}${a.ownerTeam && T(a.ownerTeam) ? ' · ' + esc(T(a.ownerTeam).name) : ''}${a.followers.length ? ` · ★ ${a.followers.length}` : ''}</div></div></div></td><td>${esc((D(a.domainId) || {}).name || '—')}</td><td>${tierBadge(a.tier) || '<span class="faint">—</span>'}</td><td>${pill(a.status)}</td><td>${person(a.steward, true)}</td><td class="r">${scoreChip(score(a.id))}</td></tr>`;
      }).join('')}</tbody></table></div>${list.length > shown.length ? `<div class="cat-more"><span class="faint small">Showing ${shown.length} of ${list.length}</span><button class="btn sm" data-act="cat-more">Show ${Math.min(100, list.length - shown.length)} more</button></div>` : ''}` : empty('No assets match these filters.')}</section>
      ${editing ? bulkBar(list) : ''}`;
    const pg = $('#bulkPage'); if (pg) pg.indeterminate = !allShown && shown.some((a) => BULK.sel.has(a.id));
    applyGates(body);
  }

  /* ---------------- views: asset ---------------- */
  function vAsset(id, tab, q) {
    const a = A(id); if (!a) return vNotFound('That asset no longer exists.');
    const d = D(a.domainId), c = d && C(d.communityId), p = parentOf(a.id);
    const relCount = out(id).length + inc(id).length;
    const tabs = [['overview', 'Overview'], ['relations', `Relations<span class="cnt">${relCount}</span>`]];
    if (LINEAGE_TYPES.includes(a.type)) tabs.push(['lineage', 'Lineage']);
    if (a.type === 'Table' || a.type === 'Column') tabs.push(['profile', 'Profile']);
    if (a.type === 'Table') tabs.push(['contract', 'Contract']);
    if (accessable(a)) tabs.push(['access', `Access<span class="cnt">${accessCount(a)}</span>`]);
    tabs.push(['quality', `Quality<span class="cnt">${rulesFor(id).length}</span>`], ['history', `History<span class="cnt">${a.versions.length}</span>`], ['activity', `Activity<span class="cnt">${a.comments.length}</span>`]);
    if (!tabs.some((t) => t[0] === tab)) tab = 'overview';
    trackView(a.id);
    const openTask = db.tasks.find((t) => t.assetId === a.id && t.status === 'Open' && t.type === 'Approval');
    const body = { overview: tabOverview, relations: tabRelations, lineage: tabLineage, profile: tabProfile, contract: tabContract, access: tabAccess, quality: tabQuality, history: tabHistory, activity: tabActivity }[tab](a, q);
    const following = a.followers.includes(db.currentUser), up = a.votes.up.includes(db.currentUser), down = a.votes.down.includes(db.currentUser);
    const ce = contractEval(a);
    return `
    <div class="crumbs"><a href="#/domains">Domains</a> / ${c ? esc(c.name) + ' / ' : ''}${d ? `<a href="#/catalog?domain=${esc(d.id)}">${esc(d.name)}</a>` : ''}${p ? ` / <a href="#/asset/${esc(p.id)}">${esc(p.name)}</a>` : ''}</div>
    ${activeAnnouncements(a.id).map((n) => `<div class="ann-banner k-${esc(n.kind.toLowerCase())}">${ic('megaphone')}<div class="grow"><b>${esc(n.title)}</b> — ${esc(n.body)} <span class="faint small">(${esc(uname(n.by))}, until ${fmtDate(n.end + 'T12:00:00')})</span></div><button class="xbtn" data-act="del-ann" data-id="${esc(n.id)}" title="Remove announcement">×</button></div>`).join('')}
    ${aiAssetNotice(a)}
    ${a.live && (a.live.anomalies || []).length ? `<div class="notice anomaly"><div class="grow"><b>Anomaly in the latest scan:</b> ${a.live.anomalies.map(esc).join('; ')}.</div><a class="btn sm" href="#/quality?tab=incidents">See incidents</a></div>` : ''}
    ${a.live && (a.live.detected || []).length && !sensitive(a) ? `<div class="notice detect"><div class="grow"><b>Looks like personal data:</b> ${esc(a.live.detected[0].type.toLowerCase())}s in ${esc(a.live.detected[0].share)}% of sampled values, but it isn’t classified.</div><button class="btn sm primary" data-act="apply-cls" data-id="${esc(a.id)}" data-cls="${esc(a.live.detected[0].suggest)}">Classify as ${a.live.detected[0].suggest}</button></div>` : ''}
    ${a.workflow ? workflowPanel(a) : a.status === 'Under Review' && openTask ? `<div class="notice"><div class="grow">Awaiting approval from ${esc(uname(openTask.assignee))}${(a.reviewers || []).length > 1 ? ` (reviewers: ${a.reviewers.map(uname).map(esc).join(', ')})` : ''}.</div>${canDecide(openTask) ? `<button class="btn sm" data-act="wf" data-id="${esc(a.id)}" data-op="reject">Reject</button><button class="btn sm primary" data-act="wf" data-id="${esc(a.id)}" data-op="approve">Approve</button>` : '<span class="small">Only reviewers can decide.</span>'}</div>` : ''}
    <div class="ahead">${typeBadge(a.type, true)}
      <div class="t"><h1>${esc(a.name)} ${pill(a.status)} ${certBadge(a)} ${ce ? `<a href="#/asset/${esc(a.id)}/contract" class="pill ${ce.ok ? 'ok' : 'bad'}" style="text-decoration:none">${ce.ok ? 'Contract honored' : 'Contract breached'}</a>` : ''}</h1>
        <div class="meta">${esc(a.type)} · ${esc(d ? d.name : 'No domain')} ${a.tier ? '· ' + tierBadge(a.tier) : ''} · <a href="#/asset/${esc(a.id)}/history">${vfmt(a.version)}</a> · updated ${ago(a.updatedAt)}</div></div>
      <div class="actions">
        <button class="btn ${following ? 'on' : ''}" data-act="follow" data-id="${esc(a.id)}" title="${following ? 'Stop following' : 'Follow to see changes on your home page'}">${ic('star')}${following ? 'Following' : 'Follow'}<span class="cnt">${a.followers.length}</span></button>
        <span class="votes"><button class="vbtn ${up ? 'on' : ''}" data-act="vote" data-dir="up" data-id="${esc(a.id)}" title="Useful">${ic('up')}${a.votes.up.length}</button><button class="vbtn ${down ? 'on' : ''}" data-act="vote" data-dir="down" data-id="${esc(a.id)}" title="Not useful">${ic('down')}${a.votes.down.length}</button></span>
        ${accessButton(a)}${wfButtons(a)}<button class="btn" data-act="edit-asset" data-id="${esc(a.id)}">Edit</button>
        <details class="menu"><summary class="btn">More ▾</summary><div class="menu-list">
          <button data-act="announce" data-id="${esc(a.id)}">Post announcement</button>
          <button data-act="report-issue" data-id="${esc(a.id)}">Report incident</button>
          <button data-act="suggest" data-id="${esc(a.id)}">Suggest a description change</button>
          ${aiSuggestMenu(a)}
          ${a.type === 'Table' ? `<button data-act="edit-contract" data-id="${esc(a.id)}">${a.contract ? 'Edit data contract' : 'Create data contract'}</button>` : ''}
          ${a.status === 'Accepted' ? (!a.certified && findWorkflow(a, 'certification') ? (a.workflow ? '' : `<button data-act="request-cert" data-id="${esc(a.id)}">Request certification</button>`) : `<button data-act="certify" data-id="${esc(a.id)}">${a.certified ? 'Revoke certification' : 'Certify asset'}</button>`) : ''}
          <button data-act="add-to-product" data-id="${esc(a.id)}">Add to data product</button>
          <button data-act="ask-about" data-id="${esc(a.id)}">Ask Cairn what this affects</button>
          <button class="danger" data-act="delete-asset" data-id="${esc(a.id)}">Delete asset</button></div></details>
      </div>
    </div>
    <nav class="tabs">${tabs.map(([k, l]) => `<a href="#/asset/${esc(a.id)}/${k}" class="${k === tab ? 'on' : ''}">${l}</a>`).join('')}</nav>
    ${body}`;
  }
  function wfButtons(a) {
    const b = (label, op, cls) => `<button class="btn ${cls || ''}" data-act="wf" data-id="${esc(a.id)}" data-op="${op}">${label}</button>`;
    switch (a.status) {
      case 'Candidate': return b('Submit for review', 'submit', 'primary');
      case 'Under Review': return '';
      case 'Accepted': return b('Deprecate', 'deprecate');
      default: return b('Reopen as candidate', 'reopen');
    }
  }
  function tabOverview(a) {
    const kids = childrenOf(a.id).sort(byName);
    const ctx = isBiz(a) ? inc(a.id, 'represents').map((r) => A(r.source)) : out(a.id, 'represents').map((r) => A(r.target));
    const pols = inc(a.id, 'governs').map((r) => A(r.source)).filter(Boolean);
    const inherited = isBiz(a) ? [] : governingPolicies(a).map(A).filter((x) => x && !pols.includes(x));
    const governed = a.type === 'Policy' ? out(a.id, 'governs').map((r) => A(r.target)).filter(Boolean) : [];
    const related = [...out(a.id, 'related').map((r) => A(r.target)), ...inc(a.id, 'related').map((r) => A(r.source))].filter(Boolean);
    const attrs = Object.entries(a.attrs || {});
    const sc = score(a.id), rs = rulesFor(a.id);
    const prods = productsOf(a.id);
    const kidsTitle = a.type === 'Database' ? 'Tables' : isBiz(a) ? 'Narrower terms' : 'Columns';
    const kidsHtml = !kids.length ? '' : isBiz(a)
      ? `<section class="card"><div class="card-h"><h2>${kidsTitle}</h2><span class="cnt">${kids.length}</span></div>${kids.map((k) => `<div class="row">${alink(k)}<span class="grow"></span>${pill(k.status)}</div>`).join('')}</section>`
      : `<section class="card"><div class="card-h"><h2>${kidsTitle}</h2><span class="cnt">${kids.length}</span></div><div class="table-wrap"><table class="tbl"><thead><tr><th>Name</th><th>${a.type === 'Database' ? 'Rows' : 'Data type'}</th><th>Classification</th><th class="r">Quality</th></tr></thead><tbody>${kids.map((k) => `<tr data-href="#/asset/${esc(k.id)}"><td>${alink(k)}</td><td class="muted">${esc(k.attrs['Data type'] || k.attrs['Row count'] || '—')}</td><td><div class="chips">${k.classifications.map(chip).join('') || '<span class="faint">—</span>'}</div></td><td class="r">${scoreChip(score(k.id))}</td></tr>`).join('')}</tbody></table></div></section>`;
    return `<div class="split"><div class="stack">
      <section class="card"><div class="card-h"><h4 style="margin:0">${isBiz(a) ? 'Definition' : 'Description'}</h4><span><button class="btn sm ghost" data-act="suggest" data-id="${esc(a.id)}">Suggest change</button><button class="btn sm ghost" data-act="edit-asset" data-id="${esc(a.id)}">Edit</button></span></div>
        ${db.tasks.some((t) => t.type === 'Suggestion' && t.status === 'Open' && t.assetId === a.id) ? '<div class="faint small" style="margin:-6px 0 8px">A suggested change is waiting for review in Tasks.</div>' : ''}<p class="desc">${esc(a.description) || '<span class="faint">No description yet.</span>'}</p></section>
      <section class="card"><div class="card-h"><h2>${attrDefs(a.type).length ? esc(a.type) + ' details' : 'Attributes'}</h2>${missingRequired(a).length ? `<span class="pill bad">${missingRequired(a).length} required missing</span>` : ''}</div>
        ${attrsHtml(a)}</section>
      ${kidsHtml}
      ${ctx.filter(Boolean).length ? `<section class="card"><div class="card-h"><h2>${isBiz(a) ? 'Implemented by' : 'Business context'}</h2></div>${ctx.filter(Boolean).map((x) => `<div class="row">${alink(x)}<span class="grow"></span>${pill(x.status)}</div>`).join('')}</section>` : ''}
      ${related.length ? `<section class="card"><div class="card-h"><h2>Related terms</h2></div>${related.map((x) => `<div class="row">${alink(x)}<span class="grow"></span>${pill(x.status)}</div>`).join('')}</section>` : ''}
      ${a.type === 'Policy' ? `<section class="card"><div class="card-h"><h2>Governs</h2><button class="btn sm" data-act="add-rel" data-id="${esc(a.id)}" data-kind="governs|out">+ Add</button></div>${governed.length ? governed.map((x) => `<div class="row">${alink(x)}<span class="grow"></span><div class="chips">${x.classifications.map(chip).join('')}</div></div>`).join('') : empty('This policy does not govern any assets yet.')}</section>` : ''}
    </div>
    <aside class="card">
      <div class="side-sec"><h4>Responsibilities</h4><div class="row"><span class="faint small" style="width:64px">Owner</span>${person(a.owner, true)}</div><div class="row"><span class="faint small" style="width:64px">Steward</span>${person(a.steward, true)}</div>
        ${a.ownerTeam ? `<div class="row"><span class="faint small" style="width:64px">Team</span>${teamLink(a.ownerTeam)}</div>` : ''}
        ${isBiz(a) ? `<div class="row"><span class="faint small" style="width:64px">Reviewers</span><span style="display:inline-flex;gap:3px;flex-wrap:wrap">${(a.reviewers || []).map((u) => avatar(u, true)).join('') || '<span class="faint small">None</span>'}</span></div>` : ''}</div>
      <div class="side-sec"><h4>Criticality</h4><select class="inp sm" data-act-change="set-tier" data-id="${esc(a.id)}">${tierOpts(a.tier || '')}</select></div>
      <div class="side-sec"><h4>Certification</h4>${a.certified ? `<div class="cert-box">${ic('cert')}<div><b>Certified</b><div class="faint small">by ${esc(uname(a.certified.by))} · ${fmtDate(a.certified.at)}</div></div></div>` : `<span class="faint small">${a.status === 'Accepted' ? 'Not certified.' : 'Only accepted assets can be certified.'}</span>`}
        ${a.status === 'Accepted' ? `<div style="margin-top:8px">${!a.certified && findWorkflow(a, 'certification') ? (a.workflow ? '<span class="faint small">Certification requested.</span>' : `<button class="btn sm" data-act="request-cert" data-id="${esc(a.id)}">Request certification</button>`) : `<button class="btn sm" data-act="certify" data-id="${esc(a.id)}">${a.certified ? 'Revoke' : 'Certify'}</button>`}</div>` : ''}</div>
      ${workflowHistoryHtml(a)}
      <div class="side-sec"><h4>Classification</h4><div class="chips">${a.classifications.map(chip).join('') || '<span class="faint small">Not classified</span>'}</div></div>
      ${a.type !== 'Policy' ? `<div class="side-sec"><h4>Governing policies</h4>${pols.length || inherited.length ? pols.map((x) => `<div class="row">${alink(x)}</div>`).join('') + inherited.map((x) => `<div class="row">${alink(x)}<span class="faint small">inherited</span></div>`).join('') : '<span class="faint small">None</span>'}</div>` : ''}
      <div class="side-sec"><h4>Data products</h4>${prods.length ? prods.map((x) => `<div class="row"><a class="alink" href="#/product/${esc(x.id)}">${ic('product')}${esc(x.name)}</a><span class="grow"></span>${pill(x.stage, PRODUCT_CLS[x.stage])}</div>`).join('') : '<span class="faint small">Not part of a data product.</span>'}</div>
      <div class="side-sec"><h4>Data quality</h4>${sc == null ? '<span class="faint small">No rules monitor this asset.</span>' : `<div style="display:flex;align-items:baseline;gap:8px"><span class="score ${scoreCls(sc)}" style="font-size:24px">${sc.toFixed(1)}%</span><span class="faint small">${rs.filter(rulePass).length}/${rs.length} rules passing</span></div>`}</div>
      <div class="side-sec"><h4>Details</h4><dl class="kv" style="grid-template-columns:80px 1fr;font-size:13px"><dt>Version</dt><dd>${vfmt(a.version)}</dd><dt>Created</dt><dd>${fmtDate(a.createdAt)}</dd><dt>Updated</dt><dd>${fmtDate(a.updatedAt)}</dd><dt>ID</dt><dd class="faint">${esc(a.id)}</dd></dl></div>
    </aside></div>`;
  }
  function tabRelations(a) {
    const groups = [];
    Object.entries(REL).forEach(([t, m]) => {
      const o = out(a.id, t), i = inc(a.id, t);
      if (o.length) groups.push([m.fwd, o.map((r) => [r, A(r.target)])]);
      if (i.length) groups.push([m.rev, i.map((r) => [r, A(r.source)])]);
    });
    return `<section class="card"><div class="card-h"><h2>Relations</h2><button class="btn sm primary" data-act="add-rel" data-id="${esc(a.id)}">+ Add relation</button></div>
      ${groups.length ? groups.map(([label, rows]) => `<div class="relgroup"><h4>${esc(a.name)} ${esc(label)}</h4>${rows.map(([r, x]) => `<div class="row">${alink(x)}<span class="grow"></span>${x ? pill(x.status) : ''}<button class="xbtn" title="Remove relation" data-act="del-rel" data-id="${esc(r.id)}">×</button></div>`).join('')}</div>`).join('') : empty('No relations yet. Link this asset to terms, policies, or upstream/downstream data.')}</section>`;
  }

  /* lineage */
  /* Place each node one column right of its furthest upstream parent, so data flows left to right without skipping columns. */
  function layerLevels(ids, hint) {
    const set = new Set(ids), lay = new Map(ids.map((id) => [id, 0]));
    const edges = db.relations.filter((r) => r.type === 'feeds' && set.has(r.source) && set.has(r.target) && r.source !== r.target);
    for (let i = 0; i < ids.length; i++) {
      let moved = false;
      edges.forEach((r) => { if (lay.get(r.target) < lay.get(r.source) + 1) { lay.set(r.target, lay.get(r.source) + 1); moved = true; } });
      if (!moved) break;
    }
    if (hint) ids.forEach((id) => { if (!edges.some((r) => r.source === id || r.target === id)) lay.set(id, hint.get(id) - Math.min(...hint.values())); });
    return lay;
  }
  function lineageSVG(focusId, upDepth, downDepth) {
    const level = new Map([[focusId, 0]]);
    walk(focusId, 'up', upDepth).forEach((d, id) => level.set(id, -d));
    walk(focusId, 'down', downDepth).forEach((d, id) => { if (!level.has(id)) level.set(id, d); });
    const ids = [...level.keys()].filter((id) => A(id));
    const layer = layerLevels(ids, level);
    const levels = [...new Set(ids.map((id) => layer.get(id)))].sort((x, y) => x - y);
    const cols = new Map(levels.map((l) => [l, ids.filter((id) => layer.get(id) === l).sort((x, y) => A(x).name.localeCompare(A(y).name))]));
    const NW = 210, NH = 56, GX = 70, GY = 18, PD = 24;
    const maxRows = Math.max(...[...cols.values()].map((c) => c.length));
    const W = levels.length * (NW + GX) - GX + PD * 2, H = maxRows * (NH + GY) - GY + PD * 2;
    const pos = new Map();
    levels.forEach((l, ci) => {
      const col = cols.get(l), off = ((maxRows - col.length) * (NH + GY)) / 2;
      col.forEach((id, ri) => pos.set(id, { x: PD + ci * (NW + GX), y: PD + off + ri * (NH + GY) }));
    });
    const edges = db.relations.filter((r) => r.type === 'feeds' && pos.has(r.source) && pos.has(r.target));
    const edgeSvg = edges.map((r) => {
      const s = pos.get(r.source), t = pos.get(r.target);
      const x1 = s.x + NW, y1 = s.y + NH / 2, x2 = t.x - 6, y2 = t.y + NH / 2, mx = (x1 + x2) / 2;
      const hl = r.source === focusId || r.target === focusId;
      return `<path class="ln-edge${hl ? ' hl' : ''}" d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}" marker-end="url(#arr${hl ? 'h' : ''})">${r.expr ? `<title>${esc(r.expr)}</title>` : ''}</path>`;
    }).join('');
    const trunc = (s, n) => (s.length > n ? '…' + s.slice(s.length - n + 1) : s);
    const nodeSvg = ids.map((id) => {
      const a = A(id), p = pos.get(id), m = TYPE_META[a.type], sc = score(id);
      const sub = [a.type, a.tier ? 'T' + a.tier : '', a.classifications.includes('PII') ? 'PII' : ''].filter(Boolean).join(' · ');
      return `<g class="ln-node${id === focusId ? ' focus' : ''}" data-act="lin-go" data-id="${id}" transform="translate(${p.x},${p.y})"><title>${esc(a.name)} (${esc(a.type)})${sc != null ? ' — quality ' + sc.toFixed(1) + '%' : ''}</title>
        <rect class="box" width="${NW}" height="${NH}" rx="8"/><rect width="5" height="${NH}" rx="2" fill="${esc(m.color)}"/>
        <text class="ty" x="16" y="20">${esc(sub)}</text><text x="16" y="40" font-weight="600">${esc(trunc(a.name, 26))}</text>
        ${a.certified ? `<circle cx="${NW - 14}" cy="15" r="5" fill="var(--accent)"><title>Certified</title></circle>` : ''}
        ${sc != null ? `<circle cx="${NW - 14}" cy="${NH - 14}" r="4" fill="var(--${scoreCls(sc)})"><title>Quality ${sc.toFixed(1)}%</title></circle>` : ''}</g>`;
    }).join('');
    const svg = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Lineage graph">
      <defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--edge)"/></marker>
      <marker id="arrh" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--accent)"/></marker></defs>
      ${edgeSvg}${nodeSvg}</svg>`;
    return { svg, count: ids.length, up: ids.filter((i) => level.get(i) < 0).length, down: ids.filter((i) => level.get(i) > 0).length };
  }
  function depthControls(base, up, down) {
    const sel = (k, v) => `<select class="inp sm" data-act-change="lin-depth" data-base="${base}" data-k="${k}">${opts([[0, 'None'], [1, '1 hop'], [2, '2 hops'], [3, '3 hops'], [6, 'All']], v)}</select>`;
    return `<span class="faint small">Upstream</span>${sel('up', up)}<span class="faint small">Downstream</span>${sel('down', down)}`;
  }
  function impactPanel(a) {
    const imp = impactOf(a.id);
    if (!imp.length) return `<section class="card"><div class="card-h"><h2>Impact analysis</h2></div>${empty('Nothing downstream depends on this asset.')}</section>`;
    const crit = imp.filter((x) => x.tier === 1), certs = imp.filter((x) => x.certified), reports = imp.filter((x) => x.type === 'Report');
    const owners = [...new Set(imp.flatMap((x) => [x.owner, x.steward]).filter(Boolean))];
    return `<section class="card"><div class="card-h"><h2>Impact analysis</h2><button class="btn sm" data-act="announce" data-id="${esc(a.id)}" data-kind="Change">${ic('megaphone')} Announce a change</button></div>
      <p style="margin-top:0">A change to <b>${esc(a.name)}</b> reaches <b>${imp.length}</b> downstream asset${imp.length === 1 ? '' : 's'}: <b>${crit.length}</b> critical, <b>${certs.length}</b> certified and <b>${reports.length}</b> report${reports.length === 1 ? '' : 's'}.</p>
      <div class="grid-2" style="margin-top:0"><div>${imp.sort((x, y) => (x.tier || 9) - (y.tier || 9)).map((x) => `<div class="row">${alink(x)}<span class="grow"></span>${tierBadge(x.tier)}</div>`).join('')}</div>
      <div><h4>People to notify</h4>${owners.map((u) => `<div class="row">${person(u, true)}<span class="faint small">${esc((U(u) || {}).role || '')}</span></div>`).join('')}</div></div></section>`;
  }
  function tabLineage(a, q) {
    const up = q.has('up') ? +q.get('up') : 3, down = q.has('down') ? +q.get('down') : 3;
    if (a.type === 'Table' && q.get('view') === 'columns') return columnLineageCard(a, up, down, '#/asset/' + a.id + '/lineage') + `<div style="margin-top:16px">${impactPanel(a)}</div>`;
    const g = lineageSVG(a.id, up, down);
    return `<section class="card"><div class="card-h"><h2>Data lineage</h2><div class="actions">${a.type === 'Table' ? linViewSeg('#/asset/' + a.id + '/lineage', 'tables', q) : ''}${depthControls('#/asset/' + a.id + '/lineage', up, down)}<a class="btn sm" href="#/lineage/${esc(a.id)}">Full view</a><button class="btn sm" data-act="add-rel" data-id="${esc(a.id)}" data-kind="feeds|in">+ Upstream</button><button class="btn sm" data-act="add-rel" data-id="${esc(a.id)}" data-kind="feeds|out">+ Downstream</button></div></div>
      ${g.count > 1 ? `<div class="lin-wrap">${g.svg}</div><p class="faint small" style="margin:10px 0 0">${g.up} upstream · ${g.down} downstream shown. Dots show certification (top) and quality (bottom). Click a node to navigate.</p>` : empty('No lineage recorded for this asset at this depth.')}</section>
      <div style="margin-top:16px">${impactPanel(a)}</div>`;
  }
  function vLineage(id, q) {
    const cands = db.assets.filter((a) => LINEAGE_TYPES.includes(a.type) && (out(a.id, 'feeds').length || inc(a.id, 'feeds').length)).sort(byName);
    if (!id || !A(id)) id = (cands.find((a) => a.id === 'tb_fact') || cands[0] || {}).id;
    const a = id && A(id);
    const up = q.has('up') ? +q.get('up') : 6, down = q.has('down') ? +q.get('down') : 6;
    if (a && a.type === 'Table' && q.get('view') === 'columns') {
      return `<div class="page-head"><div><h1>Lineage</h1><p class="sub">Column-level lineage, harvested from the SQL that builds each table.</p></div>
        <div class="actions"><select class="inp" id="lin-sel" style="width:300px">${opts(cands.map((x) => [x.id, `${x.type}: ${x.name}`]), id)}</select></div></div>${columnLineageCard(a, up, down, '#/lineage/' + a.id)}<div style="margin-top:16px">${impactPanel(a)}</div>`;
    }
    const g = a ? lineageSVG(a.id, up, down) : null;
    return `<div class="page-head"><div><h1>Lineage</h1><p class="sub">Trace how data flows from source systems through the warehouse to reports — and what a change would break.</p></div>
      <div class="actions"><select class="inp" id="lin-sel" style="width:300px">${opts(cands.map((x) => [x.id, `${x.type}: ${x.name}`]), id)}</select></div></div>
      ${a ? `<section class="card"><div class="card-h"><h2>${alink(a)}</h2><div class="actions">${a.type === 'Table' ? linViewSeg('#/lineage/' + a.id, 'tables', q) : ''}${depthControls('#/lineage/' + a.id, up, down)}</div></div>
      <div class="lin-wrap">${g.svg}</div><div class="card-h" style="margin:10px 0 0"><span class="faint small">${g.up} upstream · ${g.down} downstream · click any node to re-center.</span><div class="legend">${LINEAGE_TYPES.map((t) => `<span>${typeBadge(t)} ${t}</span>`).join('')}</div></div></section>
      <div style="margin-top:16px">${impactPanel(a)}</div>` : `<section class="card">${empty('No lineage has been recorded yet. Add "feeds data to" relations between tables, columns and reports.')}</section>`}`;
  }

  /* profile */
  function tabProfile(a) {
    if (a.type === 'Column') {
      const pr = columnProfile(a), parent = parentOf(a.id), rows = rowCount(parent);
      return `<div class="stats">${stat('Null values', pr.nullPct + '%', rows ? `≈ ${fmtNum(Math.round((rows * pr.nullPct) / 100))} rows` : '', pr.nullPct > 2 ? 'warn' : '')}${stat('Distinct values', pr.distinctPct + '%', rows ? `≈ ${fmtNum(Math.round((rows * pr.distinctPct) / 100))} values` : '')}${stat('Min', esc(pr.min), 'Lowest observed')}${stat('Max', esc(pr.max), pr.mean ? 'Mean ' + pr.mean : 'Highest observed')}</div>
        <section class="card" style="margin-top:16px"><div class="card-h"><h2>Sample values</h2>${pr.masked ? '<span class="pill bad">Masked — sensitive data</span>' : ''}</div><div class="chips">${pr.samples.map((s) => `<code class="sample">${esc(s)}</code>`).join('')}</div>
        <p class="faint small" style="margin-bottom:0">${pr.masked ? 'Values are withheld because this column is classified as, or looks like, personal or sensitive data.' : 'A few distinct values from the latest profile run.'} ${pr.live ? `Profiled from the live source ${ago(pr.at)}.` : 'Profile statistics are simulated from catalog metadata. Connect a source to profile real data.'}</p></section>`;
    }
    const pr = tableProfile(a);
    return `<div class="stats">${stat('Rows', fmtNum(pr.rows), pr.live ? `Live count · scanned ${ago(pr.at)}` : (pr.growth >= 0 ? '+' : '') + fmtNum(pr.growth) + ' in 14 days')}${stat('Columns profiled', pr.cols.length, pr.cols.filter(sensitive).length + ' sensitive')}${stat('Last loaded', pr.freshness, esc(a.attrs.Refresh || ''))}${stat('Avg. nulls', pr.cols.length ? avg(pr.cols.map((c) => columnProfile(c).nullPct)).toFixed(2) + '%' : '—', 'Across profiled columns')}</div>
      <section class="card" style="margin-top:16px"><div class="card-h"><h2>${pr.live ? 'Row count at each scan' : 'Row count, last 14 days'}</h2>${pr.live ? `<span class="pill ok">Live · ${esc(a.attrs.Source || 'source')}</span>` : '<span class="pill grey">Simulated</span>'}</div>${pr.history.length > 1 ? spark(pr.history, null, 640, 90) : `<p class="faint small" style="margin:0">${fmtNum(pr.rows)} rows at the latest scan. A trend appears after the next scan.</p>`}</section>
      <section class="card"><div class="card-h"><h2>Column profile</h2></div>${pr.cols.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Column</th><th>Type</th><th class="r">Null %</th><th class="r">Distinct %</th><th>Min</th><th>Max</th></tr></thead><tbody>${pr.cols.map((c) => { const x = columnProfile(c); return `<tr data-href="#/asset/${esc(c.id)}/profile"><td>${alink(c)}</td><td class="muted">${esc(c.attrs['Data type'] || '')}</td><td class="r">${x.nullPct}%</td><td class="r">${x.distinctPct}%</td><td class="muted">${esc(x.min)}</td><td class="muted">${esc(x.max)}</td></tr>`; }).join('')}</tbody></table></div>` : empty('No columns are cataloged for this table yet.')}</section>`;
  }

  function tabContract(a) {
    const c = a.contract;
    if (!c) return `<section class="card" style="text-align:center;padding:36px 18px">${ic('contract')}<h2 style="margin:8px 0 4px">No data contract yet</h2><p class="muted" style="max-width:520px;margin:0 auto 14px">A contract states what consumers can rely on: which columns must exist, how fresh the data is, the minimum quality score, and how it may be used. Cairn checks it continuously.</p><button class="btn primary" data-act="edit-contract" data-id="${esc(a.id)}">Create data contract</button></section>`;
    const ev = contractEval(a);
    const consumers = impactOf(a.id);
    return `<div class="split"><div class="stack">
      <section class="card"><div class="card-h"><h2>Contract status</h2><span class="pill ${ev.ok ? 'ok' : 'bad'}">${ev.ok ? 'Honored' : 'Breached'}</span></div>
        ${ev.checks.map(([k, ok, msg]) => `<div class="row"><span class="check ${ok ? 'ok' : 'bad'}">${ok ? '✓' : '✕'}</span><div class="grow"><b>${k}</b><div class="faint small">${esc(msg)}</div></div></div>`).join('')}</section>
      <section class="card"><div class="card-h"><h2>Guaranteed columns</h2><span class="cnt">${c.requiredColumns.length}</span></div>${c.requiredColumns.map((id) => { const x = A(id); return `<div class="row">${x ? alink(x) : `<span class="faint">${esc(id)} (deleted)</span>`}<span class="grow"></span><span class="muted small">${x ? esc(x.attrs['Data type'] || '') : ''}</span></div>`; }).join('') || empty('No columns are guaranteed.')}</section>
      <section class="card"><div class="card-h"><h2>Consumers covered</h2><span class="cnt">${consumers.length}</span></div>${consumers.map((x) => `<div class="row">${alink(x)}<span class="grow"></span>${person(x.owner, true)}</div>`).join('') || empty('No downstream consumers recorded.')}</section>
    </div><aside class="card">
      <div class="side-sec"><h4>Service levels</h4><dl class="kv" style="grid-template-columns:110px 1fr;font-size:13px"><dt>Freshness</dt><dd>within ${esc(c.freshnessHours)}h</dd><dt>Min. quality</dt><dd>${esc(c.minQuality)}%</dd><dt>In effect since</dt><dd>${fmtDate(c.since + 'T12:00:00')}</dd></dl></div>
      <div class="side-sec"><h4>Terms of use</h4><p style="margin:0">${esc(c.terms || '—')}</p></div>
      <div class="side-sec"><h4>Contract owner</h4>${person(c.owner, true)}</div>
      <div class="side-sec"><button class="btn sm" data-act="edit-contract" data-id="${esc(a.id)}">Edit contract</button> <button class="btn sm ghost danger" data-act="del-contract" data-id="${esc(a.id)}">Remove</button></div>
    </aside></div>`;
  }
  function rulesTable(rs, showAsset) {
    if (!rs.length) return empty('No data quality rules yet.');
    return `<div class="table-wrap"><table class="tbl"><thead><tr><th>Rule</th>${showAsset ? '<th>Asset</th>' : ''}<th>Dimension</th><th class="r">Threshold</th><th class="r">Latest</th><th>Last 14 runs</th><th>Status</th><th></th></tr></thead><tbody>${rs.map((r) => {
      const v = lastRes(r), lr = r.results[r.results.length - 1];
      const how = r.check ? `<span class="pill ok live" title="${esc(CHECK_KINDS[r.check.kind] || r.check.kind)}${r.lastSql ? '\n' + esc(r.lastSql) : ''}">Live</span>` : '<span class="pill grey" title="Results are entered or simulated, not computed from a source">Manual</span>';
      return `<tr><td style="font-weight:500">${esc(r.name)} ${how}${r.lastError ? `<div class="small" style="color:var(--bad);font-weight:400">${esc(r.lastError.message)}</div>` : lr && lr.detail ? `<div class="faint small" style="font-weight:400">${esc(lr.detail)}${lr.samples && lr.samples.length ? ` · e.g. ${lr.samples.slice(0, 3).map((x) => `<code>${esc(x)}</code>`).join(' ')}` : lr.samplesWithheld ? ' · examples withheld (sensitive)' : ''}</div>` : ''}</td>${showAsset ? `<td>${alink(A(r.assetId))}</td>` : ''}<td class="muted">${esc(r.dimension)}</td><td class="r muted">${esc(r.threshold)}%</td><td class="r">${scoreChip(v)}</td><td>${r.results.length > 1 ? spark(r.results.slice(-14).map((x) => x.pass), r.threshold) : `<span class="faint small">${r.results.length ? '1 run so far' : '—'}</span>`}</td><td>${v == null ? pill('Not run', 'grey') : rulePass(r) ? '<span class="pill ok">Passing</span>' : '<span class="pill bad">Failing</span>'}${lr && lr.at ? `<div class="faint small">${ago(lr.at)}</div>` : ''}</td><td><button class="xbtn" title="Delete rule" data-act="del-rule" data-id="${esc(r.id)}">×</button></td></tr>`;
    }).join('')}</tbody></table></div>`;
  }
  function tabQuality(a) {
    const rs = rulesFor(a.id);
    const canAdd = !isBiz(a) && a.type !== 'Policy';
    const incs = db.tasks.filter((t) => t.type === 'Issue' && t.assetId === a.id);
    return `<section class="card"><div class="card-h"><h2>Data quality rules</h2>${canAdd ? `<button class="btn sm primary" data-act="add-rule" data-id="${esc(a.id)}">+ Add rule</button>` : ''}</div>
      ${isBiz(a) ? '<p class="faint small" style="margin-top:-6px">Rules shown here run on the technical assets that implement this term.</p>' : ''}
      ${rulesTable(rs, rs.some((r) => r.assetId !== a.id))}</section>
      <section class="card"><div class="card-h"><h2>Incidents</h2><button class="btn sm" data-act="report-issue" data-id="${esc(a.id)}">+ Report incident</button></div>${incs.length ? incs.map(taskFull).join('') : empty('No incidents on this asset.')}</section>`;
  }
  const FIELD_LABEL = { name: 'Name', type: 'Type', domainId: 'Domain', description: 'Description', owner: 'Owner', steward: 'Steward', ownerTeam: 'Owning team', classifications: 'Classification', attrs: 'Attributes', tier: 'Criticality', reviewers: 'Reviewers', status: 'Status', certified: 'Certification', contract: 'Data contract' };
  function fmtField(k, v) {
    if (v == null || v === '' || (Array.isArray(v) && !v.length)) return '—';
    if (k === 'domainId') return (D(v) || {}).name || v;
    if (k === 'owner' || k === 'steward') return uname(v);
    if (k === 'ownerTeam') return teamName(v);
    if (k === 'reviewers') return v.map(uname).join(', ');
    if (k === 'classifications') return v.join(', ');
    if (k === 'attrs') return Object.entries(v).map(([a, b]) => a + ': ' + b).join('\n');
    if (k === 'tier') return `Tier ${v} · ${TIERS[v]}`;
    return String(v);
  }
  function tabHistory(a) {
    const vs = a.versions.slice().reverse();
    return `<section class="card"><div class="card-h"><h2>Version history</h2><span class="faint small">Current ${vfmt(a.version)}</span></div>
      ${vs.length ? vs.map((v) => `<div class="ver"><div class="ver-h"><span class="vtag">${vfmt(v.v)}</span>${avatar(v.user, true)}<b>${esc(uname(v.user))}</b><span class="faint small">${ago(v.at)} · ${fmtDate(v.at)}</span></div>
        ${v.changes.map((c) => `<div class="chg"><div class="faint small">${esc(FIELD_LABEL[c.field] || c.field)}</div><div class="diff">${c.field === 'description' || c.field === 'attrs' ? wordDiff(fmtField(c.field, c.from), fmtField(c.field, c.to)) : `<del>${esc(fmtField(c.field, c.from))}</del> → <ins>${esc(fmtField(c.field, c.to))}</ins>`}</div></div>`).join('')}</div>`).join('') : empty('No changes since this asset was created. Edits, approvals and certifications will appear here with a diff.')}</section>`;
  }
  function tabActivity(a) {
    const items = [
      ...a.comments.map((c) => ({ kind: 'c', at: c.at, user: c.user, text: c.text })),
      ...db.activity.filter((e) => e.assetId === a.id).map((e) => ({ kind: 'e', at: e.at, user: e.user, text: e.verb + (e.detail ? ' — ' + e.detail : '') })),
    ].sort((x, y) => y.at.localeCompare(x.at));
    return `<section class="card"><form data-form="comment" data-id="${esc(a.id)}" style="display:flex;gap:10px;align-items:flex-start;margin-bottom:8px">${avatar(db.currentUser)}<textarea class="inp" name="text" rows="2" placeholder="Add a comment, question or decision…" required></textarea><button class="btn primary">Post</button></form>
      ${items.length ? items.map((it) => it.kind === 'c'
        ? `<div class="comment">${avatar(it.user)}<div class="body"><b>${esc(uname(it.user))}</b><span class="when">${ago(it.at)}</span><p>${esc(it.text)}</p></div></div>`
        : `<div class="comment"><span class="dot"></span><div class="body event"><b>${esc(uname(it.user))}</b> ${esc(it.text)} <span class="when">${ago(it.at)}</span></div></div>`).join('') : empty('No activity yet.')}</section>`;
  }

  /* ---------------- views: glossary ---------------- */
  let gl = { q: '', domain: '' };
  function vGlossary(q) {
    gl = { q: '', domain: q.get('domain') || '' };
    const gdoms = db.domains.filter((d) => db.assets.some((a) => isBiz(a) && a.domainId === d.id));
    return `<div class="page-head"><div><h1>Business Glossary</h1><p class="sub">Shared, approved definitions for the language of the business.</p></div>
      <div class="actions"><button class="btn" data-act="gl-export">${ic('download')} Export CSV</button><button class="btn" data-act="gl-import" title="Columns: name, type, glossary, definition, synonyms, parent, steward">Import CSV</button><button class="btn primary" data-act="new-asset" data-type="Business Term">${ic('plus')} New term</button></div></div>
      <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px"><div class="cat-search" style="flex:1;min-width:240px;margin:0">${ic('search')}<input id="glq" placeholder="Search terms and definitions…"></div>
      <select class="inp" id="gl-dom" style="width:220px"><option value="">All glossaries</option>${opts(gdoms.map((d) => [d.id, d.name]), gl.domain)}</select></div>
      <div id="gl-body"></div>`;
  }
  function termCard(t, depth) {
    const syn = t.attrs.Synonyms;
    const kids = depth < 4 && !gl.q ? childrenOf(t.id).filter(isBiz).sort(byName) : [];
    const p = parentOf(t.id);
    return `<article class="term" style="margin-left:${depth * 22}px">${depth ? '<span class="branch"></span>' : ''}<div class="term-h">${typeBadge(t.type)}<a href="#/asset/${esc(t.id)}">${esc(t.name)}</a>${pill(t.status)}${certBadge(t)}${t.classifications.map(chip).join('')}<span class="grow"></span><span style="display:inline-flex;gap:2px" title="Reviewers">${(t.reviewers || []).map((u) => avatar(u, true)).join('')}</span></div><p>${esc(t.description)}</p>
      <div class="faint small">${esc((D(t.domainId) || {}).name || '')}${gl.q && p && isBiz(p) ? ' · under ' + esc(p.name) : ''} · Steward: ${esc(uname(t.steward))}${syn ? ' · Synonyms: ' + esc(syn) : ''}${t.attrs.Formula ? ' · Formula: <code>' + esc(t.attrs.Formula) + '</code>' : ''}</div></article>${kids.map((k) => termCard(k, depth + 1)).join('')}`;
  }
  function renderGloss() {
    const el = $('#gl-body'); if (!el) return;
    let terms = db.assets.filter((a) => isBiz(a) && (!gl.domain || a.domainId === gl.domain) && (!gl.q || matchText(a, gl.q)));
    if (!gl.q) terms = terms.filter((t) => { const p = parentOf(t.id); return !p || !isBiz(p); });
    terms.sort(byName);
    const groups = {};
    terms.forEach((t) => { const L = /[a-z]/i.test(t.name[0]) ? t.name[0].toUpperCase() : '#'; (groups[L] = groups[L] || []).push(t); });
    const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split('');
    el.innerHTML = `<div class="letters">${letters.map((L) => `<button data-act="gl-jump" data-l="${L}" ${groups[L] ? '' : 'disabled'}>${L}</button>`).join('')}</div>
      ${terms.length ? Object.keys(groups).sort().map((L) => `<div class="gl-letter" id="gl-${L}">${L}</div>${groups[L].map((t) => termCard(t, 0)).join('')}`).join('') : empty('No terms match your search.')}`;
  }

  /* ---------------- views: domains & products ---------------- */
  function productStats(p) {
    const as = p.assets.map(A).filter(Boolean);
    const scs = as.map((a) => score(a.id)).filter((v) => v != null);
    return { as, q: scs.length ? avg(scs) : null, cert: as.length ? as.filter((a) => a.certified).length / as.length : 0 };
  }
  function vDomains() {
    return `<div class="page-head"><div><h1>Domains & Data Products</h1><p class="sub">Communities and domains organize accountability; data products package trusted assets for consumers.</p></div>
      <div class="actions"><button class="btn" data-act="add-community">+ Community</button><button class="btn" data-act="add-domain">+ Domain</button><button class="btn primary" data-act="edit-product">${ic('plus')} Data product</button></div></div>
      <h3 class="sec-title">Data products</h3>
      <div class="grid-3" style="margin-top:0">${db.products.map((p) => { const s = productStats(p); return `<a class="card pcard" href="#/product/${esc(p.id)}"><div class="card-h" style="margin-bottom:6px"><h2>${ic('product')} ${esc(p.name)}</h2>${pill(p.stage, PRODUCT_CLS[p.stage])}</div><p class="muted small" style="margin:0 0 10px">${esc(p.description)}</p><div class="pstats"><span><b>${s.as.length}</b> assets</span><span><b>${pct(s.cert)}</b> certified</span><span>quality ${scoreChip(s.q)}</span></div><div class="faint small" style="margin-top:8px">${person(p.owner, true)}</div></a>`; }).join('') || `<div class="card">${empty('No data products yet.')}</div>`}</div>
      <h3 class="sec-title">Communities & domains</h3>
      ${db.communities.map((c) => {
        const ds = db.domains.filter((d) => d.communityId === c.id);
        return `<section class="card"><div class="card-h"><div><h2>${esc(c.name)}</h2><div class="faint small">${esc(c.description || '')}</div></div><span class="cnt">${ds.length} domain${ds.length === 1 ? '' : 's'}</span></div>
          ${ds.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Domain</th><th>Type</th><th class="r">Assets</th><th class="r">Accepted</th><th class="r">Quality</th><th>Stewards</th></tr></thead><tbody>${ds.map((d) => {
            const as = db.assets.filter((a) => a.domainId === d.id);
            const scs = as.map((a) => score(a.id)).filter((v) => v != null);
            const stewards = [...new Set(as.map((a) => a.steward).filter(Boolean))];
            return `<tr data-href="#/catalog?domain=${esc(d.id)}"><td style="font-weight:600"><a href="#/catalog?domain=${esc(d.id)}" style="color:var(--text)">${esc(d.name)}</a></td><td class="muted">${esc(d.type)}</td><td class="r">${as.length}</td><td class="r">${as.length ? pct(as.filter((a) => a.status === 'Accepted').length / as.length) : '—'}</td><td class="r">${scoreChip(scs.length ? avg(scs) : null)}</td><td><span style="display:inline-flex;gap:2px">${stewards.map((s) => avatar(s, true)).join('')}</span></td></tr>`;
          }).join('')}</tbody></table></div>` : empty('No domains in this community yet.')}</section>`;
      }).join('')}`;
  }
  function vProduct(id) {
    const p = P(id); if (!p) return vNotFound('That data product no longer exists.');
    const s = productStats(p), c = C(p.communityId);
    const sens = s.as.filter(sensitive);
    const fails = s.as.flatMap((a) => db.rules.filter((r) => r.assetId === a.id && r.results.length && !rulePass(r)));
    return `<div class="crumbs"><a href="#/domains">Domains & Products</a> / ${esc(c ? c.name : '')}</div>
      <div class="ahead"><span class="tb lg" style="--t:var(--accent)">DP</span><div class="t"><h1>${esc(p.name)} ${pill(p.stage, PRODUCT_CLS[p.stage])}</h1><div class="meta">Data product · ${esc(c ? c.name : '')} · owned by ${esc(uname(p.owner))}</div></div>
      <div class="actions"><button class="btn" data-act="edit-product" data-id="${esc(p.id)}">Edit</button><button class="btn primary" data-act="product-add" data-id="${esc(p.id)}">+ Add asset</button><button class="btn ghost danger" data-act="delete-product" data-id="${esc(p.id)}">Delete</button></div></div>
      <div class="stats">${stat('Assets', s.as.length, `${s.as.filter((a) => a.type === 'Report').length} reports · ${s.as.filter(isBiz).length} terms`)}${stat('Certified', pct(s.cert), 'Share of member assets')}${stat('Quality', s.q == null ? '—' : s.q.toFixed(1) + '%', fails.length ? fails.length + ' failing rule(s)' : 'All rules passing', scoreCls(s.q))}${stat('Sensitive assets', sens.length, sens.filter((a) => !governingPolicies(a).length).length + ' without a policy', sens.some((a) => !governingPolicies(a).length) ? 'bad' : '')}</div>
      <div class="split" style="margin-top:16px"><section class="card flush"><div class="card-h pad"><h2>Member assets</h2></div>${s.as.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Asset</th><th>Tier</th><th>Status</th><th class="r">Quality</th><th></th></tr></thead><tbody>${s.as.sort(byName).map((a) => `<tr data-href="#/asset/${esc(a.id)}"><td>${alink(a)}</td><td>${tierBadge(a.tier) || '—'}</td><td>${pill(a.status)}</td><td class="r">${scoreChip(score(a.id))}</td><td class="r"><button class="xbtn" data-act="product-remove" data-id="${esc(p.id)}" data-asset="${esc(a.id)}" title="Remove from product">×</button></td></tr>`).join('')}</tbody></table></div>` : empty('No assets yet.')}</section>
      <aside class="card"><div class="side-sec"><h4>Purpose</h4><p style="margin:0">${esc(p.description)}</p></div><div class="side-sec"><h4>Consumers</h4><p style="margin:0">${esc(p.consumers || '—')}</p></div><div class="side-sec"><h4>Owner</h4>${person(p.owner, true)}</div><div class="side-sec"><h4>Lifecycle</h4><div class="stages">${PRODUCT_STAGES.map((x) => `<span class="${x === p.stage ? 'on' : ''}">${x}</span>`).join('')}</div></div></aside></div>`;
  }

  /* ---------------- views: quality & incidents ---------------- */
  function vQuality(q) {
    const tab = q.get('tab') || 'rules';
    const rs = db.rules.filter((r) => r.results.length);
    const failing = rs.filter((r) => !rulePass(r));
    const os = overallScore();
    const monitored = new Set(db.rules.map((r) => r.assetId)).size;
    const openInc = db.tasks.filter((t) => t.type === 'Issue' && t.status === 'Open');
    const lastRun = rs.length ? rs.map((r) => r.results[r.results.length - 1].date).sort().pop() : null;
    const head = `<div class="page-head"><div><h1>Data Quality</h1><p class="sub">Rules, scores, trends and the incidents they raise.${lastRun ? ' Last run: ' + fmtDate(lastRun + 'T12:00:00') + '.' : ''}</p></div>
      <div class="actions"><div class="seg"><a href="#/quality" class="${tab === 'rules' ? 'on' : ''}">Rules</a><a href="#/quality?tab=incidents" class="${tab === 'incidents' ? 'on' : ''}">Incidents <span class="cnt">${openInc.length}</span></a></div><button class="btn primary" data-act="run-checks">${ic('play')} Run all checks</button></div></div>`;
    if (tab === 'incidents') return head + incidentBoard();
    const dims = DIMENSIONS.map((d) => [d, rs.filter((r) => r.dimension === d)]);
    return head + `<div class="stats">
        ${stat('Overall score', os == null ? '—' : os.toFixed(1) + '%', 'Average of latest rule results', scoreCls(os))}
        ${stat('Rules passing', `${rs.length - failing.length}/${rs.length}`, failing.length ? `${failing.length} below threshold` : 'All within threshold', failing.length ? 'bad' : 'ok')}
        ${stat('Assets monitored', monitored, `${pct(monitored / db.assets.filter((a) => LINEAGE_TYPES.includes(a.type)).length)} of technical assets`)}
        ${stat('Open incidents', openInc.length, `<a href="#/quality?tab=incidents">${openInc.filter((t) => t.severity === 'Critical' || t.severity === 'High').length} high or critical</a>`, openInc.length ? 'warn' : 'ok')}
      </div>
      <div class="grid-3">${dims.filter(([, x]) => x.length).map(([d, x]) => { const v = avg(x.map(lastRes)); return `<div class="stat"><div class="lbl">${d}</div><div class="val ${scoreCls(v)}" style="font-size:22px">${v.toFixed(1)}%</div><div class="hint">${x.length} rule${x.length === 1 ? '' : 's'} · ${x.filter(rulePass).length} passing</div></div>`; }).join('')}</div>
      <section class="card" style="margin-top:16px"><div class="card-h"><h2>All rules</h2><span class="faint small">Add rules from any table, column or report page.</span></div>${rulesTable(db.rules, true)}</section>`;
  }
  function incidentCard(t) {
    const a = A(t.assetId);
    const age = Math.max(0, Math.floor((Date.now() - new Date(t.createdAt)) / 864e5));
    return `<div class="icard sev-${esc((t.severity || 'Medium').toLowerCase())}"><div class="ititle">${esc(t.title)}${t.recoveredAt && t.status === 'Open' ? ' <span class="pill ok" title="The rule passed again on its latest run">Passing again</span>' : ''}</div><div class="faint small" style="margin:4px 0 8px">${a ? alink(a) : ''}</div>
      <div class="irow"><select class="inp sm" data-act-change="inc-sev" data-id="${esc(t.id)}" title="Severity">${opts(SEVERITIES, t.severity)}</select><select class="inp sm" data-act-change="reassign" data-id="${esc(t.id)}" title="Assignee">${opts(db.users.map((u) => [u.id, u.name]), t.assignee)}</select></div>
      <div class="irow" style="margin-top:6px"><span class="faint small">${age ? age + 'd open' : 'today'}</span><span class="grow"></span>${t.stage === 'Resolved' ? `<button class="btn sm" data-act="task" data-op="reopen" data-id="${esc(t.id)}">Reopen</button>` : `<select class="inp sm" data-act-change="inc-stage" data-id="${esc(t.id)}">${opts(INC_STAGES, t.stage)}</select>`}</div>
      ${t.rootCause ? `<div class="small" style="margin-top:8px"><b>${esc(t.resolution || '')}</b> — ${esc(t.rootCause)}</div>` : ''}</div>`;
  }
  function incidentBoard() {
    const incs = db.tasks.filter((t) => t.type === 'Issue');
    const sevRank = (t) => SEVERITIES.indexOf(t.severity);
    return `<div class="board">${INC_STAGES.map((s) => { const xs = incs.filter((t) => t.stage === s).sort((a, b) => sevRank(a) - sevRank(b) || b.createdAt.localeCompare(a.createdAt)); return `<div class="col"><div class="col-h"><b>${s}</b><span class="cnt">${xs.length}</span></div>${xs.map(incidentCard).join('') || '<div class="empty small">None</div>'}</div>`; }).join('')}</div>
      <p class="faint small">Incidents open automatically when a rule starts failing, with severity set by the asset’s criticality tier. Moving an incident to Resolved asks for a root cause.</p>`;
  }

  /* ---------------- views: policies & privacy ---------------- */
  function vPolicies() {
    const policies = db.assets.filter((a) => a.type === 'Policy').sort(byName);
    const suggestions = [];
    db.assets.filter((a) => !isBiz(a)).forEach((a) => {
      out(a.id, 'represents').forEach((r) => {
        const t = A(r.target); if (!t) return;
        t.classifications.filter((c) => c === 'PII' || c === 'Sensitive').forEach((c) => { if (!a.classifications.includes(c)) suggestions.push([a, t, c]); });
      });
    });
    const ungoverned = db.assets.filter((a) => sensitive(a) && !governingPolicies(a).length);
    const found = detectedUnclassified();
    const clsCounts = CLASSIFICATIONS.map((c) => [c, db.assets.filter((a) => a.classifications.includes(c)).length]);
    return `<div class="page-head"><div><h1>Policies & Privacy</h1><p class="sub">Policies, classifications and automated checks for sensitive data exposure.</p></div>
      <div class="actions"><button class="btn primary" data-act="new-asset" data-type="Policy">${ic('plus')} New policy</button></div></div>
      <section class="card detect-card"><div class="card-h"><h2>${ic('search')} Detected in the data</h2><span class="cnt">${found.length}</span>${found.length > 1 ? '<button class="btn sm primary" data-act="classify-all">Classify all</button>' : ''}</div>
        <p class="faint small" style="margin-top:-6px">Scans check a sample of each column’s values, in memory and never stored, for emails, phone numbers, card numbers, IBANs, national IDs and IP addresses.</p>
        ${found.length ? found.map(([a, d]) => `<div class="row"><div class="grow" style="min-width:0">${alink(a)}<div class="faint small">${esc(d.type)} in ${esc(d.share)}% of sampled values</div></div><button class="btn sm" data-act="apply-cls" data-id="${esc(a.id)}" data-cls="${esc(d.suggest)}">Classify as ${d.suggest}</button></div>`).join('') : empty('Nothing unclassified looks like personal data. Scans keep checking.')}</section>
      <div class="grid-2">
        <section class="card"><div class="card-h"><h2>Classification suggestions</h2><span class="cnt">${suggestions.length}</span></div>
          <p class="faint small" style="margin-top:-6px">Assets that implement a sensitive business term but are not classified to match it.</p>
          ${suggestions.length ? suggestions.map(([a, t, c]) => `<div class="row"><div class="grow">${alink(a)}<div class="faint small">represents <a href="#/asset/${esc(t.id)}">${esc(t.name)}</a> (${esc(c)})</div></div><button class="btn sm" data-act="apply-cls" data-id="${esc(a.id)}" data-cls="${esc(c)}">Classify as ${esc(c)}</button></div>`).join('') : empty('Classifications are consistent with the glossary.')}</section>
        <section class="card"><div class="card-h"><h2>Sensitive data without a policy</h2><span class="cnt">${ungoverned.length}</span></div>
          <p class="faint small" style="margin-top:-6px">PII or sensitive assets with no policy governing them directly, via their term, or via their parent.</p>
          ${ungoverned.length ? ungoverned.map((a) => `<div class="row"><div class="grow">${alink(a)}</div><div class="chips">${a.classifications.map(chip).join('')}</div><button class="btn sm" data-act="add-rel" data-id="${esc(a.id)}" data-kind="governs|in">Link policy</button></div>`).join('') : empty('Every sensitive asset is covered by a policy.')}</section>
      </div>
      <div class="grid-2">
        <section class="card"><div class="card-h"><h2>Policies</h2><span class="cnt">${policies.length}</span></div>
          ${policies.map((p) => { const g = out(p.id, 'governs').map((r) => A(r.target)).filter(Boolean); return `<div class="row" style="align-items:flex-start"><div class="grow"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">${alink(p)} ${pill(p.status)}</div><div class="muted small" style="margin-top:3px">${esc(p.description)}</div><div class="faint small" style="margin-top:4px">Governs ${g.length} asset${g.length === 1 ? '' : 's'}${g.length ? ': ' + g.map((x) => esc(x.name)).join(', ') : ''}</div></div></div>`; }).join('') || empty('No policies yet.')}</section>
        <section class="card"><div class="card-h"><h2>Classifications</h2></div>${barRows(clsCounts.map(([c, n]) => [c, n, c === 'PII' || c === 'Sensitive' ? 'var(--bad)' : c === 'Financial' ? 'var(--info)' : '']))}
          <div style="margin-top:12px">${clsCounts.filter(([, n]) => n).map(([c]) => `<a class="btn sm" style="margin:0 6px 6px 0" href="#/catalog?cls=${encodeURIComponent(c)}">View ${esc(c)} assets</a>`).join('')}</div></section>
      </div>`;
  }

  /* ---------------- views: insights ---------------- */
  function vInsights() {
    const snaps = db.snapshots;
    const kpiCard = (k) => {
      const [label, help] = KPI_METRICS[k.metric] || [k.metric, ''];
      const v = metricValue(k.metric), ok = v >= k.target;
      const series = snaps.map((s) => s.values[k.metric]).filter((x) => x != null);
      return `<div class="stat kpi"><div class="card-h" style="margin:0"><div class="lbl">${esc(label)}</div><button class="btn sm ghost" data-act="edit-kpi" data-id="${esc(k.id)}" title="Change target">Target ${esc(k.target)}%</button></div>
        <div class="val ${ok ? 'ok' : 'warn'}">${v.toFixed(1)}%</div><div class="bar" style="margin:4px 0 8px"><i style="width:${Math.min(100, v)}%;background:var(--${ok ? 'ok' : 'warn'})"></i></div>
        <div class="card-h" style="margin:0"><span class="hint">${esc(help)}</span>${spark(series, k.target, 90, 26)}</div></div>`;
    };
    const tierDist = [1, 2, 3, 4].map((t) => [`Tier ${t} · ${TIERS[t]}`, db.assets.filter((a) => a.tier === t).length]).concat([['Not set', db.assets.filter((a) => !a.tier).length, 'var(--border-strong)']]);
    const popular = db.assets.slice().sort((a, b) => popularity(b) - popularity(a)).filter((a) => popularity(a) > 0).slice(0, 6);
    const stewards = db.users.map((u) => {
      const as = db.assets.filter((a) => a.steward === u.id);
      const scs = as.map((a) => score(a.id)).filter((v) => v != null);
      return { u, n: as.length, open: db.tasks.filter((t) => t.status === 'Open' && t.assignee === u.id).length, q: scs.length ? avg(scs) : null, desc: as.length ? as.filter((a) => (a.description || '').length >= 20).length / as.length : null };
    }).filter((x) => x.n);
    return `<div class="page-head"><div><h1>Governance Insights</h1><p class="sub">Coverage KPIs against targets, tracked over time. A snapshot is recorded each day the workspace changes.</p></div></div>
      <div class="kpis">${db.kpis.map(kpiCard).join('')}</div>
      <section class="card" style="margin-top:16px"><div class="card-h"><h2>Coverage by domain</h2></div><div class="table-wrap"><table class="tbl"><thead><tr><th>Domain</th><th class="r">Assets</th><th class="r">Described</th><th class="r">Owned</th><th class="r">Tiered</th><th class="r">Certified</th><th class="r">Quality</th></tr></thead><tbody>${db.domains.map((d) => {
        const as = db.assets.filter((a) => a.domainId === d.id); if (!as.length) return '';
        const r = (f) => pct(as.filter(f).length / as.length);
        const scs = as.map((a) => score(a.id)).filter((v) => v != null);
        return `<tr data-href="#/catalog?domain=${esc(d.id)}"><td style="font-weight:600">${esc(d.name)}</td><td class="r">${as.length}</td><td class="r">${r((a) => (a.description || '').length >= 20)}</td><td class="r">${r((a) => a.owner)}</td><td class="r">${r((a) => a.tier)}</td><td class="r">${r((a) => a.certified)}</td><td class="r">${scoreChip(scs.length ? avg(scs) : null)}</td></tr>`;
      }).join('')}</tbody></table></div></section>
      <div class="grid-3">
        <section class="card"><div class="card-h"><h2>Criticality distribution</h2><a href="#/catalog?sort=tier">Catalog</a></div>${barRows(tierDist)}</section>
        <section class="card"><div class="card-h"><h2>Most valued assets</h2></div>${popular.map((a) => `<div class="row">${alink(a)}<span class="grow"></span><span class="faint small">★ ${a.followers.length} · ▲ ${a.votes.up.length}</span></div>`).join('') || empty('No follows or votes yet.')}</section>
        <section class="card"><div class="card-h"><h2>Stewardship</h2></div>${stewards.map((s) => `<div class="row">${avatar(s.u.id, true)}<div class="grow"><div style="font-weight:500">${esc(s.u.name)}</div><div class="faint small">${s.n} assets · ${s.open} open tasks · ${s.desc == null ? '—' : pct(s.desc)} described</div></div>${scoreChip(s.q)}</div>`).join('')}</section>
      </div>`;
  }

  /* ---------------- views: tasks ---------------- */
  function vTasks(q) {
    const view = q.get('view') || 'mine', st = q.get('status') || 'Open';
    const list = db.tasks.filter((t) => (view === 'all' || t.assignee === db.currentUser) && t.status === st).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    const link = (v, s, label) => `<a href="#/tasks?view=${v}&status=${s}" class="${v === view && s === st ? 'on' : ''}">${label}</a>`;
    return `<div class="page-head"><div><h1>Tasks</h1><p class="sub">Approvals, access requests and data incidents routed to the people accountable for them.</p></div>
      <div class="actions"><div class="seg">${link('mine', st, 'Assigned to me')}${link('all', st, 'Everyone')}</div><div class="seg">${link(view, 'Open', 'Open')}${link(view, 'Done', 'Completed')}</div></div></div>
      <section class="card">${list.length ? list.map(taskFull).join('') : empty(st === 'Open' ? 'No open tasks here. 🎉' : 'No completed tasks yet.')}</section>`;
  }
  function taskFull(t) {
    const a = A(t.assetId);
    const isInc = t.type === 'Issue', isSug = t.type === 'Suggestion';
    let acts = '';
    if (t.status === 'Open') {
      if (isInc) acts = `<select class="inp sm" data-act-change="inc-stage" data-id="${esc(t.id)}" title="Stage">${opts(INC_STAGES, t.stage)}</select><select class="inp sm" data-act-change="reassign" data-id="${esc(t.id)}" title="Assignee">${opts(db.users.map((u) => [u.id, u.name]), t.assignee)}</select>`;
      else if (!canDecide(t)) acts = `<span class="faint small">Waiting on ${esc(uname(t.assignee))}</span>`;
      else if (isSug) acts = `<button class="btn sm" data-act="task" data-op="decline" data-id="${esc(t.id)}">Decline</button><button class="btn sm primary" data-act="task" data-op="accept" data-id="${esc(t.id)}">Accept change</button>`;
      else acts = `<button class="btn sm" data-act="task" data-op="reject" data-id="${esc(t.id)}">${t.type === 'Access' ? 'Deny' : 'Reject'}</button><button class="btn sm primary" data-act="task" data-op="approve" data-id="${esc(t.id)}">Approve</button>`;
    } else {
      acts = `<span class="pill ${t.resolution === 'Rejected' || t.resolution === 'Declined' ? 'bad' : 'ok'}">${esc(t.resolution || 'Done')}</span>${isInc ? `<button class="btn sm" data-act="task" data-op="reopen" data-id="${esc(t.id)}">Reopen</button>` : ''}`;
    }
    return `<div class="task"><span class="pill ${TASK_CLS[t.type] || 'info'}">${esc(TASK_LABEL[t.type] || t.type)}</span><div class="grow"><div class="ttl">${esc(t.title)} ${isInc && t.severity ? pill(t.severity, SEV_CLS[t.severity]) : ''}</div>${t.note ? `<div class="note">${esc(t.note)}</div>` : ''}${accessPurpose(t)}${t.rootCause ? `<div class="note"><b>Root cause:</b> ${esc(t.rootCause)}</div>` : ''}
      ${isSug ? `<div class="diff sugg">${wordDiff(t.from, t.proposed)}</div>` : ''}
      <div class="faint small" style="display:flex;gap:12px;flex-wrap:wrap;align-items:center">${a ? alink(a) : ''}<span>Assignee: ${esc(uname(t.assignee))}</span>${dueLabel(t)}<span>Opened ${ago(t.createdAt)}${t.createdBy ? ' by ' + esc(uname(t.createdBy)) : ''}</span>${t.closedAt ? `<span>Closed ${ago(t.closedAt)}</span>` : ''}${t.type === 'Access' && a ? `<a href="#/asset/${esc(a.id)}/access">See the request</a>` : ''}</div></div>
      <div class="actions">${acts}</div></div>`;
  }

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

  /* ---- start-up ---- */
  async function boot() {
    Object.assign(FORMS, SERVER_FORMS, ALERT_FORMS, MODEL_FORMS, TEAM_FORMS, ACCESS_FORMS, BULK_FORMS, AI_FORMS, AIR_FORMS);
    let me = null;
    try {
      const r = await fetch('/api/me', { credentials: 'same-origin' });
      if (r.status === 401) { const j = await r.json().catch(() => ({})); showLogin(null, j.sso); return; }
      if (r.ok && (r.headers.get('content-type') || '').includes('json')) me = await r.json();
    } catch (e) { /* opened as a file or from a static server: run in local mode */ }
    if (!me) { startLocal(); return; }
    API.on = true;
    API.me = me;
    document.body.classList.add('server');
    try {
      let r = await api('GET', '/api/workspace');
      if (r.empty && API.me.role !== 'admin') {  // loading the demo replaces the workspace, so only an admin can do it
        showSetup('The workspace hasn’t been set up yet. Ask an admin to sign in first; it loads once, then everyone can use it.', 'Waiting for setup');
        return;
      }
      if (r.empty) {
        showSetup();
        db = migrate(window.CairnSeed());
        seedSnapshots();
        await api('POST', '/api/bootstrap', { workspace: db });
        r = await api('GET', '/api/workspace');
        hideSetup();
      }
      applyWorkspace(r);
      aiLoadCount();
    } catch (e) {
      showSetup(`Couldn’t load the workspace: ${e.message}`);
      return;
    }
    seedSnapshots();  // a steward or admin on a workspace that has no KPI history yet starts it (the server loads the demo without it)
    queueSync();
    startApp();
    setInterval(poll, 4000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
  }
  function startLocal() { db = load(); seedMetamodelLocal(db); applyMetamodel(); seedSnapshots(); save(); startApp(); }
  function startApp() {
    if (!location.hash || location.hash === '#' || location.hash === '#/') {
      let start = 'home';
      try { start = localStorage.getItem('cairn-start') === 'overview' ? 'overview' : 'home'; } catch (e) { /* storage unavailable */ }
      history.replaceState(null, '', '#/' + start);
    }
    window.addEventListener('hashchange', render);
    render();
  }
  function showSetup(err, title) {
    let el = $('#setup');
    if (!el) { el = document.createElement('div'); el.id = 'setup'; document.body.appendChild(el); }
    el.className = 'login';
    el.innerHTML = `<div class="login-card" style="text-align:center">${brandMark(40)}<h1 style="margin:10px 0 4px">${esc(title || (err ? 'Workspace unavailable' : 'Setting up your workspace'))}</h1>
      <p class="muted">${err ? esc(err) : 'Loading the demo catalog, scanning the demo databases, harvesting column lineage and running the first quality checks…'}</p>${err ? '<div class="row" style="justify-content:center;gap:8px"><button class="btn primary" data-setup-retry>Try again</button><button class="btn" data-setup-signout>Sign out</button></div>' : '<div class="spinner"></div>'}</div>`;
    const retry = el.querySelector('[data-setup-retry]');  // not an inline onclick: the page's content security policy blocks those
    if (retry) retry.addEventListener('click', () => location.reload());
    const out = el.querySelector('[data-setup-signout]');
    if (out) out.addEventListener('click', () => api('POST', '/api/logout', {}).finally(() => { location.hash = ''; location.reload(); }));
  }
  function hideSetup() { const el = $('#setup'); if (el) el.remove(); }
  const brandMark = (n) => `<svg viewBox="0 0 32 32" width="${n}" height="${n}" aria-hidden="true"><ellipse cx="16" cy="26" rx="12" ry="4" fill="#0f6e6a"/><ellipse cx="16" cy="17.5" rx="8.5" ry="3.6" fill="#13908a"/><ellipse cx="16" cy="10" rx="5" ry="3" fill="#57b8b2"/></svg>`;
  function showLogin(msg, ssoLabel) {
    const m = /sso-error=([^&]*)/.exec(location.hash);
    if (m) { msg = decodeURIComponent(m[1]); history.replaceState(null, '', location.pathname); }
    document.querySelector('.app').classList.add('hidden');
    clearTimeout(API.timer);
    API.on = false;
    let el = $('#login');
    if (!el) { el = document.createElement('div'); el.id = 'login'; document.body.appendChild(el); }
    el.className = 'login';
    el.innerHTML = `${aurora()}<form class="login-card mform" data-form="login" autocomplete="on">
      <div class="login-brand">${cairnMark(56)}<b>Cairn</b></div>
      <div><h1 style="margin:6px 0 2px;font-size:22px">Sign in</h1><p class="muted" style="margin:0">Harbor Outfitters · data governance workspace</p></div>
      ${msg ? `<div class="notice small"><div class="grow">${esc(msg)}</div></div>` : ''}
      ${ssoLabel ? `<a class="btn primary sso-btn" href="/api/sso/start">Sign in with ${esc(ssoLabel)}</a><div class="or"><span>or use a Cairn password</span></div>` : ''}
      <label>Work email<input name="email" type="email" autocomplete="username" required autofocus></label>
      <label>Password<input name="password" type="password" autocomplete="current-password" required></label>
      <div class="login-err small" role="alert"></div>
      <button class="btn ${ssoLabel ? '' : 'primary'}" style="justify-content:center;padding:10px">Sign in</button>
      <p class="faint small" style="margin:0">Demo sign-ins and their roles are listed in README.md.</p></form>`;
    const f = el.querySelector('input'); if (f) f.focus();
  }
  function renderServerUser() {
    let m = $('#userMenu');
    if (!m) {
      const sel = document.querySelector('.usersel');
      sel.outerHTML = `<span id="syncState" class="sync">All changes saved</span><details class="menu usermenu" id="userMenu"></details>`;
      m = $('#userMenu');
    }
    const u = me();
    const open = m.open;
    m.innerHTML = `<summary class="userchip">${avatar(u.id)}<span class="uname">${esc(u.name)}</span><span class="pill ${API.me.role === 'admin' ? 'info' : API.me.role === 'viewer' ? 'grey' : 'ok'}">${esc(API.me.roleLabel)}</span></summary>
      <div class="menu-list"><div class="menu-note"><b>${esc(u.name)}</b><span class="faint small">${esc(API.me.email)}</span><span class="faint small">${esc(ROLE_HELP[API.me.role])}</span></div>
      ${API.me.demoPassword ? '<div class="menu-warn small">You’re still using the published demo password.</div>' : ''}<a href="#/settings">Settings</a><button data-act="change-pw">Change password</button><button data-act="logout">${ic('logout')} Sign out</button></div>`;
    m.open = open;
    const create = document.querySelector('[data-act="new-asset"]');
    if (create) create.classList.toggle('hidden', !can('editor'));
  }

  /* ---- role gates: hide what this role cannot do (the server enforces it too) ---- */
  const ACT_NEED = {
    'new-asset': 'editor', 'edit-asset': 'editor', 'delete-asset': 'steward', wf: 'editor', announce: 'editor', 'del-ann': 'editor', certify: 'steward',
    'add-to-product': 'editor', 'edit-product': 'editor', 'product-add': 'editor', 'product-remove': 'editor', 'delete-product': 'steward', 'edit-kpi': 'steward',
    'add-rel': 'editor', 'del-rel': 'editor', 'add-rule': 'editor', 'del-rule': 'editor', 'run-checks': 'editor', 'apply-cls': 'editor', 'add-domain': 'steward',
    'add-community': 'steward', 'add-user': 'admin', 'gl-import': 'editor', 'import-json': 'admin', reset: 'admin', 'del-contract': 'steward',
    'src-scan': 'editor', 'src-test': 'editor', 'src-add': 'admin', 'src-edit': 'admin', 'src-del': 'admin', 'src-pipeline': 'steward', 'src-badload': 'steward', 'classify-all': 'steward',
    'model-type': 'admin', 'model-rel': 'admin', 'model-wf': 'admin', 'model-type-del': 'admin', 'model-rel-del': 'admin', 'model-wf-del': 'admin', 'model-wf-toggle': 'admin', 'request-cert': 'editor',
    'add-account': 'admin', 'backup-now': 'admin', 'acct-active': 'admin', 'acct-pw': 'admin', 'set-tier': 'editor', 'acct-role': 'admin',
    'team-new': 'steward', 'team-edit': 'steward', 'team-del': 'steward', 'team-lead-toggle': 'steward', 'bulk-do': 'editor', 'bulk-toggle': 'editor', 'bulk-page': 'editor', 'bulk-all': 'editor', 'bulk-undo': 'editor',
    'sugg-accept': 'editor', 'sugg-reject': 'editor', 'sugg-edit': 'editor', 'sugg-bulk-accept': 'editor', 'sugg-bulk-reject': 'editor', 'sugg-toggle': 'editor', 'sugg-page': 'editor',
    'ai-suggest': 'editor', 'sugg-feature': 'editor', 'ai-run-open': 'steward', 'ai-run-estimate': 'steward', 'ai-run-start': 'steward', 'ai-run-scope': 'steward',
    'ai-job-cancel': 'steward', 'ai-job-poll': 'admin',
    'ai-save': 'admin', 'ai-test': 'admin', 'ai-egress': 'admin',
    'slack-add': 'admin', 'slack-edit': 'admin', 'slack-test': 'admin', 'slack-del': 'admin', 'slack-active': 'admin', 'mail-preview': 'admin',
  };
  function allowed(el) {
    if (!API.on) return true;
    const act = el.dataset.act || el.dataset.actChange;
    if (act === 'edit-contract') { const a = A(el.dataset.id); return can('steward') || !!(a && a.owner === db.currentUser); }
    if (act === 'team-member-remove' || act === 'team-add-member') return canEditMembers(T(el.dataset.id));
    if (act === 'access-provision' || act === 'access-revoke') return canManageAccess(A(el.dataset.asset));
    if (act === 'bulk-do' && el.dataset.op === 'delete') return can('steward');
    if (act === 'inc-sev' || act === 'inc-stage' || act === 'reassign') { const t = db.tasks.find((x) => x.id === el.dataset.id); return can('editor') || !!(t && t.assignee === db.currentUser); }
    const need = ACT_NEED[act];
    return !need || can(need);
  }
  function applyGates(root) {
    if (!API.on || !root) return;
    root.querySelectorAll('[data-act],[data-act-change]').forEach((el) => {
      if (allowed(el)) return;
      if (el.tagName === 'SELECT') { el.disabled = true; el.title = `Your role (${API.me.roleLabel}) can’t change this`; } else el.remove();
    });
    root.querySelectorAll('details.menu .menu-list').forEach((l) => { if (!l.children.length) l.closest('details').remove(); });
  }

  /* ---- live data quality ---- */
  const CHECK_KINDS = { not_null: 'Column is populated', unique: 'Values are unique', regex: 'Values match a pattern', range: 'Values within a range', allowed: 'Values from an allowed list', freshness: 'Data loaded recently', row_count: 'Row count at least', sql: 'Custom SQL (returns a % score)' };
  const CHECK_FIELDS = { not_null: ['col'], unique: ['col'], regex: ['col', 'pattern'], range: ['col', 'min', 'max'], allowed: ['col', 'values'], freshness: ['col', 'hours'], row_count: ['min'], sql: ['sql'], '': [] };
  async function runChecksServer() {
    toast('Running checks against the live sources…');
    try {
      await runSync();
      const r = await api('POST', '/api/quality/run', {});
      await refreshNow();
      render();
      const manual = r.results.filter((x) => x.status === 'manual').length, errs = r.results.filter((x) => x.status === 'error').length;
      toast(`Ran ${r.ran} live check${r.ran === 1 ? '' : 's'}${r.incidents ? ` · ${r.incidents} incident${r.incidents > 1 ? 's' : ''} opened` : ''}${errs ? ` · ${errs} couldn’t run` : ''}${manual ? ` · ${manual} manual rule${manual > 1 ? 's' : ''} skipped` : ''}`);
    } catch (e) { toast(e.message); }
  }
  function checkFields(a) {
    const cols = a.type === 'Column' ? [] : childrenOf(a.id).filter((c) => c.type === 'Column').map((c) => c.name.split('.').pop());
    const linked = !!(a.source || (a.type === 'Column' && parentOf(a.id) && parentOf(a.id).source));
    return `<fieldset class="ck"><legend>Check that runs against the source</legend>
      ${linked ? '' : '<p class="faint small" style="margin:0">This asset isn’t linked to a scanned source yet, so checks can’t run. You can still save a manual rule.</p>'}
      <label>What to check<select name="ckind"><option value="">Manual — no automated check</option>${opts(Object.entries(CHECK_KINDS).filter(([k]) => k !== 'sql' || can('steward')), linked ? (a.type === 'Column' ? 'not_null' : 'row_count') : '')}</select></label>
      <label data-f="col">Column${a.type === 'Column' ? `<input value="${esc(a.name.split('.').pop())}" disabled>` : `<select name="ccol">${opts(cols)}</select>`}</label>
      <label data-f="pattern">Regular expression<input name="cpattern" placeholder="^[A-Z]{2}$"></label>
      <div class="row2" data-f="min"><label>Minimum<input name="cmin" placeholder="e.g. 0, 1900-01-01, today-13y"></label><label data-f="max">Maximum<input name="cmax" placeholder="e.g. 1000, today"></label></div>
      <label data-f="values">Allowed values (comma-separated)<input name="cvalues" placeholder="web, app, store"></label>
      <label data-f="hours">Maximum age (hours)<input name="chours" type="number" step="any" min="0.1" value="24"></label>
      <label data-f="sql">SQL returning one number from 0 to 100<textarea name="csql" rows="3" placeholder="SELECT 100.0 * SUM(amount >= 0) / COUNT(*) FROM &quot;sales.orders&quot;"></textarea></label>
      <div class="ck-test"><button type="button" class="btn sm" data-act="test-check" data-id="${esc(a.id)}">${ic('play')} Test against the source</button><span class="ck-result small"></span></div></fieldset>`;
  }
  function syncCheckFields(f) {
    if (!f || !f.ckind) return;
    const need = CHECK_FIELDS[f.ckind.value] || [];
    f.querySelectorAll('[data-f]').forEach((el) => { el.hidden = !need.includes(el.dataset.f) && !(el.dataset.f === 'min' && need.includes('max')); });
    const mx = f.querySelector('label[data-f="max"]'); if (mx) mx.hidden = !need.includes('max');
    const t = f.querySelector('.ck-test'); if (t) t.hidden = !f.ckind.value;
  }
  function readCheck(f) {
    if (!f.ckind || !f.ckind.value) return null;
    const k = f.ckind.value, c = { kind: k }, v = (n) => (f[n] ? String(f[n].value).trim() : '');
    if (f.ccol && v('ccol')) c.column = v('ccol');
    if (k === 'regex') c.pattern = v('cpattern');
    if (k === 'range' || k === 'row_count') { if (v('cmin')) c.min = v('cmin'); if (k === 'range' && v('cmax')) c.max = v('cmax'); }
    if (k === 'allowed') c.values = v('cvalues');
    if (k === 'freshness') c.hours = parseFloat(v('chours')) || 24;
    if (k === 'sql') c.sql = v('csql');
    return c;
  }

  /* ---- sources (connectors) ---- */
  const SRC = { list: null, kinds: {}, busy: {} };
  function vSources() {
    const head = `<div class="page-head"><div><h1>Sources</h1><p class="sub">Connect databases and files. Cairn harvests their tables and columns, profiles the data, reads lineage from SQL and runs quality checks against them.</p></div>
      <div class="actions">${API.on ? '<button class="btn primary" data-act="src-add">+ Add source</button>' : ''}</div></div>`;
    if (!API.on) return head + `<section class="card" style="text-align:center;padding:36px 18px">${ic('sources')}<h2 style="margin:8px 0 4px">Sources need the Cairn server</h2><p class="muted" style="max-width:560px;margin:0 auto">You’re running Cairn on its own in the browser. Start the server with <code>python3 server/server.py</code> and open <code>http://localhost:8765</code> to connect live databases, share one workspace and sign in with roles.</p></section>`;
    return head + `<div id="srcList">${SRC.list ? sourcesHtml() : '<div class="empty">Loading sources…</div>'}</div>`;
  }
  function loadSources() {
    if (!API.on) return;
    api('GET', '/api/connections').then((r) => { SRC.list = r.connections; SRC.kinds = r.kinds; const el = $('#srcList'); if (el) { el.innerHTML = sourcesHtml(); applyGates(el); } }).catch((e) => toast(e.message));
  }
  function sourcesHtml() {
    if (!SRC.list.length) return `<section class="card">${empty('No sources yet. Add a SQLite file, a folder of CSV files or a PostgreSQL database.')}</section>`;
    return SRC.list.map((c) => {
      const s = c.last_summary || {}, d = A(c.database_asset), busy = SRC.busy[c.id];
      const where = c.kind === 'postgres' ? `${c.config.host || 'localhost'}:${c.config.port || 5432}/${c.config.database || ''}` : c.config.path || '';
      const status = c.last_status === 'ok' ? '<span class="pill ok">Connected</span>' : c.last_status === 'error' ? '<span class="pill bad">Error</span>' : '<span class="pill grey">Not scanned</span>';
      const drift = s.drift || {};
      const driftList = [...(drift.missingTables || []), ...(drift.missing || [])];
      return `<section class="card src"><div class="card-h"><div class="src-h">${ic('sources')}<div><h2 style="margin:0">${esc(c.name)}</h2><div class="faint small">${esc(c.kindLabel)} · <code>${esc(where)}</code>${c.config.modelsDir ? ` · SQL models in <code>${esc(c.config.modelsDir)}</code>` : ''} · ${c.config.schedule ? `scans ${{ '15m': 'every 15 minutes', hourly: 'hourly', daily: 'daily' }[c.config.schedule]}` : 'manual scans'}</div></div></div>${status}</div>
        ${s.error ? `<div class="notice small" style="background:var(--bad-soft);color:var(--bad)"><div class="grow">${esc(s.error)}</div></div>` : ''}
        ${c.last_scan && !s.error ? `<div class="src-stats"><div><b>${fmtNum(s.tables || 0)}</b><span>tables</span></div><div><b>${fmtNum(s.columns || 0)}</b><span>columns</span></div><div><b>${fmtNum(s.tableLineage || 0)}</b><span>table links</span></div><div><b>${fmtNum(s.columnLineage || 0)}</b><span>column links</span></div><div><b>${ago(c.last_scan)}</b><span>last scan · ${s.seconds}s</span></div></div>` : ''}
        ${driftList.length ? `<div class="notice small"><div class="grow"><b>Schema change detected:</b> ${driftList.map(esc).join(', ')} ${driftList.length === 1 ? 'is' : 'are'} no longer in the source. Owners and followers were notified.</div></div>` : ''}
        ${s.anomalies ? `<div class="notice anomaly small"><div class="grow"><b>${s.anomalies} anomal${s.anomalies === 1 ? 'y' : 'ies'} in the last scan.</b> Incidents were opened for the owners.</div><a class="btn sm" href="#/quality?tab=incidents">See incidents</a></div>` : ''}
        ${s.detected ? `<div class="notice detect small"><div class="grow"><b>${s.detected} column${s.detected === 1 ? '' : 's'} look like personal data</b> but aren’t classified.</div><a class="btn sm" href="#/policies">Review</a></div>` : ''}
        ${(drift.added || []).length ? `<p class="small muted"><b>New since the previous scan:</b> ${drift.added.map(esc).join(', ')}</p>` : ''}
        ${(s.notes || []).length ? `<ul class="small muted" style="margin:6px 0">${s.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
        <div class="card-h" style="margin:12px 0 0"><span class="faint small">${d ? 'Catalog database: ' + alink(d) : 'Scan to add it to the catalog'}</span>
        <div class="actions"><button class="btn sm" data-act="src-test" data-id="${esc(c.id)}">Test connection</button>${c.id === 'cn_edw' ? `<button class="btn sm" data-act="src-pipeline" data-id="${esc(c.id)}" title="Rebuild the demo warehouse from its SQL models, then rescan">${ic('play')} Run demo pipeline</button><button class="btn sm" data-act="src-badload" data-id="${esc(c.id)}" title="Rebuild the warehouse with 45% of sales rows missing and a column half empty, then rescan">Simulate a bad load</button>` : ''}<button class="btn sm primary" data-act="src-scan" data-id="${esc(c.id)}" ${busy ? 'disabled' : ''}>${busy ? 'Scanning…' : 'Scan now'}</button><button class="btn sm ghost" data-act="src-edit" data-id="${esc(c.id)}">Edit</button><button class="btn sm ghost danger" data-act="src-del" data-id="${esc(c.id)}">Remove</button></div></div></section>`;
    }).join('');
  }
  function sourceForm(c) {
    c = c || { name: '', kind: 'sqlite', config: {} };
    const v = (k) => esc(c.config[k] || '');
    openModal(`<form data-form="source" data-id="${esc(c.id || '')}" class="mform"><h2>${c.id ? 'Edit source' : 'Add a data source'}</h2>
      <div class="row2"><label>Name<input name="name" required value="${esc(c.name)}" placeholder="e.g. finance_dw"></label><label>Type<select name="kind">${opts(Object.entries(SRC.kinds || { sqlite: 'SQLite database', csv: 'CSV folder', postgres: 'PostgreSQL' }), c.kind)}</select></label></div>
      <label data-k="sqlite csv">Path on the Cairn server<input name="path" value="${v('path')}" placeholder="demo/crm_prod.db or /data/exports"><span class="faint small">Relative paths start from the Cairn folder. Sources are opened read-only.</span></label>
      <div class="row2" data-k="postgres"><label>Host<input name="host" value="${v('host')}" placeholder="localhost"></label><label>Port<input name="port" value="${v('port')}" placeholder="5432"></label></div>
      <div class="row2" data-k="postgres"><label>Database<input name="database" value="${v('database')}"></label><label>User<input name="user" value="${v('user')}" autocomplete="off"></label></div>
      <div class="row2" data-k="postgres"><label>Password environment variable<input name="passwordEnv" value="${v('passwordEnv')}" placeholder="FINANCE_DB_PASSWORD"><span class="faint small">Cairn never stores passwords; set this variable where the server runs.</span></label><label>Schemas<input name="schemas" value="${v('schemas')}" placeholder="public, analytics"></label></div>
      <div class="row2"><label>Catalog database name<input name="databaseName" value="${v('databaseName')}" placeholder="defaults to the source name"></label><label>SQL models folder <span class="faint">(optional, for lineage)</span><input name="modelsDir" value="${v('modelsDir')}" placeholder="demo/models"></label></div>
      <label>Scan automatically<select name="schedule">${opts([['', 'Only when someone clicks Scan now'], ['15m', 'Every 15 minutes'], ['hourly', 'Every hour'], ['daily', 'Every day']], c.config.schedule || '')}</select><span class="faint small">Each scheduled scan also re-runs the quality checks on this source.</span></label>
      ${mActions(c.id ? 'Save source' : 'Add source')}</form>`);
    syncSourceFields($('#modalCard form'));
  }
  function syncSourceFields(f) { const k = f.kind.value; f.querySelectorAll('[data-k]').forEach((el) => { el.hidden = !el.dataset.k.split(' ').includes(k); }); }
  async function scanSource(id) {
    SRC.busy[id] = true;
    const el = $('#srcList'); if (el) { el.innerHTML = sourcesHtml(); applyGates(el); }
    try {
      await runSync();
      const r = await api('POST', `/api/connections/${id}/scan`, {});
      const s = r.summary;
      toast(`Scanned ${s.tables} tables and ${s.columns} columns · ${s.columnLineage} column lineage links${s.missing ? ` · ${s.missing} missing from source` : ''}${s.anomalies ? ` · ${s.anomalies} anomal${s.anomalies === 1 ? 'y' : 'ies'}` : ''}${s.detected ? ` · ${s.detected} column${s.detected === 1 ? '' : 's'} look personal` : ''}`);
    } catch (e) { toast(e.message); }
    SRC.busy[id] = false;
    await refreshNow();
    loadSources();
  }

  /* ---- settings: sign-ins, roles, audit ---- */
  function settingsExtras() {
    return `${can('admin') && API.me.demoPasswordAccounts ? `<div class="notice" style="margin-top:16px"><div class="grow"><b>${API.me.demoPasswordAccounts} sign-in${API.me.demoPasswordAccounts === 1 ? '' : 's'} still use the published demo password.</b> Reset ${API.me.demoPasswordAccounts === 1 ? 'it' : 'them'} below, or disable the demo accounts, before anyone else uses Cairn.</div></div>` : ''}<section class="card" style="margin-top:16px"><div class="card-h"><h2>Sign-ins & roles</h2><button class="btn sm" data-act="add-account">+ Add sign-in</button></div><div id="acctList"><div class="empty">Loading…</div></div>
        <h4 style="margin-top:16px">What each role can do</h4>${Object.entries(ROLE_HELP).map(([k, v]) => `<div class="row"><span class="pill ${k === 'admin' ? 'info' : k === 'viewer' ? 'grey' : 'ok'}" style="min-width:64px;justify-content:center">${k[0].toUpperCase() + k.slice(1)}</span><span class="small muted grow">${esc(v)}</span></div>`).join('')}</section>
      ${can('admin') ? slackCardHtml() + aiCardHtml() : ''}<div class="grid-2">      <section class="card"><div class="card-h"><h2>Your API tokens</h2><button class="btn sm" data-act="token-new">+ New token</button></div>
        <p class="faint small" style="margin-top:-4px">Tokens let scripts and other tools use the Cairn API as you, with your role. See <code>docs/API.md</code> in the Cairn folder.</p><div id="tokenList"><div class="empty">Loading…</div></div></section>
      <section class="card"><div class="card-h"><h2>Backups</h2><button class="btn sm" data-act="backup-now">Back up now</button></div><div id="backupList">${can('admin') ? '<div class="empty">Loading…</div>' : empty('Only admins can see backups.')}</div></section>
      <section class="card"><div class="card-h"><h2>Audit log</h2><span class="faint small">Sign-ins, changes, scans and checks</span></div><div id="auditList">${can('admin') ? '<div class="empty">Loading…</div>' : empty('Only admins can view the audit log.')}</div></section></div>`;
  }
  const ACC = { list: [] };
  function loadTokens() {
    api('GET', '/api/tokens').then((r) => {
      const el = $('#tokenList'); if (!el) return;
      el.innerHTML = r.tokens.map((t) => `<div class="row"><div class="grow" style="min-width:0"><b>${esc(t.name)}</b><div class="faint small"><code>${esc(t.prefix)}…</code> · created ${ago(t.created_at)} · ${t.last_used ? 'last used ' + ago(t.last_used) : 'never used'}</div></div><button class="btn sm ghost danger" data-act="token-revoke" data-id="${esc(t.id)}">Revoke</button></div>`).join('') || empty('No tokens yet.');
    }).catch((e) => toast(e.message));
  }
  function backupsHtml(r) {
    const b = r.backups;
    return `<p class="faint small" style="margin-top:-4px">${r.automatic ? `Cairn backs up automatically every ${r.everyHours} hours and keeps the newest ${r.keep}.` : 'Automatic backups are off.'} Restore one with <code>python3 server/manage.py restore &lt;file&gt;</code> while the server is stopped.</p>
      ${b.length ? b.slice(0, 6).map((x) => `<div class="row"><div class="grow" style="min-width:0"><div class="ellipsis"><code>${esc(x.file)}</code></div><div class="faint small">${ago(x.at)} · ${(x.bytes / 1e6).toFixed(1)} MB</div></div></div>`).join('') + (b.length > 6 ? `<div class="faint small">+ ${b.length - 6} older</div>` : '') : empty('No backups yet.')}`;
  }
  function loadBackups() {
    if (!can('admin')) return;
    api('GET', '/api/backups').then((r) => { const el = $('#backupList'); if (el) el.innerHTML = backupsHtml(r); }).catch((e) => toast(e.message));
  }
  function loadSettingsExtras() {
    loadAlertPrefs();
    loadTokens();
    if (!can('admin')) {
      const el = $('#acctList');
      if (el) el.innerHTML = `<div class="row">${avatar(db.currentUser)}<div class="grow"><b>${esc(me().name)}</b><div class="faint small">${esc(API.me.email)}</div></div><span class="pill ok">${esc(API.me.roleLabel)}</span></div><p class="faint small">An admin manages sign-ins and roles.</p>`;
      return;
    }
    loadBackups();
    loadAlertAdmin();
    aiLoadSettings();
    Promise.all([api('GET', '/api/accounts'), api('GET', '/api/audit?limit=60')]).then(([ac, au]) => {
      ACC.list = ac.accounts;
      const el = $('#acctList');
      if (el) {
        el.innerHTML = ac.accounts.map((x) => { const u = U(x.user_id), self = x.id === API.me.account; return `<div class="row${x.active ? '' : ' off'}">${avatar(x.user_id)}<div class="grow" style="min-width:0"><b>${esc(u ? u.name : x.user_id)}</b>${self ? ' <span class="faint small">(you)</span>' : ''}<div class="faint small ellipsis">${esc(x.email)} · ${x.last_login ? 'last sign-in ' + ago(x.last_login) : 'never signed in'}${x.active ? '' : ' · <b>disabled</b>'}</div></div>
          <select class="inp sm" data-act-change="acct-role" data-id="${esc(x.id)}" ${self ? 'disabled title="You can’t change your own role"' : ''}>${opts(Object.entries(ac.roles), x.role)}</select>${self ? '' : `<button class="btn sm ghost" data-act="acct-pw" data-id="${esc(x.id)}">Reset password</button><button class="btn sm ghost ${x.active ? 'danger' : ''}" data-act="acct-active" data-id="${esc(x.id)}">${x.active ? 'Disable' : 'Enable'}</button>`}</div>`; }).join('');
        applyGates(el);
      }
      const al = $('#auditList');
      if (al) al.innerHTML = `<div class="audit">${au.audit.map((x) => `<div class="row"><span class="faint small" style="width:72px;flex:none">${ago(x.at)}</span><div class="grow" style="min-width:0"><b class="small">${esc(x.action)}</b> <span class="small muted">${esc(x.actor)}</span>${x.target || x.detail ? `<div class="faint small ellipsis">${esc([x.target, x.detail].filter(Boolean).join(' · '))}</div>` : ''}</div></div>`).join('') || empty('Nothing recorded yet.')}</div>`;
    }).catch((e) => toast(e.message));
  }

  /* ---- column-level lineage ---- */
  function linViewSeg(base, cur, q) {
    const qq = new URLSearchParams(q.toString()); qq.delete('view');
    const qc = new URLSearchParams(qq.toString()); qc.set('view', 'columns');
    return `<div class="seg"><a href="${base}${qq.toString() ? '?' + qq : ''}" class="${cur === 'tables' ? 'on' : ''}">Tables</a><a href="${base}?${qc}" class="${cur === 'columns' ? 'on' : ''}">Columns</a></div>`;
  }
  function columnLineageCard(a, up, down, base) {
    const trace = A(parseHash().q.get('col'));
    const g = columnLineageSVG(a.id, up, down, trace && trace.id);
    const q = new URLSearchParams(); if (up !== 3) q.set('up', up); if (down !== 3) q.set('down', down);
    return `<section class="card"><div class="card-h"><h2>Column lineage</h2><div class="actions">${linViewSeg(base, 'columns', q)}${depthControls(base + '?view=columns', up, down).replace(/data-base="[^"]*"/g, `data-base="${base}"`)}</div></div>
      ${trace ? `<div class="trace-bar">Tracing <b>${esc(trace.name)}</b> · ${g.traceUp} upstream and ${g.traceDown} downstream column${g.traceDown === 1 ? '' : 's'} <span class="grow"></span><a class="btn sm" href="#/asset/${esc(trace.id)}">Open column</a><button class="btn sm ghost" data-act="col-trace" data-id="">Clear</button></div>` : ''}
      ${g.edges ? `<div class="lin-wrap">${g.svg}</div><p class="faint small" style="margin:10px 0 0">${g.tables} tables · ${g.edges} column links. Click a column to trace where it comes from and where it goes; hover a link to see the SQL. Dashed links transform the data.</p>` : empty('No column-level lineage recorded around this table. Scan a source that has SQL models or views to harvest it.')}</section>`;
  }
  function columnLineageSVG(focusId, upDepth, downDepth, traceId) {
    const level = new Map([[focusId, 0]]);
    walk(focusId, 'up', upDepth).forEach((d, id) => level.set(id, -d));
    walk(focusId, 'down', downDepth).forEach((d, id) => { if (!level.has(id)) level.set(id, d); });
    const tables = [...level.keys()].map(A).filter((x) => x && x.type === 'Table');
    const colTable = new Map();
    tables.forEach((t) => childrenOf(t.id).filter((c) => c.type === 'Column').forEach((c) => colTable.set(c.id, t.id)));
    const edges = db.relations.filter((r) => r.type === 'feeds' && colTable.has(r.source) && colTable.has(r.target) && colTable.get(r.source) !== colTable.get(r.target));
    const used = new Set(edges.flatMap((r) => [r.source, r.target]));
    const TW = 236, RH = 22, HD = 34, GX = 110, GY = 22, PD = 20;
    const colsOf = (t) => childrenOf(t.id).filter((c) => c.type === 'Column' && (t.id === focusId || used.has(c.id)));
    const shown = tables.filter((t) => t.id === focusId || colsOf(t).length);
    const layer = layerLevels(shown.map((t) => t.id), level);
    const levels = [...new Set(shown.map((t) => layer.get(t.id)))].sort((x, y) => x - y);
    const pos = new Map(), rowPos = new Map();
    let H = 0;
    levels.forEach((l, ci) => {
      let y = PD;
      shown.filter((t) => layer.get(t.id) === l).sort(byName).forEach((t) => {
        const cols = colsOf(t), h = HD + cols.length * RH + 8;
        pos.set(t.id, { x: PD + ci * (TW + GX), y, h, cols });
        cols.forEach((c, i) => rowPos.set(c.id, { x: PD + ci * (TW + GX), y: y + HD + i * RH + RH / 2 }));
        y += h + GY;
      });
      H = Math.max(H, y);
    });
    const W = levels.length * (TW + GX) - GX + PD * 2;
    let lit = null, tUp = 0, tDown = 0;
    if (traceId) {
      const u = walk(traceId, 'up', 50), d = walk(traceId, 'down', 50);
      tUp = [...u.keys()].filter((i) => (A(i) || {}).type === 'Column').length; tDown = [...d.keys()].filter((i) => (A(i) || {}).type === 'Column').length;
      lit = new Set([traceId, ...u.keys(), ...d.keys()]);
    }
    const edgeSvg = edges.filter((r) => rowPos.has(r.source) && rowPos.has(r.target)).sort((x, y) => (lit ? (lit.has(x.source) && lit.has(x.target)) - (lit.has(y.source) && lit.has(y.target)) : 0)).map((r) => {
      const s = rowPos.get(r.source), t = rowPos.get(r.target);
      const x1 = s.x + TW, x2 = t.x - 5, mx = (x1 + x2) / 2;
      const hl = colTable.get(r.source) === focusId || colTable.get(r.target) === focusId;
      const kind = r.transform && r.transform !== 'direct' ? ` (${r.transform})` : '';
      const tr = lit ? (lit.has(r.source) && lit.has(r.target) ? ' trace' : ' dim') : hl ? ' hl' : '';
      return `<path class="cl-edge${tr}${r.transform && r.transform !== 'direct' ? ' derived' : ''}" d="M${x1} ${s.y} C${mx} ${s.y} ${mx} ${t.y} ${x2} ${t.y}"><title>${esc((A(r.source) || {}).name)} → ${esc((A(r.target) || {}).name)}${kind}${r.expr ? '\n' + esc(r.expr) : ''}</title></path>`;
    }).join('');
    const trunc = (x, n) => (x.length > n ? x.slice(0, n - 1) + '…' : x);
    const boxes = [...pos.entries()].map(([id, p]) => {
      const t = A(id);
      return `<g class="cl-table${id === focusId ? ' focus' : ''}" transform="translate(${p.x},${p.y})"><rect class="box" width="${TW}" height="${p.h}" rx="8"/><rect width="${TW}" height="${HD - 6}" rx="8" class="hd"/>
        <g data-act="lin-go" data-id="${id}" style="cursor:pointer"><title>${esc(t.name)}</title><text x="12" y="19" font-weight="600">${esc(trunc(t.name, 30))}</text></g>
        ${p.cols.map((c, i) => `<g class="cl-col${lit ? (lit.has(c.id) ? ' on' : ' dim') : ''}${c.id === traceId ? ' me' : ''}" data-act="col-trace" data-id="${esc(c.id === traceId ? '' : c.id)}" transform="translate(0,${HD + i * RH})"><title>${esc(c.name)}${c.attrs['Data type'] ? ' · ' + esc(c.attrs['Data type']) : ''}</title><rect width="${TW}" height="${RH}" class="hit"/><circle cx="12" cy="${RH / 2}" r="3" fill="${sensitive(c) ? 'var(--bad)' : TYPE_META.Column.color}"/><text x="22" y="${RH / 2 + 4}">${esc(trunc(c.name.split('.').pop(), 24))}</text><text x="${TW - 10}" y="${RH / 2 + 4}" text-anchor="end" class="ty">${esc(String(c.attrs['Data type'] || '').toLowerCase().slice(0, 12))}</text></g>`).join('')}</g>`;
    }).join('');
    return { svg: `<svg width="${W}" height="${H + PD}" viewBox="0 0 ${W} ${H + PD}" role="img" aria-label="Column lineage graph">${edgeSvg}${boxes}</svg>`, tables: pos.size, edges: edges.length, traceUp: tUp, traceDown: tDown };
  }

  /* ---- email and Slack alerts (server only) ---- */
  const ALERT = { status: null, dests: [], deliveries: [] };
  const ALERT_KINDS = [
    ['approval', 'Approvals waiting for me'], ['incident', 'Incidents on things I own or steward'], ['assignment', 'Tasks assigned to me'],
    ['mention', 'Mentions'], ['overdue', 'Overdue reminders'], ['outcome', 'Outcomes of my requests'],
    ['comment', 'Comments on things I follow'], ['announcement', 'Announcements on things I follow'], ['schema', 'Schema changes'], ['activity', 'Other activity'],
  ];
  const ALERT_EVENTS = [['incident', 'Incidents'], ['approval', 'Review requests'], ['outcome', 'Approvals, rejections and certifications'], ['schema', 'Schema changes'], ['announcement', 'Announcements'], ['access', 'Data access requests and decisions']];
  const ALERT_EVENT_LABEL = Object.fromEntries(ALERT_EVENTS);
  const PREVIEW_NOTE = 'Email is in preview mode: messages are saved, not sent. Set CAIRN_SMTP_HOST to send real email (see docs/DEPLOY.md).';

  const alertPrefsHtml = (p) => `<h4 style="margin:18px 0 4px">Email alerts</h4>
    <p class="faint small" style="margin:0 0 8px">Cairn emails ${esc(API.me.email)}${ALERT.status && ALERT.status.email.mode === 'file' ? '. Email is in preview mode, so messages are saved but not sent' : ''}.</p>
    <div class="row"><div class="grow"><b>Send me</b><div class="faint small">A daily summary arrives at ${String(ALERT.status ? ALERT.status.digestHourUtc : 8).padStart(2, '0')}:00 UTC.</div></div>
      <select class="inp sm" data-act-change="alert-prefs" name="mode">${opts([['immediate', 'Alerts immediately'], ['digest', 'A daily summary'], ['off', 'No email']], p.mode)}</select></div>
    <div class="alert-kinds${p.mode === 'off' ? ' off' : ''}">${ALERT_KINDS.map(([k, l]) => `<label class="chk"><input type="checkbox" data-act-change="alert-prefs" data-kind="${k}" ${p.kinds[k] ? 'checked' : ''} ${p.mode === 'off' ? 'disabled' : ''}> ${esc(l)}</label>`).join('')}</div>
    <div class="actions" style="margin-top:10px"><button class="btn sm" data-act="alert-test-email">Send test email</button></div>`;
  function loadAlertPrefs() {
    const el = $('#alertPrefs'); if (!el) return;
    Promise.all([api('GET', '/api/alerts/prefs'), api('GET', '/api/alerts/status')]).then(([r, st]) => {
      ALERT.status = st;
      const box = $('#alertPrefs'); if (box) box.innerHTML = alertPrefsHtml(r.prefs);
    }).catch((e) => { el.innerHTML = empty(e.message); });
  }

  const slackCardHtml = () => `<section class="card" style="margin-top:16px"><div class="card-h"><h2>Slack alerts</h2><button class="btn sm" data-act="slack-add">+ Add Slack channel</button></div>
      <p class="faint small" style="margin-top:-4px">Post incidents, review requests and other events to a Slack channel. Each channel picks what it hears about.</p>
      <div id="slackList"><div class="empty">Loading…</div></div>
      <h4 style="margin-top:16px">Recent deliveries</h4><div id="alertNotice"></div><div id="deliveryList"><div class="empty">Loading…</div></div></section>`;
  const slackRowHtml = (d) => `<div class="row${d.active ? '' : ' off'}"><div class="grow" style="min-width:0"><b>${esc(d.name)}</b>
      <div class="faint small ellipsis"><code>${esc(d.url)}</code>${d.last ? ` · last message ${d.last.status === 'sent' ? 'sent' : d.last.status === 'failed' ? 'failed' : 'queued'} ${ago(d.last.at)}` : ''}</div>
      <div class="chips" style="margin-top:4px">${d.events.map((e) => `<span class="chip">${esc(ALERT_EVENT_LABEL[e] || e)}</span>`).join('')}${d.events.includes('incident') && d.min_severity !== 'Low' ? `<span class="chip">${esc(d.min_severity)} and above</span>` : ''}</div></div>
      <label class="chk small"><input type="checkbox" data-act-change="slack-active" data-id="${esc(d.id)}" ${d.active ? 'checked' : ''}> On</label>
      <button class="btn sm ghost" data-act="slack-test" data-id="${esc(d.id)}">Send test</button><button class="btn sm ghost" data-act="slack-edit" data-id="${esc(d.id)}">Edit</button><button class="btn sm ghost danger" data-act="slack-del" data-id="${esc(d.id)}">Remove</button></div>`;
  function deliveriesHtml(list) {
    return list.map((x) => {
      const cls = x.status === 'sent' ? 'ok' : x.status === 'failed' ? 'bad' : 'grey', label = x.status === 'pending' ? (x.attempts ? 'Retrying' : 'Queued') : x.status === 'sent' ? 'Sent' : 'Failed';
      const subj = x.preview ? `<button class="linkish" data-act="mail-preview" data-id="${esc(x.id)}">${esc(x.subject)}</button>` : esc(x.subject);
      return `<div class="row"><span class="chip delivery-ch">${x.channel === 'slack' ? 'Slack' : 'Email'}</span><div class="grow" style="min-width:0"><div class="ellipsis">${subj}</div>
        <div class="faint small ellipsis">${esc(x.target || '')} · ${ago(x.sent_at || x.created_at)}${x.last_error ? ` · <span class="bad">${esc(x.last_error)}</span>` : ''}</div></div>${pill(label, cls)}</div>`;
    }).join('') || empty('Nothing sent yet.');
  }
  function loadAlertAdmin() {
    if (!can('admin')) return;
    Promise.all([api('GET', '/api/alerts/destinations'), api('GET', '/api/alerts/deliveries?limit=30'), api('GET', '/api/alerts/status')]).then(([d, dl, st]) => {
      ALERT.dests = d.destinations; ALERT.status = st;
      const sl = $('#slackList'); if (sl) sl.innerHTML = d.destinations.map(slackRowHtml).join('') || empty('No Slack channels yet.');
      const dv = $('#deliveryList'); if (dv) dv.innerHTML = deliveriesHtml(dl.deliveries);
      const nt = $('#alertNotice'); if (nt) nt.innerHTML = st.email.mode === 'file' ? `<div class="notice small"><div class="grow">${esc(PREVIEW_NOTE)} Click an email below to read it.</div></div>` : '';
      const sec = $('#slackList'); if (sec) applyGates(sec);
    }).catch((e) => toast(e.message));
  }
  function slackForm(d) {
    const ev = d ? d.events : ['incident', 'approval'];
    openModal(`<form data-form="slack" ${d ? `data-id="${esc(d.id)}"` : ''} class="mform"><h2>${d ? 'Edit Slack channel' : 'Add Slack channel'}</h2>
      <label>Name<input name="name" required maxlength="80" value="${esc(d ? d.name : '')}" placeholder="e.g. #data-incidents"></label>
      <label>Webhook URL<input name="url" type="text" autocomplete="off" ${d ? '' : 'required'} placeholder="${d ? esc(d.url) + ' (leave blank to keep)' : 'https://hooks.slack.com/services/…'}"><span class="faint small">In Slack: Apps → Incoming Webhooks → Add to a channel, then paste the URL here.</span></label>
      <fieldset class="mchoice"><legend>Send to this channel</legend>${ALERT_EVENTS.map(([k, l]) => `<label class="chk"><input type="checkbox" name="events" value="${k}" ${ev.includes(k) ? 'checked' : ''}> ${esc(l)}</label>`).join('')}</fieldset>
      <label>Minimum severity for incidents<select name="min_severity">${opts([['Low', 'Low and above'], ['Medium', 'Medium and above'], ['High', 'High and above'], ['Critical', 'Critical only']], d ? d.min_severity : 'Low')}</select></label>
      ${mActions(d ? 'Save channel' : 'Add Slack channel')}</form>`);
  }
  function showResult(r, okText) {
    toast(r.ok ? okText : `Couldn’t send: ${r.error || 'unknown error'}`);
    loadAlertAdmin();
  }
  const ALERT_ACTIONS = {
    'slack-add': () => slackForm(null),
    'slack-edit': (el) => slackForm(ALERT.dests.find((d) => d.id === el.dataset.id)),
    'slack-test': (el) => { toast('Sending a test message…'); api('POST', '/api/alerts/test', { channel: 'slack', id: el.dataset.id }).then((r) => showResult(r, 'Test message sent to Slack')).catch((e) => toast(e.message)); },
    'slack-del': (el) => {
      const d = ALERT.dests.find((x) => x.id === el.dataset.id);
      if (!confirm(`Remove the Slack channel “${d.name}”? Cairn stops posting to it.`)) return;
      api('DELETE', '/api/alerts/destinations/' + d.id, {}).then(() => { toast('Slack channel removed'); loadAlertAdmin(); }).catch((e) => toast(e.message));
    },
    'alert-test-email': () => { toast('Sending a test email…'); api('POST', '/api/alerts/test', { channel: 'email' }).then((r) => showResult(r, r.mode === 'file' ? 'Test email saved in preview mode' : `Test email sent to ${API.me.email}`)).catch((e) => toast(e.message)); },
    'mail-preview': (el) => api('GET', '/api/alerts/mail/' + el.dataset.id).then((m) => openModal(`<div class="mform"><h2>${esc(m.subject)}</h2>
      <dl class="kv" style="grid-template-columns:60px 1fr;margin:0"><dt>To</dt><dd>${esc(m.to)}</dd><dt>From</dt><dd>${esc(m.from)}</dd></dl><pre class="mail-pre">${esc(m.text)}</pre>
      <div class="m-actions"><button type="button" class="btn primary" data-act="close-modal">Close</button></div></div>`)).catch((e) => toast(e.message)),
  };
  const ALERT_CHANGE_ACTIONS = {
    'alert-prefs': (t) => {
      const box = $('#alertPrefs'), kinds = {};
      box.querySelectorAll('input[data-kind]').forEach((i) => { kinds[i.dataset.kind] = i.checked; });
      api('POST', '/api/alerts/prefs', { mode: box.querySelector('select[name=mode]').value, kinds }).then((r) => { toast('Alert settings saved'); box.innerHTML = alertPrefsHtml(r.prefs); }).catch((e) => { toast(e.message); loadAlertPrefs(); });
    },
    'slack-active': (t) => {
      const d = ALERT.dests.find((x) => x.id === t.dataset.id);
      api('POST', '/api/alerts/destinations', { id: d.id, name: d.name, events: d.events, min_severity: d.min_severity, active: t.checked }).then(() => { toast(t.checked ? 'Channel turned on' : 'Channel turned off'); loadAlertAdmin(); }).catch((e) => { toast(e.message); loadAlertAdmin(); });
    },
  };
  const ALERT_FORMS = {
    slack(f) {
      const fd = new FormData(f);
      api('POST', '/api/alerts/destinations', { id: f.dataset.id || undefined, name: fd.get('name'), url: fd.get('url') || undefined, events: fd.getAll('events'), min_severity: fd.get('min_severity'), active: true })
        .then(() => { closeModal(); toast(f.dataset.id ? 'Slack channel saved' : 'Slack channel added'); loadAlertAdmin(); }).catch((e) => toast(e.message));
    },
  };

  /* ---- Ask Cairn: the front door ---- */
  // The first page people see. One box that both searches the catalog (as you type) and asks
  // questions (on Enter), a few suggestions picked for whoever is signed in, and a slim strip of
  // what needs attention. Asking turns the page into a conversation; New conversation clears it.
  const ASK = { items: [], auto: '', context: null, sel: -1, hits: [], seq: 0 };
  const firstName = () => esc((me().name || '').split(' ')[0]);
  function greeting() { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'; }
  function frontSuggestions() {
    const mine = db.tasks.filter((t) => t.status === 'Open' && t.assignee === db.currentUser);
    const watched = new Set(db.assets.filter((a) => (a.followers || []).includes(db.currentUser) || a.owner === db.currentUser || a.steward === db.currentUser).map((a) => a.id));
    const failing = db.rules.filter((r) => r.results.length && !rulePass(r) && A(r.assetId));
    const fail = failing.find((r) => watched.has(r.assetId)) || failing[0];
    const byName = (n) => db.assets.find((a) => a.name === n);
    const out = [];
    if (mine.length) out.push(['tasks', `${mine.length} task${mine.length === 1 ? '' : 's'} waiting for you`, 'What’s waiting for me?']);
    if (fail) out.push(['quality', `“${fail.name}” is failing: what’s affected?`, `What breaks if ${A(fail.assetId).name} changes?`]);
    if (watched.size) out.push(['history', 'What changed in assets I follow?', 'What changed this week?']);
    const found = detectedUnclassified().length;
    if (found && can('editor')) out.push(['policies', `${found} column${found === 1 ? '' : 's'} look like personal data`, 'Which personal data has no policy?']);
    else if (can('steward')) out.push(['policies', 'Which personal data has no policy?', 'Which personal data has no policy?']);
    const rev = byName('marts.revenue_monthly.net_revenue');
    if (rev) out.push(['lineage', 'Where does monthly revenue come from?', `Where does ${rev.name} come from?`]);
    out.push(['search', 'Show me customer tables', 'Show me customer tables']);
    return out.slice(0, 4);
  }
  function attentionStrip() {
    const mine = db.tasks.filter((t) => t.status === 'Open' && t.assignee === db.currentUser);
    const soon = mine.filter((t) => t.dueAt && (new Date(t.dueAt) - Date.now()) / 864e5 <= 1).length;
    const failing = db.rules.filter((r) => r.results.length && !rulePass(r)).length;
    const anns = activeAnnouncements().length;
    const tile = (href, label, val, sub, cls) => `<a class="front-tile" href="${href}"><span class="lbl">${label}</span><span class="val ${cls || ''}">${val}${sub ? ` <span class="sub ${cls || ''}">${sub}</span>` : ''}</span></a>`;
    return tile('#/tasks', 'Your tasks', mine.length, soon ? `${soon} due soon` : '', soon ? 'warn' : '')
      + tile('#/quality', 'Failing checks', failing, '', failing ? 'bad' : 'ok')
      + tile('#/overview', 'Announcements', anns, '', '');
  }
  function askBox(q, big) {
    return `<form data-form="ask" class="askbox${big ? ' big' : ''}" autocomplete="off"><div class="askbox-in">
      <input id="askq" name="q" maxlength="500" placeholder="${big ? 'Ask anything, or search by name' : 'Ask a follow-up, or search by name'}" value="${esc(q && q.get('q') && !ASK.items.length ? q.get('q') : '')}" aria-label="Ask Cairn or search">
      <button class="askbox-go" aria-label="Ask">${ic('send')}</button></div>
      <div id="askSuggest" class="suggest ask-suggest hidden"></div>
      ${big ? '<div class="askbox-hint">Type a name to jump to it · ask a question and press Enter</div>' : ''}</form>`;
  }
  function vFront(q) {
    if (!ASK.items.length) {
      return `${aurora()}<div class="front"><div class="front-hero">
        <div class="front-mark">${cairnMark(88)}</div>
        <h1 class="front-greet">${greeting()}, <span class="front-name">${firstName()}</span></h1>
        <p class="sub">What do you want to know about your data?</p>
        ${askBox(q, true)}
        <div class="front-chips">${frontSuggestions().map(([icn, label, question]) => `<button class="front-chip" data-act="ask-chip" data-q="${esc(question)}">${ic(icn)}<span>${esc(label)}</span></button>`).join('')}</div>
        <div class="front-strip">${attentionStrip()}</div>
        <a class="front-link" href="#/overview">See the workspace overview →</a></div></div>`;
    }
    return `${aurora()}<div class="front convo"><div class="convo-head"><h1 class="convo-title">Ask Cairn</h1><span class="grow"></span><a class="btn sm ghost" href="#/overview">Overview</a><button class="btn sm" data-act="ask-new">New conversation</button></div>
      <div id="askOut">${ASK.items.map(askCard).join('')}</div>
      <div class="convo-box">${askBox(q, false)}</div></div>`;
  }
  const vAsk = vFront;
  function mdLite(t) {
    return esc(t).split(/\n{2,}/).map((block) => {
      const lines = block.split('\n');
      const inline = (x) => x.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code>$1</code>');
      if (lines.every((l) => /^\s*[-•]\s/.test(l))) return `<ul>${lines.map((l) => `<li>${inline(l.replace(/^\s*[-•]\s/, ''))}</li>`).join('')}</ul>`;
      const first = lines.findIndex((l) => /^\s*[-•]\s/.test(l));
      if (first > 0 && lines.slice(first).every((l) => /^\s*[-•]\s/.test(l))) return `<p>${inline(lines.slice(0, first).join(' '))}</p><ul>${lines.slice(first).map((l) => `<li>${inline(l.replace(/^\s*[-•]\s/, ''))}</li>`).join('')}</ul>`;
      return `<p>${inline(lines.join('<br>'))}</p>`;
    }).join('');
  }
  /* a task inside an answer, with the buttons to act on it right there */
  function askTaskRow(t) {
    const a = A(t.assetId);
    let acts = '';
    if (t.status !== 'Open') acts = pill(t.resolution || 'Done', t.resolution === 'Rejected' || t.resolution === 'Declined' ? 'bad' : 'ok');
    else if (t.type === 'Issue') acts = `<a class="btn sm" href="#/quality?tab=incidents">Open incident</a>`;
    else if (!canDecide(t)) acts = `<span class="faint small">Waiting on ${esc(uname(t.assignee))}</span>`;
    else if (t.type === 'Suggestion') acts = `<button class="btn sm" data-act="task" data-op="decline" data-id="${esc(t.id)}">Decline</button><button class="btn sm primary" data-act="task" data-op="accept" data-id="${esc(t.id)}">Accept</button>`;
    else if (t.run) acts = `<button class="btn sm" data-act="wf-decide" data-op="reject" data-id="${esc(t.id)}">${t.type === 'Access' ? 'Deny' : 'Reject'}</button><button class="btn sm primary" data-act="wf-decide" data-op="approve" data-id="${esc(t.id)}">Approve</button>`;
    else acts = `<button class="btn sm" data-act="task" data-op="reject" data-id="${esc(t.id)}">Reject</button><button class="btn sm primary" data-act="task" data-op="approve" data-id="${esc(t.id)}">Approve</button>`;
    return `<div class="row ask-task"><span class="pill ${TASK_CLS[t.type] || 'info'}">${esc(TASK_LABEL[t.type] || t.type)}</span><div class="grow" style="min-width:0"><div class="ellipsis" style="font-weight:500">${esc(t.title)}</div><div class="faint small">${a ? alink(a) : ''} ${dueLabel(t)}</div></div><div class="actions">${acts}</div></div>`;
  }
  function askCard(it) {
    const r = it.res;
    const qline = `<div class="ask-q"><span class="ask-you">${esc(it.q)}</span></div>`;
    if (!r) return `<section class="ask-a">${qline}<div class="ask-body"><div class="faint">${it.err ? esc(it.err) : '<span class="dots">Thinking</span>'}</div></div></section>`;
    const a = A(r.asset), f = r.facts || {};
    const seen = new Set();
    const imp = (f.results || f.impacted || f.upstream || []).map((x) => ({ ...x, a: A(x.id) })).filter((x) => x.a && !seen.has(x.id) && seen.add(x.id));
    const impTitle = f.results ? (r.intent === 'access' ? 'Asset' : 'Results') : r.intent === 'changes' ? 'Changed' : f.upstream ? 'Upstream' : r.intent === 'privacy' ? (a ? 'Personal data involved' : 'Needs attention') : r.intent === 'quality' && !a ? 'Failing' : 'Downstream';
    const people = (f.people || []).filter((p) => U(p.id));
    const tasks = (f.tasks || []).map((id) => db.tasks.find((t) => t.id === id)).filter(Boolean);
    return `<section class="ask-a">${qline}<div class="ask-body">
      <div class="ask-meta">${r.intentLabel ? `<span class="pill grey">${esc(r.intentLabel)}</span>` : ''}${f.risk ? `<span class="pill ${f.risk === 'High' ? 'bad' : f.risk === 'Medium' ? 'warn' : 'ok'}">${esc(f.risk)} risk</span>` : ''}</div>
      <div class="md">${mdLite(r.answer)}</div>
      ${tasks.length ? `<div class="ask-tasks">${tasks.map(askTaskRow).join('')}</div>` : ''}
      ${a || imp.length ? `<div class="ask-facts${f.contracts && f.contracts.length || people.length ? '' : ' one'}">${imp.length ? `<div><h4>${impTitle} (${imp.length})</h4>${imp.slice(0, 10).map((x) => `<div class="row">${alink(x.a)}<span class="grow"></span>${tierBadge(x.a.tier)}${x.a.classifications.filter((c) => c === 'PII' || c === 'Sensitive').map(chip).join('')}${x.hops ? `<span class="faint small">${x.hops} hop${x.hops > 1 ? 's' : ''}</span>` : ''}</div>`).join('')}${imp.length > 10 ? `<div class="faint small">+ ${imp.length - 10} more</div>` : ''}</div>` : ''}
        ${(f.contracts || []).length || people.length ? `<div>${(f.contracts || []).length ? `<h4>Data contracts</h4>${f.contracts.map((c) => `<div class="row">${alink(A(c.id))}<span class="grow"></span><span class="pill ${c.effect === 'breach' ? 'bad' : 'warn'}">${c.effect === 'breach' ? 'Would breach' : 'At risk'}</span></div>`).join('')}` : ''}
        ${people.length ? `<h4 style="margin-top:10px">People to tell</h4>${people.slice(0, 6).map((p) => `<div class="row">${person(p.id, true)}<span class="grow"></span><span class="faint small">${esc(p.roles.join(', '))}</span></div>`).join('')}` : ''}</div>` : ''}</div>` : ''}
      <div class="ask-foot"><span class="faint small">${r.source === 'cairn' ? 'Answered by Cairn from catalog facts' : r.source === 'local' ? 'Catalog search in this browser' : `Written by Claude (${esc(r.source)}) from catalog facts`}</span>
        <span class="actions">${a ? `${alink(a)}<a class="btn sm" href="#/asset/${esc(a.id)}/lineage${a.type === 'Table' ? '?view=columns' : ''}">Open lineage</a>${f.counts && f.counts.impacted ? `<button class="btn sm" data-act="announce" data-id="${esc(a.id)}" data-kind="Change">${ic('megaphone')} Announce a change</button>` : ''}` : r.intent === 'privacy' ? '<a class="btn sm" href="#/policies">Open Policies & Privacy</a>' : r.intent === 'quality' ? '<a class="btn sm" href="#/quality">Open Data Quality</a>' : r.intent === 'tasks' ? '<a class="btn sm" href="#/tasks">Open Tasks</a>' : ''}</span></div></div></section>`;
  }
  function paintConversation(scroll) {
    if (!$('#askOut')) { render(); }
    const out = $('#askOut');
    if (!out) return;
    out.innerHTML = ASK.items.map(askCard).join('');
    applyGates(out);
    if (scroll) { const last = out.lastElementChild; if (last) last.scrollIntoView({ block: 'start', behavior: 'smooth' }); }
  }
  async function ask(question, assetId) {
    question = (question || '').trim();
    if (!question) return;
    const it = { q: question };
    ASK.items.push(it);
    if (ASK.items.length > 20) ASK.items.shift();
    hideAskSuggest();
    if (parseHash().parts[0] !== 'home' && parseHash().parts[0] !== 'ask') go('#/home'); else paintConversation(true);
    if (!API.on) {
      const hits = db.assets.filter((a) => matchText(a, question.replace(/^(show( me)?|find|list|search( for)?)\s+/i, ''))).slice(0, 12);
      it.res = { intent: 'find', intentLabel: 'Search', source: 'local', answer: `Answering questions needs the Cairn server (\`python3 server/server.py\`). ${hits.length ? `Here’s what matches in the catalog:` : 'Nothing in the catalog matches those words.'}`, facts: { results: hits.map((a) => ({ id: a.id })) } };
    } else {
      try { it.res = await api('POST', '/api/assistant', { question, assetId, contextAsset: ASK.context || undefined }); } catch (e) { it.err = e.message; }
      if (it.res && it.res.asset) ASK.context = it.res.asset;
    }
    paintConversation(true);
    const box = $('#askq'); if (box) box.focus();
  }
  function autoAsk(q) {
    const question = q.get('q'), key = q.toString();
    if (!question || ASK.auto === key) return;
    ASK.auto = key;
    ask(question, q.get('asset') || undefined);
  }

  /* type-ahead: matching assets appear under the box; Enter on one opens it, plain Enter asks */
  function hideAskSuggest() { const s = $('#askSuggest'); if (s) s.classList.add('hidden'); ASK.sel = -1; ASK.hits = []; }
  function showAskSuggest(text) {
    const s = $('#askSuggest');
    if (!s) return;
    const t = text.trim();
    if (t.length < 2 || /\?$/.test(t) || t.split(/\s+/).length > 5) { hideAskSuggest(); return; }
    const mine = ++ASK.seq;
    const draw = (hits) => {
      if (mine !== ASK.seq) return;
      ASK.hits = hits.slice(0, 5); ASK.sel = -1;
      if (!ASK.hits.length) { s.classList.add('hidden'); return; }
      s.innerHTML = ASK.hits.map((a, i) => `<a href="#/asset/${esc(a.id)}" data-i="${i}">${typeBadge(a.type)}<span class="ellipsis">${esc(a.name)}</span><span class="sub">${esc((D(a.domainId) || {}).name || '')}</span></a>`).join('')
        + `<div class="ask-sugg-foot faint small">Press Enter to ask “${esc(t)}”</div>`;
      s.classList.remove('hidden');
    };
    if (!API.on) { draw(db.assets.filter((a) => matchText(a, t))); return; }
    clearTimeout(showAskSuggest._t);
    showAskSuggest._t = setTimeout(() => api('GET', '/api/search?limit=8&q=' + encodeURIComponent(t)).then((r) => draw(r.hits.map((h) => A(h.id)).filter(Boolean))).catch(() => {}), 120);
  }
  document.addEventListener('input', (e) => { if (e.target.id === 'askq') showAskSuggest(e.target.value); });
  document.addEventListener('keydown', (e) => {
    if (e.target.id !== 'askq') return;
    const s = $('#askSuggest'), items = s ? [...s.querySelectorAll('a')] : [];
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && items.length) {
      e.preventDefault();
      if (e.key === 'ArrowDown') ASK.sel = ASK.sel + 1 >= items.length ? -1 : ASK.sel + 1;
      else ASK.sel = ASK.sel - 1 < -1 ? items.length - 1 : ASK.sel - 1;
      items.forEach((it, i) => it.classList.toggle('hl', i === ASK.sel));
    } else if (e.key === 'Enter' && ASK.sel >= 0 && items[ASK.sel]) {
      e.preventDefault(); const h = items[ASK.sel].getAttribute('href'); hideAskSuggest(); go(h);
    } else if (e.key === 'Escape') hideAskSuggest();
  });
  document.addEventListener('focusout', (e) => { if (e.target.id === 'askq') setTimeout(hideAskSuggest, 180); });

  /* ---- actions & forms used only with the server ---- */
  const SERVER_ACTIONS = {
    ...ALERT_ACTIONS,
    logout: () => api('POST', '/api/logout', {}).finally(() => { location.hash = ''; location.reload(); }),
    'change-pw': () => openModal(`<form data-form="mypw" class="mform"><h2>Change your password</h2><label>Current password<input name="current" type="password" autocomplete="current-password" required></label><label>New password<input name="password" type="password" minlength="10" autocomplete="new-password" required><span class="faint small">At least 10 characters. Other devices will be signed out.</span></label>${mActions('Change password')}</form>`),
    'ask-chip': (el) => ask(el.dataset.q),
    'ask-about': (el) => { const a = A(el.dataset.id); go(`#/home?asset=${a.id}&q=${encodeURIComponent(`What breaks if I change ${a.name}?`)}`); },
    'ask-new': () => { ASK.items = []; ASK.context = null; ASK.auto = ''; history.replaceState(null, '', '#/home'); render(); const b = $('#askq'); if (b) b.focus(); },
    'src-add': () => sourceForm(null),
    'src-edit': (el) => sourceForm(SRC.list.find((c) => c.id === el.dataset.id)),
    'src-del': (el) => { const c = SRC.list.find((x) => x.id === el.dataset.id); if (!confirm(`Remove the source “${c.name}”? Its assets stay in the catalog.`)) return; api('DELETE', '/api/connections/' + c.id, {}).then(() => { toast('Source removed'); loadSources(); }).catch((e) => toast(e.message)); },
    'src-scan': (el) => scanSource(el.dataset.id),
    'src-test': (el) => api('POST', `/api/connections/${el.dataset.id}/test`, {}).then((r) => toast(r.ok ? `Connected · ${r.tables} tables or views found` : `Couldn’t connect: ${r.error}`)).catch((e) => toast(e.message)),
    'src-badload': (el) => {
      if (!confirm('Rebuild the demo warehouse with 45% of sales rows missing and the region column a third empty? Run the demo pipeline afterwards to put it right.')) return;
      toast('Loading bad data into the demo warehouse…');
      api('POST', '/api/demo/pipeline', { bad: true }).then((r) => refreshNow().then(() => { const n = (r.scan || {}).anomalies || 0; toast(n ? `Bad load scanned: ${n} anomal${n === 1 ? 'y' : 'ies'} detected and incidents opened` : 'Bad load scanned, but nothing looked unusual'); loadSources(); })).catch((e) => toast(e.message));
    },
    'classify-all': () => {
      const list = detectedUnclassified();
      if (!confirm(`Classify ${list.length} columns as the data they appear to hold?`)) return;
      list.forEach(([a, d]) => { const before = a.classifications.slice(); a.classifications.push(d.suggest); recordVersion(a, [{ field: 'classifications', from: before, to: a.classifications.slice() }]); a.updatedAt = now(); log(a, 'classified', `${d.suggest} (detected ${d.type.toLowerCase()})`); });
      save(); toast(`Classified ${list.length} columns`); render();
    },
    'src-pipeline': (el) => {
      toast('Rebuilding the demo warehouse from its SQL models…');
      api('POST', '/api/demo/pipeline', {}).then((r) => refreshNow().then(() => { toast(`Rebuilt ${r.built.length} tables and rescanned. Freshness is now current.`); loadSources(); })).catch((e) => toast(e.message));
    },
    'test-check': (el) => {
      const f = el.closest('form'), out = f.querySelector('.ck-result'), check = readCheck(f);
      if (!check) return;
      out.textContent = 'Running…'; out.className = 'ck-result small faint';
      runSync().then(() => api('POST', '/api/quality/preview', { assetId: el.dataset.id, check })).then((r) => {
        const thr = parseFloat(f.threshold.value) || 98;
        out.className = 'ck-result small ' + (r.pass >= thr ? 'ok' : 'bad');
        out.textContent = `${r.pass.toFixed(2)}% · ${r.detail}${r.pass >= thr ? ' — would pass' : ' — would fail'}${r.samples && r.samples.length ? ` · e.g. ${r.samples.slice(0, 4).join(', ')}` : r.samplesWithheld ? ' · examples withheld (sensitive)' : ''}`;
      }).catch((e) => { out.className = 'ck-result small bad'; out.textContent = e.message; });
    },
    'add-account': () => {
      const have = new Set(ACC.list.map((x) => x.user_id)), free = db.users.filter((u) => !have.has(u.id));
      if (!free.length) { toast('Everyone already has a sign-in. Add a person first.'); return; }
      openModal(`<form data-form="account" class="mform"><h2>Add a sign-in</h2><label>Person<select name="user">${opts(free.map((u) => [u.id, `${u.name} · ${u.role}`]))}</select></label>
        <div class="row2"><label>Email<input name="email" type="email" required autocomplete="off"></label><label>Role<select name="role">${opts([['viewer', 'Viewer'], ['editor', 'Editor'], ['steward', 'Steward'], ['admin', 'Admin']], 'viewer')}</select></label></div>
        <label>Temporary password<input name="password" type="password" minlength="10" required autocomplete="new-password"><span class="faint small">At least 10 characters. Share it with the person privately.</span></label>${mActions('Create sign-in')}</form>`);
    },
    'backup-now': () => { toast('Backing up…'); api('POST', '/api/backups', {}).then((r) => { const el = $('#backupList'); if (el) el.innerHTML = backupsHtml(r); toast(`Backed up to ${r.backups[0].file}`); }).catch((e) => toast(e.message)); },
    'token-new': () => openModal(`<form data-form="token" class="mform"><h2>New API token</h2><label>What will use it?<input name="name" required maxlength="80" placeholder="e.g. nightly dbt sync"></label><p class="faint small" style="margin:0">The token acts as you, with your ${esc(API.me.roleLabel)} role. You’ll see it once; store it like a password.</p>${mActions('Create token')}</form>`),
    'token-revoke': (el) => { if (!confirm('Revoke this token? Anything using it stops working immediately.')) return; api('DELETE', '/api/tokens/' + el.dataset.id, {}).then(() => { toast('Token revoked'); loadTokens(); }).catch((e) => toast(e.message)); },
    'token-copy': (el) => { const t = $('#newToken'); navigator.clipboard.writeText(t.value).then(() => toast('Copied'), () => { t.select(); toast('Press Ctrl/⌘+C to copy'); }); },
    'col-trace': (el) => { const { parts, q } = parseHash(); if (el.dataset.id) q.set('col', el.dataset.id); else q.delete('col'); go('#/' + parts.map(encodeURIComponent).join('/') + '?' + q.toString()); },
    'acct-pw': (el) => openModal(`<form data-form="acctpw" data-id="${esc(el.dataset.id)}" class="mform"><h2>Reset password</h2><label>New password<input name="password" type="password" minlength="10" required autocomplete="new-password"></label><p class="faint small" style="margin:0">Their current sessions are signed out.</p>${mActions('Reset password')}</form>`),
    'acct-active': (el) => {
      const x = ACC.list.find((a) => a.id === el.dataset.id);
      if (x.active && !confirm(`Disable ${x.email}? They are signed out immediately.`)) return;
      api('POST', '/api/accounts/' + x.id, { active: !x.active }).then(() => { toast(x.active ? 'Sign-in disabled' : 'Sign-in enabled'); loadSettingsExtras(); }).catch((e) => toast(e.message));
    },
  };
  const SERVER_CHANGE_ACTIONS = {
    ...ALERT_CHANGE_ACTIONS,
    'acct-role': (t) => api('POST', '/api/accounts/' + t.dataset.id, { role: t.value }).then(() => { toast('Role updated'); loadSettingsExtras(); }).catch((e) => { toast(e.message); loadSettingsExtras(); }),
  };
  const SERVER_FORMS = {
    login(f) {
      const btn = f.querySelector('button'), err = f.querySelector('.login-err');
      btn.disabled = true; err.textContent = '';
      api('POST', '/api/login', { email: f.email.value, password: f.password.value })
        .then(() => location.reload())
        .catch((e) => { err.textContent = e.message; btn.disabled = false; f.password.value = ''; f.password.focus(); });
    },
    ask(f) { const v = f.q.value.trim(); if (v) { f.q.value = ''; ask(v); } },
    token(f) {
      api('POST', '/api/tokens', { name: f.name.value }).then((r) => {
        openModal(`<div class="mform"><h2>Copy your token now</h2><p class="muted" style="margin:0">This is the only time it’s shown. Send it in an <code>Authorization: Bearer</code> header.</p>
          <input class="inp mono" id="newToken" readonly value="${esc(r.token)}"><div class="m-actions"><button type="button" class="btn" data-act="token-copy">Copy</button><button type="button" class="btn primary" data-act="close-modal">Done</button></div></div>`);
        loadTokens();
      }).catch((e) => toast(e.message));
    },
    mypw(f) {
      api('POST', '/api/me/password', { current: f.current.value, password: f.password.value })
        .then(() => { API.me.demoPassword = false; closeModal(); renderServerUser(); toast('Password changed. Your other sessions were signed out.'); render(); })
        .catch((e) => toast(e.message));
    },
    source(f) {
      const fd = new FormData(f), cfg = {};
      ['path', 'databaseName', 'modelsDir', 'host', 'port', 'database', 'user', 'passwordEnv', 'schemas', 'schedule'].forEach((k) => { const v = String(fd.get(k) || '').trim(); if (v && !f.querySelector(`[name=${k}]`).closest('[hidden]')) cfg[k] = v; });
      api('POST', '/api/connections', { id: f.dataset.id || undefined, name: fd.get('name'), kind: fd.get('kind'), config: cfg })
        .then((r) => { closeModal(); toast('Source saved — scanning…'); return scanSource(r.connection.id); })
        .catch((e) => toast(e.message));
    },
    account(f) {
      const fd = new FormData(f);
      api('POST', '/api/accounts', { user: fd.get('user'), email: fd.get('email'), role: fd.get('role'), password: fd.get('password') })
        .then(() => { closeModal(); toast('Sign-in created'); loadSettingsExtras(); }).catch((e) => toast(e.message));
    },
    acctpw(f) {
      api('POST', '/api/accounts/' + f.dataset.id, { password: f.password.value }).then(() => api('GET', '/api/me')).then((m) => { API.me.demoPasswordAccounts = m.demoPasswordAccounts; closeModal(); toast('Password reset'); render(); }).catch((e) => toast(e.message));
    },
  };

  /* ---------------- views: settings ---------------- */
  function vSettings() {
    let start = 'home';
    try { start = localStorage.getItem('cairn-start') || 'home'; } catch (e) { /* storage unavailable */ }
    return `<div class="page-head"><div><h1>Settings</h1><p class="sub">People, roles and workspace data.</p></div></div>
      <section class="card" style="margin-bottom:16px"><div class="card-h"><h2>Your preferences</h2></div>
        <div class="row"><div class="grow"><b>Start page</b><div class="faint small">What you see when you open Cairn on this device.</div></div><select class="inp sm" data-act-change="start-page">${opts([['home', 'Ask: a single box to ask or search'], ['overview', 'Overview: workspace health and activity']], start)}</select></div>${API.on ? '<div id="alertPrefs"><div class="empty">Loading…</div></div>' : ''}</section>
      ${myAccessCard()}
      <div class="grid-2" style="margin-top:0">
        <section class="card"><div class="card-h"><h2>People</h2><button class="btn sm" data-act="add-user">+ Add person</button></div>
          ${db.users.map((u) => { const n = db.assets.filter((a) => a.steward === u.id).length, o = db.assets.filter((a) => a.owner === u.id).length; return `<div class="row">${avatar(u.id)}<div class="grow"><div style="font-weight:600">${esc(u.name)}${u.id === db.currentUser ? ' <span class="faint small">(you)</span>' : ''}</div><div class="faint small">${esc(u.role)}</div></div><span class="faint small">Owner of ${o} · Steward of ${n}</span></div>`; }).join('')}</section>
        <section class="card"><div class="card-h"><h2>Workspace data</h2></div>
          <p class="muted" style="margin-top:0">${API.on ? 'Stored on the Cairn server and shared by everyone who signs in. Every change is recorded in the audit log.' : 'All data is stored in this browser\'s local storage. Export a JSON snapshot to back it up or move it to another machine.'}</p>
          <div class="actions"><button class="btn" data-act="export-json">${ic('download')} Export JSON</button><button class="btn" data-act="import-json">Import JSON</button>${!API.on || API.me.demo ? '<button class="btn danger" data-act="reset">Reset demo data</button>' : ''}</div>
          <dl class="kv" style="margin-top:18px;grid-template-columns:150px 1fr"><dt>Assets</dt><dd>${db.assets.length}</dd><dt>Relations</dt><dd>${db.relations.length}</dd><dt>Data products</dt><dd>${db.products.length}</dd><dt>Quality rules</dt><dd>${db.rules.length}</dd><dt>Tasks & incidents</dt><dd>${db.tasks.length}</dd><dt>KPI snapshots</dt><dd>${db.snapshots.length}</dd><dt>Schema version</dt><dd>${db.version}</dd>${API.on ? `<dt>Server revision</dt><dd>${API.rev}</dd>` : ''}</dl></section>
      </div>${API.on ? settingsExtras() : ''}`;
  }
  const vNotFound = (msg) => `<div class="card" style="max-width:520px;margin:40px auto;text-align:center"><h1>Not found</h1><p class="muted">${esc(msg || 'That page does not exist.')}</p><a class="btn primary" href="#/home">Go home</a></div>`;

  /* ---------------- views: data model (asset types, relation types, workflows) ---------------- */
  function vModel(q) {
    const tab = q.get('tab') || 'types', admin = can('admin');
    const seg = (k, l, n) => `<a href="#/model${k === 'types' ? '' : '?tab=' + k}" class="${tab === k ? 'on' : ''}">${l} <span class="cnt">${n}</span></a>`;
    const add = { types: ['model-type', '+ New asset type'], relations: ['model-rel', '+ New relation type'], workflows: ['model-wf', '+ New workflow'] }[tab];
    const head = `<div class="page-head"><div><h1>Data model</h1><p class="sub">The asset types your organization catalogs, the details recorded for each, how assets relate, and the workflows that approve and certify them.${admin ? '' : ' Only admins can change these.'}</p></div>
      <div class="actions"><div class="seg">${seg('types', 'Asset types', typeDefs().length)}${seg('relations', 'Relation types', relDefs().length)}${seg('workflows', 'Workflows', (db.workflows || []).length)}</div>${add ? `<button class="btn primary" data-act="${add[0]}">${add[1]}</button>` : ''}</div></div>`;
    if (tab === 'relations') return head + modelRelations();
    if (tab === 'workflows') return head + modelWorkflows();
    return head + modelTypes();
  }
  function modelTypes() {
    const rows = typeDefs().map((t) => {
      const assets = db.assets.filter((a) => a.type === t.name), miss = assets.filter((a) => missingRequired(a).length).length, req = (t.attributes || []).filter((x) => x.required).length;
      const flags = [t.group, t.business ? 'needs approval, in glossary' : '', t.lineage ? 'has lineage' : ''].filter(Boolean).join(' · ');
      return `<tr><td style="min-width:220px"><div class="nm">${typeBadge(t.name)}<div style="min-width:0"><b>${esc(t.name)}</b> ${t.builtin ? '<span class="pill grey">Built-in</span>' : '<span class="pill info">Custom</span>'}<div class="faint small">${esc(flags)}</div><div class="faint small">${esc(t.description || '')}</div></div></div></td>
        <td>${(t.attributes || []).map((x) => `<span class="chip" title="${esc(ATTR_KINDS[x.kind] || x.kind)}">${esc(x.label)}${x.required ? ' *' : ''}</span>`).join(' ') || '<span class="faint">—</span>'}</td>
        <td class="r"><a href="#/catalog?type=${encodeURIComponent(t.name)}">${assets.length}</a>${req && miss ? `<div class="small" style="color:var(--bad)">${miss} missing required</div>` : ''}</td>
        <td class="r"><button class="btn sm" data-act="model-type" data-id="${esc(t.id)}">Edit</button>${t.builtin ? '' : `<button class="xbtn" title="Delete type" data-act="model-type-del" data-id="${esc(t.id)}">×</button>`}</td></tr>`;
    }).join('');
    return `<section class="card flush"><div class="table-wrap"><table class="tbl"><thead><tr><th>Asset type</th><th>Details recorded <span class="faint">(* required)</span></th><th class="r">Assets</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
  }
  function modelRelations() {
    const side = (l) => (l && l.length ? l.map(esc).join(' or ') : '<span class="faint">any asset</span>');
    const rows = relDefs().map((r) => { const n = db.relations.filter((x) => x.type === r.id).length;
      return `<tr><td><b>${esc(r.fwd)}</b> ${r.builtin ? '<span class="pill grey">Built-in</span>' : '<span class="pill info">Custom</span>'}<div class="faint small">Reverse: ${esc(r.rev)}</div></td><td>${side(r.from)} <span class="faint">→</span> ${side(r.to)}</td><td class="r">${n}</td>
        <td class="r"><button class="btn sm" data-act="model-rel" data-id="${esc(r.id)}">Edit</button>${r.builtin ? '' : `<button class="xbtn" title="Delete relation type" data-act="model-rel-del" data-id="${esc(r.id)}">×</button>`}</td></tr>`; }).join('');
    return `<section class="card flush"><div class="table-wrap"><table class="tbl"><thead><tr><th>Relation</th><th>Connects</th><th class="r">In use</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
  }
  function modelWorkflows() {
    const wfs = db.workflows || [];
    if (!wfs.length) return `<section class="card">${empty('No workflows yet. Without one, Submit for review sends a single approval to a reviewer, and stewards certify assets directly.')}</section>`;
    return wfs.map((w) => {
      const live = [...db.assets.filter((a) => a.workflow && a.workflow.wf === w.id), ...(db.access || []).filter((x) => x.workflow && x.workflow.wf === w.id).map((x) => A(x.assetId))].filter(Boolean);
      return `<section class="card wf-card"><div class="card-h"><div><h2 style="margin:0">${esc(w.name)} ${w.active ? '<span class="pill ok">Active</span>' : '<span class="pill grey">Off</span>'}</h2>
        <div class="faint small">${{ certification: 'Starts when someone requests certification', access: 'Starts when someone requests access to data' }[w.trigger] || 'Starts when someone submits an asset for review'} · ${(w.types || []).length ? w.types.map(esc).join(', ') : 'all asset types'}${w.trigger === 'approval' ? ` · if rejected, back to ${esc(w.onReject || 'Rejected')}` : ''}</div></div>
        <div class="actions"><button class="btn sm" data-act="model-wf-toggle" data-id="${esc(w.id)}">${w.active ? 'Turn off' : 'Turn on'}</button><button class="btn sm" data-act="model-wf" data-id="${esc(w.id)}">Edit</button><button class="xbtn" title="Delete workflow" data-act="model-wf-del" data-id="${esc(w.id)}">×</button></div></div>
        ${w.description ? `<p class="muted" style="margin:0 0 10px">${esc(w.description)}</p>` : ''}
        <div class="wf-flow"><span class="wf-node start">${{ certification: 'Certification requested', access: 'Access requested' }[w.trigger] || 'Submitted for review'}</span>${(w.steps || []).map((s, i) => `<span class="wf-arrow">→</span><span class="wf-node"><b>${i + 1}. ${esc(s.name)}</b><span>${esc(assigneeLabel(s.assignee))}${s.mode === 'all' ? ' (all must approve)' : ''}</span>${s.onlyIfSensitive ? '<span>only for personal data</span>' : ''}${s.dueDays ? `<span>within ${s.dueDays} day${s.dueDays === 1 ? '' : 's'}</span>` : ''}</span>`).join('')}<span class="wf-arrow">→</span><span class="wf-node end">${{ certification: 'Certified', access: 'Access approved' }[w.trigger] || 'Accepted'}</span></div>
        ${live.length ? `<div class="faint small" style="margin-top:10px">In progress: ${live.map((a) => alink(a)).join(' ')}</div>` : ''}</section>`;
    }).join('');
  }

  /* editors */
  const typeChecks = (name, sel) => typeDefs().map((t) => `<label class="chk"><input type="checkbox" name="${name}" value="${esc(t.name)}" ${(sel || []).includes(t.name) ? 'checked' : ''}> ${esc(t.name)}</label>`).join('');
  function attrRow(x) {
    x = x || { label: '', kind: 'text' };
    return `<div class="erow arow"><input class="inp" data-k="label" placeholder="Name, e.g. Retention period" value="${esc(x.label)}" ${x.system ? 'readonly' : ''}><select class="inp" data-k="kind">${opts(Object.entries(ATTR_KINDS), x.kind)}</select>
      <input class="inp" data-k="options" placeholder="Choices, comma-separated" value="${esc((x.options || []).join(', '))}"${x.kind === 'choice' || x.kind === 'multichoice' ? '' : ' hidden'}>
      <label class="chk"><input type="checkbox" data-k="required" ${x.required ? 'checked' : ''}> Required</label><span class="erow-btns"><button type="button" class="xbtn" data-act="erow-up" title="Move up">↑</button><button type="button" class="xbtn" data-act="erow-del" title="Remove">×</button></span></div>`;
  }
  function typeForm(id) {
    const t = typeDefs().find((x) => x.id === id) || { name: '', abbr: '', color: '#3f7f9f', group: 'Technical', description: '', business: false, lineage: false, attributes: [] };
    const used = t.name && db.assets.some((a) => a.type === t.name);
    openModal(`<form data-form="mtype" data-id="${esc(t.id || '')}" class="mform wide"><h2>${t.id ? 'Edit asset type' : 'New asset type'}</h2>
      <div class="row3"><label>Name<input name="name" required maxlength="40" value="${esc(t.name)}" ${t.builtin || used ? `readonly title="${t.builtin ? 'Built-in types keep their name' : 'Assets use this type, so its name is fixed'}"` : ''}></label><label>Badge<input name="abbr" required maxlength="3" value="${esc(t.abbr)}" placeholder="2–3 letters"></label><label>Color<input name="color" type="color" value="${esc(t.color)}"></label></div>
      <div class="row2"><label>Group<select name="group">${opts(TYPE_GROUPS, t.group)}</select></label><label>Description<input name="description" maxlength="200" value="${esc(t.description || '')}"></label></div>
      <div><label class="chk"><input type="checkbox" name="business" ${t.business ? 'checked' : ''}> Business asset: has reviewers, needs approval, appears in the Glossary</label><label class="chk"><input type="checkbox" name="lineage" ${t.lineage ? 'checked' : ''}> Can have lineage</label></div>
      <fieldset><legend>Details recorded for each ${esc(t.name || 'asset')}</legend><div id="erows">${(t.attributes || []).map(attrRow).join('')}</div><button type="button" class="btn sm" data-act="erow-add-attr">+ Add a detail</button></fieldset>
      ${mActions(t.id ? 'Save type' : 'Create type')}</form>`);
  }
  function relTypeForm(id) {
    const r = relDefs().find((x) => x.id === id) || { fwd: '', rev: '', from: [], to: [] };
    openModal(`<form data-form="mrel" data-id="${esc(r.id || '')}" class="mform wide"><h2>${r.id ? 'Edit relation type' : 'New relation type'}</h2>
      <div class="row2"><label>Reads as (forward)<input name="fwd" required maxlength="40" value="${esc(r.fwd)}" placeholder="e.g. is approved by"></label><label>Reverse<input name="rev" required maxlength="40" value="${esc(r.rev)}" placeholder="e.g. approves"></label></div>
      ${r.builtin ? '<p class="faint small" style="margin:0">Built-in relation types connect any assets; you can change their wording.</p>' : `<fieldset><legend>From <span class="faint">(none ticked = any type)</span></legend>${typeChecks('from', r.from)}</fieldset><fieldset><legend>To <span class="faint">(none ticked = any type)</span></legend>${typeChecks('to', r.to)}</fieldset>`}
      ${mActions(r.id ? 'Save relation type' : 'Create relation type')}</form>`);
  }
  function stepRow(s, trigger) {
    s = s || { name: '', assignee: 'steward', mode: 'any', dueDays: 3 };
    const choices = [...ASSIGNEE_RULES, ...(db.teams || []).map((x) => ['team:' + x.id, 'Team: ' + x.name]), ...db.users.map((u) => ['user:' + u.id, u.name])];
    if (s.assignee && s.assignee.startsWith('team:') && !choices.some((c) => c[0] === s.assignee)) choices.push([s.assignee, 'Team: (deleted team)']);
    return `<div class="erow srow"><input class="inp" data-k="name" placeholder="Step name, e.g. Legal review" value="${esc(s.name)}"><select class="inp" data-k="assignee">${opts(choices, s.assignee)}</select>
      <select class="inp" data-k="mode">${opts([['any', 'Any one approves'], ['all', 'All must approve']], s.mode)}</select><label class="chk">Due in <input class="inp sm" data-k="dueDays" type="number" min="0" max="90" value="${s.dueDays || ''}" style="width:60px"> days</label>
      <label class="chk sens-opt" title="Skip this step unless the asset, or a column in it, is classified as personal or sensitive data"${trigger === 'access' ? '' : ' hidden'}><input type="checkbox" data-k="onlyIfSensitive" ${s.onlyIfSensitive ? 'checked' : ''}> Only for personal data</label>
      <span class="erow-btns"><button type="button" class="xbtn" data-act="erow-up" title="Move up">↑</button><button type="button" class="xbtn" data-act="erow-del" title="Remove">×</button></span></div>`;
  }
  function workflowForm(id) {
    const w = (db.workflows || []).find((x) => x.id === id) || { name: '', description: '', trigger: 'approval', types: [], active: true, onReject: 'Rejected', steps: [{ name: 'Steward review', assignee: 'steward', mode: 'any', dueDays: 3 }] };
    openModal(`<form data-form="mwf" data-id="${esc(w.id || '')}" class="mform wide"><h2>${w.id ? 'Edit workflow' : 'New workflow'}</h2>
      <div class="row2"><label>Name<input name="name" required maxlength="60" value="${esc(w.name)}"></label><label>Starts when<select name="trigger">${opts(Object.entries(WF_TRIGGERS), w.trigger)}</select></label></div>
      <label>Description<input name="description" maxlength="240" value="${esc(w.description || '')}"></label>
      <fieldset><legend>Applies to <span class="faint">(none ticked = every asset type)</span></legend>${typeChecks('types', w.types)}</fieldset>
      <fieldset><legend>Steps, in order</legend><div id="erows">${(w.steps || []).map((s) => stepRow(s, w.trigger)).join('')}</div><button type="button" class="btn sm" data-act="erow-add-step">+ Add a step</button></fieldset>
      <div class="row2"><label>If rejected, the asset goes back to<select name="onReject">${opts([['Rejected', 'Rejected'], ['Candidate', 'Candidate (so it can be fixed and resubmitted)']], w.onReject || 'Rejected')}</select></label><label class="chk" style="align-self:end"><input type="checkbox" name="active" ${w.active ? 'checked' : ''}> Active</label></div>
      <p class="faint small" style="margin:0">Requests already in progress keep the steps they started with.</p>${mActions(w.id ? 'Save workflow' : 'Create workflow')}</form>`);
  }
  const rowsOf = (f, cls) => [...f.querySelectorAll('.' + cls)].map((r) => { const o = {}; r.querySelectorAll('[data-k]').forEach((el) => { o[el.dataset.k] = el.type === 'checkbox' ? el.checked : el.value.trim(); }); return o; });
  const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+(.)?/g, (m, c) => (c ? c.toUpperCase() : '')).replace(/^[A-Z]/, (c) => c.toLowerCase()).slice(0, 30) || 'rel';

  const MODEL_FORMS = {
    mtype(f) {
      const fd = new FormData(f), id = f.dataset.id, old = typeDefs().find((x) => x.id === id);
      const name = fd.get('name').trim();
      if (typeDefs().some((x) => x.name.toLowerCase() === name.toLowerCase() && x.id !== id)) { toast('Another asset type already has that name'); return; }
      const attributes = rowsOf(f, 'arow').filter((x) => x.label).map((x) => {
        const o = { label: x.label, kind: x.kind };
        if (x.kind === 'choice' || x.kind === 'multichoice') o.options = x.options.split(',').map((s) => s.trim()).filter(Boolean);
        if (x.required) o.required = true;
        return o;
      });
      const labels = attributes.map((x) => x.label.toLowerCase());
      if (new Set(labels).size !== labels.length) { toast('Two details have the same name'); return; }
      if (attributes.some((x) => (x.kind === 'choice' || x.kind === 'multichoice') && !x.options.length)) { toast('Give every choice detail at least one choice'); return; }
      const t = Object.assign({}, old || { id: uid('ty'), builtin: false }, { name: old && (old.builtin || db.assets.some((a) => a.type === old.name)) ? old.name : name,
        abbr: fd.get('abbr').trim().toUpperCase(), color: fd.get('color'), group: fd.get('group'), description: fd.get('description').trim(), business: !!fd.get('business'), lineage: !!fd.get('lineage'), attributes });
      if (!db.types || !db.types.length) db.types = JSON.parse(JSON.stringify(typeDefs()));
      const i = db.types.findIndex((x) => x.id === t.id);
      if (i >= 0) db.types[i] = t; else db.types.push(t);
      applyMetamodel(); save(); closeModal(); toast(old ? 'Asset type saved' : `Asset type “${t.name}” created`); render();
    },
    mrel(f) {
      const fd = new FormData(f), id = f.dataset.id, old = relDefs().find((x) => x.id === id);
      const r = Object.assign({}, old || { id: '', builtin: false }, { fwd: fd.get('fwd').trim(), rev: fd.get('rev').trim() });
      if (!r.builtin) { r.from = fd.getAll('from'); r.to = fd.getAll('to'); }
      if (!old) { let k = slug(r.fwd), n = 2; while (relDefs().some((x) => x.id === k)) k = slug(r.fwd) + n++; r.id = k; }
      if (!db.reltypes || !db.reltypes.length) db.reltypes = JSON.parse(JSON.stringify(relDefs()));
      const i = db.reltypes.findIndex((x) => x.id === r.id);
      if (i >= 0) db.reltypes[i] = r; else db.reltypes.push(r);
      applyMetamodel(); save(); closeModal(); toast(old ? 'Relation type saved' : 'Relation type created'); render();
    },
    mwf(f) {
      const fd = new FormData(f), id = f.dataset.id, old = (db.workflows || []).find((x) => x.id === id);
      const steps = rowsOf(f, 'srow').filter((s) => s.name).map((s, i) => ({ id: 's' + (i + 1), name: s.name, assignee: s.assignee, mode: s.mode, dueDays: Math.max(0, Math.min(90, parseInt(s.dueDays, 10) || 0)), ...(s.onlyIfSensitive && fd.get('trigger') === 'access' ? { onlyIfSensitive: true } : {}) }));
      if (!steps.length) { toast('Add at least one step'); return; }
      const w = Object.assign({}, old || { id: uid('wf') }, { name: fd.get('name').trim(), description: fd.get('description').trim(), trigger: fd.get('trigger'), types: fd.getAll('types'), onReject: fd.get('onReject'), active: !!fd.get('active'), steps });
      db.workflows = db.workflows || [];
      const i = db.workflows.findIndex((x) => x.id === w.id);
      if (i >= 0) db.workflows[i] = w; else db.workflows.push(w);
      save(); closeModal(); toast(old ? 'Workflow saved' : `Workflow “${w.name}” created`); render();
    },
  };
  const MODEL_ACTIONS = {
    'model-type': (el) => typeForm(el.dataset.id),
    'model-rel': (el) => relTypeForm(el.dataset.id),
    'model-wf': (el) => workflowForm(el.dataset.id),
    'model-type-del': (el) => {
      const t = typeDefs().find((x) => x.id === el.dataset.id), n = db.assets.filter((a) => a.type === t.name).length;
      if (n) { toast(`${n} asset${n === 1 ? '' : 's'} still use “${t.name}”. Change or delete them first.`); return; }
      if (!confirm(`Delete the asset type “${t.name}”?`)) return;
      db.types = db.types.filter((x) => x.id !== t.id); applyMetamodel(); save(); toast('Asset type deleted'); render();
    },
    'model-rel-del': (el) => {
      const r = relDefs().find((x) => x.id === el.dataset.id), n = db.relations.filter((x) => x.type === r.id).length;
      if (!confirm(`Delete the relation type “${r.fwd}”?${n ? ` Its ${n} relation${n === 1 ? '' : 's'} will be removed too.` : ''}`)) return;
      db.reltypes = db.reltypes.filter((x) => x.id !== r.id); db.relations = db.relations.filter((x) => x.type !== r.id); applyMetamodel(); save(); toast('Relation type deleted'); render();
    },
    'model-wf-del': (el) => {
      const w = db.workflows.find((x) => x.id === el.dataset.id);
      if (!confirm(`Delete the workflow “${w.name}”? Requests already in progress will finish with the steps they started with.`)) return;
      db.workflows = db.workflows.filter((x) => x !== w); save(); toast('Workflow deleted'); render();
    },
    'model-wf-toggle': (el) => { const w = db.workflows.find((x) => x.id === el.dataset.id); w.active = !w.active; save(); toast(w.active ? `${w.name} is on` : `${w.name} is off`); render(); },
    'erow-add-attr': () => { $('#erows').insertAdjacentHTML('beforeend', attrRow()); $('#erows .arow:last-child input').focus(); },
    'erow-add-step': () => { $('#erows').insertAdjacentHTML('beforeend', stepRow(null, $('#modalCard form').trigger.value)); $('#erows .srow:last-child input').focus(); },
    'erow-del': (el) => el.closest('.erow').remove(),
    'erow-up': (el) => { const r = el.closest('.erow'); if (r.previousElementSibling) r.parentNode.insertBefore(r, r.previousElementSibling); },
    'wf-decide': (el) => decideAndSave(db.tasks.find((t) => t.id === el.dataset.id), el.dataset.op === 'approve'),
    'wf-cancel': (el) => {
      const acc = el.dataset.kind === 'access', h = acc ? (db.access || []).find((x) => x.id === el.dataset.id) : A(el.dataset.id), a = holderAsset(h);
      if (!h || !h.workflow) { render(); return; }
      if (!confirm(`Withdraw the ${h.workflow.name} request for “${a.name}”?`)) return;
      cancelRun(h); save(); toast('Request withdrawn'); render();
    },
    'request-cert': (el) => {
      const a = A(el.dataset.id), wf = findWorkflow(a, 'certification');
      if (!wf) return;
      startWorkflow(a, wf, 'certification'); log(a, 'requested certification of', wf.name); save();
      toast(`Certification requested — ${wf.steps[0].name} is next`); render();
    },
  };

  /* ---------------- views: teams ---------------- */
  // A team is a named group of people. Assets can name one as their owning team, and workflow steps can
  // route to a team's members (see assigneeLabel and stepAssignees in the workflow engine).
  function T(id) { return (db.teams || []).find((t) => t.id === id); }
  function teamName(id) { const t = T(id); return t ? t.name : 'a deleted team'; }
  const isLead = (t) => !!t && (t.leads || []).includes(db.currentUser);
  const canEditMembers = (t) => can('steward') || isLead(t);
  const teamAssets = (t) => db.assets.filter((a) => a.ownerTeam === t.id).sort(byName);
  const teamTasks = (t) => db.tasks.filter((x) => x.status === 'Open' && x.teamId === t.id);
  const teamPeopleAll = (t) => [...new Set([...(t.leads || []), ...(t.members || [])])].filter((u) => U(u));
  const teamLink = (id) => (T(id) ? `<a href="#/teams/${esc(id)}">${esc(T(id).name)}</a>` : '<span class="faint">(deleted team)</span>');

  function vTeams() {
    const list = (db.teams || []).slice().sort((a, b) => a.name.localeCompare(b.name));
    return `<div class="page-head"><div><h1>Teams</h1><p class="sub">Groups of people who look after data together. A team can own assets and receive approval steps.</p></div>
      <div class="actions"><button class="btn primary" data-act="team-new">${ic('plus')} New team</button></div></div>
      ${list.length ? `<div class="team-grid">${list.map(teamCard).join('')}</div>` : `<section class="card">${empty('No teams yet. A steward can create one, for example “Finance Data”, and name it as the owning team of assets.')}</section>`}`;
  }
  function teamCard(t) {
    const people = teamPeopleAll(t), owned = teamAssets(t).length, open = teamTasks(t).length;
    return `<a class="card team-card" href="#/teams/${esc(t.id)}"><div class="card-h"><h2>${esc(t.name)}</h2></div>
      <p class="muted team-desc">${esc(t.description) || '<span class="faint">No description.</span>'}</p>
      <div class="team-people">${people.slice(0, 8).map((u) => `<span class="team-av${(t.leads || []).includes(u) ? ' lead' : ''}" title="${esc(uname(u))}${(t.leads || []).includes(u) ? ' (lead)' : ''}">${avatar(u)}</span>`).join('')}${people.length > 8 ? `<span class="faint small">+${people.length - 8}</span>` : ''}${people.length ? '' : '<span class="faint small">No members yet</span>'}</div>
      <div class="team-meta faint small"><span>${(t.leads || []).length ? 'Led by ' + t.leads.map(uname).map(esc).join(', ') : 'No lead'}</span><span>${owned} asset${owned === 1 ? '' : 's'}</span><span>${open} open task${open === 1 ? '' : 's'}</span></div></a>`;
  }
  function vTeam(id) {
    const t = T(id);
    if (!t) return vNotFound('That team no longer exists.');
    const assets = teamAssets(t), tasks = teamTasks(t), people = teamPeopleAll(t), steward = can('steward');
    const addable = db.users.filter((u) => !people.includes(u.id));
    const row = (u) => {
      const lead = (t.leads || []).includes(u);
      return `<div class="row">${person(u, true)}${lead ? '<span class="pill ok">Lead</span>' : ''}<span class="grow"></span>
        ${steward ? `<button class="btn sm ghost" data-act="team-lead-toggle" data-id="${esc(t.id)}" data-user="${esc(u)}">${lead ? 'Remove as lead' : 'Make lead'}</button>` : ''}
        ${lead && !steward ? '' : `<button class="xbtn" title="Remove from team" data-act="team-member-remove" data-id="${esc(t.id)}" data-user="${esc(u)}">×</button>`}</div>`;
    };
    return `<div class="crumbs"><a href="#/teams">Teams</a> / ${esc(t.name)}</div>
      <div class="page-head"><div><h1>${esc(t.name)}</h1><p class="sub">${esc(t.description) || 'No description yet.'}</p></div>
        <div class="actions"><button class="btn" data-act="team-edit" data-id="${esc(t.id)}">Edit</button><button class="btn danger" data-act="team-del" data-id="${esc(t.id)}">Delete</button></div></div>
      <div class="split"><div class="stack">
        <section class="card flush"><div class="card-h pad"><h2>Assets this team owns</h2><span class="cnt">${assets.length}</span></div>
          ${assets.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Name</th><th>Status</th><th>Tier</th><th>Owner</th></tr></thead><tbody>${assets.map((a) => `<tr data-href="#/asset/${esc(a.id)}"><td>${alink(a)}</td><td>${pill(a.status)}</td><td>${tierBadge(a.tier) || '<span class="faint">—</span>'}</td><td>${person(a.owner, true)}</td></tr>`).join('')}</tbody></table></div>` : empty('This team doesn’t own any assets yet. Choose it as the “Owning team” when you edit an asset.')}</section>
        <section class="card"><div class="card-h"><h2>Open tasks routed to this team</h2><span class="cnt">${tasks.length}</span></div>
          ${tasks.length ? tasks.map(taskFull).join('') : empty('Nothing is waiting on this team. Tasks appear here when a workflow step is routed to the team.')}</section>
      </div>
      <aside class="card"><div class="side-sec"><h4>People <span class="cnt">${people.length}</span></h4>${people.map(row).join('') || '<span class="faint small">No one yet.</span>'}
        ${canEditMembers(t) && addable.length ? `<div style="margin-top:10px"><select class="inp sm" data-act-change="team-add-member" data-id="${esc(t.id)}" aria-label="Add a person"><option value="">Add a person…</option>${opts(addable.map((u) => [u.id, `${u.name} · ${u.role}`]))}</select></div>` : ''}
        <p class="faint small" style="margin:10px 0 0">Leads can add and remove members. Stewards and admins can also change leads.</p></div></aside></div>`;
  }
  function teamForm(t) {
    const isNew = !t;
    t = t || { name: '', description: '', leads: [db.currentUser], members: [db.currentUser] };
    const box = (name, sel) => db.users.map((u) => `<label class="chk"><input type="checkbox" name="${name}" value="${esc(u.id)}" ${(sel || []).includes(u.id) ? 'checked' : ''}> ${esc(u.name)}</label>`).join('');
    openModal(`<form data-form="team" data-id="${isNew ? '' : esc(t.id)}" class="mform"><h2>${isNew ? 'New team' : 'Edit team'}</h2>
      <label>Name<input name="name" required maxlength="80" value="${esc(t.name)}" placeholder="e.g. Finance Data"></label>
      <label>What does this team look after?<textarea name="description" rows="2" maxlength="300">${esc(t.description)}</textarea></label>
      <fieldset class="mchoice"><legend>Leads <span class="faint">(can add and remove members)</span></legend>${box('leads', t.leads)}</fieldset>
      <fieldset class="mchoice"><legend>Members</legend>${box('members', t.members)}</fieldset>
      ${mActions(isNew ? 'Create team' : 'Save team')}</form>`);
  }
  const TEAM_ACTIONS = {
    'team-new': () => teamForm(null),
    'team-edit': (el) => teamForm(T(el.dataset.id)),
    'team-del': (el) => {
      const t = T(el.dataset.id), owned = teamAssets(t);
      const used = (db.workflows || []).filter((w) => (w.steps || []).some((s) => s.assignee === 'team:' + t.id));
      if (!confirm(`Delete the team “${t.name}”?${owned.length ? ` Its ${owned.length} asset${owned.length === 1 ? '' : 's'} will have no owning team.` : ''}${used.length ? ` ${used.map((w) => '“' + w.name + '”').join(' and ')} routes a step to this team; that step will go to the asset’s owner instead.` : ''}`)) return;
      owned.forEach((a) => { recordVersion(a, [{ field: 'ownerTeam', from: t.id, to: null }]); a.ownerTeam = null; a.updatedAt = now(); });
      db.teams = db.teams.filter((x) => x !== t);
      log(null, 'deleted the team', t.name);
      save(); toast('Team deleted'); go('#/teams');
    },
    'team-member-remove': (el) => {
      const t = T(el.dataset.id), u = el.dataset.user;
      t.members = (t.members || []).filter((x) => x !== u);
      if ((t.leads || []).includes(u)) t.leads = t.leads.filter((x) => x !== u);
      save(); toast(`${uname(u)} removed from ${t.name}`); render();
    },
    'team-lead-toggle': (el) => {
      const t = T(el.dataset.id), u = el.dataset.user, on = !(t.leads || []).includes(u);
      t.leads = on ? [...(t.leads || []), u] : t.leads.filter((x) => x !== u);
      if (on && !(t.members || []).includes(u)) t.members = [...(t.members || []), u];
      save(); toast(on ? `${uname(u)} now leads ${t.name}` : `${uname(u)} no longer leads ${t.name}`); render();
    },
  };
  const TEAM_CHANGE_ACTIONS = {
    'team-add-member': (sel) => {
      const t = T(sel.dataset.id), u = sel.value;
      if (!t || !u) return;
      t.members = [...(t.members || []), u];
      save(); toast(`${uname(u)} added to ${t.name}`); render();
    },
  };
  const TEAM_FORMS = {
    team(f) {
      const fd = new FormData(f), id = f.dataset.id, name = fd.get('name').trim();
      if (!name) return;
      if ((db.teams || []).some((x) => x.name.toLowerCase() === name.toLowerCase() && x.id !== id)) { toast('Another team already has that name'); return; }
      const leads = fd.getAll('leads'), members = [...new Set([...leads, ...fd.getAll('members')])];
      let t = id && T(id);
      if (t) Object.assign(t, { name, description: fd.get('description').trim(), leads, members });
      else { t = { id: uid('tm'), name, description: fd.get('description').trim(), leads, members, createdAt: now() }; db.teams.push(t); log(null, 'created the team', name); }
      save(); closeModal(); toast(id ? 'Team saved' : `Team “${name}” created`); go('#/teams/' + t.id);
    },
  };

  /* ---------------- views: data access requests ---------------- */
  // Cairn records and routes the decision; the data team still grants the real database permission.
  // A request lives in db.access and carries its own workflow run (see the workflow engine).
  const ACCESS_CLS = { Pending: 'info', Approved: 'ok', Denied: 'bad', Withdrawn: 'grey', Revoked: 'bad', Expired: 'muted' };
  const ACCESS_LEVELS = ['Read', 'Read and export'];
  const ACCESS_DURATIONS = [[30, '30 days'], [90, '90 days'], [180, '180 days'], [0, 'No end date']];
  const ACCESS_NOTE = 'Cairn records and routes the decision. Your data team grants the actual database permission.';
  const FALLBACK_ACCESS_WF = { id: 'builtin_access', name: 'Data access', onReject: '', steps: [{ id: 's1', name: 'Owner approval', assignee: 'owner', mode: 'any', dueDays: 2 }] };
  const accessable = (a) => !!a && !isBiz(a) && a.type !== 'Policy';
  const accessOf = (assetId) => (db.access || []).filter((x) => x.assetId === assetId);
  const accessLive = (x) => x.status === 'Approved' && (!x.expiresAt || new Date(x.expiresAt) > new Date());
  const accessStatus = (x) => (x.status === 'Approved' && !accessLive(x) ? 'Expired' : x.status);
  const myGrant = (assetId) => accessOf(assetId).find((x) => x.requester === db.currentUser && accessLive(x));
  const myPending = (assetId) => accessOf(assetId).find((x) => x.requester === db.currentUser && x.status === 'Pending');
  const durationText = (x) => (x.durationDays ? `for ${x.durationDays} days` : 'with no end date');
  const untilText = (x) => (x.expiresAt ? fmtDate(x.expiresAt) : 'No end date');
  const accessCount = (a) => accessOf(a.id).filter((x) => accessLive(x) || x.status === 'Pending').length;
  const daysLeft = (x) => Math.ceil((new Date(x.expiresAt) - Date.now()) / 864e5);
  /* who may record that the database permission was set up, or take access away */
  const canManageAccess = (a) => !!a && (can('steward') || a.owner === db.currentUser || a.steward === db.currentUser || isLead(T(a.ownerTeam)));

  /* the button or pill in an asset's header */
  function accessButton(a) {
    if (!accessable(a)) return '';
    const g = myGrant(a.id), p = myPending(a.id);
    if (g) return `<a class="pill ok access-chip" href="#/asset/${esc(a.id)}/access">${g.expiresAt ? 'You have access until ' + fmtDate(g.expiresAt) : 'You have access'}</a>`;
    if (p) return `<a class="pill info access-chip" href="#/asset/${esc(a.id)}/access">Access requested</a>`;
    return `<button class="btn" data-act="request-access" data-id="${esc(a.id)}">${ic('access')} Request access</button>`;
  }
  function expiryPill(x) {
    if (!x.expiresAt) return '';
    const d = daysLeft(x);
    return d <= 7 ? `<span class="pill ${d <= 2 ? 'bad' : 'warn'}">Ends ${d <= 0 ? 'today' : d === 1 ? 'tomorrow' : 'in ' + d + ' days'}</span>` : '';
  }
  function provisionCell(x, a) {
    if (x.provisioned) return `${pill('Yes', 'ok')} <span class="faint small">by ${esc(uname(x.provisionedBy))}${x.provisionedAt ? ' · ' + ago(x.provisionedAt) : ''}</span>`;
    return `${pill('Not yet', 'warn')}${canManageAccess(a) ? ` <button class="btn sm" data-act="access-provision" data-id="${esc(x.id)}" data-asset="${esc(a.id)}">Mark provisioned</button>` : ''}`;
  }
  function grantRow(x, a) {
    return `<tr><td>${person(x.requester, true)}</td><td>${esc(x.level)}</td><td>${esc(untilText(x))} ${expiryPill(x)}</td><td>${provisionCell(x, a)}</td>
      <td class="r">${canManageAccess(a) ? `<button class="btn sm danger" data-act="access-revoke" data-id="${esc(x.id)}" data-asset="${esc(a.id)}">Revoke</button>` : ''}</td></tr>`;
  }
  function pendingCard(x, a) {
    return `<div class="access-req"><div class="row">${person(x.requester, true)}<span class="grow"></span>${pill('Pending', ACCESS_CLS.Pending)}</div>
      <div class="faint small">${esc(x.level)} ${esc(durationText(x))} · asked ${ago(x.createdAt)}</div>
      <p class="desc" style="margin:6px 0">${esc(x.purpose)}</p>${x.note ? `<div class="faint small">${esc(x.note)}</div>` : ''}
      ${x.workflow ? workflowPanel(x) : x.requester === db.currentUser ? `<button class="btn sm ghost" data-act="access-withdraw" data-id="${esc(x.id)}">Withdraw request</button>` : ''}</div>`;
  }
  function pastRow(x) {
    const st = accessStatus(x), when = x.revokedAt || x.expiredAt || x.decidedAt || x.createdAt;
    const why = st === 'Revoked' && x.revokeReason ? ` — ${esc(x.revokeReason)}` : '';
    return `<div class="row">${person(x.requester, true)}<span class="faint small">${esc(x.level)}</span><span class="grow"></span><span class="faint small">${ago(when)}${why}</span>${pill(st, ACCESS_CLS[st])}</div>`;
  }
  function tabAccess(a) {
    const all = accessOf(a.id).slice().sort((x, y) => y.createdAt.localeCompare(x.createdAt));
    const grants = all.filter(accessLive), pending = all.filter((x) => x.status === 'Pending'), past = all.filter((x) => !accessLive(x) && x.status !== 'Pending').slice(0, 12);
    return `<div class="notice access-note"><div class="grow">${esc(ACCESS_NOTE)}</div>${accessable(a) && !myGrant(a.id) && !myPending(a.id) ? `<button class="btn sm primary" data-act="request-access" data-id="${esc(a.id)}">Request access</button>` : ''}</div>
      <section class="card flush"><div class="card-h pad"><h2>Who has access</h2><span class="cnt">${grants.length}</span></div>
        ${grants.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Person</th><th>Level</th><th>Until</th><th>Database permission set up</th><th></th></tr></thead><tbody>${grants.map((x) => grantRow(x, a)).join('')}</tbody></table></div>` : empty('Nobody has recorded access yet. Cairn tracks requests made through it, not permissions granted elsewhere.')}</section>
      <section class="card"><div class="card-h"><h2>Pending requests</h2><span class="cnt">${pending.length}</span></div>${pending.length ? pending.map((x) => pendingCard(x, a)).join('') : empty('No requests are waiting.')}</section>
      ${past.length ? `<section class="card"><div class="card-h"><h2>Earlier requests</h2></div>${past.map(pastRow).join('')}</section>` : ''}`;
  }
  /* who a request would go to, step by step, for the person about to send it */
  function routePreview(a) {
    const wf = findWorkflow(a, 'access') || FALLBACK_ACCESS_WF, acc = { requester: db.currentUser };
    return activeSteps({ trigger: 'access', steps: wf.steps }, a).map((i) => wf.steps[i]).map((s) => `${esc(s.name)} (${stepAssignees(s, a, acc).map((u) => esc(uname(u))).join(' or ') || 'nobody yet'})`).join(' → ');
  }
  function accessForm(a) {
    openModal(`<form data-form="access" data-id="${esc(a.id)}" class="mform"><h2>Request access</h2><p class="muted" style="margin:-6px 0 0">To <b>${esc(a.name)}</b></p>
      <label>What do you need it for?<textarea name="purpose" rows="3" required minlength="10" maxlength="500" placeholder="e.g. Monthly revenue reconciliation for the finance close"></textarea><span class="faint small">At least 10 characters. The people who decide will read this.</span></label>
      <div class="row2"><label>Access level<select name="level">${opts(ACCESS_LEVELS, 'Read')}</select></label><label>For how long<select name="durationDays">${opts(ACCESS_DURATIONS, 90)}</select></label></div>
      <label>Anything else? <span class="faint">(optional)</span><input name="note" maxlength="200"></label>
      <p class="faint small" style="margin:0">Goes to: ${routePreview(a)}.${sensitiveForRun(a) ? ' This data includes personal or sensitive columns.' : ''}<br>${esc(ACCESS_NOTE)}</p>
      ${mActions('Send request')}</form>`);
  }
  function revokeForm(x) {
    const a = A(x.assetId);
    openModal(`<form data-form="access-revoke" data-id="${esc(x.id)}" class="mform"><h2>Revoke access</h2><p class="muted" style="margin:-6px 0 0">${esc(uname(x.requester))}’s ${esc(x.level.toLowerCase())} access to <b>${esc(a ? a.name : 'this asset')}</b></p>
      <label>Why?<textarea name="reason" rows="2" required maxlength="300" placeholder="e.g. The project ended"></textarea></label>
      <p class="faint small" style="margin:0">${x.provisioned ? 'Remember to remove the database permission as well.' : 'The database permission was not recorded as set up.'}</p>${mActions('Revoke access')}</form>`);
  }
  /* "Your data access" on the settings page */
  function myAccessCard() {
    const mine = (db.access || []).filter((x) => x.requester === db.currentUser).sort((x, y) => y.createdAt.localeCompare(x.createdAt));
    return `<section class="card" style="margin-bottom:16px"><div class="card-h"><h2>Your data access</h2><span class="cnt">${mine.length}</span></div>
      ${mine.length ? mine.map((x) => {
        const a = A(x.assetId), st = accessStatus(x);
        const when = st === 'Approved' ? `${x.expiresAt ? 'until ' + fmtDate(x.expiresAt) : 'no end date'} ${expiryPill(x)}` : st === 'Pending' ? `asked ${ago(x.createdAt)}` : ago(x.revokedAt || x.expiredAt || x.decidedAt || x.createdAt);
        return `<div class="row access-mine">${a ? alink(a) : '<span class="faint">(deleted)</span>'}<span class="faint small">${esc(x.level)}</span><span class="grow"></span>${st === 'Approved' ? `<span class="faint small">${x.provisioned ? 'Set up' : 'Not set up yet'}</span>` : ''}<span class="faint small">${when}</span>${pill(st, ACCESS_CLS[st])}${st === 'Pending' ? `<button class="btn sm ghost" data-act="access-withdraw" data-id="${esc(x.id)}">Withdraw</button>` : ''}</div>`;
      }).join('') : empty('You haven’t asked for access to anything yet. Open a table, column or report and choose Request access.')}
      <p class="faint small" style="margin:10px 0 0">${esc(ACCESS_NOTE)}</p></section>`;
  }
  const ACCESS_ACTIONS = {
    'request-access': (el) => { const a = A(el.dataset.id); if (a) accessForm(a); },
    'access-withdraw': (el) => {
      const x = (db.access || []).find((y) => y.id === el.dataset.id);
      if (!x || x.status !== 'Pending') { render(); return; }
      if (!confirm('Withdraw this access request?')) return;
      if (x.workflow) cancelRun(x);
      else { Object.assign(x, { status: 'Withdrawn', decidedAt: now() }); log(A(x.assetId), ACCESS_LOG); }
      save(); toast('Request withdrawn'); render();
    },
    'access-provision': (el) => {
      const x = (db.access || []).find((y) => y.id === el.dataset.id), a = x && A(x.assetId);
      if (!x || !a) return;
      Object.assign(x, { provisioned: true, provisionedBy: db.currentUser, provisionedAt: now() });
      log(a, ACCESS_LOG);
      notify([x.requester], `Your access to “${a.name}” is set up`, `#/asset/${a.id}/access`, 'outcome');
      save(); toast(`Recorded: ${uname(x.requester)}’s access is set up`); render();
    },
    'access-revoke': (el) => { const x = (db.access || []).find((y) => y.id === el.dataset.id); if (x) revokeForm(x); },
  };
  const ACCESS_FORMS = {
    access(f) {
      const fd = new FormData(f), a = A(f.dataset.id), purpose = String(fd.get('purpose') || '').trim();
      if (!a) return;
      if (purpose.length < 10) { toast('Say what the access is for, in at least 10 characters'); return; }
      if (myGrant(a.id) || myPending(a.id)) { closeModal(); toast('You already have access, or a request is waiting'); render(); return; }
      const wf = findWorkflow(a, 'access') || FALLBACK_ACCESS_WF;
      const stuck = activeSteps({ trigger: 'access', steps: wf.steps }, a).map((i) => wf.steps[i]).find((s) => !stepAssignees(s, a, { requester: db.currentUser }).length);
      if (stuck) { toast(`Nobody can approve this request yet: “${stuck.name}” has no one to go to. Ask a steward to set an owner for ${a.name}, then try again.`); return; }
      const acc = { id: uid('ax'), assetId: a.id, requester: db.currentUser, purpose: purpose.slice(0, 2000), level: ACCESS_LEVELS.includes(fd.get('level')) ? fd.get('level') : 'Read', durationDays: +fd.get('durationDays') || 0,
        status: 'Pending', createdAt: now(), decidedAt: null, decidedBy: null, expiresAt: null, provisioned: false, provisionedBy: null, provisionedAt: null, workflow: null, lastWorkflow: null, note: String(fd.get('note') || '').trim().slice(0, 2000) };
      db.access.unshift(acc);
      startWorkflow(acc, wf, 'access');
      log(a, ACCESS_LOG);
      save(); closeModal(); toast(acc.workflow ? `Request sent — ${acc.workflow.steps[acc.workflow.step].name} is next` : 'Request sent'); go(`#/asset/${a.id}/access`);
    },
    'access-revoke'(f) {
      const x = (db.access || []).find((y) => y.id === f.dataset.id), a = x && A(x.assetId), reason = String(new FormData(f).get('reason') || '').trim();
      if (!x || !a || !reason) return;
      Object.assign(x, { status: 'Revoked', revokedAt: now(), revokedBy: db.currentUser, revokeReason: reason });
      log(a, ACCESS_LOG);
      notify([x.requester], `Your access to “${a.name}” was ended: ${reason}`, `#/asset/${a.id}/access`, 'outcome');
      save(); closeModal(); toast('Access revoked'); render();
    },
  };

  /* ---------------- bulk editing in the catalog ---------------- */
  // Tick assets in the catalog, then change them all at once. A change is applied in one save: each asset
  // gets its own version entry, and one activity entry sums the whole thing up. For about ten seconds the
  // toast offers Undo, which puts the old values back as another versioned change.
  const BULK = { sel: new Set(), limit: 100, undo: null, undoTimer: null };
  const UNDO_MS = 10000;
  const nAssets = (n) => `${n} asset${n === 1 ? '' : 's'}`;
  const assetMap = () => new Map(db.assets.map((a) => [a.id, a]));
  function bulkPrune() { const m = assetMap(); BULK.sel.forEach((id) => { if (!m.has(id)) BULK.sel.delete(id); }); }
  const BULK_MENU = [['owner', 'Set owner'], ['steward', 'Set steward'], ['ownerTeam', 'Set owning team'], ['tier', 'Set tier'], ['cls-add', 'Add classification'], ['cls-remove', 'Remove classification'],
    ['status', 'Set status'], ['product', 'Add to data product'], ['follow', 'Follow'], ['delete', 'Delete']];

  /* what each action would do to the selected assets, without doing it */
  function bulkPlan(op, v) {
    const plan = [], skipped = [], same = [];
    const m = assetMap();
    [...BULK.sel].map((id) => m.get(id)).filter(Boolean).forEach((a) => {
      let set = null, why = '';
      switch (op) {
        case 'owner': case 'steward': case 'ownerTeam': if ((a[op] || null) !== (v || null)) set = { [op]: v || null }; break;
        case 'tier': if ((a.tier || null) !== (v ? +v : null)) set = { tier: v ? +v : null }; break;
        case 'cls-add': if (!a.classifications.includes(v)) set = { classifications: [...a.classifications, v] }; break;
        case 'cls-remove': if (a.classifications.includes(v)) set = { classifications: a.classifications.filter((c) => c !== v) }; break;
        case 'status':
          if (a.status === v) break;
          if (a.status === 'Under Review' || a.workflow) why = 'is under review';
          else if (a.certified && v !== 'Accepted' && !can('steward')) why = 'is certified, so a steward must change it';
          else { set = { status: v }; if (v !== 'Accepted' && a.certified) set.certified = null; }
          break;
        case 'product': if (!(P(v) && P(v).assets.includes(a.id))) set = {}; break;
        case 'follow': if (!a.followers.includes(db.currentUser)) set = {}; break;
        case 'delete': set = {}; break;
        default: break;
      }
      if (set) plan.push({ a, set }); else if (why) skipped.push({ a, why }); else same.push(a);
    });
    return { plan, skipped, same };
  }
  /* the confirmation line, e.g. "Change owner on 23 assets to Tom Okafor" */
  function bulkSentence(op, v) {
    const n = nAssets(BULK.sel.size);
    switch (op) {
      case 'owner': return `Change owner on ${n} to ${v ? uname(v) : 'nobody'}`;
      case 'steward': return `Change steward on ${n} to ${v ? uname(v) : 'nobody'}`;
      case 'ownerTeam': return `Change owning team on ${n} to ${v ? teamName(v) : 'no team'}`;
      case 'tier': return `Set criticality on ${n} to ${v ? `Tier ${v} · ${TIERS[v]}` : 'not set'}`;
      case 'cls-add': return `Add the ${v} classification to ${n}`;
      case 'cls-remove': return `Remove the ${v} classification from ${n}`;
      case 'status': return `Set status to ${v} on ${n}`;
      case 'product': return `Add ${n} to the data product ${P(v) ? P(v).name : ''}`;
      case 'follow': return `Follow ${n}`;
      default: return `Delete ${n}`;
    }
  }
  function bulkSummary(f) {
    const v = f.value ? f.value.value : '', { plan, skipped, same } = bulkPlan(f.dataset.op, v);
    const el = $('#bulkSum', f); if (!el) return;
    const bits = [`${plan.length} will change`, same.length ? `${same.length} already match` : '', skipped.length ? `${skipped.length} skipped (${[...new Set(skipped.map((s) => s.why))].join('; ')})` : ''].filter(Boolean);
    el.innerHTML = `<b>${esc(bulkSentence(f.dataset.op, v))}.</b><div class="faint small">${esc(bits.join(' · '))}</div>`;
    const go = f.querySelector('.btn.primary, .btn.danger-fill'); if (go) go.disabled = !plan.length;
  }
  function bulkForm(op) {
    if (!BULK.sel.size) return;
    const classes = CLASSIFICATIONS.map((c) => [c, c]);
    const status = [['Candidate', 'Candidate'], ...(can('steward') ? [['Accepted', 'Accepted']] : []), ['Deprecated', 'Deprecated']];
    const picker = {
      owner: () => `<label>Owner<select name="value">${userOpts('', true)}</select></label>`,
      steward: () => `<label>Steward<select name="value">${userOpts('', true)}</select></label>`,
      ownerTeam: () => `<label>Owning team<select name="value"><option value="">— No team —</option>${opts((db.teams || []).map((t) => [t.id, t.name]), '')}</select></label>`,
      tier: () => `<label>Criticality<select name="value">${tierOpts('')}</select></label>`,
      'cls-add': () => `<label>Classification to add<select name="value">${opts(classes, classes[0][0])}</select></label>`,
      'cls-remove': () => `<label>Classification to remove<select name="value">${opts(classes, classes[0][0])}</select></label>`,
      status: () => `<label>Status<select name="value">${opts(status, 'Candidate')}</select></label>${can('steward') ? '<p class="faint small" style="margin:0">Approval workflows normally decide whether an asset is Accepted. Setting it here skips them, so use it for clean-up. Assets already under review are left alone.</p>' : '<p class="faint small" style="margin:0">Only a steward can mark assets Accepted here. Approval workflows normally decide that.</p>'}`,
      product: () => (db.products.length ? `<label>Data product<select name="value">${opts(db.products.map((p) => [p.id, p.name]), db.products[0].id)}</select></label>` : '<p class="muted">No data products exist yet. Create one from Domains & Products first.</p>'),
      follow: () => '',
      delete: () => '<p class="muted" style="margin:0">Their relations, quality rules, incidents, announcements and access requests are removed too. Child assets such as columns are not deleted unless you selected them. This cannot be undone.</p>',
    }[op]();
    const title = (BULK_MENU.find((m) => m[0] === op) || [0, 'Edit'])[1];
    openModal(`<form data-form="bulk" data-op="${op}" class="mform"><h2>${esc(title)} on ${nAssets(BULK.sel.size)}</h2>${picker}
      <div class="notice small" id="bulkSum"></div>${mActions(op === 'delete' ? 'Delete assets' : 'Apply to ' + nAssets(BULK.sel.size))}</form>`);
    const f = $('#modalCard form');
    if (op === 'delete') { const b = f.querySelector('.btn.primary'); b.classList.remove('primary'); b.classList.add('danger-fill'); }
    if (op === 'product' && !db.products.length) { f.querySelector('.btn.primary').disabled = true; $('#bulkSum', f).remove(); return; }
    bulkSummary(f);
  }
  const bulkLabel = (op, v) => ({ owner: `owner → ${v ? uname(v) : 'nobody'}`, steward: `steward → ${v ? uname(v) : 'nobody'}`, ownerTeam: `owning team → ${v ? teamName(v) : 'none'}`,
    tier: `criticality → ${v ? `Tier ${v}` : 'not set'}`, 'cls-add': `added classification ${v}`, 'cls-remove': `removed classification ${v}`, status: `status → ${v}`,
    product: `added to data product ${P(v) ? P(v).name : ''}`, follow: 'followed' }[op] || op);
  function bulkApply(op, v) {
    const { plan, skipped } = bulkPlan(op, v);
    if (!plan.length) { closeModal(); toast('Nothing to change'); return; }
    const label = bulkLabel(op, v), entries = [], ts = now();
    if (op === 'delete') {
      removeAssets(new Set(plan.map((p) => p.a.id)));
      BULK.sel.clear();
      log(null, 'bulk deleted', `${nAssets(plan.length)}`);
      save(); closeModal(); toast(`Deleted ${nAssets(plan.length)}`); renderCat(); return;
    }
    plan.forEach(({ a, set }) => {
      if (op === 'product') { P(v).assets.push(a.id); entries.push({ id: a.id }); return; }
      if (op === 'follow') { a.followers.push(db.currentUser); entries.push({ id: a.id }); return; }
      const changes = [], prev = {};
      Object.entries(set).forEach(([k, val]) => {
        if (JSON.stringify(a[k] == null ? null : a[k]) === JSON.stringify(val == null ? null : val)) return;
        changes.push(k === 'certified' ? { field: 'certified', from: 'Certified', to: 'Not certified' } : { field: k, from: a[k] == null ? null : a[k], to: val });
        prev[k] = a[k] == null ? null : a[k]; a[k] = val;
      });
      recordVersion(a, changes, op === 'status' && v === 'Accepted');
      a.updatedAt = ts;
      entries.push({ id: a.id, prev, applied: set });
    });
    log(null, 'bulk updated', `${nAssets(plan.length)}: ${label}`);
    save(); closeModal(); renderCat();
    const undo = { op, v, label, entries, at: Date.now() };
    const offer = () => {
      if (API.on && API.lastSyncOk === false) return;  // the server refused or conflicted, so there is nothing to undo
      undo.at = Date.now(); BULK.undo = undo; clearTimeout(BULK.undoTimer); BULK.undoTimer = setTimeout(() => { BULK.undo = null; }, UNDO_MS);
      toastUndo(`${nAssets(plan.length)} updated: ${label}${skipped.length ? ` (${skipped.length} skipped)` : ''}`);
    };
    if (API.on) runSync().then(offer); else offer();
  }
  function bulkUndo() {
    const u = BULK.undo;
    if (!u || Date.now() - u.at > UNDO_MS + 500) { toast('It’s too late to undo that'); BULK.undo = null; return; }
    BULK.undo = null; clearTimeout(BULK.undoTimer);
    const ts = now(), m = assetMap();
    let restored = 0;
    u.entries.forEach((e) => {
      const a = m.get(e.id); if (!a) return;
      if (u.op === 'product') { const p = P(u.v); if (p && p.assets.includes(e.id)) { p.assets = p.assets.filter((x) => x !== e.id); restored++; } return; }
      if (u.op === 'follow') { if (a.followers.includes(db.currentUser)) { a.followers = a.followers.filter((x) => x !== db.currentUser); restored++; } return; }
      const changes = [];
      Object.keys(e.prev).forEach((k) => {  // only put back what is still as the bulk change left it
        if (JSON.stringify(a[k] == null ? null : a[k]) !== JSON.stringify(e.applied[k] == null ? null : e.applied[k])) return;
        changes.push(k === 'certified' ? { field: 'certified', from: 'Not certified', to: 'Certified' } : { field: k, from: a[k] == null ? null : a[k], to: e.prev[k] });
        a[k] = e.prev[k];
      });
      if (changes.length) { recordVersion(a, changes); a.updatedAt = ts; restored++; }
    });
    if (!restored) { toast('Nothing to undo: those assets have changed since'); return; }
    log(null, 'bulk updated', `Undid: ${u.label}`);
    save(); toast(`Undone on ${nAssets(restored)}`); if ($('#cat-body')) renderCat(); else render();
  }
  function toastUndo(msg) {
    const t = $('#toast'); t.innerHTML = `${esc(msg)} <button class="toast-undo" data-act="bulk-undo">Undo</button>`;
    t.classList.add('show', 'has-action');
    clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show', 'has-action'), UNDO_MS);
  }
  /* the sticky bar under the catalog list */
  function bulkBar(list) {
    const n = BULK.sel.size;
    if (!n) return '';
    const visible = new Set(list.map((a) => a.id)), hidden = [...BULK.sel].filter((id) => !visible.has(id)).length;
    return `<div class="bulk-bar" role="region" aria-label="Selected assets"><b>${n} selected</b>${hidden ? `<span class="faint small">${hidden} not shown with these filters</span>` : ''}
      <button class="btn sm ghost" data-act="bulk-clear">Clear</button><span class="grow"></span>
      <details class="menu up"><summary class="btn sm primary">Edit selected ▾</summary><div class="menu-list">${BULK_MENU.map(([op, l]) => `<button data-act="bulk-do" data-op="${op}"${op === 'delete' ? ' class="danger"' : ''}>${l}</button>`).join('')}</div></details></div>`;
  }
  /* the strip above the list: select everything that matches, or say that everything is selected */
  function bulkBanner(list, shown) {
    const n = BULK.sel.size;
    if (!n || list.length <= shown.length) return '';
    const allShown = shown.every((a) => BULK.sel.has(a.id)), allMatching = list.every((a) => BULK.sel.has(a.id));
    if (allMatching) return `<div class="bulk-banner">All ${list.length} matching assets are selected. <button class="linkish" data-act="bulk-clear">Clear selection</button></div>`;
    return allShown ? `<div class="bulk-banner">The ${shown.length} shown are selected. <button class="linkish" data-act="bulk-all">Select all ${list.length} matching</button></div>` : '';
  }
  const BULK_ACTIONS = {
    'bulk-do': (el) => bulkForm(el.dataset.op),
    'bulk-clear': () => { BULK.sel.clear(); renderCat(); },
    'bulk-all': () => { catFiltered().forEach((a) => BULK.sel.add(a.id)); renderCat(); },
    'bulk-undo': bulkUndo,
    'cat-more': () => { BULK.limit += 100; renderCat(); },
  };
  const BULK_CHANGE_ACTIONS = {
    'bulk-toggle': (t) => { if (t.checked) BULK.sel.add(t.dataset.id); else BULK.sel.delete(t.dataset.id); renderCat(); const el = $(`#cat-body input[data-id="${CSS.escape(t.dataset.id)}"]`); if (el) el.focus(); },
    'bulk-page': (t) => {
      const shown = catSorted().list.slice(0, BULK.limit);
      shown.forEach((a) => (t.checked ? BULK.sel.add(a.id) : BULK.sel.delete(a.id)));
      renderCat(); const el = $('#bulkPage'); if (el) el.focus();
    },
  };
  const BULK_FORMS = {
    bulk(f) { bulkApply(f.dataset.op, f.value ? f.value.value : ''); },
  };

  /* ---------------- AI: suggestions inbox and Settings → AI ---------------- */
  // Claude never writes to the catalog. What it proposes lands in the suggestions inbox, and a person accepts it: the change is then
  // applied in their name, with their permissions (the server checks it exactly like a manual edit). Settings → AI is for admins.
  const AIS = { pending: 0, capped: false, ver: null, status: 'pending', asset: '', feature: '', key: '', list: [], total: 0, sel: new Set(), loading: false, settings: null };
  const SUGG_STATUSES = [['pending', 'Pending'], ['accepted', 'Accepted'], ['rejected', 'Rejected'], ['superseded', 'Set aside']];
  const SUGG_FIELD = { description: 'Description', classifications: 'Classification', represents: 'Business term', rule: 'Quality rule' };
  const SUGG_FEATURES = [['', 'All'], ['classify', 'Labels'], ['describe', 'Descriptions'], ['glossary', 'Term links'], ['rules', 'Rule ideas'], ['dev', 'Test']];
  const AI_MODEL_NAMES = { 'claude-opus-5-5': 'Claude Opus 5.5', 'claude-sonnet-5-5': 'Claude Sonnet 5.5', 'claude-haiku-5-5': 'Claude Haiku 5.5' };  // mirrors ai.MODELS on the server
  const SUGG_BULK_MAX = 100;
  const AI_MODES = [['auto', 'Auto: use Claude only if ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN is set on the server'],
    ['on', 'On: use any credential the server finds, including an ant auth login profile'], ['off', 'Off: never call Claude']];

  /* ---- the inbox ---- */
  function aiLoadCount() {
    if (!API.on || !can('editor')) return Promise.resolve();
    return api('GET', '/api/suggestions/count').then((r) => {
      AIS.pending = r.pending; AIS.capped = !!r.capped;
      const p = (parseHash().parts[0] || 'home');
      renderNav(p === 'asset' ? 'catalog' : p === 'product' ? 'domains' : p === 'ask' ? 'home' : p);
    }).catch(() => {});
  }
  function vSuggestions(q) {
    AIS.status = SUGG_STATUSES.some((s) => s[0] === q.get('status')) ? q.get('status') : 'pending';
    AIS.asset = q.get('asset') || '';
    const asset = AIS.asset ? A(AIS.asset) : null;
    const chip = ([k, l]) => `<a href="#/suggestions?status=${k}${AIS.asset ? '&asset=' + encodeURIComponent(AIS.asset) : ''}" data-act="sugg-status" data-status="${k}" class="${k === AIS.status ? 'on' : ''}">${l}${k === 'pending' && AIS.pending ? ` (${AIS.capped ? '500+' : AIS.pending})` : ''}</a>`;
    return `<div class="page-head"><div><h1>AI suggestions</h1><p class="sub">Changes Claude proposed. Nothing changes until someone accepts it, and accepting applies it in your name, with your permissions.</p></div>
      <div class="actions"><select class="inp sm" aria-label="Filter by kind" data-act-change="sugg-feature">${opts(SUGG_FEATURES, AIS.feature)}</select>${aiRunButton()}<div class="seg">${SUGG_STATUSES.map(chip).join('')}</div></div></div>
      ${AIS.asset ? `<div class="notice small"><div class="grow">Showing suggestions for <b>${esc(asset ? asset.name : AIS.asset)}</b> · <a href="#/suggestions?status=${AIS.status}">Show all</a></div></div>` : ''}
      <div id="suggBody">${AIS.key === `${AIS.status}|${AIS.asset}|${AIS.feature}` ? suggBodyHtml() : '<div class="empty">Loading…</div>'}</div>${aiJobsCardHtml()}`;
  }
  function suggLoad() {
    if (!API.on || !can('editor')) return Promise.resolve();
    const key = `${AIS.status}|${AIS.asset}|${AIS.feature}`;
    AIS.loading = true;
    return api('GET', `/api/suggestions?status=${AIS.status}&limit=200${AIS.asset ? '&asset=' + encodeURIComponent(AIS.asset) : ''}${AIS.feature ? '&feature=' + encodeURIComponent(AIS.feature) : ''}`).then((r) => {
      AIS.loading = false;
      if (key !== `${AIS.status}|${AIS.asset}|${AIS.feature}`) return;
      AIS.key = key; AIS.list = r.suggestions; AIS.total = r.total;
      const ids = new Set(AIS.list.map((s) => s.id));
      AIS.sel.forEach((id) => { if (!ids.has(id)) AIS.sel.delete(id); });
      suggRender();
    }).catch((e) => { AIS.loading = false; const el = $('#suggBody'); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; });
  }
  function suggWho(s) {
    const by = s.decidedBy ? uname(s.decidedBy) : '';
    if (s.status === 'accepted') return `Accepted by ${esc(by)} ${ago(s.decidedAt)}${JSON.stringify(s.applied) !== JSON.stringify(s.proposed) ? ' (edited)' : ''}`;
    if (s.status === 'rejected') return `Rejected by ${esc(by)} ${ago(s.decidedAt)}${s.reason ? ': ' + esc(s.reason) : ''}`;
    return `Set aside${s.reason ? ': ' + esc(s.reason) : ''} ${s.decidedAt ? ago(s.decidedAt) : ''}`;
  }
  function suggValue(s, which) {
    if (s.field === 'description') {
      const t = which === 'current' ? (s.current || '') : (s.proposed || '');
      if (!t) return `<span class="faint">${which === 'current' ? 'No description' : ''}</span>`;
      return t.length > 220 ? `<details class="sugg-more"><summary>${esc(t.slice(0, 200))}… <span class="linkish">more</span></summary>${esc(t)}</details>` : esc(t);
    }
    if (s.field === 'rule') {
      if (which === 'proposed') return `${esc(s.proposed.name)} <code class="sugg-rule">${esc(s.ruleSummary || '')}</code>`;
      return (s.current || []).map((r) => esc(r.name)).join(', ') || '<span class="faint">No rules yet</span>';
    }
    if (s.field === 'classifications') {
      if (which === 'proposed') return `<span class="chip ${esc(s.proposed)}">+ ${esc(s.proposed)}</span>`;
      return (s.current || []).map((c) => `<span class="chip ${esc(c)}">${esc(c)}</span>`).join(' ') || '<span class="faint">None yet</span>';
    }
    if (which === 'proposed') return `<a href="#/asset/${esc(s.proposed)}">${esc(s.termName || s.proposed)}</a>`;
    return (s.current || []).map((id) => { const t = A(id); return t ? `<a href="#/asset/${esc(t.id)}">${esc(t.name)}</a>` : ''; }).filter(Boolean).join(', ') || '<span class="faint">No term linked yet</span>';
  }
  function suggRowHtml(s) {
    const pending = s.status === 'pending', a = A(s.assetId);
    const asset = a ? alink(a) : `<span>${esc(s.assetName || s.assetId)}</span>`;
    const model = s.model === 'dev' ? '<span class="pill grey">Test suggestion</span>' : `<span class="pill info">${esc(AI_MODEL_NAMES[s.model] || 'Claude')}</span>`;
    const conf = s.confidence != null ? `<span class="faint small">${Math.round(s.confidence * 100)}% sure</span>` : '';
    const acts = !pending ? `<span class="faint small">${suggWho(s)}</span>`
      : s.stale ? `<button class="btn sm" data-act="sugg-accept" data-id="${esc(s.id)}">Dismiss</button>`
        : `<button class="btn sm" data-act="sugg-reject" data-id="${esc(s.id)}">Reject</button><button class="btn sm" data-act="sugg-edit" data-id="${esc(s.id)}">Edit…</button><button class="btn sm primary" data-act="sugg-accept" data-id="${esc(s.id)}">Accept</button>`;
    return `<div class="task sugg">${pending ? `<input type="checkbox" aria-label="Select" data-act-change="sugg-toggle" data-id="${esc(s.id)}" ${AIS.sel.has(s.id) ? 'checked' : ''}>` : ''}
      <div class="grow"><div class="ttl">${asset} <span class="faint small">${esc(SUGG_FIELD[s.field] || s.field)}</span> ${model} ${conf}</div>
        <div class="sugg-diff"><div class="sugg-old">${suggValue(s, 'current')}</div><div class="sugg-new">${suggValue(s, 'proposed')}</div></div>
        ${s.rationale ? `<div class="note">${esc(s.rationale)}</div>` : ''}
        ${s.stale ? `<div class="faint small" style="color:var(--warn)">This changed since it was suggested (${esc(s.staleReason)}), so it can’t be applied.</div>` : ''}
        <div class="faint small">Suggested ${ago(s.createdAt)}</div></div>
      <div class="actions">${acts}</div></div>`;
  }
  function suggBodyHtml() {
    if (!AIS.list.length) return `<section class="card">${empty(AIS.status === 'pending' ? 'No suggestions waiting. When AI features are turned on, what they propose shows up here.' : 'Nothing here yet.')}</section>`;
    const pend = AIS.status === 'pending', allOn = pend && AIS.list.every((s) => AIS.sel.has(s.id));
    return `<section class="card">${pend ? `<label class="chk small" style="padding:4px 0 8px"><input type="checkbox" id="suggPage" data-act-change="sugg-page" ${allOn ? 'checked' : ''}> Select all ${AIS.list.length} on this page</label>` : ''}${AIS.list.map(suggRowHtml).join('')}</section>${suggBar()}`;
  }
  function suggRender() {
    const el = $('#suggBody'); if (!el) return;
    el.innerHTML = suggBodyHtml();
    applyGates(el);
  }
  function suggBar() {
    const n = AIS.sel.size;
    if (!n || AIS.status !== 'pending') return '';
    return `<div class="bulk-bar" role="region" aria-label="Selected suggestions"><b>${n} selected</b><button class="btn sm ghost" data-act="sugg-clear">Clear</button><span class="grow"></span>
      <button class="btn sm" data-act="sugg-bulk-reject">Reject selected</button><button class="btn sm primary" data-act="sugg-bulk-accept">Accept selected</button></div>`;
  }
  function suggEditForm(id) {
    const s = AIS.list.find((x) => x.id === id); if (!s) return;
    let field;
    if (s.field === 'description') field = `<label>Description<textarea name="value" rows="6" maxlength="5000">${esc(s.proposed)}</textarea></label>`;
    else if (s.field === 'rule') field = suggRuleFields(s);
    else if (s.field === 'classifications') field = `<label>Classification<select name="value">${opts(CLASSIFICATIONS, s.proposed)}</select></label>`;
    else field = `<label>Business term<select name="value">${opts(db.assets.filter((x) => isBiz(x) && x.id !== s.assetId).sort(byName).map((x) => [x.id, x.name]), s.proposed)}</select></label>`;
    openModal(`<form data-form="sugg-edit" data-id="${esc(id)}" class="mform"><h2>Edit, then accept</h2>
      <p class="faint small">${esc(s.assetName || '')} · ${esc(SUGG_FIELD[s.field] || s.field)}. Your version is applied in your name.</p>${field}${mActions('Accept')}</form>`);
  }
  function suggRuleFields(s) {
    const p = s.proposed, c = p.check || {}, k = c.kind, inp = (n, l, v, extra) => `<label>${l}<input name="${n}" value="${esc(v == null ? '' : v)}" ${extra || ''}></label>`;
    const kind = { regex: inp('pattern', 'Pattern', c.pattern, 'maxlength="200"'), range: inp('min', 'Minimum', c.min) + inp('max', 'Maximum', c.max),
      allowed: `<label>Allowed values (one per line)<textarea name="values" rows="4">${esc(String(c.values || '').split(', ').join('\n'))}</textarea></label>`,
      freshness: inp('hours', 'Newest load at most this many hours old', c.hours, 'type="number" min="1" max="8760" step="any"') + (s.assetType === 'Table' ? inp('column', 'Load-time column (optional)', c.column) : ''),
      row_count: inp('min_rows', 'Minimum rows', c.min, 'type="number" min="1" step="1"') }[k] || '';
    return `${inp('name', 'Name', p.name, 'maxlength="120"')}<label>Dimension<select name="dimension">${opts(DIMENSIONS, p.dimension)}</select></label>
      ${inp('threshold', 'Pass threshold (%)', p.threshold, 'type="number" min="50" max="100" step="any"')}<p class="faint small">Check: ${esc(String(k).replace('_', ' '))}</p>${kind}<input type="hidden" name="kind" value="${esc(k)}">`;
  }
  function suggRuleValue(f) {
    const g = (n) => (f[n] ? f[n].value.trim() : ''), kind = g('kind'), chk = { kind };
    if (kind === 'regex') chk.pattern = g('pattern');
    else if (kind === 'range') { if (g('min')) chk.min = g('min'); if (g('max')) chk.max = g('max'); }
    else if (kind === 'allowed') chk.values = g('values').split('\n').map((x) => x.trim()).filter(Boolean);
    else if (kind === 'freshness') { chk.hours = Number(g('hours')); if (g('column')) chk.column = g('column'); }
    else if (kind === 'row_count') chk.min_rows = Number(g('min_rows'));
    return { name: g('name'), dimension: g('dimension'), threshold: Number(g('threshold')), check: chk };
  }
  function suggDecide(decisions) {
    return api('POST', '/api/suggestions/decide', { decisions }).then((r) => {
      AIS.sel.clear();
      const n = (k) => r.results.filter((x) => x.result === k).length;
      const bits = [];
      if (r.accepted) bits.push(`Accepted ${r.accepted}`);
      if (r.rejected) bits.push(`Rejected ${r.rejected}`);
      if (r.accepted && r.results.some((x) => x.result === 'accepted' && AIS.list.some((s) => s.id === x.id && s.field === 'rule'))) bits.push('Rule added. Run checks to evaluate it');
      if (r.stale) bits.push(`${r.stale} had changed since and ${r.stale === 1 ? 'was' : 'were'} set aside`);
      const one = r.results.length === 1 ? r.results[0] : null;
      if (r.denied) bits.push(one && one.error ? one.error : `${r.denied} you can’t apply`);
      if (n('invalid')) bits.push(one && one.error ? one.error : `${n('invalid')} had a value that isn’t allowed`);
      if (n('not_found') + n('already_decided')) bits.push(`${n('not_found') + n('already_decided')} already decided or gone`);
      toast(bits.join(' · ') || 'Nothing changed');
      return refreshNow().then(() => { aiLoadCount(); return suggLoad(); });
    }).catch((e) => toast(e.message));
  }
  const suggSelected = (action) => [...AIS.sel].slice(0, SUGG_BULK_MAX).map((id) => ({ id, action }));

  /* ---- Settings → AI (admins) ---- */
  const aiMoney = (x) => '$' + Number(x || 0).toFixed(Number(x || 0) >= 0.01 || !x ? 2 : 4);
  const aiModelLabel = (m) => `${m.label.replace(/^Claude /, '')} · $${m.inputPerMTok} / $${m.outputPerMTok} per M tokens`;
  const aiCardHtml = () => `<section class="card" id="aiCard" style="margin-top:16px"><div class="card-h"><h2>AI</h2><span class="faint small">Claude in Cairn</span></div><div id="aiSettings"><div class="empty">Loading…</div></div></section>`;
  function aiOutcomeCls(o) { return o === 'ok' ? 'ok' : o === 'refused' || o === 'invalid_output' || o === 'empty' ? 'warn' : 'bad'; }
  function aiCallsHtml(calls) {
    if (!calls.length) return empty('No calls yet.');
    return calls.map((c) => `<div class="row"><span class="faint small" style="width:72px;flex:none">${ago(c.at)}</span><div class="grow" style="min-width:0"><div class="ellipsis small"><b>${esc(c.feature)}</b> · ${esc(c.servedModel || c.model)} · ${esc(c.actor === 'system' ? 'Cairn (automated)' : uname(c.actor))}</div>
      <div class="faint small">${fmtNum(c.inputTokens)} in / ${fmtNum(c.outputTokens)} out · ${aiMoney(c.costUsd)}${c.egress === 'samples' ? ' · with sample values' : ''}</div></div>${pill(c.outcome, aiOutcomeCls(c.outcome))}</div>`).join('');
  }
  function aiSettingsHtml(r, calls) {
    const s = r.settings, lk = r.locks, u = r.usage;
    const ok = r.status.available;
    const lockNote = (t) => (t ? `<div class="faint small">Set on the server (<code>${esc(t)}</code>)</div>` : '');
    const feat = r.features.map((f) => { const v = s.features[f.id] || {}; return `<div class="row ai-feat" data-feature="${esc(f.id)}"><label class="chk grow"><input type="checkbox" data-k="enabled" ${v.enabled ? 'checked' : ''}> ${esc(f.label)}</label>
      <select class="inp sm" data-k="model">${opts(r.models.map((m) => [m.id, aiModelLabel(m)]), v.model || f.defaultModel)}</select></div>`; }).join('');
    return `<p class="small" style="margin-top:-4px">${ok ? '<span class="pill ok">Available</span> Claude is available on this server.' : `<span class="pill warn">Not available</span> ${esc(r.status.reason || '')}. Set <code>ANTHROPIC_API_KEY</code>, or run <code>ant auth login</code> as the user that runs Cairn and choose On below, then restart.`}</p>
      <div id="aiForm">
      <label class="small"><b>Use Claude</b><select class="inp" id="aiMode" ${lk.enabled ? 'disabled' : ''}>${opts(AI_MODES, s.enabled)}</select></label>${lk.enabled ? `<div class="faint small">Turned off on the server (<code>${esc(lk.enabled)}</code>)</div>` : ''}
      <h4 style="margin-top:14px">What Claude may see</h4>
      <div class="radios"><label class="chk"><input type="radio" name="aiEgress" value="metadata" data-act-change="ai-egress" ${s.egress === 'metadata' ? 'checked' : ''} ${lk.egress ? 'disabled' : ''}> Catalog metadata only (recommended): names, types, descriptions, classifications, lineage and profile percentages</label>
      <label class="chk"><input type="radio" name="aiEgress" value="metadata+samples" data-act-change="ai-egress" ${s.egress === 'metadata+samples' ? 'checked' : ''} ${lk.egress ? 'disabled' : ''}> Metadata and a few sample values. Never for columns classified PII or Sensitive, inside such a table, or detected as personal data.</label></div>${lockNote(lk.egress)}
      <h4 style="margin-top:14px">Monthly budget (USD)</h4>
      <input class="inp" id="aiCap" type="number" min="0" step="1" value="${esc(s.monthlyCapUsd)}" style="width:120px"> <span class="faint small">0 means no calls. Each person is limited to ${r.userLimitPerHour || 'unlimited'} calls an hour.</span>${lk.monthlyCapUsd ? `<div class="faint small">Lowered on the server (<code>${esc(lk.monthlyCapUsd)}</code>): the budget in force is ${aiMoney(r.effective.monthlyCapUsd)}</div>` : ''}
      <div class="small" style="margin-top:6px">${aiMoney(u.spentUsd)} of ${aiMoney(u.capUsd)} this month${u.jobsReservedUsd ? ` · ${aiMoney(u.jobsReservedUsd)} held for running bulk runs` : ''} · ${fmtNum(u.calls)} call${u.calls === 1 ? '' : 's'}</div>
      <h4 style="margin-top:14px">Features</h4>${feat}<div class="faint small" style="margin-top:6px">Bulk runs use the Message Batches API at half price. Results are kept by Anthropic for 29 days.</div>
      <div class="row" style="margin-top:12px;gap:8px"><button class="btn primary" data-act="ai-save">Save</button><button class="btn" data-act="ai-test">Test connection</button></div></div>
      <h4 style="margin-top:16px">Recent calls</h4><div id="aiCalls">${aiCallsHtml(calls || [])}</div>`;
  }
  function aiLoadSettings() {
    if (!API.on || !can('admin')) return;
    Promise.all([api('GET', '/api/ai/settings'), api('GET', '/api/ai/calls?limit=20')]).then(([r, c]) => {
      AIS.settings = r;
      const el = $('#aiSettings'); if (el) { el.innerHTML = aiSettingsHtml(r, c.calls); applyGates(el); }
    }).catch((e) => { const el = $('#aiSettings'); if (el) el.innerHTML = empty(e.message); });
  }
  function aiSave() {
    const r = AIS.settings, f = $('#aiForm'); if (!r || !f) return;
    const s = r.settings, patch = {};
    const mode = $('#aiMode').value; if (!r.locks.enabled && mode !== s.enabled) patch.enabled = mode;
    const eg = f.querySelector('input[name=aiEgress]:checked'); if (eg && !r.locks.egress && eg.value !== s.egress) patch.egress = eg.value;
    const cap = Number($('#aiCap').value); if ($('#aiCap').value === '' || !isFinite(cap) || cap < 0) { toast('Enter a budget of 0 or more'); return; }
    if (cap !== s.monthlyCapUsd) patch.monthlyCapUsd = cap;
    f.querySelectorAll('.ai-feat').forEach((row) => {
      const id = row.dataset.feature, cur = s.features[id] || {}, ch = {};
      const on = row.querySelector('[data-k=enabled]').checked, model = row.querySelector('[data-k=model]').value;
      if (on !== cur.enabled) ch.enabled = on;
      if (model !== cur.model) ch.model = model;
      if (Object.keys(ch).length) (patch.features = patch.features || {})[id] = ch;
    });
    if (!Object.keys(patch).length) { toast('Nothing to save'); return; }
    api('POST', '/api/ai/settings', patch).then(() => { toast('AI settings saved'); aiLoadSettings(); }).catch((e) => toast(e.message));
  }
  function aiTest() {
    api('POST', '/api/ai/test', {}).then((r) => { toast(r.ok ? `Claude answered (${r.model}, ${aiMoney(r.costUsd)})` : `No answer: ${r.note || r.outcome}`); aiLoadSettings(); }).catch((e) => toast(e.message));
  }
  const AI_ACTIONS = {
    'sugg-accept': (el) => suggDecide([{ id: el.dataset.id, action: 'accept' }]),
    'sugg-reject': (el) => suggDecide([{ id: el.dataset.id, action: 'reject' }]),
    'sugg-edit': (el) => suggEditForm(el.dataset.id),
    'sugg-bulk-accept': () => suggDecide(suggSelected('accept')),
    'sugg-bulk-reject': () => suggDecide(suggSelected('reject')),
    'sugg-clear': () => { AIS.sel.clear(); suggRender(); },
    'sugg-status': (el) => go(el.getAttribute('href')),
    'ai-save': aiSave,
    'ai-test': aiTest,
  };
  const AI_CHANGE_ACTIONS = {
    'sugg-toggle': (t) => {
      if (t.checked && AIS.sel.size >= SUGG_BULK_MAX) { t.checked = false; toast(`Select up to ${SUGG_BULK_MAX} at a time`); return; }
      if (t.checked) AIS.sel.add(t.dataset.id); else AIS.sel.delete(t.dataset.id);
      suggRender(); const el = $(`#suggBody input[data-id="${CSS.escape(t.dataset.id)}"]`); if (el) el.focus();
    },
    'sugg-page': (t) => {
      AIS.list.slice(0, SUGG_BULK_MAX).forEach((s) => (t.checked ? AIS.sel.add(s.id) : AIS.sel.delete(s.id)));
      suggRender(); const el = $('#suggPage'); if (el) el.focus();
    },
    'ai-egress': (t) => {
      if (t.value === 'metadata+samples' && !confirm('Sample values from your sources will be sent to Anthropic. Continue?')) {
        const m = document.querySelector('input[name=aiEgress][value=metadata]'); if (m) m.checked = true;
      }
    },
  };
  const AI_FORMS = {
    'sugg-edit'(f) {
      const s = AIS.list.find((x) => x.id === f.dataset.id);
      const v = s && s.field === 'rule' ? suggRuleValue(f) : f.value.value;
      closeModal();
      suggDecide([{ id: f.dataset.id, action: 'accept', value: v }]);
    },
  };

  /* ---------------- AI: Suggest on one asset, and bulk runs ---------------- */
  // Claude's proposals always land in the suggestions inbox. Suggest asks about one asset and waits for the answer. A bulk run
  // (stewards and up) is sent in the background at half price and tracked here until it finishes. See 76-ai.js for the inbox.
  const AIR = { jobs: [], timer: null, est: null, estKey: '' };
  const AIR_FEATURE_BUTTON = {
    describe: ['Draft a description with Claude', ['Table', 'Column']],
    classify: ['Suggest data classes with Claude', ['Table', 'Column']],
    glossary: ['Suggest business terms with Claude', ['Table', 'Column', 'Report']],
    rules: ['Suggest quality rules with Claude', ['Table', 'Column']],
  };
  const AIR_JOB_PILL = { running: 'info', canceling: 'info', collecting: 'info', submitting: 'info', done: 'ok', canceled: 'grey', lost: 'bad', failed: 'bad' };
  const aiCanFeature = (f) => !!(API.on && can('editor') && API.me && API.me.ai && API.me.ai.features && API.me.ai.features[f]);
  const aiMoney2 = (x) => '$' + Number(x || 0).toFixed(Number(x || 0) >= 1 || !x ? 2 : 4);

  function aiSuggestMenu(a) {
    return Object.keys(AIR_FEATURE_BUTTON).filter((f) => aiCanFeature(f) && AIR_FEATURE_BUTTON[f][1].includes(a.type) && (f !== 'rules' || a.source))
      .map((f) => `<button data-act="ai-suggest" data-feature="${f}" data-id="${esc(a.id)}">${esc(AIR_FEATURE_BUTTON[f][0])}</button>`).join('');
  }
  function aiSuggest(el) {
    const id = el.dataset.id, feature = el.dataset.feature;
    el.disabled = true;
    toast('Asking Claude…');
    api('POST', '/api/ai/suggest', { assetId: id, feature }).then((r) => {
      el.disabled = false;
      if (r.ok && r.created && r.created.length) {
        const t = $('#toast'), n = r.created.length;
        t.innerHTML = `Claude suggested ${n} change${n === 1 ? '' : 's'} · <a href="#/suggestions?asset=${encodeURIComponent(id)}">Review</a>`;
        t.classList.add('show'); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), 6000);
        aiLoadAssetNotice(id); aiLoadCount();
      } else toast(r.note || 'Claude had nothing to add.');
    }).catch((e) => { el.disabled = false; toast(e.message); });
  }
  const aiAssetNotice = () => '<div id="aiAssetNotice"></div>';
  function aiLoadAssetNotice(id) {
    if (!API.on || !can('editor')) return;
    api('GET', `/api/suggestions?asset=${encodeURIComponent(id)}&limit=1`).then((r) => {
      const el = $('#aiAssetNotice'); if (!el) return;
      el.innerHTML = r.total > 0 ? `<div class="notice small"><div class="grow">${r.total} AI suggestion${r.total === 1 ? '' : 's'} waiting for this asset · <a href="#/suggestions?asset=${encodeURIComponent(id)}">Review</a></div></div>` : '';
    }).catch(() => {});
  }

  /* ---- bulk runs ---- */
  function aiRunButton() {
    return API.on && can('steward') && API.me && API.me.ai && API.me.ai.bulk ? '<button class="btn" data-act="ai-run-open">Run on many assets…</button>' : '';
  }
  function aiRunForm() {
    const feats = ['classify', 'describe', 'glossary'].filter(aiCanFeature);
    if (!feats.length) { toast('No bulk-capable AI feature is turned on'); return; }
    AIR.est = null; AIR.estKey = '';
    openModal(`<form data-form="ai-run" class="mform"><h2>Run Claude on many assets</h2>
      <p class="faint small">Runs in the background at half price, usually within an hour. Everything it proposes goes to the inbox for review.</p>
      <label>What to suggest<select name="feature" data-act-change="ai-run-scope">${opts(feats.map((f) => [f, AIR_FEATURE_BUTTON[f][0].replace(' with Claude', '')]), feats[0])}</select></label>
      <div class="radios"><label class="chk"><input type="radio" name="scope" value="all" checked data-act-change="ai-run-scope"> Everything</label>
        <label class="chk"><input type="radio" name="scope" value="domain" data-act-change="ai-run-scope"> A domain <select name="domain" data-act-change="ai-run-scope">${opts(db.domains.map((d) => [d.id, d.name]), '')}</select></label>
        <label class="chk"><input type="radio" name="scope" value="connection" data-act-change="ai-run-scope"> A source <select name="connection" data-act-change="ai-run-scope"><option value="">Loading…</option></select></label></div>
      <div id="aiRunResult" class="small" style="margin:8px 0">Press Estimate to see what this would cost.</div>
      <div class="m-actions"><button type="button" class="btn" data-act="close-modal">Cancel</button><button type="button" class="btn" data-act="ai-run-estimate">Estimate</button><button class="btn primary" data-act="ai-run-start" id="aiRunStart" disabled>Start</button></div></form>`);
    api('GET', '/api/connections').then((r) => {
      const s = $('#modalCard select[name=connection]'); if (s) s.innerHTML = opts((r.connections || []).map((c) => [c.id, c.name]), '');
    }).catch(() => {});
  }
  function aiRunChoice() {
    const f = $('#modalCard form'); if (!f) return null;
    const fd = new FormData(f), kind = fd.get('scope');
    const scope = kind === 'domain' ? { domain: fd.get('domain') } : kind === 'connection' ? { connection: fd.get('connection') } : {};
    return { feature: fd.get('feature'), scope };
  }
  function aiRunEstimate() {
    const ch = aiRunChoice(); if (!ch) return;
    const out = $('#aiRunResult'); out.textContent = 'Estimating…';
    api('POST', '/api/ai/jobs', Object.assign({ dryRun: true }, ch)).then((r) => {
      if (!r.ok) { out.textContent = r.note || 'Nothing to do'; return; }
      AIR.est = r; AIR.estKey = JSON.stringify(ch);
      out.textContent = `About ${fmtNum(r.items)} assets in ${fmtNum(r.requests)} requests. At most ${aiMoney2(r.estimateUsd)} (you have ${aiMoney2(r.remainingUsd)} left this month). Runs in the background at half price, usually within an hour.`;
      const b = $('#aiRunStart'); if (b) b.disabled = false;
    }).catch((e) => { out.textContent = e.message; });
  }
  function aiRunScopeChanged() {
    AIR.est = null; AIR.estKey = '';
    const b = $('#aiRunStart'); if (b) b.disabled = true;
  }
  function aiRunStart() {
    const ch = aiRunChoice();
    if (!ch || !AIR.est || AIR.estKey !== JSON.stringify(ch)) { toast('Estimate this choice first'); return; }
    api('POST', '/api/ai/jobs', ch).then((r) => {
      if (!r.ok) { toast(r.note || 'The run did not start'); return; }
      closeModal(); toast('Bulk run started'); aiJobsLoad();
    }).catch((e) => toast(e.message));
  }
  function aiJobRowHtml(j) {
    const c = j.counts || {}, fin = (c.succeeded || 0) + (c.errored || 0) + (c.expired || 0) + (c.canceled || 0);
    const open = ['submitting', 'running', 'canceling', 'collecting'].includes(j.status);
    return `<div class="row"><div class="grow" style="min-width:0"><div class="small"><b>${esc(j.featureLabel)}</b> · ${esc(uname(j.createdBy))} · ${ago(j.createdAt)} ${pill(j.status, AIR_JOB_PILL[j.status] || 'grey')}</div>
      <div class="faint small">${fin} of ${j.requests} requests · ${aiMoney2(j.costUsd)}${open && j.reservedUsd ? ` · up to ${aiMoney2(j.reservedUsd)} held` : ''} · ${j.suggestions} suggestion${j.suggestions === 1 ? '' : 's'} made${j.invalid ? `, ${j.invalid} dropped` : ''}${j.note ? ' · ' + esc(j.note) : ''}</div></div>
      ${j.canCancel ? `<button class="btn sm" data-act="ai-job-cancel" data-id="${esc(j.id)}">Cancel</button>` : ''}${open && can('admin') ? `<button class="btn sm" data-act="ai-job-poll" data-id="${esc(j.id)}">Check now</button>` : ''}</div>`;
  }
  function aiJobsCardHtml() {
    if (!(API.on && can('steward'))) return '';
    return `<section class="card" id="aiJobsCard" style="margin-top:16px"><div class="card-h"><h2>Bulk runs</h2><span class="faint small">Half price, in the background</span></div><div id="aiJobs">${aiJobsBody()}</div></section>`;
  }
  const aiJobsBody = () => (AIR.jobs.length ? AIR.jobs.map(aiJobRowHtml).join('') : empty('No bulk runs yet.'));
  function aiJobsLoad() {
    clearTimeout(AIR.timer);
    if (!API.on || !can('steward') || (parseHash().parts[0] || '') !== 'suggestions') return Promise.resolve();
    return api('GET', '/api/ai/jobs?limit=10').then((r) => {
      const before = Object.fromEntries(AIR.jobs.map((j) => [j.id, j.suggestions]));
      AIR.jobs = r.jobs;
      const el = $('#aiJobs'); if (el) { el.innerHTML = aiJobsBody(); applyGates(el); }
      if (AIR.jobs.some((j) => before[j.id] !== undefined && before[j.id] !== j.suggestions)) { suggLoad(); aiLoadCount(); }
      if (AIR.jobs.some((j) => ['submitting', 'running', 'canceling', 'collecting'].includes(j.status))) AIR.timer = setTimeout(aiJobsLoad, 30000);
    }).catch(() => {});
  }
  const AIR_ACTIONS = {
    'ai-suggest': aiSuggest,
    'ai-run-open': aiRunForm,
    'ai-run-estimate': aiRunEstimate,
    'ai-run-start': aiRunStart,
    'ai-job-cancel': (el) => { if (!confirm('Cancel this bulk run? Results that already finished are kept.')) return; api('POST', `/api/ai/jobs/${encodeURIComponent(el.dataset.id)}/cancel`, {}).then(() => { toast('Canceling…'); aiJobsLoad(); }).catch((e) => toast(e.message)); },
    'ai-job-poll': (el) => api('POST', `/api/ai/jobs/${encodeURIComponent(el.dataset.id)}/poll`, {}).then(() => aiJobsLoad()).catch((e) => toast(e.message)),
  };
  const AIR_CHANGE_ACTIONS = {
    'sugg-feature': (t) => { AIS.feature = t.value; AIS.key = ''; suggLoad(); },
    'ai-run-scope': aiRunScopeChanged,
  };
  const AIR_FORMS = { 'ai-run'() { aiRunStart(); } };

  /* ---------------- forms ---------------- */
  function suggestDomain(type) {
    const g = (TYPE_META[type] || {}).group;
    const want = { 'Business Term': 'Glossary', KPI: 'Glossary', Policy: 'Policy Set', 'Code Set': 'Reference Data', Report: 'Report Catalog' }[type]
      || { Business: 'Glossary', Governance: 'Policy Set', Analytics: 'Report Catalog' }[g] || 'Physical Data Dictionary';
    return (db.domains.find((d) => d.type === want) || db.domains[0]).id;
  }
  const mActions = (label) => `<div class="m-actions"><button type="button" class="btn" data-act="close-modal">Cancel</button><button class="btn primary">${label}</button></div>`;
  function assetForm(a, presetType) {
    const isNew = !a;
    a = a || { name: '', type: presetType || 'Business Term', domainId: '', description: '', owner: db.currentUser, steward: '', classifications: [], attrs: {}, status: 'Candidate', tier: '', reviewers: [] };
    if (isNew && !a.domainId) a.domainId = suggestDomain(a.type);
    const parent = isNew ? null : parentOf(a.id);
    const containers = db.assets.filter((x) => ['Database', 'Table', 'Business Term', 'KPI'].includes(x.type) && x.id !== a.id).sort(byName);
    openModal(`<form data-form="asset" data-id="${isNew ? '' : esc(a.id)}" class="mform">
      <h2>${isNew ? 'Create asset' : 'Edit asset'}</h2>
      <label>Name<input name="name" required maxlength="160" value="${esc(a.name)}"></label>
      <div class="row2"><label>Type<select name="type">${opts(Object.keys(TYPE_META), a.type)}</select></label><label>Domain<select name="domainId">${domainOpts(a.domainId)}</select></label></div>
      <div class="row2">${isNew ? `<label>Initial status<select name="status">${opts(can('steward') ? ['Candidate', 'Accepted'] : ['Candidate'], 'Candidate')}</select></label>` : ''}<label>Criticality<select name="tier">${tierOpts(a.tier || '')}</select></label></div>
      <label>Part of / broader term <span class="faint">(optional)</span><select name="parent"><option value="">— none —</option>${opts(containers.map((x) => [x.id, `${x.type}: ${x.name}`]), parent ? parent.id : '')}</select></label>
      <label>Definition / description<textarea name="description" rows="4">${esc(a.description)}</textarea></label>
      <div class="row2"><label>Owner<select name="owner">${userOpts(a.owner, true)}</select></label><label>Steward<select name="steward">${userOpts(a.steward, true)}</select></label></div>
      ${(db.teams || []).length || a.ownerTeam ? `<label>Owning team <span class="faint">(optional)</span><select name="ownerTeam"><option value="">— No team —</option>${opts((db.teams || []).map((x) => [x.id, x.name]), a.ownerTeam || '')}</select></label>` : ''}
      <fieldset class="biz-only"${BIZ.includes(a.type) ? '' : ' hidden'}><legend>Reviewers (approve terms & KPIs)</legend>${db.users.map((u) => `<label class="chk"><input type="checkbox" name="reviewers" value="${esc(u.id)}" ${(a.reviewers || []).includes(u.id) ? 'checked' : ''}> ${esc(u.name)}</label>`).join('')}</fieldset>
      <fieldset><legend>Classification</legend>${CLASSIFICATIONS.map((c) => `<label class="chk"><input type="checkbox" name="cls" value="${c}" ${a.classifications.includes(c) ? 'checked' : ''}> ${c}</label>`).join('')}</fieldset>
      <div class="attr-slot">${attrFieldsHtml(a.type, a.attrs)}</div>
      <label>Other attributes <span class="faint">(one per line — key: value)</span><textarea name="attrs" rows="3" placeholder="Retention: 7 years">${esc(Object.entries(a.attrs || {}).filter(([k]) => !attrDefs(a.type).some((d) => d.label === k)).map(([k, v]) => k + ': ' + v).join('\n'))}</textarea></label>
      ${mActions(isNew ? 'Create' : 'Save changes')}</form>`);
  }
  function relForm(a, kind) {
    const choices = Object.entries(REL).flatMap(([t, m]) => [...(relAllowed(m, a, 'out') ? [[`${t}|out`, `${a.name} ${m.fwd} …`]] : []), ...(t === 'related' || !relAllowed(m, a, 'in') ? [] : [[`${t}|in`, `${a.name} ${m.rev} …`]])]);
    const sel = choices.some((c) => c[0] === kind) ? kind : (choices.find((c) => c[0] === 'related|out') || choices[0])[0];
    openModal(`<form data-form="rel" data-id="${esc(a.id)}" class="mform"><h2>Add relation</h2>
      <label>Relation<select name="kind">${opts(choices, sel)}</select></label>
      <label>Asset<select name="target" required>${relTargets(a, sel)}</select></label>${mActions('Add relation')}</form>`);
  }
  function relTargets(a, kind) {
    const [t, dir] = kind.split('|'), rt = REL[t];
    return assetOpts(a.id, '', (x) => !rt || relTargetOk(rt, x, dir));
  }
  function ruleForm(a) {
    openModal(`<form data-form="rule" data-id="${esc(a.id)}" class="mform"><h2>New data quality rule</h2><p class="muted" style="margin:-6px 0 0">On <b>${esc(a.name)}</b></p>
      <label>Rule name<input name="name" required placeholder="e.g. postal_code matches country format"></label>
      <div class="row2"><label>Dimension<select name="dimension">${opts(DIMENSIONS)}</select></label><label>Pass threshold (%)<input name="threshold" type="number" min="0" max="100" step="any" value="98"></label></div>
      ${API.on ? checkFields(a) : '<label>Check expression <span class="faint">(documentation only)</span><textarea name="expr" rows="2" placeholder="share of rows where email matches the address pattern"></textarea></label>'}${mActions('Create rule')}</form>`);
    syncCheckFields($('#modalCard form'));
  }
  function issueForm(a) {
    const sev = a.tier === 1 ? 'Critical' : a.tier === 2 ? 'High' : 'Medium';
    openModal(`<form data-form="issue" data-id="${esc(a.id)}" class="mform"><h2>Report a data incident</h2><p class="muted" style="margin:-6px 0 0">On <b>${esc(a.name)}</b></p>
      <label>Summary<input name="title" required placeholder="What's wrong?"></label>
      <label>Details<textarea name="note" rows="3"></textarea></label>
      <div class="row2"><label>Severity<select name="severity">${opts(SEVERITIES, sev)}</select></label><label>Assign to<select name="assignee">${userOpts(a.steward || a.owner || db.currentUser)}</select></label></div>${mActions('Open incident')}</form>`);
  }
  function resolveForm(t) {
    openModal(`<form data-form="resolve" data-id="${esc(t.id)}" class="mform"><h2>Resolve incident</h2><p class="muted" style="margin:-6px 0 0">${esc(t.title)}</p>
      <label>Resolution<select name="resolution">${opts(RESOLUTIONS)}</select></label>
      <label>Root cause<textarea name="rootCause" rows="3" required placeholder="What caused it, and what changed to fix it?"></textarea></label>${mActions('Resolve')}</form>`);
  }
  function announceForm(a, kind) {
    openModal(`<form data-form="announce" data-id="${esc(a.id)}" class="mform"><h2>Post an announcement</h2><p class="muted" style="margin:-6px 0 0">Shown on <b>${esc(a.name)}</b> and on everyone's home page while active.</p>
      <div class="row2"><label>Type<select name="kind">${opts(ANN_KINDS, kind || 'Notice')}</select></label><span></span></div>
      <label>Title<input name="title" required maxlength="120"></label>
      <label>Details<textarea name="body" rows="3" required></textarea></label>
      <div class="row2"><label>Starts<input type="date" name="start" value="${today()}" required></label><label>Ends<input type="date" name="end" value="${new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10)}" required></label></div>${mActions('Post')}</form>`);
  }
  function productForm(p) {
    const isNew = !p;
    p = p || { name: '', description: '', communityId: db.communities[0].id, owner: db.currentUser, stage: 'Ideation', consumers: '' };
    openModal(`<form data-form="product" data-id="${isNew ? '' : esc(p.id)}" class="mform"><h2>${isNew ? 'New data product' : 'Edit data product'}</h2>
      <label>Name<input name="name" required value="${esc(p.name)}"></label>
      <label>Purpose<textarea name="description" rows="3">${esc(p.description)}</textarea></label>
      <div class="row2"><label>Community<select name="communityId">${opts(db.communities.map((c) => [c.id, c.name]), p.communityId)}</select></label><label>Lifecycle stage<select name="stage">${opts(PRODUCT_STAGES, p.stage)}</select></label></div>
      <div class="row2"><label>Owner<select name="owner">${userOpts(p.owner)}</select></label><label>Consumers<input name="consumers" value="${esc(p.consumers)}" placeholder="Who relies on it?"></label></div>${mActions(isNew ? 'Create' : 'Save')}</form>`);
  }
  function productAssetForm(p, assetId) {
    if (p) openModal(`<form data-form="product-asset" data-id="${esc(p.id)}" class="mform"><h2>Add asset to ${esc(p.name)}</h2><label>Asset<select name="asset" required>${assetOpts(null, null, (a) => !p.assets.includes(a.id))}</select></label>${mActions('Add')}</form>`);
    else openModal(`<form data-form="product-asset" data-asset="${esc(assetId)}" class="mform"><h2>Add to a data product</h2>${db.products.length ? `<label>Data product<select name="product">${opts(db.products.map((x) => [x.id, x.name]))}</select></label>${mActions('Add')}` : `<p class="muted">No data products exist yet. Create one from Domains & Products.</p><div class="m-actions"><button type="button" class="btn" data-act="close-modal">Close</button></div>`}</form>`);
  }
  function contractForm(a) {
    const c = a.contract || { requiredColumns: [], freshnessHours: 24, minQuality: 98, terms: '', owner: a.owner || db.currentUser };
    const cols = childrenOf(a.id).filter((x) => x.type === 'Column').sort(byName);
    openModal(`<form data-form="contract" data-id="${esc(a.id)}" class="mform"><h2>${a.contract ? 'Edit' : 'Create'} data contract</h2><p class="muted" style="margin:-6px 0 0">For <b>${esc(a.name)}</b></p>
      <fieldset><legend>Guaranteed columns</legend>${cols.map((x) => `<label class="chk"><input type="checkbox" name="cols" value="${esc(x.id)}" ${c.requiredColumns.includes(x.id) ? 'checked' : ''}> ${esc(x.name.split('.').pop())}</label>`).join('') || '<span class="faint small">No columns cataloged for this table.</span>'}</fieldset>
      <div class="row2"><label>Freshness (max hours)<input type="number" name="freshness" min="0.1" step="any" value="${esc(c.freshnessHours)}" required></label><label>Minimum quality (%)<input type="number" name="minQuality" min="0" max="100" step="any" value="${esc(c.minQuality)}" required></label></div>
      <label>Contract owner<select name="owner">${userOpts(c.owner)}</select></label>
      <label>Terms of use<textarea name="terms" rows="3" placeholder="Who may use this data, and for what?">${esc(c.terms)}</textarea></label>${mActions(a.contract ? 'Save contract' : 'Create contract')}</form>`);
  }
  function suggestForm(a) {
    openModal(`<form data-form="suggest" data-id="${esc(a.id)}" class="mform"><h2>Suggest a change</h2><p class="muted" style="margin:-6px 0 0">Your proposal goes to ${esc(uname(a.steward || a.owner))} for review. Nothing changes until they accept it.</p>
      <label>Proposed ${isBiz(a) ? 'definition' : 'description'}<textarea name="proposed" rows="5" required>${esc(a.description)}</textarea></label>
      <label>Why? <span class="faint">(optional)</span><input name="reason" placeholder="e.g. aligns with finance’s definition"></label>${mActions('Send suggestion')}</form>`);
  }
  function kpiForm(k) {
    openModal(`<form data-form="kpi" data-id="${esc(k.id)}" class="mform"><h2>${esc(KPI_METRICS[k.metric][0])}</h2><p class="muted" style="margin:-6px 0 0">${esc(KPI_METRICS[k.metric][1])}</p><label>Target (%)<input type="number" name="target" min="0" max="100" step="any" value="${esc(k.target)}" required></label>${mActions('Save target')}</form>`);
  }
  function simpleForm(kind) {
    if (kind === 'domain') openModal(`<form data-form="domain" class="mform"><h2>New domain</h2><label>Name<input name="name" required></label><div class="row2"><label>Type<select name="type">${opts(DOMAIN_TYPES)}</select></label><label>Community<select name="communityId">${opts(db.communities.map((c) => [c.id, c.name]))}</select></label></div>${mActions('Create')}</form>`);
    if (kind === 'community') openModal(`<form data-form="community" class="mform"><h2>New community</h2><label>Name<input name="name" required></label><label>Description<textarea name="description" rows="2"></textarea></label>${mActions('Create')}</form>`);
    if (kind === 'user') openModal(`<form data-form="user" class="mform"><h2>Add person</h2><label>Full name<input name="name" required></label><label>Role<input name="role" placeholder="e.g. Data Steward · Supply Chain"></label>${mActions('Add')}</form>`);
  }

  function recordVersion(a, changes, major) {
    if (!changes.length) return;
    a.version = major ? Math.floor(a.version || 0) + 1 : Math.round(((a.version || 0.1) + 0.1) * 10) / 10;
    a.versions.push({ v: a.version, at: now(), user: db.currentUser, changes });
    if (a.versions.length > 50) a.versions.shift();
  }
  const FORMS = {
    asset(f) {
      const fd = new FormData(f), id = f.dataset.id;
      const type = fd.get('type');
      const af = readAttrFields(f, type);
      if (af.missing.length) { toast(`Fill in the required detail${af.missing.length > 1 ? 's' : ''}: ${af.missing.join(', ')}`); return; }
      const attrs = {};
      String(fd.get('attrs') || '').split('\n').forEach((l) => { const i = l.indexOf(':'); if (i > 0 && l.slice(0, i).trim()) attrs[l.slice(0, i).trim()] = l.slice(i + 1).trim(); });
      Object.assign(attrs, af.attrs);
      const data = { name: fd.get('name').trim(), type, domainId: fd.get('domainId'), description: fd.get('description').trim(), owner: fd.get('owner') || null, steward: fd.get('steward') || null, classifications: fd.getAll('cls'), attrs, tier: fd.get('tier') ? +fd.get('tier') : null };
      if (f.elements.ownerTeam) data.ownerTeam = fd.get('ownerTeam') || null;
      if (BIZ.includes(type)) data.reviewers = fd.getAll('reviewers');
      let a;
      if (id) {
        a = A(id);
        const changes = Object.keys(data).filter((k) => JSON.stringify(a[k] == null ? null : a[k]) !== JSON.stringify(data[k] == null ? null : data[k])).map((k) => ({ field: k, from: a[k], to: data[k] }));
        Object.assign(a, data, { updatedAt: now() });
        recordVersion(a, changes);
        if (changes.length) log(a, 'edited', changes.map((c) => FIELD_LABEL[c.field] || c.field).join(', ').toLowerCase());
      } else {
        a = Object.assign({ id: uid('as'), status: fd.get('status'), createdAt: now(), updatedAt: now(), comments: [], followers: [db.currentUser], votes: { up: [], down: [] }, versions: [], certified: null }, data);
        a.version = a.status === 'Accepted' ? 1 : 0.1;
        if (BIZ.includes(type) && !a.reviewers.length) a.reviewers = [a.owner || db.currentUser];
        db.assets.push(a);
        log(a, 'created');
      }
      const parent = fd.get('parent');
      const cur = inc(a.id, 'contains')[0];
      if ((cur && cur.source) !== (parent || undefined)) {
        db.relations = db.relations.filter((r) => !(r.type === 'contains' && r.target === a.id));
        if (parent) db.relations.push({ id: uid('r'), type: 'contains', source: parent, target: a.id });
      }
      save(); closeModal(); toast(id ? 'Changes saved' : 'Asset created'); go('#/asset/' + a.id);
    },
    rel(f) {
      const fd = new FormData(f), a = A(f.dataset.id), [type, dir] = fd.get('kind').split('|'), t = fd.get('target');
      const source = dir === 'out' ? a.id : t, target = dir === 'out' ? t : a.id;
      if (db.relations.some((r) => r.type === type && r.source === source && r.target === target)) { toast('That relation already exists'); return; }
      if (type === 'contains') db.relations = db.relations.filter((r) => !(r.type === 'contains' && r.target === target));
      db.relations.push({ id: uid('r'), type, source, target });
      log(a, type === 'feeds' ? 'added lineage to' : 'added a relation to', `${REL[type][dir === 'out' ? 'fwd' : 'rev']} ${(A(t) || {}).name}`);
      save(); closeModal(); toast('Relation added'); render();
    },
    rule(f) {
      const fd = new FormData(f), a = A(f.dataset.id);
      const thr = Math.max(0, Math.min(100, parseFloat(fd.get('threshold')) || 98));
      const check = readCheck(f);
      const r = { id: uid('q'), name: fd.get('name').trim(), assetId: a.id, dimension: fd.get('dimension'), threshold: thr, expr: fd.get('expr') || '', results: [] };
      if (check) r.check = check;
      db.rules.push(r);
      log(a, 'added a quality rule to', fd.get('name').trim());
      save(); closeModal(); render();
      if (check && API.on) {
        toast('Rule created — running it against the source…');
        runSync().then(() => api('POST', '/api/quality/run', { rules: [r.id] })).then((res) => refreshNow().then(() => { const x = res.results[0]; toast(x && x.status === 'error' ? 'Check failed to run: ' + x.error : x ? `${r.name}: ${x.pass.toFixed(2)}% — ${x.status === 'pass' ? 'passing' : 'failing'}` : 'Rule saved'); }))
          .catch((e) => toast(e.message));
      } else toast(API.on ? 'Rule created (manual — no check attached)' : 'Rule created — run checks to evaluate it');
    },
    issue(f) {
      const fd = new FormData(f), a = A(f.dataset.id);
      db.tasks.unshift({ id: uid('tk'), type: 'Issue', title: fd.get('title').trim(), note: fd.get('note').trim(), assetId: a.id, assignee: fd.get('assignee'), severity: fd.get('severity'), stage: 'New', status: 'Open', createdAt: now(), createdBy: db.currentUser });
      log(a, 'opened an incident on', fd.get('title').trim());
      notify([fd.get('assignee'), ...a.followers], `${fd.get('severity')} incident on ${a.name}: ${fd.get('title').trim()}`, '#/quality?tab=incidents', 'incident');
      save(); closeModal(); toast('Incident opened'); render();
    },
    resolve(f) {
      const fd = new FormData(f), t = db.tasks.find((x) => x.id === f.dataset.id);
      Object.assign(t, { stage: 'Resolved', status: 'Done', resolution: fd.get('resolution'), rootCause: fd.get('rootCause').trim(), closedAt: now() });
      const ra = A(t.assetId);
      log(ra, 'resolved an incident on', `${t.title} (${t.resolution})`);
      notify([t.createdBy, t.assignee, ...(ra ? ra.followers : [])], `Incident resolved on ${ra ? ra.name : 'an asset'}: ${t.title}`, '#/quality?tab=incidents', 'incident');
      save(); closeModal(); toast('Incident resolved'); render();
    },
    announce(f) {
      const fd = new FormData(f), a = A(f.dataset.id);
      if (fd.get('end') < fd.get('start')) { toast('End date must be after the start date'); return; }
      db.announcements.unshift({ id: uid('an'), assetId: a.id, kind: fd.get('kind'), title: fd.get('title').trim(), body: fd.get('body').trim(), start: fd.get('start'), end: fd.get('end'), by: db.currentUser, at: now() });
      log(a, 'posted an announcement on', fd.get('title').trim());
      const downstream = fd.get('kind') === 'Notice' ? [] : impactOf(a.id).flatMap((x) => [x.owner, x.steward]);
      notify([...a.followers, a.owner, a.steward, ...downstream], `${fd.get('kind')} on ${a.name}: ${fd.get('title').trim()}`, '#/asset/' + a.id, 'announcement');
      save(); closeModal(); toast('Announcement posted'); render();
    },
    comment(f) {
      const fd = new FormData(f), a = A(f.dataset.id), text = fd.get('text').trim();
      if (!text) return;
      a.comments.push({ id: uid('c'), user: db.currentUser, at: now(), text });
      log(a, 'commented on');
      const mentioned = db.users.filter((u) => text.toLowerCase().includes('@' + u.name.split(' ')[0].toLowerCase())).map((u) => u.id);
      const snippet = `“${text.slice(0, 60)}${text.length > 60 ? '…' : ''}”`;
      notify(mentioned, `${me().name} mentioned you on ${a.name}: ${snippet}`, `#/asset/${a.id}/activity`, 'mention');
      notify([...a.followers, a.owner, a.steward].filter((u) => !mentioned.includes(u)), `${me().name} commented on ${a.name}: ${snippet}`, `#/asset/${a.id}/activity`, 'comment');
      save(); render();
    },
    product(f) {
      const fd = new FormData(f), id = f.dataset.id;
      const data = { name: fd.get('name').trim(), description: fd.get('description').trim(), communityId: fd.get('communityId'), stage: fd.get('stage'), owner: fd.get('owner'), consumers: fd.get('consumers').trim() };
      let p;
      if (id) { p = P(id); Object.assign(p, data); } else { p = Object.assign({ id: uid('dp'), assets: [] }, data); db.products.push(p); }
      save(); closeModal(); toast(id ? 'Data product saved' : 'Data product created'); go('#/product/' + p.id);
    },
    'product-asset'(f) {
      const fd = new FormData(f);
      const p = P(f.dataset.id || fd.get('product')), aid = f.dataset.asset || fd.get('asset');
      if (!p || !aid) return;
      if (!p.assets.includes(aid)) p.assets.push(aid);
      log(A(aid), 'added to data product', p.name);
      save(); closeModal(); toast(`Added to ${p.name}`); render();
    },
    contract(f) {
      const fd = new FormData(f), a = A(f.dataset.id), isNew = !a.contract;
      a.contract = { requiredColumns: fd.getAll('cols'), freshnessHours: Math.max(0.1, +fd.get('freshness')), minQuality: Math.max(0, Math.min(100, +fd.get('minQuality'))), owner: fd.get('owner'), terms: fd.get('terms').trim(), since: isNew ? today() : a.contract.since };
      recordVersion(a, [{ field: 'contract', from: isNew ? 'No contract' : 'Previous contract', to: `Freshness ≤ ${a.contract.freshnessHours}h · quality ≥ ${a.contract.minQuality}% · ${a.contract.requiredColumns.length} guaranteed column(s)` }]);
      log(a, isNew ? 'created a data contract for' : 'updated the data contract for');
      notify([...impactOf(a.id).flatMap((x) => [x.owner, x.steward]), ...a.followers], `Data contract ${isNew ? 'published' : 'updated'} for ${a.name}`, `#/asset/${a.id}/contract`, 'activity');
      save(); closeModal(); toast(isNew ? 'Contract created' : 'Contract saved'); go(`#/asset/${a.id}/contract`);
    },
    suggest(f) {
      const fd = new FormData(f), a = A(f.dataset.id), proposed = fd.get('proposed').trim();
      if (proposed === (a.description || '').trim()) { toast('The proposal is the same as the current text'); return; }
      const assignee = a.steward || a.owner || db.currentUser;
      db.tasks.unshift({ id: uid('tk'), type: 'Suggestion', field: 'description', from: a.description, proposed, title: `Update ${isBiz(a) ? 'definition' : 'description'} of “${a.name}”`, note: fd.get('reason').trim(), assetId: a.id, assignee, status: 'Open', createdAt: now(), createdBy: db.currentUser });
      log(a, 'suggested a change to');
      notify([assignee], `${me().name} suggested a change to ${a.name}`, '#/tasks', 'approval');
      save(); closeModal(); toast(`Suggestion sent to ${uname(assignee)}`); render();
    },
    kpi(f) { const k = db.kpis.find((x) => x.id === f.dataset.id); k.target = Math.max(0, Math.min(100, +new FormData(f).get('target'))); save(); closeModal(); toast('Target updated'); render(); },
    domain(f) { const fd = new FormData(f); db.domains.push({ id: uid('dm'), name: fd.get('name').trim(), type: fd.get('type'), communityId: fd.get('communityId') }); save(); closeModal(); toast('Domain created'); render(); },
    community(f) { const fd = new FormData(f); db.communities.push({ id: uid('cm'), name: fd.get('name').trim(), description: fd.get('description').trim() }); save(); closeModal(); toast('Community created'); render(); },
    user(f) { const fd = new FormData(f); db.users.push({ id: uid('u'), name: fd.get('name').trim(), role: fd.get('role').trim() || 'Contributor' }); save(); closeModal(); toast('Person added'); render(); },
  };

  /* ---------------- workflow ---------------- */
  function closeApprovals(assetId, resolution) {
    db.tasks.filter((t) => t.assetId === assetId && t.status === 'Open' && t.type === 'Approval').forEach((t) => Object.assign(t, { status: 'Done', resolution, closedAt: now() }));
  }
  function workflow(a, op) {
    if (a.workflow && (op === 'approve' || op === 'reject')) { const t = myRunTask(a); if (t) decideAndSave(t, op === 'approve'); else toast('This step is waiting on someone else'); return; }
    if (op === 'submit') {
      const wf = findWorkflow(a, 'approval'), miss = missingRequired(a);
      if (miss.length) { toast(`Fill in the required detail${miss.length > 1 ? 's' : ''} first: ${miss.join(', ')}`); return; }
      if (wf) {
        const prev = a.status; a.status = 'Under Review'; a.updatedAt = now();
        recordVersion(a, [{ field: 'status', from: prev, to: 'Under Review' }]);
        startWorkflow(a, wf, 'approval'); log(a, 'submitted for review', wf.name);
        save(); toast(a.workflow ? `Submitted — ${a.workflow.steps[a.workflow.step].name} is next` : `${a.name} was approved`); render(); return;
      }
    }
    if ((op === 'reopen' || op === 'deprecate') && a.workflow) cancelRun(a);
    const next = { submit: 'Under Review', approve: 'Accepted', reject: 'Rejected', deprecate: 'Deprecated', reopen: 'Candidate' }[op];
    const verb = { submit: 'submitted for review', approve: 'approved', reject: 'rejected', deprecate: 'deprecated', reopen: 'reopened' }[op];
    const pending = db.tasks.find((t) => t.assetId === a.id && t.status === 'Open' && t.type === 'Approval');
    if ((op === 'approve' || op === 'reject') && pending && !canDecide(pending)) { toast(`Only ${uname(pending.assignee)} or another reviewer can decide this`); return; }
    if (op === 'deprecate' && !confirm(`Deprecate “${a.name}”? It will remain in the catalog but be marked as no longer in use.`)) return;
    const prev = a.status;
    a.status = next; a.updatedAt = now();
    const changes = [{ field: 'status', from: prev, to: next }];
    if (next !== 'Accepted' && a.certified) { changes.push({ field: 'certified', from: 'Certified', to: 'Not certified' }); a.certified = null; }
    recordVersion(a, changes, op === 'approve');
    if (op === 'submit') {
      const pool = (a.reviewers && a.reviewers.length ? a.reviewers : [a.owner]).filter(Boolean);
      const roles = API.roles || {};  // never yourself: another reviewer, else a steward or admin, else anyone else (the server holds to the same rule)
      const staff = db.users.find((u) => u.id !== db.currentUser && RANK[roles[u.id]] >= RANK.steward);
      const approver = pool.find((u) => u !== db.currentUser && U(u)) || (staff && staff.id) || (db.users.find((u) => u.id !== db.currentUser) || me()).id;
      db.tasks.unshift({ id: uid('tk'), type: 'Approval', title: `Approve “${a.name}”`, assetId: a.id, assignee: approver, status: 'Open', createdAt: now(), createdBy: db.currentUser, note: `Review the ${a.type.toLowerCase()} and approve it for enterprise use.` });
      notify([approver], `${me().name} asked you to approve “${a.name}”`, '#/asset/' + a.id, 'approval');
    }
    if (op === 'approve' || op === 'reject') {
      closeApprovals(a.id, op === 'approve' ? 'Approved' : 'Rejected');
      notify([pending && pending.createdBy, a.owner, ...a.followers], `“${a.name}” was ${op === 'approve' ? 'approved' : 'rejected'} by ${me().name}`, '#/asset/' + a.id, 'outcome');
    }
    log(a, verb);
    save(); toast(`${a.name}: ${next}`); render();
  }
  function runChecks() {
    let opened = 0;
    db.rules.forEach((r) => {
      const wasPassing = r.results.length ? rulePass(r) : true;
      const last = r.results[r.results.length - 1];
      const base = last ? last.pass : Math.min(100, r.threshold + 1.2);
      const d = last ? new Date(last.date + 'T12:00:00') : new Date(Date.now() - 864e5);
      d.setDate(d.getDate() + 1);
      const v = Math.max(80, Math.min(100, base + (Math.random() - 0.52) * (r.threshold >= 99.5 ? 0.4 : 1.4)));
      r.results.push({ date: d.toISOString().slice(0, 10), pass: +v.toFixed(2) });
      if (r.results.length > 30) r.results.shift();
      if (wasPassing && !rulePass(r)) {
        const a = A(r.assetId);
        if (a && !db.tasks.some((t) => t.status === 'Open' && t.ruleId === r.id)) {
          opened++;
          const sev = a.tier === 1 ? 'Critical' : a.tier === 2 ? 'High' : 'Medium';
          db.tasks.unshift({ id: uid('tk'), type: 'Issue', title: `Rule failing: ${r.name}`, ruleId: r.id, assetId: a.id, assignee: a.steward || a.owner || db.currentUser, severity: sev, stage: 'New', status: 'Open', createdAt: now(), createdBy: db.currentUser, note: `Latest result ${lastRes(r).toFixed(2)}% is below the ${r.threshold}% threshold.` });
          log(a, 'opened an incident on', `rule “${r.name}” started failing`);
          notify([a.steward || a.owner, ...a.followers], `${sev} incident: “${r.name}” is failing on ${a.name}`, '#/quality?tab=incidents', 'incident');
        }
      }
    });
    save(); toast(`Ran ${db.rules.length} checks${opened ? ` · ${opened} incident${opened > 1 ? 's' : ''} opened` : ''}`); render();
  }
  /* Remove assets and everything that only exists for them: relations, rules, incidents and tasks, announcements,
     access requests, and their place in data products. One place, so deleting one asset and deleting a hundred behave alike. */
  function removeAssets(ids) {
    // Access records stay: granted access becomes Revoked so scripts can still take the database permission away, and waiting requests are withdrawn.
    (db.access || []).filter((x) => ids.has(x.assetId)).forEach((x) => {
      const a = A(x.assetId), ts = now();
      if (x.status === 'Approved') {
        Object.assign(x, { status: 'Revoked', revokedAt: ts, revokedBy: db.currentUser, revokeReason: 'Asset deleted' });
        notify([x.requester, a && a.owner], `${uname(x.requester)}’s access to “${a ? a.name : 'an asset'}” ended because the asset was deleted${x.provisioned ? '. The database permission may need removing' : ''}`, '#/settings', 'outcome');
      } else if (x.status === 'Pending') Object.assign(x, { status: 'Withdrawn', workflow: null, lastWorkflow: Object.assign({}, x.workflow, { endedAt: ts, outcome: 'Cancelled' }), decidedAt: ts });
    });
    db.assets = db.assets.filter((x) => !ids.has(x.id));
    db.relations = db.relations.filter((r) => !ids.has(r.source) && !ids.has(r.target));
    db.rules = db.rules.filter((r) => !ids.has(r.assetId));
    db.tasks = db.tasks.filter((t) => !ids.has(t.assetId));
    db.announcements = db.announcements.filter((n) => !ids.has(n.assetId));
    db.products.forEach((p) => (p.assets = p.assets.filter((x) => !ids.has(x))));
  }
  function deleteAsset(a) {
    if (!confirm(`Delete “${a.name}”? Its relations, quality rules, incidents and announcements will also be removed. This cannot be undone.`)) return;
    const kids = descendants(a.id);
    const ids = new Set([a.id]);
    if (kids.length && confirm(`Also delete its ${kids.length} child asset(s)?`)) kids.forEach((k) => ids.add(k.id));
    removeAssets(ids);
    log(a, 'deleted');
    db.activity[0].assetId = null;
    save(); toast('Asset deleted'); go('#/catalog');
  }

  function importGlossary(text) {
    const rows = parseCSV(text);
    if (rows.length < 2) { toast('That CSV has no rows'); return; }
    const head = rows[0].map((h) => h.trim().toLowerCase());
    const col = (r, k) => { const i = head.indexOf(k); return i >= 0 ? (r[i] || '').trim() : ''; };
    if (!head.includes('name')) { toast('The CSV needs a "name" column'); return; }
    const findTerm = (n) => db.assets.find((a) => isBiz(a) && a.name.toLowerCase() === n.toLowerCase());
    const defDomain = suggestDomain('Business Term');
    let created = 0, updated = 0; const parents = [];
    rows.slice(1).forEach((r) => {
      const name = col(r, 'name'); if (!name) return;
      const type = /kpi/i.test(col(r, 'type')) ? 'KPI' : 'Business Term';
      const dom = db.domains.find((d) => d.name.toLowerCase() === col(r, 'glossary').toLowerCase());
      const steward = db.users.find((u) => u.name.toLowerCase() === col(r, 'steward').toLowerCase());
      const def = col(r, 'definition'), syn = col(r, 'synonyms');
      let t = findTerm(name);
      if (t) {
        const changes = [];
        if (def && def !== t.description) { changes.push({ field: 'description', from: t.description, to: def }); t.description = def; }
        if (syn && syn !== t.attrs.Synonyms) { const before = Object.assign({}, t.attrs); t.attrs.Synonyms = syn; changes.push({ field: 'attrs', from: before, to: Object.assign({}, t.attrs) }); }
        if (changes.length) { recordVersion(t, changes); t.updatedAt = now(); updated++; }
      } else {
        t = { id: uid('as'), name, type, domainId: dom ? dom.id : defDomain, status: 'Candidate', description: def, owner: db.currentUser, steward: steward ? steward.id : null, classifications: [], attrs: syn ? { Synonyms: syn } : {}, tier: null, certified: null, reviewers: [db.currentUser], followers: [], votes: { up: [], down: [] }, versions: [], version: 0.1, comments: [], createdAt: now(), updatedAt: now() };
        db.assets.push(t); created++;
      }
      if (col(r, 'parent')) parents.push([t, col(r, 'parent')]);
    });
    parents.forEach(([t, pn]) => { const p = findTerm(pn); if (p && p !== t && !inc(t.id, 'contains').length) db.relations.push({ id: uid('r'), type: 'contains', source: p.id, target: t.id }); });
    log(null, 'imported glossary terms', `${created} new, ${updated} updated`);
    save(); toast(`Imported ${created} new and updated ${updated} term${updated === 1 ? '' : 's'}`); render();
  }
  function download(name, text, type) {
    const blob = new Blob([text], { type }), url = URL.createObjectURL(blob), el = document.createElement('a');
    el.href = url; el.download = name; document.body.appendChild(el); el.click(); el.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const csvCell = (v) => { const s = String(v == null ? '' : v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  const toggle = (arr, v) => { const i = arr.indexOf(v); if (i >= 0) arr.splice(i, 1); else arr.push(v); return i < 0; };

  /* ---------------- workflow engine: multi-step approval, certification and data access ---------------- */
  // A run is stored on its holder with a copy of the steps it started with, so editing a workflow
  // later never changes requests already in flight. Each step opens one task per assignee.
  // The holder is the asset for approval and certification runs, and the access request itself for
  // access runs, because many people can ask for access to the same asset at the same time. Tasks of an
  // access run carry accessId as well as assetId; assignees are always worked out from the asset.
  const WF_TRIGGERS = { approval: 'Approval — when someone submits an asset for review', certification: 'Certification — when someone requests certification', access: 'Access — when someone requests access to data' };
  const ASSIGNEE_RULES = [['steward', 'The asset’s steward'], ['owner', 'The asset’s owner'], ['reviewers', 'The asset’s reviewers'], ['owner-team', 'The asset’s owning team'], ['role:steward', 'Any steward or admin'], ['role:admin', 'Any admin']];
  function assigneeLabel(v) {
    if (v && v.startsWith('user:')) return uname(v.slice(5));
    if (v && v.startsWith('team:')) return 'Team: ' + teamName(v.slice(5));
    return (ASSIGNEE_RULES.find((x) => x[0] === v) || [0, v])[1];
  }
  /* The shared activity feed says only that access changed on an asset: who asked, why and why it ended stay on the request itself,
     which only the people involved can see. The server writes the same words, and rewrites older entries to them. */
  const ACCESS_LOG = 'changed access on';
  const isAccessItem = (h) => !!h && !!h.requester && !h.type;
  const holderAsset = (h) => (isAccessItem(h) ? A(h.assetId) : h);
  /* the purpose of an access request is read from the request (which approvers can see), not copied into the task */
  const accessPurpose = (t) => { const x = t.accessId && (db.access || []).find((y) => y.id === t.accessId); return x && x.purpose ? `<div class="note"><b>Purpose:</b> ${esc(x.purpose)}</div>` : ''; };
  const holderOfTask = (t) => (t.accessId ? (db.access || []).find((x) => x.id === t.accessId) : A(t.assetId));
  /* an asset counts as sensitive here when it, or any column inside it, is classified PII or Sensitive */
  const sensitiveForRun = (a) => !!a && (sensitive(a) || descendants(a.id).some(sensitive));
  /* the steps of a run that will run. Only access workflows can skip a step (one for personal data only); at least the first step always runs. */
  function activeSteps(run, a) {
    const sens = sensitiveForRun(a);
    const act = run.steps.map((s, i) => (run.trigger === 'access' && s.onlyIfSensitive && !sens ? -1 : i)).filter((i) => i >= 0);
    return act.length ? act : [0];
  }
  function findWorkflow(a, trigger) {
    const list = (db.workflows || []).filter((w) => w.active && w.trigger === trigger && (w.steps || []).length && (!(w.types || []).length || w.types.includes(a.type)));
    return list.find((w) => (w.types || []).length) || list[0] || null;  // a workflow for this exact type wins over a catch-all
  }
  const teamPeople = (id) => { const t = T(id); return t ? (t.members && t.members.length ? t.members : t.leads || []) : []; };
  /* the team a step is routed to, if its rule names one */
  function routeTeam(step, a) {
    const v = step.assignee || '';
    if (v.startsWith('team:') && T(v.slice(5))) return v.slice(5);
    return v === 'owner-team' && a.ownerTeam && T(a.ownerTeam) ? a.ownerTeam : null;
  }
  function stepAssignees(step, a, acc, submitter) {
    const v = step.assignee || 'owner';
    let list = [];
    if (v === 'reviewers') list = a.reviewers && a.reviewers.length ? a.reviewers : [a.owner];
    else if (v === 'owner') list = [a.owner];
    else if (v === 'steward') list = [a.steward || a.owner];
    else if (v === 'owner-team') list = a.ownerTeam ? teamPeople(a.ownerTeam) : [];
    else if (v.startsWith('team:')) list = teamPeople(v.slice(5));
    else if (v.startsWith('role:')) {
      const need = v.slice(5), roles = API.roles || {};
      list = API.on ? db.users.filter((u) => roles[u.id] && RANK[roles[u.id]] >= RANK[need]).map((u) => u.id) : [a.steward || a.owner];
    } else if (v.startsWith('user:')) list = [v.slice(5)];
    if (v === 'owner-team' && !list.length) list = [a.owner];  // an asset with no owning team goes to its owner
    list = [...new Set(list.filter((u) => u && U(u)))];
    const requester = acc && acc.requester;
    if (acc) {  // an access request never goes to its requester; with nobody else on the route it goes to the owner or steward, then any steward or admin
      let who = list.filter((u) => u !== requester);
      if (!who.length) who = [a.owner, a.steward].filter((u) => u && U(u) && u !== requester).slice(0, 1);
      if (!who.length) { const roles = API.roles || {}; who = db.users.filter((u) => u.id !== requester && RANK[roles[u.id]] >= RANK.steward).slice(0, 1).map((u) => u.id); }
      const fresh = who.filter((u) => u !== db.currentUser);  // and nobody signs off two steps of the same request when someone else can
      return fresh.length ? fresh : who;
    }
    const by = submitter || db.currentUser;  // the person who submitted: they don't sign off their own request when someone else can (the server holds to the same rule)
    const others = list.filter((u) => u !== by), fresh = others.filter((u) => u !== db.currentUser);  // and, if possible, nobody signs off two steps
    if (fresh.length) return fresh;
    if (others.length) return others;
    const roles = API.roles || {};  // nobody else on the route: the owner or steward, then any steward or admin, but never the submitter (the server holds to the same rule)
    let who = [a.owner, a.steward].filter((u) => u && U(u) && u !== by).slice(0, 1);
    if (!who.length) who = db.users.filter((u) => u.id !== by && RANK[roles[u.id]] >= RANK.steward).slice(0, 1).map((u) => u.id);
    return who.length ? who : list.length ? list : [a.owner || db.currentUser];
  }
  function startWorkflow(h, wf, trigger) {
    h.workflow = { id: uid('run'), wf: wf.id, name: wf.name, trigger, step: 0, steps: JSON.parse(JSON.stringify(wf.steps)), onReject: wf.onReject || '', startedAt: now(), by: db.currentUser, history: [] };
    openStep(h);
  }
  function openStep(h) {
    const acc = isAccessItem(h) ? h : null, a = holderAsset(h), run = h.workflow;
    const act = activeSteps(run, a);
    let step = run.steps[run.step];
    while (step && !act.includes(run.step)) {  // a step for personal data only: skip it when there is none
      run.history.push({ step: run.step, name: step.name, user: run.by, at: now(), decision: 'Skipped' });
      run.step++; step = run.steps[run.step];
    }
    if (!step) { run.step = run.steps.length - 1; finishRun(h, 'Approved'); return; }
    const who = stepAssignees(step, a, acc, run.by), team = routeTeam(step, a);
    if (!who.length) { toast(`Nobody can approve “${step.name}” for ${a.name}. Ask a steward to set an owner.`); return; }
    const due = step.dueDays ? new Date(Date.now() + step.dueDays * 864e5).toISOString() : null;
    const all = step.mode === 'all' && who.length > 1 ? ' Everyone assigned must approve.' : '';
    who.forEach((u) => db.tasks.unshift(acc
      ? { id: uid('tk'), type: 'Access', title: `Access request: ${a.name} for ${uname(acc.requester)}`, assetId: a.id, accessId: acc.id, assignee: u, status: 'Open', createdAt: now(), createdBy: run.by, dueAt: due,
        run: run.id, wfStep: run.step, wfName: run.name, ...(team ? { teamId: team } : {}), note: `${step.name}, step ${run.step + 1} of ${run.steps.length}. ${acc.level} access ${durationText(acc)}.${all}` }
      : { id: uid('tk'), type: 'Approval', title: `${step.name}: “${a.name}”`, assetId: a.id, assignee: u, status: 'Open', createdAt: now(), createdBy: run.by, dueAt: due,
        run: run.id, wfStep: run.step, wfName: run.name, ...(team ? { teamId: team } : {}), note: `Step ${run.step + 1} of ${run.steps.length} in ${run.name}${run.trigger === 'certification' ? ' (certification request)' : ''}.${all}` }));
    if (acc) notify(who, `${uname(acc.requester)} asked for access to “${a.name}”: your ${step.name.toLowerCase()} is needed`, `#/asset/${a.id}/access`, 'approval');
    else notify(who, `${run.name}: ${uname(run.by)} needs your ${step.name.toLowerCase()} of “${a.name}”`, '#/asset/' + a.id, 'approval');
  }
  const closeTasks = (list, resolution) => list.forEach((x) => Object.assign(x, { status: 'Done', resolution, closedAt: now() }));
  function decideStep(t, approve) {
    const h = holderOfTask(t), run = h && h.workflow;
    if (!run || run.id !== t.run) { closeTasks([t], 'Cancelled'); return 'stale'; }
    const a = holderAsset(h), step = run.steps[run.step];
    const open = db.tasks.filter((x) => x.run === run.id && x.wfStep === run.step && x.status === 'Open');
    Object.assign(t, { status: 'Done', resolution: approve ? 'Approved' : 'Rejected', closedAt: now(), decidedBy: db.currentUser });
    run.history.push(Object.assign({ step: run.step, name: step.name, user: db.currentUser, at: now(), decision: approve ? 'Approved' : 'Rejected' }, t.assignee !== db.currentUser ? { onBehalfOf: t.assignee } : {}));
    const rest = open.filter((x) => x !== t);
    if (!approve) { closeTasks(rest, 'Not needed'); finishRun(h, 'Rejected'); return 'rejected'; }
    if (step.mode === 'all' && rest.length) { if (isAccessItem(h)) log(a, ACCESS_LOG); else log(a, 'approved a step of', `${step.name} (${run.name}), waiting on ${rest.map((x) => uname(x.assignee)).join(', ')}`); return 'waiting'; }
    closeTasks(rest, 'Not needed');
    if (run.step + 1 < run.steps.length) {
      if (isAccessItem(h)) log(a, ACCESS_LOG); else log(a, 'approved a step of', `${step.name} (${run.name})`);
      run.step++;
      openStep(h);
      return h.workflow ? 'next' : 'done';
    }
    finishRun(h, 'Approved');
    return 'done';
  }
  function finishRun(h, outcome) {
    if (isAccessItem(h)) { finishAccess(h, outcome); return; }
    const a = h, run = a.workflow, changes = [];
    if (run.trigger === 'approval') {
      const prev = a.status, next = outcome === 'Approved' ? 'Accepted' : outcome === 'Cancelled' ? 'Candidate' : run.onReject || 'Rejected';
      a.status = next;
      changes.push({ field: 'status', from: prev, to: next });
      if (next !== 'Accepted' && a.certified) { changes.push({ field: 'certified', from: 'Certified', to: 'Not certified' }); a.certified = null; }
    } else if (outcome === 'Approved') {
      a.certified = { by: db.currentUser, at: now() };
      changes.push({ field: 'certified', from: 'Not certified', to: 'Certified' });
    }
    a.lastWorkflow = Object.assign({}, run, { endedAt: now(), outcome });
    a.workflow = null;
    a.updatedAt = now();
    recordVersion(a, changes, run.trigger === 'approval' && outcome === 'Approved');
    const what = run.trigger === 'certification' ? (outcome === 'Approved' ? 'certified' : outcome === 'Cancelled' ? 'withdrew certification request for' : 'declined certification of')
      : outcome === 'Approved' ? 'approved' : outcome === 'Cancelled' ? 'withdrew the review of' : 'rejected';
    log(a, what, run.name);
    if (outcome !== 'Cancelled') notify([run.by, a.owner, ...a.followers], `“${a.name}” was ${run.trigger === 'certification' ? (outcome === 'Approved' ? 'certified' : 'not certified') : outcome.toLowerCase()} — ${run.name}`, '#/asset/' + a.id, 'outcome');
  }
  /* the end of an access run: the request itself records the decision */
  function finishAccess(acc, outcome) {
    const run = acc.workflow, a = A(acc.assetId), ts = now();
    acc.lastWorkflow = Object.assign({}, run, { endedAt: ts, outcome });
    acc.workflow = null;
    if (outcome === 'Approved') Object.assign(acc, { status: 'Approved', decidedAt: ts, decidedBy: db.currentUser, expiresAt: acc.durationDays ? new Date(Date.now() + acc.durationDays * 864e5).toISOString() : null });
    else if (outcome === 'Rejected') Object.assign(acc, { status: 'Denied', decidedAt: ts, decidedBy: db.currentUser });
    else Object.assign(acc, { status: 'Withdrawn', decidedAt: ts });
    log(a, ACCESS_LOG);
    const href = `#/asset/${a.id}/access`;
    if (outcome === 'Approved') notify([acc.requester], `Your access to “${a.name}” was approved (${acc.level}${acc.expiresAt ? ', until ' + fmtDate(acc.expiresAt) : ''}). Your data team still has to set up the database permission.`, href, 'outcome');
    else if (outcome === 'Rejected') notify([acc.requester], `Your request for access to “${a.name}” was denied by ${me().name}`, href, 'outcome');
  }
  function cancelRun(h) {
    const run = h.workflow;
    closeTasks(db.tasks.filter((x) => x.run === run.id && x.status === 'Open'), 'Cancelled');
    run.history.push({ step: run.step, name: run.steps[run.step].name, user: db.currentUser, at: now(), decision: 'Cancelled' });
    finishRun(h, 'Cancelled');
  }
  const canCancelRun = (h) => h.workflow && (h.workflow.by === db.currentUser || can('admin'));
  const myRunTask = (h) => h.workflow && db.tasks.find((t) => t.run === h.workflow.id && t.wfStep === h.workflow.step && t.status === 'Open' && (t.assignee === db.currentUser || (API.on && can('admin'))));
  function dueLabel(t) {
    if (!t.dueAt || t.status !== 'Open') return '';
    const days = Math.ceil((new Date(t.dueAt) - Date.now()) / 864e5);
    return days < 0 ? `<span class="pill bad">Overdue ${-days}d</span>` : `<span class="pill ${days <= 1 ? 'warn' : 'grey'}">Due ${days === 0 ? 'today' : days === 1 ? 'tomorrow' : 'in ' + days + 'd'}</span>`;
  }
  /* one line of a run's history */
  const historyLine = (h) => (h.decision === 'Skipped' ? `${esc(h.name)}: skipped, no personal data` : `${esc(h.name)}: ${esc(h.decision.toLowerCase())} by ${esc(uname(h.user))}${h.onBehalfOf ? ` for ${esc(uname(h.onBehalfOf))}` : ''} · ${ago(h.at)}`);
  /* the workflow banner on an asset page, or on one access request */
  function workflowPanel(h) {
    const run = h.workflow;
    if (!run) return '';
    const acc = isAccessItem(h);
    const open = db.tasks.filter((t) => t.run === run.id && t.wfStep === run.step && t.status === 'Open');
    const mine = myRunTask(h);
    return `<div class="wf-banner"><div class="grow"><div><b>${esc(run.name)}</b> · step ${run.step + 1} of ${run.steps.length}: ${esc(run.steps[run.step].name)} — waiting on ${open.map((t) => esc(uname(t.assignee))).join(run.steps[run.step].mode === 'all' ? ' and ' : ' or ') || 'nobody'} ${open[0] ? dueLabel(open[0]) : ''}</div>
      <div class="stages wf-stages">${run.steps.map((s, i) => `<span class="${i < run.step ? 'done' : i === run.step ? 'on' : ''}" title="${esc(assigneeLabel(s.assignee))}">${esc(s.name)}</span>`).join('')}</div></div>
      <div class="actions">${mine ? `<button class="btn sm" data-act="wf-decide" data-op="reject" data-id="${esc(mine.id)}">${acc ? 'Deny' : 'Reject'}</button><button class="btn sm primary" data-act="wf-decide" data-op="approve" data-id="${esc(mine.id)}">Approve step</button>` : ''}${canCancelRun(h) ? `<button class="btn sm ghost" data-act="wf-cancel" data-id="${esc(h.id)}" data-kind="${acc ? 'access' : 'asset'}">Withdraw request</button>` : ''}</div></div>`;
  }
  function workflowHistoryHtml(a) {
    const runs = [a.workflow, a.lastWorkflow].filter(Boolean);
    if (!runs.length) return '';
    return runs.map((r) => `<div class="side-sec"><h4>${r === a.workflow ? 'Workflow in progress' : 'Last workflow'}</h4><div class="small"><b>${esc(r.name)}</b>${r.outcome ? ` · ${pill(r.outcome, r.outcome === 'Approved' ? 'ok' : r.outcome === 'Rejected' ? 'bad' : 'grey')}` : ''}</div>
      ${(r.history || []).map((h) => `<div class="faint small">${historyLine(h)}</div>`).join('')}<div class="faint small">Requested by ${esc(uname(r.by))} · ${ago(r.startedAt)}</div></div>`).join('');
  }
  /* the name of the next step that would run, if nobody could be given it */
  function nextStepBlocked(h) {
    if (!isAccessItem(h) || !h.workflow) return '';
    const run = h.workflow, a = holderAsset(h), act = activeSteps(run, a), nxt = act.find((i) => i > run.step);
    return nxt !== undefined && !stepAssignees(run.steps[nxt], a, h).length ? run.steps[nxt].name : '';
  }
  function decideAndSave(t, approve) {
    const h = holderOfTask(t), a = h && holderAsset(h);
    if (!h || !a) { closeTasks([t], 'Cancelled'); save(); toast('That request no longer exists'); render(); return; }
    if (!canDecide(t)) { toast(`Only ${uname(t.assignee)} can decide this step`); return; }
    const blocked = approve && nextStepBlocked(h);
    if (blocked) { toast(`Nobody can approve the next step, “${blocked}”. Ask a steward to set an owner or fix the workflow first.`); return; }
    const res = decideStep(t, approve);
    save();
    const acc = isAccessItem(h), next = h.workflow ? h.workflow.steps[h.workflow.step].name : '';
    toast((acc
      ? { rejected: `Denied — ${a.name}`, waiting: 'Approved. Waiting on the other approvers.', next: `Approved — moved to “${next}”`, done: `Access approved — ${a.name}`, stale: 'That request had already ended' }
      : { rejected: `Rejected — ${a.name}`, waiting: 'Approved. Waiting on the other approvers.', next: `Approved — moved to “${next}”`, done: `${a.name}: ${a.lastWorkflow && a.lastWorkflow.trigger === 'certification' ? 'certified' : 'accepted'}`, stale: 'That request had already ended' })[res] || 'Done');
    render();
  }

  /* ---------------- events ---------------- */
  const ACTIONS = {
    'new-asset': (el) => assetForm(null, el.dataset.type),
    'edit-asset': (el) => assetForm(A(el.dataset.id)),
    'delete-asset': (el) => deleteAsset(A(el.dataset.id)),
    'report-issue': (el) => issueForm(A(el.dataset.id)),
    announce: (el) => announceForm(A(el.dataset.id), el.dataset.kind),
    'del-ann': (el) => { if (!confirm('Remove this announcement?')) return; db.announcements = db.announcements.filter((n) => n.id !== el.dataset.id); save(); render(); },
    wf: (el) => workflow(A(el.dataset.id), el.dataset.op),
    follow: (el) => { const a = A(el.dataset.id); const on = toggle(a.followers, db.currentUser); save(); toast(on ? `Following ${a.name}` : `Unfollowed ${a.name}`); render(); },
    vote: (el) => {
      const a = A(el.dataset.id), dir = el.dataset.dir, other = dir === 'up' ? 'down' : 'up';
      a.votes[other] = a.votes[other].filter((u) => u !== db.currentUser);
      toggle(a.votes[dir], db.currentUser); save(); render();
    },
    certify: (el) => {
      const a = A(el.dataset.id);
      if (a.certified) { if (!confirm(`Revoke certification of “${a.name}”?`)) return; recordVersion(a, [{ field: 'certified', from: 'Certified', to: 'Not certified' }]); a.certified = null; log(a, 'revoked certification of'); }
      else { a.certified = { by: db.currentUser, at: now() }; recordVersion(a, [{ field: 'certified', from: 'Not certified', to: 'Certified' }]); log(a, 'certified'); notify([...a.followers, a.owner, a.steward], `${a.name} was certified by ${me().name}`, '#/asset/' + a.id, 'outcome'); }
      a.updatedAt = now(); save(); toast(a.certified ? 'Asset certified' : 'Certification revoked'); render();
    },
    'add-to-product': (el) => productAssetForm(null, el.dataset.id),
    suggest: (el) => suggestForm(A(el.dataset.id)),
    'edit-contract': (el) => contractForm(A(el.dataset.id)),
    'del-contract': (el) => { const a = A(el.dataset.id); if (!confirm(`Remove the data contract for “${a.name}”?`)) return; a.contract = null; recordVersion(a, [{ field: 'contract', from: 'Contract in effect', to: 'No contract' }]); log(a, 'removed the data contract for'); save(); toast('Contract removed'); render(); },
    bell: () => { $('#bellMenu').classList.toggle('hidden'); },
    'notif-open': (el) => { const n = db.notifications.find((x) => x.id === el.dataset.id); if (n) n.read = true; save(); $('#bellMenu').classList.add('hidden'); go(n ? n.href : '#/home'); renderBell(); },
    'notif-all': () => { db.notifications.forEach((n) => { if (n.user === db.currentUser) n.read = true; }); save(); renderBell(); },
    'gl-export': () => {
      const terms = db.assets.filter(isBiz).sort(byName);
      const rows = terms.map((t) => { const p = parentOf(t.id); return [t.name, t.type, (D(t.domainId) || {}).name, t.status, t.description, t.attrs.Synonyms || '', p && isBiz(p) ? p.name : '', uname(t.steward)]; });
      download('cairn-glossary.csv', [['name', 'type', 'glossary', 'status', 'definition', 'synonyms', 'parent', 'steward'], ...rows].map((r) => r.map(csvCell).join(',')).join('\n'), 'text/csv');
    },
    'gl-import': () => {
      const inp = document.createElement('input'); inp.type = 'file'; inp.accept = '.csv,text/csv';
      inp.onchange = () => { const file = inp.files[0]; if (!file) return; const rd = new FileReader(); rd.onload = () => importGlossary(String(rd.result)); rd.readAsText(file); };
      inp.click();
    },
    'edit-product': (el) => productForm(el.dataset.id ? P(el.dataset.id) : null),
    'product-add': (el) => productAssetForm(P(el.dataset.id)),
    'product-remove': (el) => { const p = P(el.dataset.id); p.assets = p.assets.filter((x) => x !== el.dataset.asset); save(); toast('Removed from product'); render(); },
    'delete-product': (el) => { const p = P(el.dataset.id); if (!confirm(`Delete data product “${p.name}”? Its assets stay in the catalog.`)) return; db.products = db.products.filter((x) => x !== p); save(); toast('Data product deleted'); go('#/domains'); },
    'edit-kpi': (el) => kpiForm(db.kpis.find((k) => k.id === el.dataset.id)),
    'add-rel': (el) => relForm(A(el.dataset.id), el.dataset.kind),
    'del-rel': (el) => { const r = db.relations.find((x) => x.id === el.dataset.id); if (!r) return; db.relations = db.relations.filter((x) => x !== r); log(A(r.source), 'removed a relation from', `${REL[r.type].fwd} ${(A(r.target) || {}).name}`); save(); toast('Relation removed'); render(); },
    'add-rule': (el) => ruleForm(A(el.dataset.id)),
    'del-rule': (el) => { const r = db.rules.find((x) => x.id === el.dataset.id); if (!r || !confirm(`Delete rule “${r.name}”?`)) return; db.rules = db.rules.filter((x) => x !== r); save(); toast('Rule deleted'); render(); },
    'run-checks': () => (API.on ? runChecksServer() : runChecks()),
    'lin-go': (el) => { const { parts } = parseHash(); go(parts[0] === 'lineage' ? '#/lineage/' + el.dataset.id : '#/asset/' + el.dataset.id + '/lineage'); },
    task: (el) => {
      const t = db.tasks.find((x) => x.id === el.dataset.id); if (!t) return;
      const op = el.dataset.op, a = A(t.assetId);
      if (op === 'accept' || op === 'decline') {
        if (!canDecide(t)) { toast(`Only ${uname(t.assignee)}, the owner or the steward can decide this`); return; }
        if (op === 'accept' && a) {
          const before = a.description; a.description = t.proposed; a.updatedAt = now();
          recordVersion(a, [{ field: 'description', from: before, to: t.proposed }]);
          log(a, 'accepted a suggested change to', `proposed by ${uname(t.createdBy)}`);
        }
        Object.assign(t, { status: 'Done', resolution: op === 'accept' ? 'Accepted' : 'Declined', closedAt: now() });
        notify([t.createdBy], `Your suggestion for ${a ? a.name : 'an asset'} was ${op === 'accept' ? 'accepted' : 'declined'} by ${me().name}`, a ? '#/asset/' + a.id + '/history' : '#/tasks', 'outcome');
        save(); toast(op === 'accept' ? 'Change applied' : 'Suggestion declined'); render(); return;
      }
      if ((op === 'approve' || op === 'reject') && t.run) { decideAndSave(t, op === 'approve'); return; }
      if ((op === 'approve' || op === 'reject') && a) { workflow(a, op); return; }
      if (op === 'approve' || op === 'reject') Object.assign(t, { status: 'Done', resolution: op === 'approve' ? 'Approved' : 'Rejected', closedAt: now() });
      if (op === 'resolve') { resolveForm(t); return; }
      if (op === 'reopen') { Object.assign(t, { status: 'Open', stage: t.type === 'Issue' ? 'New' : t.stage, resolution: null, rootCause: null, closedAt: null }); if (a) log(a, 'reopened an incident on', t.title); }
      save(); toast('Task updated'); render();
    },
    'apply-cls': (el) => { const a = A(el.dataset.id); const before = a.classifications.slice(); if (!a.classifications.includes(el.dataset.cls)) a.classifications.push(el.dataset.cls); recordVersion(a, [{ field: 'classifications', from: before, to: a.classifications.slice() }]); a.updatedAt = now(); log(a, 'classified', el.dataset.cls); save(); toast(`${a.name} classified as ${el.dataset.cls}`); render(); },
    'add-domain': () => simpleForm('domain'),
    'add-community': () => simpleForm('community'),
    'add-user': () => simpleForm('user'),
    'close-modal': closeModal,
    'gl-jump': (el) => { const t = $('#gl-' + el.dataset.l); if (t) t.scrollIntoView({ behavior: 'smooth' }); },
    'export-csv': () => {
      const rows = catFiltered().sort(byName).map((a) => [a.id, a.name, a.type, (D(a.domainId) || {}).name, a.status, a.tier ? 'Tier ' + a.tier : '', a.certified ? 'yes' : 'no', uname(a.owner), uname(a.steward), a.classifications.join('; '), score(a.id) == null ? '' : score(a.id).toFixed(2), a.description]);
      download('cairn-catalog.csv', [['id', 'name', 'type', 'domain', 'status', 'tier', 'certified', 'owner', 'steward', 'classifications', 'quality', 'description'], ...rows].map((r) => r.map(csvCell).join(',')).join('\n'), 'text/csv');
    },
    'export-json': () => download(`cairn-export-${today()}.json`, JSON.stringify(db, null, 2), 'application/json'),
    'import-json': () => $('#importFile').click(),
    reset: () => {
      if (!confirm(API.on ? 'Replace the shared workspace for EVERYONE with the original demo data? This cannot be undone.' : 'Replace all workspace data with the original demo data?')) return;
      if (API.on) { api('POST', '/api/reset', {}).then(() => { location.hash = '#/home'; location.reload(); }).catch((e) => toast(e.message)); return; }
      db = migrate(window.CairnSeed()); seedMetamodelLocal(db); applyMetamodel(); seedSnapshots(); save(); toast('Demo data restored'); go('#/home');
    },
    ...SERVER_ACTIONS,
    ...MODEL_ACTIONS,
    ...TEAM_ACTIONS,
    ...ACCESS_ACTIONS,
    ...BULK_ACTIONS,
    ...AI_ACTIONS,
    ...AIR_ACTIONS,
  };
  const CHANGE_ACTIONS = {
    reassign: (t) => { const tk = db.tasks.find((x) => x.id === t.dataset.id); tk.assignee = t.value; notify([t.value], `${me().name} assigned you: ${tk.title}`, tk.type === 'Issue' ? '#/quality?tab=incidents' : '#/tasks', 'assignment'); save(); toast(`Assigned to ${uname(t.value)}`); render(); },
    'inc-sev': (t) => { const tk = db.tasks.find((x) => x.id === t.dataset.id); tk.severity = t.value; save(); toast(`Severity set to ${t.value}`); render(); },
    'inc-stage': (t) => {
      const tk = db.tasks.find((x) => x.id === t.dataset.id);
      if (t.value === 'Resolved') { t.value = tk.stage; resolveForm(tk); return; }
      tk.stage = t.value; save(); toast(`Incident moved to ${t.value}`); render();
    },
    'set-tier': (t) => { const a = A(t.dataset.id), v = t.value ? +t.value : null; recordVersion(a, [{ field: 'tier', from: a.tier, to: v }]); a.tier = v; a.updatedAt = now(); log(a, 'set criticality of', v ? `Tier ${v} · ${TIERS[v]}` : 'cleared'); save(); toast('Criticality updated'); render(); },
    'start-page': (t) => { try { localStorage.setItem('cairn-start', t.value); } catch (e) { /* storage unavailable */ } toast(t.value === 'overview' ? 'Cairn will open on the Overview' : 'Cairn will open on Ask'); },
    'lin-depth': (t) => { const { q } = parseHash(); q.set(t.dataset.k, t.value); go(t.dataset.base + '?' + q.toString()); },
    ...SERVER_CHANGE_ACTIONS,
    ...TEAM_CHANGE_ACTIONS,
    ...BULK_CHANGE_ACTIONS,
    ...AI_CHANGE_ACTIONS,
    ...AIR_CHANGE_ACTIONS,
  };

  document.addEventListener('click', (e) => {
    const el = e.target.closest('[data-act]');
    if (el && ACTIONS[el.dataset.act]) {
      e.preventDefault();
      if (!allowed(el)) { toast(`Your role (${API.me.roleLabel}) can’t do that`); return; }
      const menu = el.closest('details.menu'); if (menu) menu.open = false;
      ACTIONS[el.dataset.act](el, e); return;
    }
    if (e.target === $('#modal')) { closeModal(); return; }
    document.querySelectorAll('details.menu[open]').forEach((m) => { if (!m.contains(e.target)) m.open = false; });
    if (!e.target.closest('#bellWrap')) $('#bellMenu').classList.add('hidden');
    const row = e.target.closest('tr[data-href]');
    if (row && !e.target.closest('a,button,select,input')) go(row.dataset.href);
  });
  document.addEventListener('submit', (e) => {
    const f = e.target;
    if (f.dataset.form && FORMS[f.dataset.form]) { e.preventDefault(); FORMS[f.dataset.form](f); }
  });
  document.addEventListener('change', (e) => {
    const t = e.target;
    if (t.dataset.actChange && CHANGE_ACTIONS[t.dataset.actChange]) { CHANGE_ACTIONS[t.dataset.actChange](t); return; }
    if (t.name === 'ckind' && t.form) { syncCheckFields(t.form); return; }
    if (t.name === 'kind' && t.form && t.form.dataset.form === 'source') { syncSourceFields(t.form); return; }
    if (t.id === 'userSel') { db.currentUser = t.value; save(); toast(`Now acting as ${me().name}`); render(); }
    else if (t.id === 'lin-sel') go('#/lineage/' + t.value);
    else if (t.id === 'cat-sort') { cat.sort = t.value; history.replaceState(null, '', catHash({})); renderCat(); }
    else if (t.form && t.form.dataset.form === 'bulk') bulkSummary(t.form);
    else if (t.name === 'trigger' && t.form && t.form.dataset.form === 'mwf') t.form.querySelectorAll('.sens-opt').forEach((el) => { el.hidden = t.value !== 'access'; });
    else if (t.id === 'gl-dom') { gl.domain = t.value; renderGloss(); }
    else if (t.name === 'type' && t.form && t.form.dataset.form === 'asset') {
      if (!t.form.dataset.id) t.form.domainId.value = suggestDomain(t.value);
      const fs = t.form.querySelector('.biz-only'); if (fs) fs.hidden = !BIZ.includes(t.value);
      const slot = t.form.querySelector('.attr-slot'); if (slot) slot.innerHTML = attrFieldsHtml(t.value, (A(t.form.dataset.id) || {}).attrs);
    }
    else if (t.name === 'kind' && t.form && t.form.dataset.form === 'rel') { t.form.target.innerHTML = relTargets(A(t.form.dataset.id), t.value); }
    else if (t.dataset.k === 'kind' && t.closest('.arow')) { const o = t.closest('.arow').querySelector('[data-k=options]'); o.hidden = !(t.value === 'choice' || t.value === 'multichoice'); }
    else if (t.name === 'parent' && t.form && t.form.dataset.form === 'asset' && t.value) { const p = A(t.value); if (p) t.form.domainId.value = p.domainId; }
    else if (t.id === 'importFile' && t.files[0]) {
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const d = JSON.parse(reader.result);
          if (!d || !(d.version >= 1) || !Array.isArray(d.assets)) throw new Error('bad');
          if (API.on) {
            if (!confirm(`Replace the shared workspace for everyone with “${t.files[0].name}”?`)) { t.value = ''; return; }
            const w = migrate(d); api('POST', '/api/import', { workspace: w }).then((r) => { if (r && r.warnings && r.warnings.length) alert('Imported. These values in the file were not valid and were left out:\n\n' + r.warnings.join('\n')); location.hash = '#/home'; location.reload(); }).catch((er) => toast(er.message)); t.value = ''; return;
          }
          db = migrate(d); seedMetamodelLocal(db); applyMetamodel(); seedSnapshots(); save(); toast('Workspace imported'); go('#/home');
        } catch (err) { toast('That file is not a valid Cairn export'); }
        t.value = '';
      };
      reader.readAsText(t.files[0]);
    }
  });
  document.addEventListener('input', (e) => {
    if (e.target.id === 'catq') { cat.q = e.target.value; history.replaceState(null, '', catHash({})); renderCat(); }
    if (e.target.id === 'glq') { gl.q = e.target.value; renderGloss(); }
  });

  /* global search */
  const gs = $('#gsearch'), sug = $('#gsuggest');
  let sugIdx = -1;
  let sugSeq = 0;
  function suggest() {
    const v = gs.value.trim();
    if (!v) { sug.classList.add('hidden'); return; }
    const pq = parseQuery(v), t = pq.text.toLowerCase();
    if (API.on && t) {
      const mine = ++sugSeq;
      clearTimeout(suggest._t);
      suggest._t = setTimeout(() => api('GET', '/api/search?limit=40&q=' + encodeURIComponent(pq.text)).then((r) => {
        if (mine !== sugSeq) return;
        const rank = new Map(r.hits.map((h, i) => [h.id, i]));
        const hits = db.assets.filter((a) => (rank.has(a.id) || matchText(a, t)) && pq.filters.every(([k, x]) => tokenMatch(a, k, x)))
          .sort((x, y) => (rank.has(x.id) ? rank.get(x.id) : 999) - (rank.has(y.id) ? rank.get(y.id) : 999)).slice(0, 7);
        drawSuggest(hits, v);
      }).catch(() => {}), 120);
      return;
    }
    const hits = db.assets.filter((a) => searchMatch(a, v)).sort((x, y) => {
      const sx = t && x.name.toLowerCase().startsWith(t) ? 0 : 1, sy = t && y.name.toLowerCase().startsWith(t) ? 0 : 1;
      return sx - sy || (y.certified ? 1 : 0) - (x.certified ? 1 : 0) || popularity(y) - popularity(x) || byName(x, y);
    }).slice(0, 7);
    drawSuggest(hits, v);
  }
  function drawSuggest(hits, v) {
    sugIdx = -1;
    sug.innerHTML = (hits.length ? hits.map((a) => `<a href="#/asset/${esc(a.id)}">${typeBadge(a.type)}<span class="ellipsis">${esc(a.name)}</span>${a.certified ? `<span class="cert-dot">${ic('cert')}</span>` : ''}<span class="sub">${esc((D(a.domainId) || {}).name || '')}</span></a>`).join('') : '<div class="empty" style="padding:10px">No matching assets</div>')
      + `<a href="#/catalog?q=${encodeURIComponent(v)}" style="color:var(--accent);font-weight:500">${ic('search')} See all results for “${esc(v)}”</a>`;
    sug.classList.remove('hidden');
  }
  gs.addEventListener('input', suggest);
  gs.addEventListener('focus', suggest);
  gs.addEventListener('blur', () => setTimeout(() => sug.classList.add('hidden'), 160));
  gs.addEventListener('keydown', (e) => {
    const items = [...sug.querySelectorAll('a')];
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!items.length) return;
      sugIdx = (sugIdx + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      items.forEach((it, i) => it.classList.toggle('hl', i === sugIdx));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const target = items[sugIdx];
      go(target ? target.getAttribute('href') : '#/catalog?q=' + encodeURIComponent(gs.value.trim()));
      gs.value = ''; gs.blur(); sug.classList.add('hidden');
    } else if (e.key === 'Escape') { gs.blur(); }
  });
  sug.addEventListener('mousedown', (e) => { const a = e.target.closest('a'); if (a) { e.preventDefault(); go(a.getAttribute('href')); gs.value = ''; gs.blur(); sug.classList.add('hidden'); } });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !$('#modal').classList.contains('hidden')) closeModal();
    if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); gs.focus(); }
  });

  boot();
})();
