  /* ---------------- workflow engine: multi-step approval and certification ---------------- */
  // A run is stored on the asset (a.workflow) with a copy of the steps it started with, so editing a
  // workflow later never changes requests already in flight. Each step opens one task per assignee.
  const WF_TRIGGERS = { approval: 'Approval — when someone submits an asset for review', certification: 'Certification — when someone requests certification' };
  const ASSIGNEE_RULES = [['steward', 'The asset’s steward'], ['owner', 'The asset’s owner'], ['reviewers', 'The asset’s reviewers'], ['role:steward', 'Any steward or admin'], ['role:admin', 'Any admin']];
  function assigneeLabel(v) {
    if (v && v.startsWith('user:')) return uname(v.slice(5));
    return (ASSIGNEE_RULES.find((x) => x[0] === v) || [0, v])[1];
  }
  function findWorkflow(a, trigger) {
    const list = (db.workflows || []).filter((w) => w.active && w.trigger === trigger && (w.steps || []).length && (!(w.types || []).length || w.types.includes(a.type)));
    return list.find((w) => (w.types || []).length) || list[0] || null;  // a workflow for this exact type wins over a catch-all
  }
  function stepAssignees(step, a) {
    const v = step.assignee || 'owner';
    let list = [];
    if (v === 'reviewers') list = a.reviewers && a.reviewers.length ? a.reviewers : [a.owner];
    else if (v === 'owner') list = [a.owner];
    else if (v === 'steward') list = [a.steward || a.owner];
    else if (v.startsWith('role:')) {
      const need = v.slice(5), roles = API.roles || {};
      list = API.on ? db.users.filter((u) => roles[u.id] && RANK[roles[u.id]] >= RANK[need]).map((u) => u.id) : [a.steward || a.owner];
    } else if (v.startsWith('user:')) list = [v.slice(5)];
    list = [...new Set(list.filter((u) => u && U(u)))];
    const others = list.filter((u) => u !== db.currentUser);  // nobody signs off their own request when someone else can
    return others.length ? others : list.length ? list : [a.owner || db.currentUser];
  }
  function startWorkflow(a, wf, trigger) {
    a.workflow = { id: uid('run'), wf: wf.id, name: wf.name, trigger, step: 0, steps: JSON.parse(JSON.stringify(wf.steps)), onReject: wf.onReject || '', startedAt: now(), by: db.currentUser, history: [] };
    openStep(a);
  }
  function openStep(a) {
    const run = a.workflow, step = run.steps[run.step], who = stepAssignees(step, a);
    const due = step.dueDays ? new Date(Date.now() + step.dueDays * 864e5).toISOString() : null;
    who.forEach((u) => db.tasks.unshift({ id: uid('tk'), type: 'Approval', title: `${step.name}: “${a.name}”`, assetId: a.id, assignee: u, status: 'Open', createdAt: now(), createdBy: run.by, dueAt: due,
      run: run.id, wfStep: run.step, wfName: run.name, note: `Step ${run.step + 1} of ${run.steps.length} in ${run.name}${run.trigger === 'certification' ? ' (certification request)' : ''}.${step.mode === 'all' && who.length > 1 ? ' Everyone assigned must approve.' : ''}` }));
    notify(who, `${run.name}: ${uname(run.by)} needs your ${step.name.toLowerCase()} of “${a.name}”`, '#/asset/' + a.id, 'approval');
  }
  const closeTasks = (list, resolution) => list.forEach((x) => Object.assign(x, { status: 'Done', resolution, closedAt: now() }));
  function decideStep(t, approve) {
    const a = A(t.assetId), run = a && a.workflow;
    if (!run || run.id !== t.run) { closeTasks([t], 'Cancelled'); return 'stale'; }
    const step = run.steps[run.step];
    const open = db.tasks.filter((x) => x.run === run.id && x.wfStep === run.step && x.status === 'Open');
    Object.assign(t, { status: 'Done', resolution: approve ? 'Approved' : 'Rejected', closedAt: now(), decidedBy: db.currentUser });
    run.history.push(Object.assign({ step: run.step, name: step.name, user: db.currentUser, at: now(), decision: approve ? 'Approved' : 'Rejected' }, t.assignee !== db.currentUser ? { onBehalfOf: t.assignee } : {}));
    const rest = open.filter((x) => x !== t);
    if (!approve) { closeTasks(rest, 'Not needed'); finishRun(a, 'Rejected'); return 'rejected'; }
    if (step.mode === 'all' && rest.length) { log(a, 'approved a step of', `${step.name} (${run.name}), waiting on ${rest.map((x) => uname(x.assignee)).join(', ')}`); return 'waiting'; }
    closeTasks(rest, 'Not needed');
    if (run.step + 1 < run.steps.length) {
      log(a, 'approved a step of', `${step.name} (${run.name})`);
      run.step++;
      openStep(a);
      return 'next';
    }
    finishRun(a, 'Approved');
    return 'done';
  }
  function finishRun(a, outcome) {
    const run = a.workflow, changes = [];
    if (run.trigger === 'approval') {
      const prev = a.status, next = outcome === 'Approved' ? 'Accepted' : outcome === 'Cancelled' ? 'Candidate' : run.onReject || 'Rejected';
      a.status = next;
      changes.push({ field: 'status', from: prev, to: next });
      if (next !== 'Accepted' && a.certified) { changes.push({ field: 'certified', from: 'Certified', to: 'Not certified' }); a.certified = null; }
    } else if (outcome === 'Approved') {
      a.certified = { by: db.currentUser, at: now() };
      changes.push({ field: 'certified', from: 'Not certified', to: 'Certified' });
    }
    a.lastWorkflow = Object.assign({}, run, { endedAt: now(), outcome });
    a.workflow = null;
    a.updatedAt = now();
    recordVersion(a, changes, run.trigger === 'approval' && outcome === 'Approved');
    const what = run.trigger === 'certification' ? (outcome === 'Approved' ? 'certified' : outcome === 'Cancelled' ? 'withdrew certification request for' : 'declined certification of')
      : outcome === 'Approved' ? 'approved' : outcome === 'Cancelled' ? 'withdrew the review of' : 'rejected';
    log(a, what, run.name);
    if (outcome !== 'Cancelled') notify([run.by, a.owner, ...a.followers], `“${a.name}” was ${run.trigger === 'certification' ? (outcome === 'Approved' ? 'certified' : 'not certified') : outcome.toLowerCase()} — ${run.name}`, '#/asset/' + a.id, 'outcome');
  }
  function cancelRun(a) {
    const run = a.workflow;
    closeTasks(db.tasks.filter((x) => x.run === run.id && x.status === 'Open'), 'Cancelled');
    run.history.push({ step: run.step, name: run.steps[run.step].name, user: db.currentUser, at: now(), decision: 'Cancelled' });
    finishRun(a, 'Cancelled');
  }
  const canCancelRun = (a) => a.workflow && (a.workflow.by === db.currentUser || can('admin'));
  const myRunTask = (a) => a.workflow && db.tasks.find((t) => t.run === a.workflow.id && t.wfStep === a.workflow.step && t.status === 'Open' && (t.assignee === db.currentUser || (API.on && can('admin'))));
  function dueLabel(t) {
    if (!t.dueAt || t.status !== 'Open') return '';
    const days = Math.ceil((new Date(t.dueAt) - Date.now()) / 864e5);
    return days < 0 ? `<span class="pill bad">Overdue ${-days}d</span>` : `<span class="pill ${days <= 1 ? 'warn' : 'grey'}">Due ${days === 0 ? 'today' : days === 1 ? 'tomorrow' : 'in ' + days + 'd'}</span>`;
  }
  /* the workflow banner on an asset page */
  function workflowPanel(a) {
    const run = a.workflow;
    if (!run) return '';
    const open = db.tasks.filter((t) => t.run === run.id && t.wfStep === run.step && t.status === 'Open');
    const mine = myRunTask(a);
    return `<div class="wf-banner"><div class="grow"><div><b>${esc(run.name)}</b> · step ${run.step + 1} of ${run.steps.length}: ${esc(run.steps[run.step].name)} — waiting on ${open.map((t) => esc(uname(t.assignee))).join(run.steps[run.step].mode === 'all' ? ' and ' : ' or ') || 'nobody'} ${open[0] ? dueLabel(open[0]) : ''}</div>
      <div class="stages wf-stages">${run.steps.map((s, i) => `<span class="${i < run.step ? 'done' : i === run.step ? 'on' : ''}" title="${esc(assigneeLabel(s.assignee))}">${esc(s.name)}</span>`).join('')}</div></div>
      <div class="actions">${mine ? `<button class="btn sm" data-act="wf-decide" data-op="reject" data-id="${mine.id}">Reject</button><button class="btn sm primary" data-act="wf-decide" data-op="approve" data-id="${mine.id}">Approve step</button>` : ''}${canCancelRun(a) ? `<button class="btn sm ghost" data-act="wf-cancel" data-id="${a.id}">Withdraw request</button>` : ''}</div></div>`;
  }
  function workflowHistoryHtml(a) {
    const runs = [a.workflow, a.lastWorkflow].filter(Boolean);
    if (!runs.length) return '';
    return runs.map((r) => `<div class="side-sec"><h4>${r === a.workflow ? 'Workflow in progress' : 'Last workflow'}</h4><div class="small"><b>${esc(r.name)}</b>${r.outcome ? ` · ${pill(r.outcome, r.outcome === 'Approved' ? 'ok' : r.outcome === 'Rejected' ? 'bad' : 'grey')}` : ''}</div>
      ${(r.history || []).map((h) => `<div class="faint small">${esc(h.name)}: ${esc(h.decision.toLowerCase())} by ${esc(uname(h.user))}${h.onBehalfOf ? ` for ${esc(uname(h.onBehalfOf))}` : ''} · ${ago(h.at)}</div>`).join('')}<div class="faint small">Requested by ${esc(uname(r.by))} · ${ago(r.startedAt)}</div></div>`).join('');
  }
  function decideAndSave(t, approve) {
    const a = A(t.assetId);
    if (!canDecide(t)) { toast(`Only ${uname(t.assignee)} can decide this step`); return; }
    const res = decideStep(t, approve);
    save();
    toast({ rejected: `Rejected — ${a.name}`, waiting: 'Approved. Waiting on the other approvers.', next: `Approved — moved to “${a.workflow ? a.workflow.steps[a.workflow.step].name : ''}”`, done: `${a.name}: ${a.lastWorkflow && a.lastWorkflow.trigger === 'certification' ? 'certified' : 'accepted'}`, stale: 'That request had already ended' }[res] || 'Done');
    render();
  }
