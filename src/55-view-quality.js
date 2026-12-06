  /* ---------------- views: quality & incidents ---------------- */
  function vQuality(q) {
    const tab = q.get('tab') || 'rules';
    const rs = db.rules.filter((r) => r.results.length);
    const failing = rs.filter((r) => !rulePass(r));
    const os = overallScore();
    const monitored = new Set(db.rules.map((r) => r.assetId)).size;
    const openInc = db.tasks.filter((t) => t.type === 'Issue' && t.status === 'Open');
    const lastRun = rs.length ? rs.map((r) => r.results[r.results.length - 1].date).sort().pop() : null;
    const head = `<div class="page-head"><div><h1>Data Quality</h1><p class="sub">Rules, scores, trends and the incidents they raise.${lastRun ? ' Last run: ' + fmtDate(lastRun + 'T12:00:00') + '.' : ''}</p></div>
      <div class="actions"><div class="seg"><a href="#/quality" class="${tab === 'rules' ? 'on' : ''}">Rules</a><a href="#/quality?tab=incidents" class="${tab === 'incidents' ? 'on' : ''}">Incidents <span class="cnt">${openInc.length}</span></a></div><button class="btn primary" data-act="run-checks">${ic('play')} Run all checks</button></div></div>`;
    if (tab === 'incidents') return head + incidentBoard();
    const dims = DIMENSIONS.map((d) => [d, rs.filter((r) => r.dimension === d)]);
    return head + `<div class="stats">
        ${stat('Overall score', os == null ? '—' : os.toFixed(1) + '%', 'Average of latest rule results', scoreCls(os))}
        ${stat('Rules passing', `${rs.length - failing.length}/${rs.length}`, failing.length ? `${failing.length} below threshold` : 'All within threshold', failing.length ? 'bad' : 'ok')}
        ${stat('Assets monitored', monitored, `${pct(monitored / db.assets.filter((a) => LINEAGE_TYPES.includes(a.type)).length)} of technical assets`)}
        ${stat('Open incidents', openInc.length, `<a href="#/quality?tab=incidents">${openInc.filter((t) => t.severity === 'Critical' || t.severity === 'High').length} high or critical</a>`, openInc.length ? 'warn' : 'ok')}
      </div>
      <div class="grid-3">${dims.filter(([, x]) => x.length).map(([d, x]) => { const v = avg(x.map(lastRes)); return `<div class="stat"><div class="lbl">${d}</div><div class="val ${scoreCls(v)}" style="font-size:22px">${v.toFixed(1)}%</div><div class="hint">${x.length} rule${x.length === 1 ? '' : 's'} · ${x.filter(rulePass).length} passing</div></div>`; }).join('')}</div>
      <section class="card" style="margin-top:16px"><div class="card-h"><h2>All rules</h2><span class="faint small">Add rules from any table, column or report page.</span></div>${rulesTable(db.rules, true)}</section>`;
  }
  function incidentCard(t) {
    const a = A(t.assetId);
    const age = Math.max(0, Math.floor((Date.now() - new Date(t.createdAt)) / 864e5));
    return `<div class="icard sev-${esc((t.severity || 'Medium').toLowerCase())}"><div class="ititle">${esc(t.title)}${t.recoveredAt && t.status === 'Open' ? ' <span class="pill ok" title="The rule passed again on its latest run">Passing again</span>' : ''}</div><div class="faint small" style="margin:4px 0 8px">${a ? alink(a) : ''}</div>
      <div class="irow"><select class="inp sm" data-act-change="inc-sev" data-id="${esc(t.id)}" title="Severity">${opts(SEVERITIES, t.severity)}</select><select class="inp sm" data-act-change="reassign" data-id="${esc(t.id)}" title="Assignee">${opts(db.users.map((u) => [u.id, u.name]), t.assignee)}</select></div>
      <div class="irow" style="margin-top:6px"><span class="faint small">${age ? age + 'd open' : 'today'}</span><span class="grow"></span>${t.stage === 'Resolved' ? `<button class="btn sm" data-act="task" data-op="reopen" data-id="${esc(t.id)}">Reopen</button>` : `<select class="inp sm" data-act-change="inc-stage" data-id="${esc(t.id)}">${opts(INC_STAGES, t.stage)}</select>`}</div>
      ${t.rootCause ? `<div class="small" style="margin-top:8px"><b>${esc(t.resolution || '')}</b> — ${esc(t.rootCause)}</div>` : ''}</div>`;
  }
  function incidentBoard() {
    const incs = db.tasks.filter((t) => t.type === 'Issue');
    const sevRank = (t) => SEVERITIES.indexOf(t.severity);
    return `<div class="board">${INC_STAGES.map((s) => { const xs = incs.filter((t) => t.stage === s).sort((a, b) => sevRank(a) - sevRank(b) || b.createdAt.localeCompare(a.createdAt)); return `<div class="col"><div class="col-h"><b>${s}</b><span class="cnt">${xs.length}</span></div>${xs.map(incidentCard).join('') || '<div class="empty small">None</div>'}</div>`; }).join('')}</div>
      <p class="faint small">Incidents open automatically when a rule starts failing, with severity set by the asset’s criticality tier. Moving an incident to Resolved asks for a root cause.</p>`;
  }
