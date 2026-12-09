  /* ---- settings: sign-ins, roles, audit ---- */
  function settingsExtras() {
    return `${can('admin') && API.me.demoPasswordAccounts ? `<div class="notice" style="margin-top:16px"><div class="grow"><b>${API.me.demoPasswordAccounts} sign-in${API.me.demoPasswordAccounts === 1 ? '' : 's'} still use the published demo password.</b> Reset ${API.me.demoPasswordAccounts === 1 ? 'it' : 'them'} below, or disable the demo accounts, before anyone else uses Cairn.</div></div>` : ''}<section class="card" style="margin-top:16px"><div class="card-h"><h2>Sign-ins & roles</h2><button class="btn sm" data-act="add-account">+ Add sign-in</button></div><div id="acctList"><div class="empty">Loading…</div></div>
        <h4 style="margin-top:16px">What each role can do</h4>${Object.entries(ROLE_HELP).map(([k, v]) => `<div class="row"><span class="pill ${k === 'admin' ? 'info' : k === 'viewer' ? 'grey' : 'ok'}" style="min-width:64px;justify-content:center">${k[0].toUpperCase() + k.slice(1)}</span><span class="small muted grow">${esc(v)}</span></div>`).join('')}</section>
      ${can('admin') ? slackCardHtml() + aiCardHtml() : ''}<div class="grid-2">      <section class="card"><div class="card-h"><h2>Your API tokens</h2><button class="btn sm" data-act="token-new">+ New token</button></div>
        <p class="faint small" style="margin-top:-4px">Tokens let scripts and other tools use the Cairn API as you, with your role. See <code>docs/API.md</code> in the Cairn folder.</p><div id="tokenList"><div class="empty">Loading…</div></div></section>
      <section class="card"><div class="card-h"><h2>Backups</h2><button class="btn sm" data-act="backup-now">Back up now</button></div><div id="backupList">${can('admin') ? '<div class="empty">Loading…</div>' : empty('Only admins can see backups.')}</div></section>
      <section class="card"><div class="card-h"><h2>Audit log</h2><span class="faint small">Sign-ins, changes, scans and checks</span></div><div id="auditList">${can('admin') ? '<div class="empty">Loading…</div>' : empty('Only admins can view the audit log.')}</div></section></div>`;
  }
  const ACC = { list: [] };
  function loadTokens() {
    api('GET', '/api/tokens').then((r) => {
      const el = $('#tokenList'); if (!el) return;
      el.innerHTML = r.tokens.map((t) => `<div class="row"><div class="grow" style="min-width:0"><b>${esc(t.name)}</b><div class="faint small"><code>${esc(t.prefix)}…</code> · created ${ago(t.created_at)} · ${t.last_used ? 'last used ' + ago(t.last_used) : 'never used'}</div></div><button class="btn sm ghost danger" data-act="token-revoke" data-id="${esc(t.id)}">Revoke</button></div>`).join('') || empty('No tokens yet.');
    }).catch((e) => toast(e.message));
  }
  function backupsHtml(r) {
    const b = r.backups;
    return `<p class="faint small" style="margin-top:-4px">${r.automatic ? `Cairn backs up automatically every ${r.everyHours} hours and keeps the newest ${r.keep}.` : 'Automatic backups are off.'} Restore one with <code>python3 server/manage.py restore &lt;file&gt;</code> while the server is stopped.</p>
      ${b.length ? b.slice(0, 6).map((x) => `<div class="row"><div class="grow" style="min-width:0"><div class="ellipsis"><code>${esc(x.file)}</code></div><div class="faint small">${ago(x.at)} · ${(x.bytes / 1e6).toFixed(1)} MB</div></div></div>`).join('') + (b.length > 6 ? `<div class="faint small">+ ${b.length - 6} older</div>` : '') : empty('No backups yet.')}`;
  }
  function loadBackups() {
    if (!can('admin')) return;
    api('GET', '/api/backups').then((r) => { const el = $('#backupList'); if (el) el.innerHTML = backupsHtml(r); }).catch((e) => toast(e.message));
  }
  function loadSettingsExtras() {
    loadAlertPrefs();
    loadTokens();
    if (!can('admin')) {
      const el = $('#acctList');
      if (el) el.innerHTML = `<div class="row">${avatar(db.currentUser)}<div class="grow"><b>${esc(me().name)}</b><div class="faint small">${esc(API.me.email)}</div></div><span class="pill ok">${esc(API.me.roleLabel)}</span></div><p class="faint small">An admin manages sign-ins and roles.</p>`;
      return;
    }
    loadBackups();
    loadAlertAdmin();
    aiLoadSettings();
    Promise.all([api('GET', '/api/accounts'), api('GET', '/api/audit?limit=60')]).then(([ac, au]) => {
      ACC.list = ac.accounts;
      const el = $('#acctList');
      if (el) {
        el.innerHTML = ac.accounts.map((x) => { const u = U(x.user_id), self = x.id === API.me.account; return `<div class="row${x.active ? '' : ' off'}">${avatar(x.user_id)}<div class="grow" style="min-width:0"><b>${esc(u ? u.name : x.user_id)}</b>${self ? ' <span class="faint small">(you)</span>' : ''}<div class="faint small ellipsis">${esc(x.email)} · ${x.last_login ? 'last sign-in ' + ago(x.last_login) : 'never signed in'}${x.active ? '' : ' · <b>disabled</b>'}</div></div>
          <select class="inp sm" data-act-change="acct-role" data-id="${esc(x.id)}" ${self ? 'disabled title="You can’t change your own role"' : ''}>${opts(Object.entries(ac.roles), x.role)}</select>${self ? '' : `<button class="btn sm ghost" data-act="acct-pw" data-id="${esc(x.id)}">Reset password</button><button class="btn sm ghost ${x.active ? 'danger' : ''}" data-act="acct-active" data-id="${esc(x.id)}">${x.active ? 'Disable' : 'Enable'}</button>`}</div>`; }).join('');
        applyGates(el);
      }
      const al = $('#auditList');
      if (al) al.innerHTML = `<div class="audit">${au.audit.map((x) => `<div class="row"><span class="faint small" style="width:72px;flex:none">${ago(x.at)}</span><div class="grow" style="min-width:0"><b class="small">${esc(x.action)}</b> <span class="small muted">${esc(x.actor)}</span>${x.target || x.detail ? `<div class="faint small ellipsis">${esc([x.target, x.detail].filter(Boolean).join(' · '))}</div>` : ''}</div></div>`).join('') || empty('Nothing recorded yet.')}</div>`;
    }).catch((e) => toast(e.message));
  }
