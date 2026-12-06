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
