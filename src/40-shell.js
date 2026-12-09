  /* ---------------- shell ---------------- */
  const NAV = [
    ['home', 'Ask', 'ask'], ['overview', 'Overview', 'overview'], ['catalog', 'Catalog'], ['glossary', 'Glossary'], ['domains', 'Domains & Products'], null,
    ['lineage', 'Lineage'], ['quality', 'Data Quality'], ['policies', 'Policies & Privacy'], ['insights', 'Insights'], null,
    ['sources', 'Sources'], ['tasks', 'Tasks'], ['suggestions', 'AI suggestions', 'sparkle'], ['teams', 'Teams'], ['model', 'Data model'], ['settings', 'Settings'],
  ];
  function renderNav(active) {
    const myOpen = db.tasks.filter((t) => t.status === 'Open' && t.assignee === db.currentUser).length;
    $('#nav').innerHTML = NAV.map((n) => {
      if (!n) return '<div class="sep"></div>';
      const [k, l, icn] = n;
      if (k === 'suggestions' && !(API.on && can('editor'))) return '';
      const badge = k === 'tasks' && myOpen ? `<span class="badge">${myOpen}</span>` : k === 'suggestions' && AIS.pending ? `<span class="badge">${AIS.capped ? '500+' : AIS.pending}</span>` : '';
      return `<a href="#/${k}" class="${k === active ? 'on' : ''}">${ic(icn || k)}<span>${l}</span>${badge}</a>`;
    }).join('');
  }
  function renderUser() {
    if (API.on) { renderServerUser(); renderBell(); return; }
    $('#userSel').innerHTML = opts(db.users.map((u) => [u.id, u.name]), db.currentUser);
    $('#userAvatar').outerHTML = avatar(db.currentUser).replace('class="avatar"', 'id="userAvatar" class="avatar"');
    renderBell();
  }
  function renderBell() {
    const mine = db.notifications.filter((n) => n.user === db.currentUser);
    const unread = mine.filter((n) => !n.read).length;
    const c = $('#bellCount'); c.textContent = unread > 9 ? '9+' : unread; c.classList.toggle('hidden', !unread);
    $('#bellMenu').innerHTML = `<div class="card-h" style="padding:6px 8px 4px;margin:0"><b>Notifications</b>${unread ? '<button class="btn sm ghost" data-act="notif-all">Mark all read</button>' : ''}</div>
      ${mine.slice(0, 12).map((n) => `<a href="${esc(n.href)}" class="notif ${n.read ? '' : 'unread'}" data-act="notif-open" data-id="${esc(n.id)}"><span class="ndot"></span><span class="grow">${esc(n.text)}<span class="faint small" style="display:block">${ago(n.at)}</span></span></a>`).join('') || '<div class="empty">You’re all caught up.</div>'}`;
  }

  function parseHash() {
    const h = location.hash.slice(1) || '/home';
    const [path, qs] = h.split('?');
    return { parts: path.split('/').filter(Boolean).map(decodeURIComponent), q: new URLSearchParams(qs || '') };
  }
  let lastPath = '';
  function render() {
    clearTimeout(AIR.timer);
    const { parts, q } = parseHash();
    const r = parts[0] || 'home';
    let html;
    switch (r) {
      case 'home': html = vFront(q); break;
      case 'overview': html = vHome(); break;
      case 'catalog': html = vCatalog(q); break;
      case 'asset': html = vAsset(parts[1], parts[2] || 'overview', q); break;
      case 'glossary': html = vGlossary(q); break;
      case 'domains': html = vDomains(); break;
      case 'product': html = vProduct(parts[1]); break;
      case 'lineage': html = vLineage(parts[1], q); break;
      case 'quality': html = vQuality(q); break;
      case 'policies': html = vPolicies(); break;
      case 'insights': html = vInsights(); break;
      case 'tasks': html = vTasks(q); break;
      case 'suggestions': html = API.on && can('editor') ? vSuggestions(q) : vNotFound('AI suggestions need the Cairn server and the Editor role.'); break;
      case 'teams': html = parts[1] ? vTeam(parts[1]) : vTeams(); break;
      case 'settings': html = vSettings(); break;
      case 'model': html = vModel(q); break;
      case 'sources': html = vSources(); break;
      case 'ask': html = vAsk(q); break;
      default: html = vNotFound();
    }
    API.pendingRender = false;
    $('#main').innerHTML = html;
    renderNav(r === 'asset' ? 'catalog' : r === 'product' ? 'domains' : r === 'ask' ? 'home' : r);
    document.body.classList.toggle('front-page', r === 'home' || r === 'ask');
    renderUser();
    if (r === 'catalog') renderCat();
    if (r === 'glossary') renderGloss();
    if (r === 'sources') loadSources();
    if (r === 'settings' && API.on) loadSettingsExtras();
    if (r === 'suggestions' && API.on) { suggLoad(); aiLoadCount(); aiJobsLoad(); }
    if (r === 'asset' && API.on && can('editor')) aiLoadAssetNotice(parts[1]);
    if (r === 'ask' || r === 'home') autoAsk(q);
    applyGates($('#main'));
    document.querySelectorAll('.lin-wrap').forEach((w) => {
      const f = w.querySelector('.ln-node.focus');
      if (!f) return;
      const m = /translate\(([\d.]+),([\d.]+)\)/.exec(f.getAttribute('transform'));
      if (m) { w.scrollLeft = +m[1] + 105 - w.clientWidth / 2; w.scrollTop = +m[2] + 26 - w.clientHeight / 2; }
    });
    const path = parts.join('/');
    if (path !== lastPath) { window.scrollTo(0, 0); lastPath = path; }
    const titleEl = $('#main h1');
    document.title = (titleEl ? titleEl.textContent.trim() + ' · ' : '') + 'Cairn';
  }
  const go = (h) => { if (location.hash === h) render(); else location.hash = h; };

  function toast(msg) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), 2400);
  }
  function openModal(html) { $('#modalCard').innerHTML = html; $('#modal').classList.remove('hidden'); const f = $('#modalCard input:not([type=checkbox]), #modalCard select, #modalCard textarea'); if (f) f.focus(); }
  function closeModal() { $('#modal').classList.add('hidden'); $('#modalCard').innerHTML = ''; if (API.pendingRender) render(); }
