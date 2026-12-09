  /* ---------------- AI: Suggest on one asset, and bulk runs ---------------- */
  // Claude's proposals always land in the suggestions inbox. Suggest asks about one asset and waits for the answer. A bulk run
  // (stewards and up) is sent in the background at half price and tracked here until it finishes. See 76-ai.js for the inbox.
  const AIR = { jobs: [], timer: null, est: null, estKey: '' };
  const AIR_FEATURE_BUTTON = {
    describe: ['Draft a description with Claude', ['Table', 'Column']],
    classify: ['Suggest data classes with Claude', ['Table', 'Column']],
    glossary: ['Suggest business terms with Claude', ['Table', 'Column', 'Report']],
    rules: ['Suggest quality rules with Claude', ['Table', 'Column']],
  };
  const AIR_JOB_PILL = { running: 'info', canceling: 'info', collecting: 'info', submitting: 'info', done: 'ok', canceled: 'grey', lost: 'bad', failed: 'bad' };
  const aiCanFeature = (f) => !!(API.on && can('editor') && API.me && API.me.ai && API.me.ai.features && API.me.ai.features[f]);
  const aiMoney2 = (x) => '$' + Number(x || 0).toFixed(Number(x || 0) >= 1 || !x ? 2 : 4);

  function aiSuggestMenu(a) {
    return Object.keys(AIR_FEATURE_BUTTON).filter((f) => aiCanFeature(f) && AIR_FEATURE_BUTTON[f][1].includes(a.type) && (f !== 'rules' || a.source))
      .map((f) => `<button data-act="ai-suggest" data-feature="${f}" data-id="${esc(a.id)}">${esc(AIR_FEATURE_BUTTON[f][0])}</button>`).join('');
  }
  function aiSuggest(el) {
    const id = el.dataset.id, feature = el.dataset.feature;
    el.disabled = true;
    toast('Asking Claude…');
    api('POST', '/api/ai/suggest', { assetId: id, feature }).then((r) => {
      el.disabled = false;
      if (r.ok && r.created && r.created.length) {
        const t = $('#toast'), n = r.created.length;
        t.innerHTML = `Claude suggested ${n} change${n === 1 ? '' : 's'} · <a href="#/suggestions?asset=${encodeURIComponent(id)}">Review</a>`;
        t.classList.add('show'); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), 6000);
        aiLoadAssetNotice(id); aiLoadCount();
      } else toast(r.note || 'Claude had nothing to add.');
    }).catch((e) => { el.disabled = false; toast(e.message); });
  }
  const aiAssetNotice = () => '<div id="aiAssetNotice"></div>';
  function aiLoadAssetNotice(id) {
    if (!API.on || !can('editor')) return;
    api('GET', `/api/suggestions?asset=${encodeURIComponent(id)}&limit=1`).then((r) => {
      const el = $('#aiAssetNotice'); if (!el) return;
      el.innerHTML = r.total > 0 ? `<div class="notice small"><div class="grow">${r.total} AI suggestion${r.total === 1 ? '' : 's'} waiting for this asset · <a href="#/suggestions?asset=${encodeURIComponent(id)}">Review</a></div></div>` : '';
    }).catch(() => {});
  }

  /* ---- bulk runs ---- */
  function aiRunButton() {
    return API.on && can('steward') && API.me && API.me.ai && API.me.ai.bulk ? '<button class="btn" data-act="ai-run-open">Run on many assets…</button>' : '';
  }
  function aiRunForm() {
    const feats = ['classify', 'describe', 'glossary'].filter(aiCanFeature);
    if (!feats.length) { toast('No bulk-capable AI feature is turned on'); return; }
    AIR.est = null; AIR.estKey = '';
    openModal(`<form data-form="ai-run" class="mform"><h2>Run Claude on many assets</h2>
      <p class="faint small">Runs in the background at half price, usually within an hour. Everything it proposes goes to the inbox for review.</p>
      <label>What to suggest<select name="feature" data-act-change="ai-run-scope">${opts(feats.map((f) => [f, AIR_FEATURE_BUTTON[f][0].replace(' with Claude', '')]), feats[0])}</select></label>
      <div class="radios"><label class="chk"><input type="radio" name="scope" value="all" checked data-act-change="ai-run-scope"> Everything</label>
        <label class="chk"><input type="radio" name="scope" value="domain" data-act-change="ai-run-scope"> A domain <select name="domain" data-act-change="ai-run-scope">${opts(db.domains.map((d) => [d.id, d.name]), '')}</select></label>
        <label class="chk"><input type="radio" name="scope" value="connection" data-act-change="ai-run-scope"> A source <select name="connection" data-act-change="ai-run-scope"><option value="">Loading…</option></select></label></div>
      <div id="aiRunResult" class="small" style="margin:8px 0">Press Estimate to see what this would cost.</div>
      <div class="m-actions"><button type="button" class="btn" data-act="close-modal">Cancel</button><button type="button" class="btn" data-act="ai-run-estimate">Estimate</button><button class="btn primary" data-act="ai-run-start" id="aiRunStart" disabled>Start</button></div></form>`);
    api('GET', '/api/connections').then((r) => {
      const s = $('#modalCard select[name=connection]'); if (s) s.innerHTML = opts((r.connections || []).map((c) => [c.id, c.name]), '');
    }).catch(() => {});
  }
  function aiRunChoice() {
    const f = $('#modalCard form'); if (!f) return null;
    const fd = new FormData(f), kind = fd.get('scope');
    const scope = kind === 'domain' ? { domain: fd.get('domain') } : kind === 'connection' ? { connection: fd.get('connection') } : {};
    return { feature: fd.get('feature'), scope };
  }
  function aiRunEstimate() {
    const ch = aiRunChoice(); if (!ch) return;
    const out = $('#aiRunResult'); out.textContent = 'Estimating…';
    api('POST', '/api/ai/jobs', Object.assign({ dryRun: true }, ch)).then((r) => {
      if (!r.ok) { out.textContent = r.note || 'Nothing to do'; return; }
      AIR.est = r; AIR.estKey = JSON.stringify(ch);
      out.textContent = `About ${fmtNum(r.items)} assets in ${fmtNum(r.requests)} requests. At most ${aiMoney2(r.estimateUsd)} (you have ${aiMoney2(r.remainingUsd)} left this month). Runs in the background at half price, usually within an hour.`;
      const b = $('#aiRunStart'); if (b) b.disabled = false;
    }).catch((e) => { out.textContent = e.message; });
  }
  function aiRunScopeChanged() {
    AIR.est = null; AIR.estKey = '';
    const b = $('#aiRunStart'); if (b) b.disabled = true;
  }
  function aiRunStart() {
    const ch = aiRunChoice();
    if (!ch || !AIR.est || AIR.estKey !== JSON.stringify(ch)) { toast('Estimate this choice first'); return; }
    api('POST', '/api/ai/jobs', ch).then((r) => {
      if (!r.ok) { toast(r.note || 'The run did not start'); return; }
      closeModal(); toast('Bulk run started'); aiJobsLoad();
    }).catch((e) => toast(e.message));
  }
  function aiJobRowHtml(j) {
    const c = j.counts || {}, fin = (c.succeeded || 0) + (c.errored || 0) + (c.expired || 0) + (c.canceled || 0);
    const open = ['submitting', 'running', 'canceling', 'collecting'].includes(j.status);
    return `<div class="row"><div class="grow" style="min-width:0"><div class="small"><b>${esc(j.featureLabel)}</b> · ${esc(uname(j.createdBy))} · ${ago(j.createdAt)} ${pill(j.status, AIR_JOB_PILL[j.status] || 'grey')}</div>
      <div class="faint small">${fin} of ${j.requests} requests · ${aiMoney2(j.costUsd)}${open && j.reservedUsd ? ` · up to ${aiMoney2(j.reservedUsd)} held` : ''} · ${j.suggestions} suggestion${j.suggestions === 1 ? '' : 's'} made${j.invalid ? `, ${j.invalid} dropped` : ''}${j.note ? ' · ' + esc(j.note) : ''}</div></div>
      ${j.canCancel ? `<button class="btn sm" data-act="ai-job-cancel" data-id="${esc(j.id)}">Cancel</button>` : ''}${open && can('admin') ? `<button class="btn sm" data-act="ai-job-poll" data-id="${esc(j.id)}">Check now</button>` : ''}</div>`;
  }
  function aiJobsCardHtml() {
    if (!(API.on && can('steward'))) return '';
    return `<section class="card" id="aiJobsCard" style="margin-top:16px"><div class="card-h"><h2>Bulk runs</h2><span class="faint small">Half price, in the background</span></div><div id="aiJobs">${aiJobsBody()}</div></section>`;
  }
  const aiJobsBody = () => (AIR.jobs.length ? AIR.jobs.map(aiJobRowHtml).join('') : empty('No bulk runs yet.'));
  function aiJobsLoad() {
    clearTimeout(AIR.timer);
    if (!API.on || !can('steward') || (parseHash().parts[0] || '') !== 'suggestions') return Promise.resolve();
    return api('GET', '/api/ai/jobs?limit=10').then((r) => {
      const before = Object.fromEntries(AIR.jobs.map((j) => [j.id, j.suggestions]));
      AIR.jobs = r.jobs;
      const el = $('#aiJobs'); if (el) { el.innerHTML = aiJobsBody(); applyGates(el); }
      if (AIR.jobs.some((j) => before[j.id] !== undefined && before[j.id] !== j.suggestions)) { suggLoad(); aiLoadCount(); }
      if (AIR.jobs.some((j) => ['submitting', 'running', 'canceling', 'collecting'].includes(j.status))) AIR.timer = setTimeout(aiJobsLoad, 30000);
    }).catch(() => {});
  }
  const AIR_ACTIONS = {
    'ai-suggest': aiSuggest,
    'ai-run-open': aiRunForm,
    'ai-run-estimate': aiRunEstimate,
    'ai-run-start': aiRunStart,
    'ai-job-cancel': (el) => { if (!confirm('Cancel this bulk run? Results that already finished are kept.')) return; api('POST', `/api/ai/jobs/${encodeURIComponent(el.dataset.id)}/cancel`, {}).then(() => { toast('Canceling…'); aiJobsLoad(); }).catch((e) => toast(e.message)); },
    'ai-job-poll': (el) => api('POST', `/api/ai/jobs/${encodeURIComponent(el.dataset.id)}/poll`, {}).then(() => aiJobsLoad()).catch((e) => toast(e.message)),
  };
  const AIR_CHANGE_ACTIONS = {
    'sugg-feature': (t) => { AIS.feature = t.value; AIS.key = ''; suggLoad(); },
    'ai-run-scope': aiRunScopeChanged,
  };
  const AIR_FORMS = { 'ai-run'() { aiRunStart(); } };
