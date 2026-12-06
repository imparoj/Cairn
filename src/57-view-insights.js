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
