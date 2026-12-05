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
