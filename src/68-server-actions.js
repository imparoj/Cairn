  /* ---- actions & forms used only with the server ---- */
  const SERVER_ACTIONS = {
    ...ALERT_ACTIONS,
    logout: () => api('POST', '/api/logout', {}).finally(() => { location.hash = ''; location.reload(); }),
    'change-pw': () => openModal(`<form data-form="mypw" class="mform"><h2>Change your password</h2><label>Current password<input name="current" type="password" autocomplete="current-password" required></label><label>New password<input name="password" type="password" minlength="10" autocomplete="new-password" required><span class="faint small">At least 10 characters. Other devices will be signed out.</span></label>${mActions('Change password')}</form>`),
    'ask-chip': (el) => ask(el.dataset.q),
    'ask-about': (el) => { const a = A(el.dataset.id); go(`#/home?asset=${a.id}&q=${encodeURIComponent(`What breaks if I change ${a.name}?`)}`); },
    'ask-new': () => { ASK.items = []; ASK.context = null; ASK.auto = ''; history.replaceState(null, '', '#/home'); render(); const b = $('#askq'); if (b) b.focus(); },
    'src-add': () => sourceForm(null),
    'src-edit': (el) => sourceForm(SRC.list.find((c) => c.id === el.dataset.id)),
    'src-del': (el) => { const c = SRC.list.find((x) => x.id === el.dataset.id); if (!confirm(`Remove the source “${c.name}”? Its assets stay in the catalog.`)) return; api('DELETE', '/api/connections/' + c.id, {}).then(() => { toast('Source removed'); loadSources(); }).catch((e) => toast(e.message)); },
    'src-scan': (el) => scanSource(el.dataset.id),
    'src-test': (el) => api('POST', `/api/connections/${el.dataset.id}/test`, {}).then((r) => toast(r.ok ? `Connected · ${r.tables} tables or views found` : `Couldn’t connect: ${r.error}`)).catch((e) => toast(e.message)),
    'src-badload': (el) => {
      if (!confirm('Rebuild the demo warehouse with 45% of sales rows missing and the region column a third empty? Run the demo pipeline afterwards to put it right.')) return;
      toast('Loading bad data into the demo warehouse…');
      api('POST', '/api/demo/pipeline', { bad: true }).then((r) => refreshNow().then(() => { const n = (r.scan || {}).anomalies || 0; toast(n ? `Bad load scanned: ${n} anomal${n === 1 ? 'y' : 'ies'} detected and incidents opened` : 'Bad load scanned, but nothing looked unusual'); loadSources(); })).catch((e) => toast(e.message));
    },
    'classify-all': () => {
      const list = detectedUnclassified();
      if (!confirm(`Classify ${list.length} columns as the data they appear to hold?`)) return;
      list.forEach(([a, d]) => { const before = a.classifications.slice(); a.classifications.push(d.suggest); recordVersion(a, [{ field: 'classifications', from: before, to: a.classifications.slice() }]); a.updatedAt = now(); log(a, 'classified', `${d.suggest} (detected ${d.type.toLowerCase()})`); });
      save(); toast(`Classified ${list.length} columns`); render();
    },
    'src-pipeline': (el) => {
      toast('Rebuilding the demo warehouse from its SQL models…');
      api('POST', '/api/demo/pipeline', {}).then((r) => refreshNow().then(() => { toast(`Rebuilt ${r.built.length} tables and rescanned. Freshness is now current.`); loadSources(); })).catch((e) => toast(e.message));
    },
    'test-check': (el) => {
      const f = el.closest('form'), out = f.querySelector('.ck-result'), check = readCheck(f);
      if (!check) return;
      out.textContent = 'Running…'; out.className = 'ck-result small faint';
      runSync().then(() => api('POST', '/api/quality/preview', { assetId: el.dataset.id, check })).then((r) => {
        const thr = parseFloat(f.threshold.value) || 98;
        out.className = 'ck-result small ' + (r.pass >= thr ? 'ok' : 'bad');
        out.textContent = `${r.pass.toFixed(2)}% · ${r.detail}${r.pass >= thr ? ' — would pass' : ' — would fail'}${r.samples && r.samples.length ? ` · e.g. ${r.samples.slice(0, 4).join(', ')}` : r.samplesWithheld ? ' · examples withheld (sensitive)' : ''}`;
      }).catch((e) => { out.className = 'ck-result small bad'; out.textContent = e.message; });
    },
    'add-account': () => {
      const have = new Set(ACC.list.map((x) => x.user_id)), free = db.users.filter((u) => !have.has(u.id));
      if (!free.length) { toast('Everyone already has a sign-in. Add a person first.'); return; }
      openModal(`<form data-form="account" class="mform"><h2>Add a sign-in</h2><label>Person<select name="user">${opts(free.map((u) => [u.id, `${u.name} · ${u.role}`]))}</select></label>
        <div class="row2"><label>Email<input name="email" type="email" required autocomplete="off"></label><label>Role<select name="role">${opts([['viewer', 'Viewer'], ['editor', 'Editor'], ['steward', 'Steward'], ['admin', 'Admin']], 'viewer')}</select></label></div>
        <label>Temporary password<input name="password" type="password" minlength="10" required autocomplete="new-password"><span class="faint small">At least 10 characters. Share it with the person privately.</span></label>${mActions('Create sign-in')}</form>`);
    },
    'backup-now': () => { toast('Backing up…'); api('POST', '/api/backups', {}).then((r) => { const el = $('#backupList'); if (el) el.innerHTML = backupsHtml(r); toast(`Backed up to ${r.backups[0].file}`); }).catch((e) => toast(e.message)); },
    'token-new': () => openModal(`<form data-form="token" class="mform"><h2>New API token</h2><label>What will use it?<input name="name" required maxlength="80" placeholder="e.g. nightly dbt sync"></label><p class="faint small" style="margin:0">The token acts as you, with your ${esc(API.me.roleLabel)} role. You’ll see it once; store it like a password.</p>${mActions('Create token')}</form>`),
    'token-revoke': (el) => { if (!confirm('Revoke this token? Anything using it stops working immediately.')) return; api('DELETE', '/api/tokens/' + el.dataset.id, {}).then(() => { toast('Token revoked'); loadTokens(); }).catch((e) => toast(e.message)); },
    'token-copy': (el) => { const t = $('#newToken'); navigator.clipboard.writeText(t.value).then(() => toast('Copied'), () => { t.select(); toast('Press Ctrl/⌘+C to copy'); }); },
    'col-trace': (el) => { const { parts, q } = parseHash(); if (el.dataset.id) q.set('col', el.dataset.id); else q.delete('col'); go('#/' + parts.map(encodeURIComponent).join('/') + '?' + q.toString()); },
    'acct-pw': (el) => openModal(`<form data-form="acctpw" data-id="${esc(el.dataset.id)}" class="mform"><h2>Reset password</h2><label>New password<input name="password" type="password" minlength="10" required autocomplete="new-password"></label><p class="faint small" style="margin:0">Their current sessions are signed out.</p>${mActions('Reset password')}</form>`),
    'acct-active': (el) => {
      const x = ACC.list.find((a) => a.id === el.dataset.id);
      if (x.active && !confirm(`Disable ${x.email}? They are signed out immediately.`)) return;
      api('POST', '/api/accounts/' + x.id, { active: !x.active }).then(() => { toast(x.active ? 'Sign-in disabled' : 'Sign-in enabled'); loadSettingsExtras(); }).catch((e) => toast(e.message));
    },
  };
  const SERVER_CHANGE_ACTIONS = {
    ...ALERT_CHANGE_ACTIONS,
    'acct-role': (t) => api('POST', '/api/accounts/' + t.dataset.id, { role: t.value }).then(() => { toast('Role updated'); loadSettingsExtras(); }).catch((e) => { toast(e.message); loadSettingsExtras(); }),
  };
  const SERVER_FORMS = {
    login(f) {
      const btn = f.querySelector('button'), err = f.querySelector('.login-err');
      btn.disabled = true; err.textContent = '';
      api('POST', '/api/login', { email: f.email.value, password: f.password.value })
        .then(() => location.reload())
        .catch((e) => { err.textContent = e.message; btn.disabled = false; f.password.value = ''; f.password.focus(); });
    },
    ask(f) { const v = f.q.value.trim(); if (v) { f.q.value = ''; ask(v); } },
    token(f) {
      api('POST', '/api/tokens', { name: f.name.value }).then((r) => {
        openModal(`<div class="mform"><h2>Copy your token now</h2><p class="muted" style="margin:0">This is the only time it’s shown. Send it in an <code>Authorization: Bearer</code> header.</p>
          <input class="inp mono" id="newToken" readonly value="${esc(r.token)}"><div class="m-actions"><button type="button" class="btn" data-act="token-copy">Copy</button><button type="button" class="btn primary" data-act="close-modal">Done</button></div></div>`);
        loadTokens();
      }).catch((e) => toast(e.message));
    },
    mypw(f) {
      api('POST', '/api/me/password', { current: f.current.value, password: f.password.value })
        .then(() => { API.me.demoPassword = false; closeModal(); renderServerUser(); toast('Password changed. Your other sessions were signed out.'); render(); })
        .catch((e) => toast(e.message));
    },
    source(f) {
      const fd = new FormData(f), cfg = {};
      ['path', 'databaseName', 'modelsDir', 'host', 'port', 'database', 'user', 'passwordEnv', 'schemas', 'schedule'].forEach((k) => { const v = String(fd.get(k) || '').trim(); if (v && !f.querySelector(`[name=${k}]`).closest('[hidden]')) cfg[k] = v; });
      api('POST', '/api/connections', { id: f.dataset.id || undefined, name: fd.get('name'), kind: fd.get('kind'), config: cfg })
        .then((r) => { closeModal(); toast('Source saved — scanning…'); return scanSource(r.connection.id); })
        .catch((e) => toast(e.message));
    },
    account(f) {
      const fd = new FormData(f);
      api('POST', '/api/accounts', { user: fd.get('user'), email: fd.get('email'), role: fd.get('role'), password: fd.get('password') })
        .then(() => { closeModal(); toast('Sign-in created'); loadSettingsExtras(); }).catch((e) => toast(e.message));
    },
    acctpw(f) {
      api('POST', '/api/accounts/' + f.dataset.id, { password: f.password.value }).then(() => api('GET', '/api/me')).then((m) => { API.me.demoPasswordAccounts = m.demoPasswordAccounts; closeModal(); toast('Password reset'); render(); }).catch((e) => toast(e.message));
    },
  };
