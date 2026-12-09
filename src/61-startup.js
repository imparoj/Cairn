  /* ---- start-up ---- */
  async function boot() {
    Object.assign(FORMS, SERVER_FORMS, ALERT_FORMS, MODEL_FORMS, TEAM_FORMS, ACCESS_FORMS, BULK_FORMS, AI_FORMS, AIR_FORMS);
    let me = null;
    try {
      const r = await fetch('/api/me', { credentials: 'same-origin' });
      if (r.status === 401) { const j = await r.json().catch(() => ({})); showLogin(null, j.sso); return; }
      if (r.ok && (r.headers.get('content-type') || '').includes('json')) me = await r.json();
    } catch (e) { /* opened as a file or from a static server: run in local mode */ }
    if (!me) { startLocal(); return; }
    API.on = true;
    API.me = me;
    document.body.classList.add('server');
    try {
      let r = await api('GET', '/api/workspace');
      if (r.empty && API.me.role !== 'admin') {  // loading the demo replaces the workspace, so only an admin can do it
        showSetup('The workspace hasn’t been set up yet. Ask an admin to sign in first; it loads once, then everyone can use it.', 'Waiting for setup');
        return;
      }
      if (r.empty) {
        showSetup();
        db = migrate(window.CairnSeed());
        seedSnapshots();
        await api('POST', '/api/bootstrap', { workspace: db });
        r = await api('GET', '/api/workspace');
        hideSetup();
      }
      applyWorkspace(r);
      aiLoadCount();
    } catch (e) {
      showSetup(`Couldn’t load the workspace: ${e.message}`);
      return;
    }
    seedSnapshots();  // a steward or admin on a workspace that has no KPI history yet starts it (the server loads the demo without it)
    queueSync();
    startApp();
    setInterval(poll, 4000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
  }
  function startLocal() { db = load(); seedMetamodelLocal(db); applyMetamodel(); seedSnapshots(); save(); startApp(); }
  function startApp() {
    if (!location.hash || location.hash === '#' || location.hash === '#/') {
      let start = 'home';
      try { start = localStorage.getItem('cairn-start') === 'overview' ? 'overview' : 'home'; } catch (e) { /* storage unavailable */ }
      history.replaceState(null, '', '#/' + start);
    }
    window.addEventListener('hashchange', render);
    render();
  }
  function showSetup(err, title) {
    let el = $('#setup');
    if (!el) { el = document.createElement('div'); el.id = 'setup'; document.body.appendChild(el); }
    el.className = 'login';
    el.innerHTML = `<div class="login-card" style="text-align:center">${brandMark(40)}<h1 style="margin:10px 0 4px">${esc(title || (err ? 'Workspace unavailable' : 'Setting up your workspace'))}</h1>
      <p class="muted">${err ? esc(err) : 'Loading the demo catalog, scanning the demo databases, harvesting column lineage and running the first quality checks…'}</p>${err ? '<div class="row" style="justify-content:center;gap:8px"><button class="btn primary" data-setup-retry>Try again</button><button class="btn" data-setup-signout>Sign out</button></div>' : '<div class="spinner"></div>'}</div>`;
    const retry = el.querySelector('[data-setup-retry]');  // not an inline onclick: the page's content security policy blocks those
    if (retry) retry.addEventListener('click', () => location.reload());
    const out = el.querySelector('[data-setup-signout]');
    if (out) out.addEventListener('click', () => api('POST', '/api/logout', {}).finally(() => { location.hash = ''; location.reload(); }));
  }
  function hideSetup() { const el = $('#setup'); if (el) el.remove(); }
  const brandMark = (n) => `<svg viewBox="0 0 32 32" width="${n}" height="${n}" aria-hidden="true"><ellipse cx="16" cy="26" rx="12" ry="4" fill="#0f6e6a"/><ellipse cx="16" cy="17.5" rx="8.5" ry="3.6" fill="#13908a"/><ellipse cx="16" cy="10" rx="5" ry="3" fill="#57b8b2"/></svg>`;
  function showLogin(msg, ssoLabel) {
    const m = /sso-error=([^&]*)/.exec(location.hash);
    if (m) { msg = decodeURIComponent(m[1]); history.replaceState(null, '', location.pathname); }
    document.querySelector('.app').classList.add('hidden');
    clearTimeout(API.timer);
    API.on = false;
    let el = $('#login');
    if (!el) { el = document.createElement('div'); el.id = 'login'; document.body.appendChild(el); }
    el.className = 'login';
    el.innerHTML = `${aurora()}<form class="login-card mform" data-form="login" autocomplete="on">
      <div class="login-brand">${cairnMark(56)}<b>Cairn</b></div>
      <div><h1 style="margin:6px 0 2px;font-size:22px">Sign in</h1><p class="muted" style="margin:0">Harbor Outfitters · data governance workspace</p></div>
      ${msg ? `<div class="notice small"><div class="grow">${esc(msg)}</div></div>` : ''}
      ${ssoLabel ? `<a class="btn primary sso-btn" href="/api/sso/start">Sign in with ${esc(ssoLabel)}</a><div class="or"><span>or use a Cairn password</span></div>` : ''}
      <label>Work email<input name="email" type="email" autocomplete="username" required autofocus></label>
      <label>Password<input name="password" type="password" autocomplete="current-password" required></label>
      <div class="login-err small" role="alert"></div>
      <button class="btn ${ssoLabel ? '' : 'primary'}" style="justify-content:center;padding:10px">Sign in</button>
      <p class="faint small" style="margin:0">Demo sign-ins and their roles are listed in README.md.</p></form>`;
    const f = el.querySelector('input'); if (f) f.focus();
  }
  function renderServerUser() {
    let m = $('#userMenu');
    if (!m) {
      const sel = document.querySelector('.usersel');
      sel.outerHTML = `<span id="syncState" class="sync">All changes saved</span><details class="menu usermenu" id="userMenu"></details>`;
      m = $('#userMenu');
    }
    const u = me();
    const open = m.open;
    m.innerHTML = `<summary class="userchip">${avatar(u.id)}<span class="uname">${esc(u.name)}</span><span class="pill ${API.me.role === 'admin' ? 'info' : API.me.role === 'viewer' ? 'grey' : 'ok'}">${esc(API.me.roleLabel)}</span></summary>
      <div class="menu-list"><div class="menu-note"><b>${esc(u.name)}</b><span class="faint small">${esc(API.me.email)}</span><span class="faint small">${esc(ROLE_HELP[API.me.role])}</span></div>
      ${API.me.demoPassword ? '<div class="menu-warn small">You’re still using the published demo password.</div>' : ''}<a href="#/settings">Settings</a><button data-act="change-pw">Change password</button><button data-act="logout">${ic('logout')} Sign out</button></div>`;
    m.open = open;
    const create = document.querySelector('[data-act="new-asset"]');
    if (create) create.classList.toggle('hidden', !can('editor'));
  }
