  /* ---------------- views: tasks ---------------- */
  function vTasks(q) {
    const view = q.get('view') || 'mine', st = q.get('status') || 'Open';
    const list = db.tasks.filter((t) => (view === 'all' || t.assignee === db.currentUser) && t.status === st).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    const link = (v, s, label) => `<a href="#/tasks?view=${v}&status=${s}" class="${v === view && s === st ? 'on' : ''}">${label}</a>`;
    return `<div class="page-head"><div><h1>Tasks</h1><p class="sub">Approvals, access requests and data incidents routed to the people accountable for them.</p></div>
      <div class="actions"><div class="seg">${link('mine', st, 'Assigned to me')}${link('all', st, 'Everyone')}</div><div class="seg">${link(view, 'Open', 'Open')}${link(view, 'Done', 'Completed')}</div></div></div>
      <section class="card">${list.length ? list.map(taskFull).join('') : empty(st === 'Open' ? 'No open tasks here. 🎉' : 'No completed tasks yet.')}</section>`;
  }
  function taskFull(t) {
    const a = A(t.assetId);
    const isInc = t.type === 'Issue', isSug = t.type === 'Suggestion';
    let acts = '';
    if (t.status === 'Open') {
      if (isInc) acts = `<select class="inp sm" data-act-change="inc-stage" data-id="${esc(t.id)}" title="Stage">${opts(INC_STAGES, t.stage)}</select><select class="inp sm" data-act-change="reassign" data-id="${esc(t.id)}" title="Assignee">${opts(db.users.map((u) => [u.id, u.name]), t.assignee)}</select>`;
      else if (!canDecide(t)) acts = `<span class="faint small">Waiting on ${esc(uname(t.assignee))}</span>`;
      else if (isSug) acts = `<button class="btn sm" data-act="task" data-op="decline" data-id="${esc(t.id)}">Decline</button><button class="btn sm primary" data-act="task" data-op="accept" data-id="${esc(t.id)}">Accept change</button>`;
      else acts = `<button class="btn sm" data-act="task" data-op="reject" data-id="${esc(t.id)}">${t.type === 'Access' ? 'Deny' : 'Reject'}</button><button class="btn sm primary" data-act="task" data-op="approve" data-id="${esc(t.id)}">Approve</button>`;
    } else {
      acts = `<span class="pill ${t.resolution === 'Rejected' || t.resolution === 'Declined' ? 'bad' : 'ok'}">${esc(t.resolution || 'Done')}</span>${isInc ? `<button class="btn sm" data-act="task" data-op="reopen" data-id="${esc(t.id)}">Reopen</button>` : ''}`;
    }
    return `<div class="task"><span class="pill ${TASK_CLS[t.type] || 'info'}">${esc(TASK_LABEL[t.type] || t.type)}</span><div class="grow"><div class="ttl">${esc(t.title)} ${isInc && t.severity ? pill(t.severity, SEV_CLS[t.severity]) : ''}</div>${t.note ? `<div class="note">${esc(t.note)}</div>` : ''}${accessPurpose(t)}${t.rootCause ? `<div class="note"><b>Root cause:</b> ${esc(t.rootCause)}</div>` : ''}
      ${isSug ? `<div class="diff sugg">${wordDiff(t.from, t.proposed)}</div>` : ''}
      <div class="faint small" style="display:flex;gap:12px;flex-wrap:wrap;align-items:center">${a ? alink(a) : ''}<span>Assignee: ${esc(uname(t.assignee))}</span>${dueLabel(t)}<span>Opened ${ago(t.createdAt)}${t.createdBy ? ' by ' + esc(uname(t.createdBy)) : ''}</span>${t.closedAt ? `<span>Closed ${ago(t.closedAt)}</span>` : ''}${t.type === 'Access' && a ? `<a href="#/asset/${esc(a.id)}/access">See the request</a>` : ''}</div></div>
      <div class="actions">${acts}</div></div>`;
  }
