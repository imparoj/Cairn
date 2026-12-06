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
