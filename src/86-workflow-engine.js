  /* ---------------- workflow engine: multi-step approval, certification and data access ---------------- */
  // A run is stored on its holder with a copy of the steps it started with, so editing a workflow
  // later never changes requests already in flight. Each step opens one task per assignee.
  // The holder is the asset for approval and certification runs, and the access request itself for
  // access runs, because many people can ask for access to the same asset at the same time. Tasks of an
  // access run carry accessId as well as assetId; assignees are always worked out from the asset.
  const WF_TRIGGERS = { approval: 'Approval — when someone submits an asset for review', certification: 'Certification — when someone requests certification', access: 'Access — when someone requests access to data' };
  const ASSIGNEE_RULES = [['steward', 'The asset’s steward'], ['owner', 'The asset’s owner'], ['reviewers', 'The asset’s reviewers'], ['owner-team', 'The asset’s owning team'], ['role:steward', 'Any steward or admin'], ['role:admin', 'Any admin']];
  function assigneeLabel(v) {
    if (v && v.startsWith('user:')) return uname(v.slice(5));
    if (v && v.startsWith('team:')) return 'Team: ' + teamName(v.slice(5));
    return (ASSIGNEE_RULES.find((x) => x[0] === v) || [0, v])[1];
  }
  /* The shared activity feed says only that access changed on an asset: who asked, why and why it ended stay on the request itself,
     which only the people involved can see. The server writes the same words, and rewrites older entries to them. */
  const ACCESS_LOG = 'changed access on';
  const isAccessItem = (h) => !!h && !!h.requester && !h.type;
  const holderAsset = (h) => (isAccessItem(h) ? A(h.assetId) : h);
  /* the purpose of an access request is read from the request (which approvers can see), not copied into the task */
  const accessPurpose = (t) => { const x = t.accessId && (db.access || []).find((y) => y.id === t.accessId); return x && x.purpose ? `<div class="note"><b>Purpose:</b> ${esc(x.purpose)}</div>` : ''; };
  const holderOfTask = (t) => (t.accessId ? (db.access || []).find((x) => x.id === t.accessId) : A(t.assetId));
  /* an asset counts as sensitive here when it, or any column inside it, is classified PII or Sensitive */
  const sensitiveForRun = (a) => !!a && (sensitive(a) || descendants(a.id).some(sensitive));
  /* the steps of a run that will run. Only access workflows can skip a step (one for personal data only); at least the first step always runs. */
  function activeSteps(run, a) {
    const sens = sensitiveForRun(a);
    const act = run.steps.map((s, i) => (run.trigger === 'access' && s.onlyIfSensitive && !sens ? -1 : i)).filter((i) => i >= 0);
    return act.length ? act : [0];
  }
  function findWorkflow(a, trigger) {
    const list = (db.workflows || []).filter((w) => w.active && w.trigger === trigger && (w.steps || []).length && (!(w.types || []).length || w.types.includes(a.type)));
    return list.find((w) => (w.types || []).length) || list[0] || null;  // a workflow for this exact type wins over a catch-all
  }
  const teamPeople = (id) => { const t = T(id); return t ? (t.members && t.members.length ? t.members : t.leads || []) : []; };
  /* the team a step is routed to, if its rule names one */
  function routeTeam(step, a) {
    const v = step.assignee || '';
    if (v.startsWith('team:') && T(v.slice(5))) return v.slice(5);
    return v === 'owner-team' && a.ownerTeam && T(a.ownerTeam) ? a.ownerTeam : null;
  }
  function stepAssignees(step, a, acc, submitter) {
    const v = step.assignee || 'owner';
    let list = [];
    if (v === 'reviewers') list = a.reviewers && a.reviewers.length ? a.reviewers : [a.owner];
    else if (v === 'owner') list = [a.owner];
    else if (v === 'steward') list = [a.steward || a.owner];
    else if (v === 'owner-team') list = a.ownerTeam ? teamPeople(a.ownerTeam) : [];
    else if (v.startsWith('team:')) list = teamPeople(v.slice(5));
    else if (v.startsWith('role:')) {
      const need = v.slice(5), roles = API.roles || {};
      list = API.on ? db.users.filter((u) => roles[u.id] && RANK[roles[u.id]] >= RANK[need]).map((u) => u.id) : [a.steward || a.owner];
    } else if (v.startsWith('user:')) list = [v.slice(5)];
    if (v === 'owner-team' && !list.length) list = [a.owner];  // an asset with no owning team goes to its owner
    list = [...new Set(list.filter((u) => u && U(u)))];
    const requester = acc && acc.requester;
    if (acc) {  // an access request never goes to its requester; with nobody else on the route it goes to the owner or steward, then any steward or admin
      let who = list.filter((u) => u !== requester);
      if (!who.length) who = [a.owner, a.steward].filter((u) => u && U(u) && u !== requester).slice(0, 1);
      if (!who.length) { const roles = API.roles || {}; who = db.users.filter((u) => u.id !== requester && RANK[roles[u.id]] >= RANK.steward).slice(0, 1).map((u) => u.id); }
      const fresh = who.filter((u) => u !== db.currentUser);  // and nobody signs off two steps of the same request when someone else can
      return fresh.length ? fresh : who;
    }
    const by = submitter || db.currentUser;  // the person who submitted: they don't sign off their own request when someone else can (the server holds to the same rule)
    const others = list.filter((u) => u !== by), fresh = others.filter((u) => u !== db.currentUser);  // and, if possible, nobody signs off two steps
    if (fresh.length) return fresh;
    if (others.length) return others;
    const roles = API.roles || {};  // nobody else on the route: the owner or steward, then any steward or admin, but never the submitter (the server holds to the same rule)
    let who = [a.owner, a.steward].filter((u) => u && U(u) && u !== by).slice(0, 1);
    if (!who.length) who = db.users.filter((u) => u.id !== by && RANK[roles[u.id]] >= RANK.steward).slice(0, 1).map((u) => u.id);
    return who.length ? who : list.length ? list : [a.owner || db.currentUser];
  }
  function startWorkflow(h, wf, trigger) {
    h.workflow = { id: uid('run'), wf: wf.id, name: wf.name, trigger, step: 0, steps: JSON.parse(JSON.stringify(wf.steps)), onReject: wf.onReject || '', startedAt: now(), by: db.currentUser, history: [] };
    openStep(h);
  }
  function openStep(h) {
    const acc = isAccessItem(h) ? h : null, a = holderAsset(h), run = h.workflow;
    const act = activeSteps(run, a);
    let step = run.steps[run.step];
    while (step && !act.includes(run.step)) {  // a step for personal data only: skip it when there is none
      run.history.push({ step: run.step, name: step.name, user: run.by, at: now(), decision: 'Skipped' });
      run.step++; step = run.steps[run.step];
    }
    if (!step) { run.step = run.steps.length - 1; finishRun(h, 'Approved'); return; }
    const who = stepAssignees(step, a, acc, run.by), team = routeTeam(step, a);
    if (!who.length) { toast(`Nobody can approve “${step.name}” for ${a.name}. Ask a steward to set an owner.`); return; }
    const due = step.dueDays ? new Date(Date.now() + step.dueDays * 864e5).toISOString() : null;
    const all = step.mode === 'all' && who.length > 1 ? ' Everyone assigned must approve.' : '';
    who.forEach((u) => db.tasks.unshift(acc
      ? { id: uid('tk'), type: 'Access', title: `Access request: ${a.name} for ${uname(acc.requester)}`, assetId: a.id, accessId: acc.id, assignee: u, status: 'Open', createdAt: now(), createdBy: run.by, dueAt: due,
        run: run.id, wfStep: run.step, wfName: run.name, ...(team ? { teamId: team } : {}), note: `${step.name}, step ${run.step + 1} of ${run.steps.length}. ${acc.level} access ${durationText(acc)}.${all}` }
      : { id: uid('tk'), type: 'Approval', title: `${step.name}: “${a.name}”`, assetId: a.id, assignee: u, status: 'Open', createdAt: now(), createdBy: run.by, dueAt: due,
        run: run.id, wfStep: run.step, wfName: run.name, ...(team ? { teamId: team } : {}), note: `Step ${run.step + 1} of ${run.steps.length} in ${run.name}${run.trigger === 'certification' ? ' (certification request)' : ''}.${all}` }));
    if (acc) notify(who, `${uname(acc.requester)} asked for access to “${a.name}”: your ${step.name.toLowerCase()} is needed`, `#/asset/${a.id}/access`, 'approval');
    else notify(who, `${run.name}: ${uname(run.by)} needs your ${step.name.toLowerCase()} of “${a.name}”`, '#/asset/' + a.id, 'approval');
  }
  const closeTasks = (list, resolution) => list.forEach((x) => Object.assign(x, { status: 'Done', resolution, closedAt: now() }));
  function decideStep(t, approve) {
    const h = holderOfTask(t), run = h && h.workflow;
    if (!run || run.id !== t.run) { closeTasks([t], 'Cancelled'); return 'stale'; }
    const a = holderAsset(h), step = run.steps[run.step];
    const open = db.tasks.filter((x) => x.run === run.id && x.wfStep === run.step && x.status === 'Open');
    Object.assign(t, { status: 'Done', resolution: approve ? 'Approved' : 'Rejected', closedAt: now(), decidedBy: db.currentUser });
    run.history.push(Object.assign({ step: run.step, name: step.name, user: db.currentUser, at: now(), decision: approve ? 'Approved' : 'Rejected' }, t.assignee !== db.currentUser ? { onBehalfOf: t.assignee } : {}));
    const rest = open.filter((x) => x !== t);
    if (!approve) { closeTasks(rest, 'Not needed'); finishRun(h, 'Rejected'); return 'rejected'; }
    if (step.mode === 'all' && rest.length) { if (isAccessItem(h)) log(a, ACCESS_LOG); else log(a, 'approved a step of', `${step.name} (${run.name}), waiting on ${rest.map((x) => uname(x.assignee)).join(', ')}`); return 'waiting'; }
    closeTasks(rest, 'Not needed');
    if (run.step + 1 < run.steps.length) {
      if (isAccessItem(h)) log(a, ACCESS_LOG); else log(a, 'approved a step of', `${step.name} (${run.name})`);
      run.step++;
      openStep(h);
      return h.workflow ? 'next' : 'done';
    }
    finishRun(h, 'Approved');
    return 'done';
  }
  function finishRun(h, outcome) {
    if (isAccessItem(h)) { finishAccess(h, outcome); return; }
    const a = h, run = a.workflow, changes = [];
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
  /* the end of an access run: the request itself records the decision */
  function finishAccess(acc, outcome) {
    const run = acc.workflow, a = A(acc.assetId), ts = now();
    acc.lastWorkflow = Object.assign({}, run, { endedAt: ts, outcome });
    acc.workflow = null;
    if (outcome === 'Approved') Object.assign(acc, { status: 'Approved', decidedAt: ts, decidedBy: db.currentUser, expiresAt: acc.durationDays ? new Date(Date.now() + acc.durationDays * 864e5).toISOString() : null });
    else if (outcome === 'Rejected') Object.assign(acc, { status: 'Denied', decidedAt: ts, decidedBy: db.currentUser });
    else Object.assign(acc, { status: 'Withdrawn', decidedAt: ts });
    log(a, ACCESS_LOG);
    const href = `#/asset/${a.id}/access`;
    if (outcome === 'Approved') notify([acc.requester], `Your access to “${a.name}” was approved (${acc.level}${acc.expiresAt ? ', until ' + fmtDate(acc.expiresAt) : ''}). Your data team still has to set up the database permission.`, href, 'outcome');
    else if (outcome === 'Rejected') notify([acc.requester], `Your request for access to “${a.name}” was denied by ${me().name}`, href, 'outcome');
  }
  function cancelRun(h) {
    const run = h.workflow;
    closeTasks(db.tasks.filter((x) => x.run === run.id && x.status === 'Open'), 'Cancelled');
    run.history.push({ step: run.step, name: run.steps[run.step].name, user: db.currentUser, at: now(), decision: 'Cancelled' });
    finishRun(h, 'Cancelled');
  }
  const canCancelRun = (h) => h.workflow && (h.workflow.by === db.currentUser || can('admin'));
  const myRunTask = (h) => h.workflow && db.tasks.find((t) => t.run === h.workflow.id && t.wfStep === h.workflow.step && t.status === 'Open' && (t.assignee === db.currentUser || (API.on && can('admin'))));
  function dueLabel(t) {
    if (!t.dueAt || t.status !== 'Open') return '';
    const days = Math.ceil((new Date(t.dueAt) - Date.now()) / 864e5);
    return days < 0 ? `<span class="pill bad">Overdue ${-days}d</span>` : `<span class="pill ${days <= 1 ? 'warn' : 'grey'}">Due ${days === 0 ? 'today' : days === 1 ? 'tomorrow' : 'in ' + days + 'd'}</span>`;
  }
  /* one line of a run's history */
  const historyLine = (h) => (h.decision === 'Skipped' ? `${esc(h.name)}: skipped, no personal data` : `${esc(h.name)}: ${esc(h.decision.toLowerCase())} by ${esc(uname(h.user))}${h.onBehalfOf ? ` for ${esc(uname(h.onBehalfOf))}` : ''} · ${ago(h.at)}`);
  /* the workflow banner on an asset page, or on one access request */
  function workflowPanel(h) {
    const run = h.workflow;
    if (!run) return '';
    const acc = isAccessItem(h);
    const open = db.tasks.filter((t) => t.run === run.id && t.wfStep === run.step && t.status === 'Open');
    const mine = myRunTask(h);
    return `<div class="wf-banner"><div class="grow"><div><b>${esc(run.name)}</b> · step ${run.step + 1} of ${run.steps.length}: ${esc(run.steps[run.step].name)} — waiting on ${open.map((t) => esc(uname(t.assignee))).join(run.steps[run.step].mode === 'all' ? ' and ' : ' or ') || 'nobody'} ${open[0] ? dueLabel(open[0]) : ''}</div>
      <div class="stages wf-stages">${run.steps.map((s, i) => `<span class="${i < run.step ? 'done' : i === run.step ? 'on' : ''}" title="${esc(assigneeLabel(s.assignee))}">${esc(s.name)}</span>`).join('')}</div></div>
      <div class="actions">${mine ? `<button class="btn sm" data-act="wf-decide" data-op="reject" data-id="${esc(mine.id)}">${acc ? 'Deny' : 'Reject'}</button><button class="btn sm primary" data-act="wf-decide" data-op="approve" data-id="${esc(mine.id)}">Approve step</button>` : ''}${canCancelRun(h) ? `<button class="btn sm ghost" data-act="wf-cancel" data-id="${esc(h.id)}" data-kind="${acc ? 'access' : 'asset'}">Withdraw request</button>` : ''}</div></div>`;
  }
  function workflowHistoryHtml(a) {
    const runs = [a.workflow, a.lastWorkflow].filter(Boolean);
    if (!runs.length) return '';
    return runs.map((r) => `<div class="side-sec"><h4>${r === a.workflow ? 'Workflow in progress' : 'Last workflow'}</h4><div class="small"><b>${esc(r.name)}</b>${r.outcome ? ` · ${pill(r.outcome, r.outcome === 'Approved' ? 'ok' : r.outcome === 'Rejected' ? 'bad' : 'grey')}` : ''}</div>
      ${(r.history || []).map((h) => `<div class="faint small">${historyLine(h)}</div>`).join('')}<div class="faint small">Requested by ${esc(uname(r.by))} · ${ago(r.startedAt)}</div></div>`).join('');
  }
  /* the name of the next step that would run, if nobody could be given it */
  function nextStepBlocked(h) {
    if (!isAccessItem(h) || !h.workflow) return '';
    const run = h.workflow, a = holderAsset(h), act = activeSteps(run, a), nxt = act.find((i) => i > run.step);
    return nxt !== undefined && !stepAssignees(run.steps[nxt], a, h).length ? run.steps[nxt].name : '';
  }
  function decideAndSave(t, approve) {
    const h = holderOfTask(t), a = h && holderAsset(h);
    if (!h || !a) { closeTasks([t], 'Cancelled'); save(); toast('That request no longer exists'); render(); return; }
    if (!canDecide(t)) { toast(`Only ${uname(t.assignee)} can decide this step`); return; }
    const blocked = approve && nextStepBlocked(h);
    if (blocked) { toast(`Nobody can approve the next step, “${blocked}”. Ask a steward to set an owner or fix the workflow first.`); return; }
    const res = decideStep(t, approve);
    save();
    const acc = isAccessItem(h), next = h.workflow ? h.workflow.steps[h.workflow.step].name : '';
    toast((acc
      ? { rejected: `Denied — ${a.name}`, waiting: 'Approved. Waiting on the other approvers.', next: `Approved — moved to “${next}”`, done: `Access approved — ${a.name}`, stale: 'That request had already ended' }
      : { rejected: `Rejected — ${a.name}`, waiting: 'Approved. Waiting on the other approvers.', next: `Approved — moved to “${next}”`, done: `${a.name}: ${a.lastWorkflow && a.lastWorkflow.trigger === 'certification' ? 'certified' : 'accepted'}`, stale: 'That request had already ended' })[res] || 'Done');
    render();
  }
