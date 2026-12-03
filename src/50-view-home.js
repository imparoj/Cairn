  /* ---------------- views: home ---------------- */
  function stat(lbl, val, hint, cls) { return `<div class="stat"><div class="lbl">${lbl}</div><div class="val ${cls || ''}">${val}</div><div class="hint">${hint}</div></div>`; }
  function actRow(e) {
    const a = e.assetId && A(e.assetId);
    const target = a ? `<a href="#/asset/${a.id}">${esc(a.name)}</a>` : `<b>${esc(e.assetName)}</b>`;
    return `<div class="row">${avatar(e.user, true)}<div class="grow"><div><b>${esc(uname(e.user))}</b> ${esc(e.verb)} ${target}${e.detail ? ` <span class="faint">— ${esc(e.detail)}</span>` : ''}</div><div class="faint small">${ago(e.at)}</div></div></div>`;
  }
  function taskRowCompact(t) {
    const a = A(t.assetId);
    return `<div class="row"><span class="pill ${TASK_CLS[t.type] || 'info'}">${TASK_LABEL[t.type] || t.type}</span><div class="grow"><a href="#/tasks" class="ellipsis" style="display:block;color:var(--text);font-weight:500">${esc(t.title)}</a><div class="faint small">${a ? esc(a.name) + ' · ' : ''}${ago(t.createdAt)}</div></div>${t.severity ? pill(t.severity, SEV_CLS[t.severity]) : dueLabel(t)}</div>`;
  }
  function annCard(n, withAsset) {
    const a = A(n.assetId);
    return `<div class="ann k-${n.kind.toLowerCase()}"><div class="ann-h">${ic('megaphone')}<b>${esc(n.title)}</b><span class="pill ${n.kind === 'Outage' ? 'bad' : n.kind === 'Change' ? 'warn' : 'info'}">${esc(n.kind)}</span></div>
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
    <div class="page-head"><div><h1>Good ${greet}, ${esc(me().name.split(' ')[0])}</h1><p class="sub">Governance health across ${db.domains.length} domains, ${db.products.length} data products and ${db.communities.length} communities.</p></div></div>
    ${(db.views[db.currentUser] || []).filter(A).length ? `<div class="recent"><span class="faint small">Recently viewed</span>${db.views[db.currentUser].map(A).filter(Boolean).slice(0, 6).map((a) => `<a class="rchip" href="#/asset/${a.id}">${typeBadge(a.type)}<span class="ellipsis">${esc(a.name)}</span></a>`).join('')}</div>` : ''}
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
