  /* ---------------- data model: asset types, attributes, relation types ---------------- */
  // TYPE_META, BIZ, LINEAGE_TYPES and REL start with Cairn's built-ins and are rebuilt from the
  // workspace's data model (db.types, db.reltypes) whenever it loads or changes.
  const BUILTIN_TYPE_META = JSON.parse(JSON.stringify(TYPE_META));
  const ATTR_KINDS = { text: 'Short text', longtext: 'Long text', number: 'Number', date: 'Date', choice: 'Single choice', multichoice: 'Multiple choice', boolean: 'Yes / no', url: 'Link', user: 'Person' };
  const TYPE_GROUPS = ['Business', 'Technical', 'Governance', 'Analytics'];
  const DEFAULTS = window.CairnDefaults || { types: [], reltypes: [], workflows: [], demoAssets: [], demoTeams: [], demoTeamOwners: {}, demoWorkflowPatch: {} };
  const typeDefs = () => (db && db.types && db.types.length ? db.types : DEFAULTS.types);
  const relDefs = () => (db && db.reltypes && db.reltypes.length ? db.reltypes : DEFAULTS.reltypes);
  const typeDef = (name) => typeDefs().find((t) => t.name === name);
  const attrDefs = (typeName) => ((typeDef(typeName) || {}).attributes || []);

  function applyMetamodel() {
    const defs = typeDefs();
    Object.keys(TYPE_META).forEach((k) => delete TYPE_META[k]);
    defs.forEach((t) => { TYPE_META[t.name] = { color: t.color || '#777777', abbr: t.abbr || t.name.slice(0, 2).toUpperCase(), group: t.group || 'Technical' }; });
    if (!defs.length) Object.assign(TYPE_META, BUILTIN_TYPE_META);
    (db ? db.assets : []).forEach((a) => { if (!TYPE_META[a.type]) TYPE_META[a.type] = BUILTIN_TYPE_META[a.type] || { color: '#777777', abbr: '?', group: 'Technical' }; });
    BIZ.length = 0;
    BIZ.push(...(defs.length ? defs.filter((t) => t.business).map((t) => t.name) : ['Business Term', 'KPI']));
    LINEAGE_TYPES.length = 0;
    LINEAGE_TYPES.push(...(defs.length ? defs.filter((t) => t.lineage).map((t) => t.name) : ['Database', 'Table', 'Column', 'Report']));
    Object.keys(REL).forEach((k) => delete REL[k]);
    relDefs().forEach((r) => { REL[r.id] = { fwd: r.fwd, rev: r.rev, from: r.from || [], to: r.to || [] }; });
    (db ? db.relations : []).forEach((r) => { if (!REL[r.type]) REL[r.type] = { fwd: r.type, rev: r.type, from: [], to: [] }; });
  }
  // A relation type may be used from asset a in this direction ("out" = a is the source).
  const relAllowed = (rt, a, dir) => { const side = dir === 'out' ? rt.from : rt.to; return !side || !side.length || side.includes(a.type); };
  const relTargetOk = (rt, x, dir) => { const side = dir === 'out' ? rt.to : rt.from; return !side || !side.length || side.includes(x.type); };

  /* Load the default data model into a browser-only workspace (the server does this for shared workspaces). */
  function seedMetamodelLocal(d) {
    seedMetamodelCore(d);
    seedLocalExtras(d);
  }
  /* What later versions add to a browser-only workspace that already exists: the "Data access" workflow, and the demo teams. Each is added once. */
  function seedLocalExtras(d) {
    const copy = (x) => JSON.parse(JSON.stringify(x));
    d.teams = d.teams || []; d.access = d.access || []; d.workflows = d.workflows || [];
    const demo = d.assets.some((a) => a.id === 'tb_fact');
    if (demo && !d.teamsSeeded && !d.teams.length) {
      d.teams = copy(DEFAULTS.demoTeams || []).map((t) => Object.assign(t, { createdAt: new Date().toISOString() }));
      Object.entries(DEFAULTS.demoTeamOwners || {}).forEach(([tid, ids]) => ids.forEach((id) => { const a = d.assets.find((x) => x.id === id); if (a && !a.ownerTeam) a.ownerTeam = tid; }));
    }
    if (demo) d.teamsSeeded = true;
    if (!d.accessWfSeeded) {
      if (!d.workflows.some((w) => w.trigger === 'access')) {
        const wf = (DEFAULTS.workflows || []).find((w) => w.trigger === 'access');
        if (wf) d.workflows.push(copy(wf));
      }
      d.accessWfSeeded = true;
    }
    if (demo && d.teams.some((t) => t.id === 'tm_priv')) {  // the privacy review of the access workflow goes to the Privacy Office
      Object.entries(DEFAULTS.demoWorkflowPatch || {}).forEach(([wid, steps]) => {
        const w = d.workflows.find((x) => x.id === wid);
        if (w) w.steps.forEach((s) => { if (steps[s.id] && s.assignee === 'role:steward') Object.assign(s, steps[s.id]); });
      });
    }
  }
  function seedMetamodelCore(d) {
    if (d.types && d.types.length) return;
    const copy = (x) => JSON.parse(JSON.stringify(x));
    d.types = copy(DEFAULTS.types); d.reltypes = copy(DEFAULTS.reltypes); d.workflows = copy(DEFAULTS.workflows);
    const have = new Set(d.assets.map((a) => a.id)), ts = new Date().toISOString();
    if (!have.has('tb_fact')) return;
    DEFAULTS.demoAssets.forEach((x) => {
      if (have.has(x.id)) return;
      d.assets.push({ id: x.id, name: x.name, type: x.type, domainId: x.domainId, status: x.status, owner: x.owner, steward: x.steward, tier: x.tier, description: x.description,
        attrs: copy(x.attrs), classifications: [], certified: null, reviewers: [x.owner], followers: [x.owner], votes: { up: [], down: [] }, versions: [], version: x.status === 'Accepted' ? 1 : 0.1, comments: [], createdAt: ts, updatedAt: ts });
      ['produces', 'trainedOn', 'usedBy'].forEach((rt) => (x[rt] || []).forEach((t) => { if (have.has(t)) d.relations.push({ id: 'r_' + Math.random().toString(36).slice(2, 9), type: rt, source: x.id, target: t }); }));
    });
  }

  /* attribute fields on the asset form */
  function attrInput(d, v, i) {
    const n = 'attr__' + i, req = d.required ? ' required' : '', val = v == null ? '' : String(v);
    const lab = `${esc(d.label)}${d.required ? ' <span class="req" title="Required">*</span>' : ''}`;
    const options = d.options || [];
    switch (d.kind) {
      case 'longtext': return `<label>${lab}<textarea name="${n}" rows="3"${req}>${esc(val)}</textarea></label>`;
      case 'number': return `<label>${lab}<input name="${n}" type="number" step="any" value="${esc(val)}"${req}></label>`;
      case 'date': return `<label>${lab}<input name="${n}" type="date" value="${esc(val)}"${req}></label>`;
      case 'url': return `<label>${lab}<input name="${n}" type="url" placeholder="https://" value="${esc(val)}"${req}></label>`;
      case 'choice': return `<label>${lab}<select name="${n}"${req}><option value="">— Not set —</option>${opts(options.includes(val) || !val ? options : [...options, val], val)}</select></label>`;
      case 'boolean': return `<label>${lab}<select name="${n}"${req}><option value="">— Not set —</option>${opts(['Yes', 'No'], val)}</select></label>`;
      case 'user': return `<label>${lab}<select name="${n}"${req}>${userOpts(val, true)}</select></label>`;
      case 'multichoice': { const on = val.split(',').map((x) => x.trim()); return `<fieldset class="mchoice" data-required="${d.required ? 1 : ''}"><legend>${lab}</legend>${options.map((o) => `<label class="chk"><input type="checkbox" name="${n}" value="${esc(o)}" ${on.includes(o) ? 'checked' : ''}> ${esc(o)}</label>`).join('')}</fieldset>`; }
      default: return `<label>${lab}<input name="${n}" value="${esc(val)}"${req}></label>`;
    }
  }
  function attrFieldsHtml(typeName, attrs) {
    const defs = attrDefs(typeName);
    if (!defs.length) return '';
    return `<fieldset class="attr-fields"><legend>${esc(typeName)} details</legend><div class="attr-grid">${defs.map((d, i) => attrInput(d, (attrs || {})[d.label], i)).join('')}</div></fieldset>`;
  }
  function readAttrFields(f, typeName) {
    const fd = new FormData(f), out = {}, missing = [];
    attrDefs(typeName).forEach((d, i) => {
      const v = d.kind === 'multichoice' ? fd.getAll('attr__' + i).join(', ') : String(fd.get('attr__' + i) || '').trim();
      if (v) out[d.label] = v; else if (d.required) missing.push(d.label);
    });
    return { attrs: out, missing };
  }
  /* attribute values on the asset page */
  function attrValueHtml(d, v) {
    if (!d) return esc(v);
    switch (d.kind) {
      case 'url': return /^https?:\/\//i.test(v) ? `<a href="${esc(v)}" target="_blank" rel="noopener noreferrer">${esc(v.replace(/^https?:\/\//, ''))}</a>` : esc(v);
      case 'user': return U(v) ? person(v, true) : esc(v);
      case 'date': return /^\d{4}-\d{2}-\d{2}$/.test(v) ? fmtDate(v + 'T12:00:00') : esc(v);
      case 'number': return isFinite(+v) && v !== '' ? fmtNum(+v) : esc(v);
      case 'multichoice': return `<span class="chips">${String(v).split(',').map((x) => x.trim()).filter(Boolean).map((x) => `<span class="chip">${esc(x)}</span>`).join('')}</span>`;
      default: return `<span class="pre">${esc(v)}</span>`;
    }
  }
  function attrsHtml(a) {
    const defs = attrDefs(a.type), attrs = a.attrs || {}, labels = new Set(defs.map((d) => d.label));
    const rows = defs.map((d) => [d.label, attrs[d.label], d]).filter(([, v, d]) => v || d.required)
      .concat(Object.entries(attrs).filter(([k]) => !labels.has(k)).map(([k, v]) => [k, v, null]));
    if (!rows.length) return empty(defs.length ? `No ${a.type.toLowerCase()} details recorded yet.` : 'No attributes recorded.');
    return `<dl class="kv">${rows.map(([k, v, d]) => `<dt>${esc(k)}</dt><dd>${v ? attrValueHtml(d, v) : '<span class="pill bad">Missing — required</span>'}</dd>`).join('')}</dl>`;
  }
  const missingRequired = (a) => attrDefs(a.type).filter((d) => d.required && !(a.attrs || {})[d.label]).map((d) => d.label);
