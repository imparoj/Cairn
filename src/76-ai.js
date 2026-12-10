  /* ---------------- AI: suggestions inbox and Settings → AI ---------------- */
  // Claude never writes to the catalog. What it proposes lands in the suggestions inbox, and a person accepts it: the change is then
  // applied in their name, with their permissions (the server checks it exactly like a manual edit). Settings → AI is for admins.
  const AIS = { pending: 0, capped: false, ver: null, status: 'pending', asset: '', feature: '', key: '', list: [], total: 0, sel: new Set(), loading: false, settings: null };
  const SUGG_STATUSES = [['pending', 'Pending'], ['accepted', 'Accepted'], ['rejected', 'Rejected'], ['superseded', 'Set aside']];
  const SUGG_FIELD = { description: 'Description', classifications: 'Classification', represents: 'Business term', rule: 'Quality rule' };
  const SUGG_FEATURES = [['', 'All'], ['classify', 'Labels'], ['describe', 'Descriptions'], ['glossary', 'Term links'], ['rules', 'Rule ideas'], ['dev', 'Test']];
  const AI_MODEL_NAMES = { 'claude-opus-5-5': 'Claude Opus 5.5', 'claude-sonnet-5-5': 'Claude Sonnet 5.5', 'claude-haiku-5-5': 'Claude Haiku 5.5' };  // mirrors ai.MODELS on the server
  const SUGG_BULK_MAX = 100;
  const AI_MODES = [['auto', 'Auto: use Claude only if ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN is set on the server'],
    ['on', 'On: use any credential the server finds, including an ant auth login profile'], ['off', 'Off: never call Claude']];

  /* ---- the inbox ---- */
  function aiLoadCount() {
    if (!API.on || !can('editor')) return Promise.resolve();
    return api('GET', '/api/suggestions/count').then((r) => {
      AIS.pending = r.pending; AIS.capped = !!r.capped;
      const p = (parseHash().parts[0] || 'home');
      renderNav(p === 'asset' ? 'catalog' : p === 'product' ? 'domains' : p === 'ask' ? 'home' : p);
    }).catch(() => {});
  }
  function vSuggestions(q) {
    AIS.status = SUGG_STATUSES.some((s) => s[0] === q.get('status')) ? q.get('status') : 'pending';
    AIS.asset = q.get('asset') || '';
    const asset = AIS.asset ? A(AIS.asset) : null;
    const chip = ([k, l]) => `<a href="#/suggestions?status=${k}${AIS.asset ? '&asset=' + encodeURIComponent(AIS.asset) : ''}" data-act="sugg-status" data-status="${k}" class="${k === AIS.status ? 'on' : ''}">${l}${k === 'pending' && AIS.pending ? ` (${AIS.capped ? '500+' : AIS.pending})` : ''}</a>`;
    return `<div class="page-head"><div><h1>AI suggestions</h1><p class="sub">Changes Claude proposed. Nothing changes until someone accepts it, and accepting applies it in your name, with your permissions.</p></div>
      <div class="actions"><select class="inp sm" aria-label="Filter by kind" data-act-change="sugg-feature">${opts(SUGG_FEATURES, AIS.feature)}</select>${aiRunButton()}<div class="seg">${SUGG_STATUSES.map(chip).join('')}</div></div></div>
      ${AIS.asset ? `<div class="notice small"><div class="grow">Showing suggestions for <b>${esc(asset ? asset.name : AIS.asset)}</b> · <a href="#/suggestions?status=${AIS.status}">Show all</a></div></div>` : ''}
      <div id="suggBody">${AIS.key === `${AIS.status}|${AIS.asset}|${AIS.feature}` ? suggBodyHtml() : '<div class="empty">Loading…</div>'}</div>${aiJobsCardHtml()}`;
  }
  function suggLoad() {
    if (!API.on || !can('editor')) return Promise.resolve();
    const key = `${AIS.status}|${AIS.asset}|${AIS.feature}`;
    AIS.loading = true;
    return api('GET', `/api/suggestions?status=${AIS.status}&limit=200${AIS.asset ? '&asset=' + encodeURIComponent(AIS.asset) : ''}${AIS.feature ? '&feature=' + encodeURIComponent(AIS.feature) : ''}`).then((r) => {
      AIS.loading = false;
      if (key !== `${AIS.status}|${AIS.asset}|${AIS.feature}`) return;
      AIS.key = key; AIS.list = r.suggestions; AIS.total = r.total;
      const ids = new Set(AIS.list.map((s) => s.id));
      AIS.sel.forEach((id) => { if (!ids.has(id)) AIS.sel.delete(id); });
      suggRender();
    }).catch((e) => { AIS.loading = false; const el = $('#suggBody'); if (el) el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; });
  }
  function suggWho(s) {
    const by = s.decidedBy ? uname(s.decidedBy) : '';
    if (s.status === 'accepted') return `Accepted by ${esc(by)} ${ago(s.decidedAt)}${JSON.stringify(s.applied) !== JSON.stringify(s.proposed) ? ' (edited)' : ''}`;
    if (s.status === 'rejected') return `Rejected by ${esc(by)} ${ago(s.decidedAt)}${s.reason ? ': ' + esc(s.reason) : ''}`;
    return `Set aside${s.reason ? ': ' + esc(s.reason) : ''} ${s.decidedAt ? ago(s.decidedAt) : ''}`;
  }
  function suggValue(s, which) {
    if (s.field === 'description') {
      const t = which === 'current' ? (s.current || '') : (s.proposed || '');
      if (!t) return `<span class="faint">${which === 'current' ? 'No description' : ''}</span>`;
      return t.length > 220 ? `<details class="sugg-more"><summary>${esc(t.slice(0, 200))}… <span class="linkish">more</span></summary>${esc(t)}</details>` : esc(t);
    }
    if (s.field === 'rule') {
      if (which === 'proposed') return `${esc(s.proposed.name)} <code class="sugg-rule">${esc(s.ruleSummary || '')}</code>`;
      return (s.current || []).map((r) => esc(r.name)).join(', ') || '<span class="faint">No rules yet</span>';
    }
    if (s.field === 'classifications') {
      if (which === 'proposed') return `<span class="chip ${esc(s.proposed)}">+ ${esc(s.proposed)}</span>`;
      return (s.current || []).map((c) => `<span class="chip ${esc(c)}">${esc(c)}</span>`).join(' ') || '<span class="faint">None yet</span>';
    }
    if (which === 'proposed') return `<a href="#/asset/${esc(s.proposed)}">${esc(s.termName || s.proposed)}</a>`;
    return (s.current || []).map((id) => { const t = A(id); return t ? `<a href="#/asset/${esc(t.id)}">${esc(t.name)}</a>` : ''; }).filter(Boolean).join(', ') || '<span class="faint">No term linked yet</span>';
  }
  function suggRowHtml(s) {
    const pending = s.status === 'pending', a = A(s.assetId);
    const asset = a ? alink(a) : `<span>${esc(s.assetName || s.assetId)}</span>`;
    const model = s.model === 'dev' ? '<span class="pill grey">Test suggestion</span>' : `<span class="pill info">${esc(AI_MODEL_NAMES[s.model] || 'Claude')}</span>`;
    const conf = s.confidence != null ? `<span class="faint small">${Math.round(s.confidence * 100)}% sure</span>` : '';
    const acts = !pending ? `<span class="faint small">${suggWho(s)}</span>`
      : s.stale ? `<button class="btn sm" data-act="sugg-accept" data-id="${esc(s.id)}">Dismiss</button>`
        : `<button class="btn sm" data-act="sugg-reject" data-id="${esc(s.id)}">Reject</button><button class="btn sm" data-act="sugg-edit" data-id="${esc(s.id)}">Edit…</button><button class="btn sm primary" data-act="sugg-accept" data-id="${esc(s.id)}">Accept</button>`;
    return `<div class="task sugg">${pending ? `<input type="checkbox" aria-label="Select" data-act-change="sugg-toggle" data-id="${esc(s.id)}" ${AIS.sel.has(s.id) ? 'checked' : ''}>` : ''}
      <div class="grow"><div class="ttl">${asset} <span class="faint small">${esc(SUGG_FIELD[s.field] || s.field)}</span> ${model} ${conf}</div>
        <div class="sugg-diff"><div class="sugg-old">${suggValue(s, 'current')}</div><div class="sugg-new">${suggValue(s, 'proposed')}</div></div>
        ${s.rationale ? `<div class="note">${esc(s.rationale)}</div>` : ''}
        ${s.stale ? `<div class="faint small" style="color:var(--warn)">This changed since it was suggested (${esc(s.staleReason)}), so it can’t be applied.</div>` : ''}
        <div class="faint small">Suggested ${ago(s.createdAt)}</div></div>
      <div class="actions">${acts}</div></div>`;
  }
  function suggBodyHtml() {
    if (!AIS.list.length) return `<section class="card">${empty(AIS.status === 'pending' ? 'No suggestions waiting. When AI features are turned on, what they propose shows up here.' : 'Nothing here yet.')}</section>`;
    const pend = AIS.status === 'pending', allOn = pend && AIS.list.every((s) => AIS.sel.has(s.id));
    return `<section class="card">${pend ? `<label class="chk small" style="padding:4px 0 8px"><input type="checkbox" id="suggPage" data-act-change="sugg-page" ${allOn ? 'checked' : ''}> Select all ${AIS.list.length} on this page</label>` : ''}${AIS.list.map(suggRowHtml).join('')}</section>${suggBar()}`;
  }
  function suggRender() {
    const el = $('#suggBody'); if (!el) return;
    el.innerHTML = suggBodyHtml();
    applyGates(el);
  }
  function suggBar() {
    const n = AIS.sel.size;
    if (!n || AIS.status !== 'pending') return '';
    return `<div class="bulk-bar" role="region" aria-label="Selected suggestions"><b>${n} selected</b><button class="btn sm ghost" data-act="sugg-clear">Clear</button><span class="grow"></span>
      <button class="btn sm" data-act="sugg-bulk-reject">Reject selected</button><button class="btn sm primary" data-act="sugg-bulk-accept">Accept selected</button></div>`;
  }
  function suggEditForm(id) {
    const s = AIS.list.find((x) => x.id === id); if (!s) return;
    let field;
    if (s.field === 'description') field = `<label>Description<textarea name="value" rows="6" maxlength="5000">${esc(s.proposed)}</textarea></label>`;
    else if (s.field === 'rule') field = suggRuleFields(s);
    else if (s.field === 'classifications') field = `<label>Classification<select name="value">${opts(CLASSIFICATIONS, s.proposed)}</select></label>`;
    else field = `<label>Business term<select name="value">${opts(db.assets.filter((x) => isBiz(x) && x.id !== s.assetId).sort(byName).map((x) => [x.id, x.name]), s.proposed)}</select></label>`;
    openModal(`<form data-form="sugg-edit" data-id="${esc(id)}" class="mform"><h2>Edit, then accept</h2>
      <p class="faint small">${esc(s.assetName || '')} · ${esc(SUGG_FIELD[s.field] || s.field)}. Your version is applied in your name.</p>${field}${mActions('Accept')}</form>`);
  }
  function suggRuleFields(s) {
    const p = s.proposed, c = p.check || {}, k = c.kind, inp = (n, l, v, extra) => `<label>${l}<input name="${n}" value="${esc(v == null ? '' : v)}" ${extra || ''}></label>`;
    const kind = { regex: inp('pattern', 'Pattern', c.pattern, 'maxlength="200"'), range: inp('min', 'Minimum', c.min) + inp('max', 'Maximum', c.max),
      allowed: `<label>Allowed values (one per line)<textarea name="values" rows="4">${esc(String(c.values || '').split(', ').join('\n'))}</textarea></label>`,
      freshness: inp('hours', 'Newest load at most this many hours old', c.hours, 'type="number" min="1" max="8760" step="any"') + (s.assetType === 'Table' ? inp('column', 'Load-time column (optional)', c.column) : ''),
      row_count: inp('min_rows', 'Minimum rows', c.min, 'type="number" min="1" step="1"') }[k] || '';
    return `${inp('name', 'Name', p.name, 'maxlength="120"')}<label>Dimension<select name="dimension">${opts(DIMENSIONS, p.dimension)}</select></label>
      ${inp('threshold', 'Pass threshold (%)', p.threshold, 'type="number" min="50" max="100" step="any"')}<p class="faint small">Check: ${esc(String(k).replace('_', ' '))}</p>${kind}<input type="hidden" name="kind" value="${esc(k)}">`;
  }
  function suggRuleValue(f) {
    const g = (n) => (f[n] ? f[n].value.trim() : ''), kind = g('kind'), chk = { kind };
    if (kind === 'regex') chk.pattern = g('pattern');
    else if (kind === 'range') { if (g('min')) chk.min = g('min'); if (g('max')) chk.max = g('max'); }
    else if (kind === 'allowed') chk.values = g('values').split('\n').map((x) => x.trim()).filter(Boolean);
    else if (kind === 'freshness') { chk.hours = Number(g('hours')); if (g('column')) chk.column = g('column'); }
    else if (kind === 'row_count') chk.min_rows = Number(g('min_rows'));
    return { name: g('name'), dimension: g('dimension'), threshold: Number(g('threshold')), check: chk };
  }
  function suggDecide(decisions) {
    return api('POST', '/api/suggestions/decide', { decisions }).then((r) => {
      AIS.sel.clear();
      const n = (k) => r.results.filter((x) => x.result === k).length;
      const bits = [];
      if (r.accepted) bits.push(`Accepted ${r.accepted}`);
      if (r.rejected) bits.push(`Rejected ${r.rejected}`);
      if (r.accepted && r.results.some((x) => x.result === 'accepted' && AIS.list.some((s) => s.id === x.id && s.field === 'rule'))) bits.push('Rule added. Run checks to evaluate it');
      if (r.stale) bits.push(`${r.stale} had changed since and ${r.stale === 1 ? 'was' : 'were'} set aside`);
      const one = r.results.length === 1 ? r.results[0] : null;
      if (r.denied) bits.push(one && one.error ? one.error : `${r.denied} you can’t apply`);
      if (n('invalid')) bits.push(one && one.error ? one.error : `${n('invalid')} had a value that isn’t allowed`);
      if (n('not_found') + n('already_decided')) bits.push(`${n('not_found') + n('already_decided')} already decided or gone`);
      toast(bits.join(' · ') || 'Nothing changed');
      return refreshNow().then(() => { aiLoadCount(); return suggLoad(); });
    }).catch((e) => toast(e.message));
  }
  const suggSelected = (action) => [...AIS.sel].slice(0, SUGG_BULK_MAX).map((id) => ({ id, action }));

  /* ---- Settings → AI (admins) ---- */
  const aiMoney = (x) => '$' + Number(x || 0).toFixed(Number(x || 0) >= 0.01 || !x ? 2 : 4);
  const aiModelLabel = (m) => `${m.label.replace(/^Claude /, '')} · $${m.inputPerMTok} / $${m.outputPerMTok} per M tokens`;
  const aiCardHtml = () => `<section class="card" id="aiCard" style="margin-top:16px"><div class="card-h"><h2>AI</h2><span class="faint small">Claude in Cairn</span></div><div id="aiSettings"><div class="empty">Loading…</div></div></section>`;
  function aiOutcomeCls(o) { return o === 'ok' ? 'ok' : o === 'refused' || o === 'invalid_output' || o === 'empty' ? 'warn' : 'bad'; }
  function aiCallsHtml(calls) {
    if (!calls.length) return empty('No calls yet.');
    return calls.map((c) => `<div class="row"><span class="faint small" style="width:72px;flex:none">${ago(c.at)}</span><div class="grow" style="min-width:0"><div class="ellipsis small"><b>${esc(c.feature)}</b> · ${esc(c.servedModel || c.model)} · ${esc(c.actor === 'system' ? 'Cairn (automated)' : uname(c.actor))}</div>
      <div class="faint small">${fmtNum(c.inputTokens)} in / ${fmtNum(c.outputTokens)} out · ${aiMoney(c.costUsd)}${c.egress === 'samples' ? ' · with sample values' : ''}</div></div>${pill(c.outcome, aiOutcomeCls(c.outcome))}</div>`).join('');
  }
  function aiSettingsHtml(r, calls) {
    const s = r.settings, lk = r.locks, u = r.usage;
    const ok = r.status.available;
    const lockNote = (t) => (t ? `<div class="faint small">Set on the server (<code>${esc(t)}</code>)</div>` : '');
    const feat = r.features.map((f) => { const v = s.features[f.id] || {}; return `<div class="row ai-feat" data-feature="${esc(f.id)}"><label class="chk grow"><input type="checkbox" data-k="enabled" ${v.enabled ? 'checked' : ''}> ${esc(f.label)}</label>
      <select class="inp sm" data-k="model">${opts(r.models.map((m) => [m.id, aiModelLabel(m)]), v.model || f.defaultModel)}</select></div>`; }).join('');
    return `<p class="small" style="margin-top:-4px">${ok ? '<span class="pill ok">Available</span> Claude is available on this server.' : `<span class="pill warn">Not available</span> ${esc(r.status.reason || '')}. Set <code>ANTHROPIC_API_KEY</code>, or run <code>ant auth login</code> as the user that runs Cairn and choose On below, then restart.`}</p>
      <div id="aiForm">
      <label class="small"><b>Use Claude</b><select class="inp" id="aiMode" ${lk.enabled ? 'disabled' : ''}>${opts(AI_MODES, s.enabled)}</select></label>${lk.enabled ? `<div class="faint small">Turned off on the server (<code>${esc(lk.enabled)}</code>)</div>` : ''}
      <h4 style="margin-top:14px">What Claude may see</h4>
      <div class="radios"><label class="chk"><input type="radio" name="aiEgress" value="metadata" data-act-change="ai-egress" ${s.egress === 'metadata' ? 'checked' : ''} ${lk.egress ? 'disabled' : ''}> Catalog metadata only (recommended): names, types, descriptions, classifications, lineage and profile percentages</label>
      <label class="chk"><input type="radio" name="aiEgress" value="metadata+samples" data-act-change="ai-egress" ${s.egress === 'metadata+samples' ? 'checked' : ''} ${lk.egress ? 'disabled' : ''}> Metadata and a few sample values. Never for columns classified PII or Sensitive, inside such a table, or detected as personal data.</label></div>${lockNote(lk.egress)}
      <h4 style="margin-top:14px">Monthly budget (USD)</h4>
      <input class="inp" id="aiCap" type="number" min="0" step="1" value="${esc(s.monthlyCapUsd)}" style="width:120px"> <span class="faint small">0 means no calls. Each person is limited to ${r.userLimitPerHour || 'unlimited'} calls an hour.</span>${lk.monthlyCapUsd ? `<div class="faint small">Lowered on the server (<code>${esc(lk.monthlyCapUsd)}</code>): the budget in force is ${aiMoney(r.effective.monthlyCapUsd)}</div>` : ''}
      <div class="small" style="margin-top:6px">${aiMoney(u.spentUsd)} of ${aiMoney(u.capUsd)} this month${u.jobsReservedUsd ? ` · ${aiMoney(u.jobsReservedUsd)} held for running bulk runs` : ''} · ${fmtNum(u.calls)} call${u.calls === 1 ? '' : 's'}</div>
      <h4 style="margin-top:14px">Features</h4>${feat}<div class="faint small" style="margin-top:6px">Bulk runs use the Message Batches API at half price. Results are kept by Anthropic for 29 days.</div>
      <div class="row" style="margin-top:12px;gap:8px"><button class="btn primary" data-act="ai-save">Save</button><button class="btn" data-act="ai-test">Test connection</button></div></div>
      <h4 style="margin-top:16px">Recent calls</h4><div id="aiCalls">${aiCallsHtml(calls || [])}</div>`;
  }
  function aiLoadSettings() {
    if (!API.on || !can('admin')) return;
    Promise.all([api('GET', '/api/ai/settings'), api('GET', '/api/ai/calls?limit=20')]).then(([r, c]) => {
      AIS.settings = r;
      const el = $('#aiSettings'); if (el) { el.innerHTML = aiSettingsHtml(r, c.calls); applyGates(el); }
    }).catch((e) => { const el = $('#aiSettings'); if (el) el.innerHTML = empty(e.message); });
  }
  function aiSave() {
    const r = AIS.settings, f = $('#aiForm'); if (!r || !f) return;
    const s = r.settings, patch = {};
    const mode = $('#aiMode').value; if (!r.locks.enabled && mode !== s.enabled) patch.enabled = mode;
    const eg = f.querySelector('input[name=aiEgress]:checked'); if (eg && !r.locks.egress && eg.value !== s.egress) patch.egress = eg.value;
    const cap = Number($('#aiCap').value); if ($('#aiCap').value === '' || !isFinite(cap) || cap < 0) { toast('Enter a budget of 0 or more'); return; }
    if (cap !== s.monthlyCapUsd) patch.monthlyCapUsd = cap;
    f.querySelectorAll('.ai-feat').forEach((row) => {
      const id = row.dataset.feature, cur = s.features[id] || {}, ch = {};
      const on = row.querySelector('[data-k=enabled]').checked, model = row.querySelector('[data-k=model]').value;
      if (on !== cur.enabled) ch.enabled = on;
      if (model !== cur.model) ch.model = model;
      if (Object.keys(ch).length) (patch.features = patch.features || {})[id] = ch;
    });
    if (!Object.keys(patch).length) { toast('Nothing to save'); return; }
    api('POST', '/api/ai/settings', patch).then(() => { toast('AI settings saved'); aiLoadSettings(); }).catch((e) => toast(e.message));
  }
  function aiTest() {
    api('POST', '/api/ai/test', {}).then((r) => { toast(r.ok ? `Claude answered (${r.model}, ${aiMoney(r.costUsd)})` : `No answer: ${r.note || r.outcome}`); aiLoadSettings(); }).catch((e) => toast(e.message));
  }
  const AI_ACTIONS = {
    'sugg-accept': (el) => suggDecide([{ id: el.dataset.id, action: 'accept' }]),
    'sugg-reject': (el) => suggDecide([{ id: el.dataset.id, action: 'reject' }]),
    'sugg-edit': (el) => suggEditForm(el.dataset.id),
    'sugg-bulk-accept': () => suggDecide(suggSelected('accept')),
    'sugg-bulk-reject': () => suggDecide(suggSelected('reject')),
    'sugg-clear': () => { AIS.sel.clear(); suggRender(); },
    'sugg-status': (el) => go(el.getAttribute('href')),
    'ai-save': aiSave,
    'ai-test': aiTest,
  };
  const AI_CHANGE_ACTIONS = {
    'sugg-toggle': (t) => {
      if (t.checked && AIS.sel.size >= SUGG_BULK_MAX) { t.checked = false; toast(`Select up to ${SUGG_BULK_MAX} at a time`); return; }
      if (t.checked) AIS.sel.add(t.dataset.id); else AIS.sel.delete(t.dataset.id);
      suggRender(); const el = $(`#suggBody input[data-id="${CSS.escape(t.dataset.id)}"]`); if (el) el.focus();
    },
    'sugg-page': (t) => {
      AIS.list.slice(0, SUGG_BULK_MAX).forEach((s) => (t.checked ? AIS.sel.add(s.id) : AIS.sel.delete(s.id)));
      suggRender(); const el = $('#suggPage'); if (el) el.focus();
    },
    'ai-egress': (t) => {
      if (t.value === 'metadata+samples' && !confirm('Sample values from your sources will be sent to Anthropic. Continue?')) {
        const m = document.querySelector('input[name=aiEgress][value=metadata]'); if (m) m.checked = true;
      }
    },
  };
  const AI_FORMS = {
    'sugg-edit'(f) {
      const s = AIS.list.find((x) => x.id === f.dataset.id);
      const v = s && s.field === 'rule' ? suggRuleValue(f) : f.value.value;
      closeModal();
      suggDecide([{ id: f.dataset.id, action: 'accept', value: v }]);
    },
  };
