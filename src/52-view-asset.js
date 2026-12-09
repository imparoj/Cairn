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
