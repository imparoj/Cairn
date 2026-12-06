  /* ---- sources (connectors) ---- */
  const SRC = { list: null, kinds: {}, busy: {} };
  function vSources() {
    const head = `<div class="page-head"><div><h1>Sources</h1><p class="sub">Connect databases and files. Cairn harvests their tables and columns, profiles the data, reads lineage from SQL and runs quality checks against them.</p></div>
      <div class="actions">${API.on ? '<button class="btn primary" data-act="src-add">+ Add source</button>' : ''}</div></div>`;
    if (!API.on) return head + `<section class="card" style="text-align:center;padding:36px 18px">${ic('sources')}<h2 style="margin:8px 0 4px">Sources need the Cairn server</h2><p class="muted" style="max-width:560px;margin:0 auto">You’re running Cairn on its own in the browser. Start the server with <code>python3 server/server.py</code> and open <code>http://localhost:8765</code> to connect live databases, share one workspace and sign in with roles.</p></section>`;
    return head + `<div id="srcList">${SRC.list ? sourcesHtml() : '<div class="empty">Loading sources…</div>'}</div>`;
  }
  function loadSources() {
    if (!API.on) return;
    api('GET', '/api/connections').then((r) => { SRC.list = r.connections; SRC.kinds = r.kinds; const el = $('#srcList'); if (el) { el.innerHTML = sourcesHtml(); applyGates(el); } }).catch((e) => toast(e.message));
  }
  function sourcesHtml() {
    if (!SRC.list.length) return `<section class="card">${empty('No sources yet. Add a SQLite file, a folder of CSV files or a PostgreSQL database.')}</section>`;
    return SRC.list.map((c) => {
      const s = c.last_summary || {}, d = A(c.database_asset), busy = SRC.busy[c.id];
      const where = c.kind === 'postgres' ? `${c.config.host || 'localhost'}:${c.config.port || 5432}/${c.config.database || ''}` : c.config.path || '';
      const status = c.last_status === 'ok' ? '<span class="pill ok">Connected</span>' : c.last_status === 'error' ? '<span class="pill bad">Error</span>' : '<span class="pill grey">Not scanned</span>';
      const drift = s.drift || {};
      const driftList = [...(drift.missingTables || []), ...(drift.missing || [])];
      return `<section class="card src"><div class="card-h"><div class="src-h">${ic('sources')}<div><h2 style="margin:0">${esc(c.name)}</h2><div class="faint small">${esc(c.kindLabel)} · <code>${esc(where)}</code>${c.config.modelsDir ? ` · SQL models in <code>${esc(c.config.modelsDir)}</code>` : ''} · ${c.config.schedule ? `scans ${{ '15m': 'every 15 minutes', hourly: 'hourly', daily: 'daily' }[c.config.schedule]}` : 'manual scans'}</div></div></div>${status}</div>
        ${s.error ? `<div class="notice small" style="background:var(--bad-soft);color:var(--bad)"><div class="grow">${esc(s.error)}</div></div>` : ''}
        ${c.last_scan && !s.error ? `<div class="src-stats"><div><b>${fmtNum(s.tables || 0)}</b><span>tables</span></div><div><b>${fmtNum(s.columns || 0)}</b><span>columns</span></div><div><b>${fmtNum(s.tableLineage || 0)}</b><span>table links</span></div><div><b>${fmtNum(s.columnLineage || 0)}</b><span>column links</span></div><div><b>${ago(c.last_scan)}</b><span>last scan · ${s.seconds}s</span></div></div>` : ''}
        ${driftList.length ? `<div class="notice small"><div class="grow"><b>Schema change detected:</b> ${driftList.map(esc).join(', ')} ${driftList.length === 1 ? 'is' : 'are'} no longer in the source. Owners and followers were notified.</div></div>` : ''}
        ${s.anomalies ? `<div class="notice anomaly small"><div class="grow"><b>${s.anomalies} anomal${s.anomalies === 1 ? 'y' : 'ies'} in the last scan.</b> Incidents were opened for the owners.</div><a class="btn sm" href="#/quality?tab=incidents">See incidents</a></div>` : ''}
        ${s.detected ? `<div class="notice detect small"><div class="grow"><b>${s.detected} column${s.detected === 1 ? '' : 's'} look like personal data</b> but aren’t classified.</div><a class="btn sm" href="#/policies">Review</a></div>` : ''}
        ${(drift.added || []).length ? `<p class="small muted"><b>New since the previous scan:</b> ${drift.added.map(esc).join(', ')}</p>` : ''}
        ${(s.notes || []).length ? `<ul class="small muted" style="margin:6px 0">${s.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
        <div class="card-h" style="margin:12px 0 0"><span class="faint small">${d ? 'Catalog database: ' + alink(d) : 'Scan to add it to the catalog'}</span>
        <div class="actions"><button class="btn sm" data-act="src-test" data-id="${esc(c.id)}">Test connection</button>${c.id === 'cn_edw' ? `<button class="btn sm" data-act="src-pipeline" data-id="${esc(c.id)}" title="Rebuild the demo warehouse from its SQL models, then rescan">${ic('play')} Run demo pipeline</button><button class="btn sm" data-act="src-badload" data-id="${esc(c.id)}" title="Rebuild the warehouse with 45% of sales rows missing and a column half empty, then rescan">Simulate a bad load</button>` : ''}<button class="btn sm primary" data-act="src-scan" data-id="${esc(c.id)}" ${busy ? 'disabled' : ''}>${busy ? 'Scanning…' : 'Scan now'}</button><button class="btn sm ghost" data-act="src-edit" data-id="${esc(c.id)}">Edit</button><button class="btn sm ghost danger" data-act="src-del" data-id="${esc(c.id)}">Remove</button></div></div></section>`;
    }).join('');
  }
  function sourceForm(c) {
    c = c || { name: '', kind: 'sqlite', config: {} };
    const v = (k) => esc(c.config[k] || '');
    openModal(`<form data-form="source" data-id="${esc(c.id || '')}" class="mform"><h2>${c.id ? 'Edit source' : 'Add a data source'}</h2>
      <div class="row2"><label>Name<input name="name" required value="${esc(c.name)}" placeholder="e.g. finance_dw"></label><label>Type<select name="kind">${opts(Object.entries(SRC.kinds || { sqlite: 'SQLite database', csv: 'CSV folder', postgres: 'PostgreSQL' }), c.kind)}</select></label></div>
      <label data-k="sqlite csv">Path on the Cairn server<input name="path" value="${v('path')}" placeholder="demo/crm_prod.db or /data/exports"><span class="faint small">Relative paths start from the Cairn folder. Sources are opened read-only.</span></label>
      <div class="row2" data-k="postgres"><label>Host<input name="host" value="${v('host')}" placeholder="localhost"></label><label>Port<input name="port" value="${v('port')}" placeholder="5432"></label></div>
      <div class="row2" data-k="postgres"><label>Database<input name="database" value="${v('database')}"></label><label>User<input name="user" value="${v('user')}" autocomplete="off"></label></div>
      <div class="row2" data-k="postgres"><label>Password environment variable<input name="passwordEnv" value="${v('passwordEnv')}" placeholder="FINANCE_DB_PASSWORD"><span class="faint small">Cairn never stores passwords; set this variable where the server runs.</span></label><label>Schemas<input name="schemas" value="${v('schemas')}" placeholder="public, analytics"></label></div>
      <div class="row2"><label>Catalog database name<input name="databaseName" value="${v('databaseName')}" placeholder="defaults to the source name"></label><label>SQL models folder <span class="faint">(optional, for lineage)</span><input name="modelsDir" value="${v('modelsDir')}" placeholder="demo/models"></label></div>
      <label>Scan automatically<select name="schedule">${opts([['', 'Only when someone clicks Scan now'], ['15m', 'Every 15 minutes'], ['hourly', 'Every hour'], ['daily', 'Every day']], c.config.schedule || '')}</select><span class="faint small">Each scheduled scan also re-runs the quality checks on this source.</span></label>
      ${mActions(c.id ? 'Save source' : 'Add source')}</form>`);
    syncSourceFields($('#modalCard form'));
  }
  function syncSourceFields(f) { const k = f.kind.value; f.querySelectorAll('[data-k]').forEach((el) => { el.hidden = !el.dataset.k.split(' ').includes(k); }); }
  async function scanSource(id) {
    SRC.busy[id] = true;
    const el = $('#srcList'); if (el) { el.innerHTML = sourcesHtml(); applyGates(el); }
    try {
      await runSync();
      const r = await api('POST', `/api/connections/${id}/scan`, {});
      const s = r.summary;
      toast(`Scanned ${s.tables} tables and ${s.columns} columns · ${s.columnLineage} column lineage links${s.missing ? ` · ${s.missing} missing from source` : ''}${s.anomalies ? ` · ${s.anomalies} anomal${s.anomalies === 1 ? 'y' : 'ies'}` : ''}${s.detected ? ` · ${s.detected} column${s.detected === 1 ? '' : 's'} look personal` : ''}`);
    } catch (e) { toast(e.message); }
    SRC.busy[id] = false;
    await refreshNow();
    loadSources();
  }
