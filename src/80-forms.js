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
