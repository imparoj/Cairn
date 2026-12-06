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
