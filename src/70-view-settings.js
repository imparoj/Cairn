  /* ---------------- views: settings ---------------- */
  function vSettings() {
    let start = 'home';
    try { start = localStorage.getItem('cairn-start') || 'home'; } catch (e) { /* storage unavailable */ }
    return `<div class="page-head"><div><h1>Settings</h1><p class="sub">People, roles and workspace data.</p></div></div>
      <section class="card" style="margin-bottom:16px"><div class="card-h"><h2>Your preferences</h2></div>
        <div class="row"><div class="grow"><b>Start page</b><div class="faint small">What you see when you open Cairn on this device.</div></div><select class="inp sm" data-act-change="start-page">${opts([['home', 'Ask: a single box to ask or search'], ['overview', 'Overview: workspace health and activity']], start)}</select></div>${API.on ? '<div id="alertPrefs"><div class="empty">Loading…</div></div>' : ''}</section>
      ${myAccessCard()}
      <div class="grid-2" style="margin-top:0">
        <section class="card"><div class="card-h"><h2>People</h2><button class="btn sm" data-act="add-user">+ Add person</button></div>
          ${db.users.map((u) => { const n = db.assets.filter((a) => a.steward === u.id).length, o = db.assets.filter((a) => a.owner === u.id).length; return `<div class="row">${avatar(u.id)}<div class="grow"><div style="font-weight:600">${esc(u.name)}${u.id === db.currentUser ? ' <span class="faint small">(you)</span>' : ''}</div><div class="faint small">${esc(u.role)}</div></div><span class="faint small">Owner of ${o} · Steward of ${n}</span></div>`; }).join('')}</section>
        <section class="card"><div class="card-h"><h2>Workspace data</h2></div>
          <p class="muted" style="margin-top:0">${API.on ? 'Stored on the Cairn server and shared by everyone who signs in. Every change is recorded in the audit log.' : 'All data is stored in this browser\'s local storage. Export a JSON snapshot to back it up or move it to another machine.'}</p>
          <div class="actions"><button class="btn" data-act="export-json">${ic('download')} Export JSON</button><button class="btn" data-act="import-json">Import JSON</button>${!API.on || API.me.demo ? '<button class="btn danger" data-act="reset">Reset demo data</button>' : ''}</div>
          <dl class="kv" style="margin-top:18px;grid-template-columns:150px 1fr"><dt>Assets</dt><dd>${db.assets.length}</dd><dt>Relations</dt><dd>${db.relations.length}</dd><dt>Data products</dt><dd>${db.products.length}</dd><dt>Quality rules</dt><dd>${db.rules.length}</dd><dt>Tasks & incidents</dt><dd>${db.tasks.length}</dd><dt>KPI snapshots</dt><dd>${db.snapshots.length}</dd><dt>Schema version</dt><dd>${db.version}</dd>${API.on ? `<dt>Server revision</dt><dd>${API.rev}</dd>` : ''}</dl></section>
      </div>${API.on ? settingsExtras() : ''}`;
  }
  const vNotFound = (msg) => `<div class="card" style="max-width:520px;margin:40px auto;text-align:center"><h1>Not found</h1><p class="muted">${esc(msg || 'That page does not exist.')}</p><a class="btn primary" href="#/home">Go home</a></div>`;
