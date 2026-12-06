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
