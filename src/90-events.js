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
