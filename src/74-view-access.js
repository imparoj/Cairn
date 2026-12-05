  /* ---------------- views: data access requests ---------------- */
  // Cairn records and routes the decision; the data team still grants the real database permission.
  // A request lives in db.access and carries its own workflow run (see the workflow engine).
  const ACCESS_CLS = { Pending: 'info', Approved: 'ok', Denied: 'bad', Withdrawn: 'grey', Revoked: 'bad', Expired: 'muted' };
  const ACCESS_LEVELS = ['Read', 'Read and export'];
  const ACCESS_DURATIONS = [[30, '30 days'], [90, '90 days'], [180, '180 days'], [0, 'No end date']];
  const ACCESS_NOTE = 'Cairn records and routes the decision. Your data team grants the actual database permission.';
  const FALLBACK_ACCESS_WF = { id: 'builtin_access', name: 'Data access', onReject: '', steps: [{ id: 's1', name: 'Owner approval', assignee: 'owner', mode: 'any', dueDays: 2 }] };
  const accessable = (a) => !!a && !isBiz(a) && a.type !== 'Policy';
  const accessOf = (assetId) => (db.access || []).filter((x) => x.assetId === assetId);
  const accessLive = (x) => x.status === 'Approved' && (!x.expiresAt || new Date(x.expiresAt) > new Date());
  const accessStatus = (x) => (x.status === 'Approved' && !accessLive(x) ? 'Expired' : x.status);
  const myGrant = (assetId) => accessOf(assetId).find((x) => x.requester === db.currentUser && accessLive(x));
  const myPending = (assetId) => accessOf(assetId).find((x) => x.requester === db.currentUser && x.status === 'Pending');
  const durationText = (x) => (x.durationDays ? `for ${x.durationDays} days` : 'with no end date');
  const untilText = (x) => (x.expiresAt ? fmtDate(x.expiresAt) : 'No end date');
  const accessCount = (a) => accessOf(a.id).filter((x) => accessLive(x) || x.status === 'Pending').length;
  const daysLeft = (x) => Math.ceil((new Date(x.expiresAt) - Date.now()) / 864e5);
  /* who may record that the database permission was set up, or take access away */
  const canManageAccess = (a) => !!a && (can('steward') || a.owner === db.currentUser || a.steward === db.currentUser || isLead(T(a.ownerTeam)));

  /* the button or pill in an asset's header */
  function accessButton(a) {
    if (!accessable(a)) return '';
    const g = myGrant(a.id), p = myPending(a.id);
    if (g) return `<a class="pill ok access-chip" href="#/asset/${esc(a.id)}/access">${g.expiresAt ? 'You have access until ' + fmtDate(g.expiresAt) : 'You have access'}</a>`;
    if (p) return `<a class="pill info access-chip" href="#/asset/${esc(a.id)}/access">Access requested</a>`;
    return `<button class="btn" data-act="request-access" data-id="${esc(a.id)}">${ic('access')} Request access</button>`;
  }
  function expiryPill(x) {
    if (!x.expiresAt) return '';
    const d = daysLeft(x);
    return d <= 7 ? `<span class="pill ${d <= 2 ? 'bad' : 'warn'}">Ends ${d <= 0 ? 'today' : d === 1 ? 'tomorrow' : 'in ' + d + ' days'}</span>` : '';
  }
  function provisionCell(x, a) {
    if (x.provisioned) return `${pill('Yes', 'ok')} <span class="faint small">by ${esc(uname(x.provisionedBy))}${x.provisionedAt ? ' · ' + ago(x.provisionedAt) : ''}</span>`;
    return `${pill('Not yet', 'warn')}${canManageAccess(a) ? ` <button class="btn sm" data-act="access-provision" data-id="${esc(x.id)}" data-asset="${esc(a.id)}">Mark provisioned</button>` : ''}`;
  }
  function grantRow(x, a) {
    return `<tr><td>${person(x.requester, true)}</td><td>${esc(x.level)}</td><td>${esc(untilText(x))} ${expiryPill(x)}</td><td>${provisionCell(x, a)}</td>
      <td class="r">${canManageAccess(a) ? `<button class="btn sm danger" data-act="access-revoke" data-id="${esc(x.id)}" data-asset="${esc(a.id)}">Revoke</button>` : ''}</td></tr>`;
  }
  function pendingCard(x, a) {
    return `<div class="access-req"><div class="row">${person(x.requester, true)}<span class="grow"></span>${pill('Pending', ACCESS_CLS.Pending)}</div>
      <div class="faint small">${esc(x.level)} ${esc(durationText(x))} · asked ${ago(x.createdAt)}</div>
      <p class="desc" style="margin:6px 0">${esc(x.purpose)}</p>${x.note ? `<div class="faint small">${esc(x.note)}</div>` : ''}
      ${x.workflow ? workflowPanel(x) : x.requester === db.currentUser ? `<button class="btn sm ghost" data-act="access-withdraw" data-id="${esc(x.id)}">Withdraw request</button>` : ''}</div>`;
  }
  function pastRow(x) {
    const st = accessStatus(x), when = x.revokedAt || x.expiredAt || x.decidedAt || x.createdAt;
    const why = st === 'Revoked' && x.revokeReason ? ` — ${esc(x.revokeReason)}` : '';
    return `<div class="row">${person(x.requester, true)}<span class="faint small">${esc(x.level)}</span><span class="grow"></span><span class="faint small">${ago(when)}${why}</span>${pill(st, ACCESS_CLS[st])}</div>`;
  }
  function tabAccess(a) {
    const all = accessOf(a.id).slice().sort((x, y) => y.createdAt.localeCompare(x.createdAt));
    const grants = all.filter(accessLive), pending = all.filter((x) => x.status === 'Pending'), past = all.filter((x) => !accessLive(x) && x.status !== 'Pending').slice(0, 12);
    return `<div class="notice access-note"><div class="grow">${esc(ACCESS_NOTE)}</div>${accessable(a) && !myGrant(a.id) && !myPending(a.id) ? `<button class="btn sm primary" data-act="request-access" data-id="${esc(a.id)}">Request access</button>` : ''}</div>
      <section class="card flush"><div class="card-h pad"><h2>Who has access</h2><span class="cnt">${grants.length}</span></div>
        ${grants.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Person</th><th>Level</th><th>Until</th><th>Database permission set up</th><th></th></tr></thead><tbody>${grants.map((x) => grantRow(x, a)).join('')}</tbody></table></div>` : empty('Nobody has recorded access yet. Cairn tracks requests made through it, not permissions granted elsewhere.')}</section>
      <section class="card"><div class="card-h"><h2>Pending requests</h2><span class="cnt">${pending.length}</span></div>${pending.length ? pending.map((x) => pendingCard(x, a)).join('') : empty('No requests are waiting.')}</section>
      ${past.length ? `<section class="card"><div class="card-h"><h2>Earlier requests</h2></div>${past.map(pastRow).join('')}</section>` : ''}`;
  }
  /* who a request would go to, step by step, for the person about to send it */
  function routePreview(a) {
    const wf = findWorkflow(a, 'access') || FALLBACK_ACCESS_WF, acc = { requester: db.currentUser };
    return activeSteps({ trigger: 'access', steps: wf.steps }, a).map((i) => wf.steps[i]).map((s) => `${esc(s.name)} (${stepAssignees(s, a, acc).map((u) => esc(uname(u))).join(' or ') || 'nobody yet'})`).join(' → ');
  }
  function accessForm(a) {
    openModal(`<form data-form="access" data-id="${esc(a.id)}" class="mform"><h2>Request access</h2><p class="muted" style="margin:-6px 0 0">To <b>${esc(a.name)}</b></p>
      <label>What do you need it for?<textarea name="purpose" rows="3" required minlength="10" maxlength="500" placeholder="e.g. Monthly revenue reconciliation for the finance close"></textarea><span class="faint small">At least 10 characters. The people who decide will read this.</span></label>
      <div class="row2"><label>Access level<select name="level">${opts(ACCESS_LEVELS, 'Read')}</select></label><label>For how long<select name="durationDays">${opts(ACCESS_DURATIONS, 90)}</select></label></div>
      <label>Anything else? <span class="faint">(optional)</span><input name="note" maxlength="200"></label>
      <p class="faint small" style="margin:0">Goes to: ${routePreview(a)}.${sensitiveForRun(a) ? ' This data includes personal or sensitive columns.' : ''}<br>${esc(ACCESS_NOTE)}</p>
      ${mActions('Send request')}</form>`);
  }
  function revokeForm(x) {
    const a = A(x.assetId);
    openModal(`<form data-form="access-revoke" data-id="${esc(x.id)}" class="mform"><h2>Revoke access</h2><p class="muted" style="margin:-6px 0 0">${esc(uname(x.requester))}’s ${esc(x.level.toLowerCase())} access to <b>${esc(a ? a.name : 'this asset')}</b></p>
      <label>Why?<textarea name="reason" rows="2" required maxlength="300" placeholder="e.g. The project ended"></textarea></label>
      <p class="faint small" style="margin:0">${x.provisioned ? 'Remember to remove the database permission as well.' : 'The database permission was not recorded as set up.'}</p>${mActions('Revoke access')}</form>`);
  }
  /* "Your data access" on the settings page */
  function myAccessCard() {
    const mine = (db.access || []).filter((x) => x.requester === db.currentUser).sort((x, y) => y.createdAt.localeCompare(x.createdAt));
    return `<section class="card" style="margin-bottom:16px"><div class="card-h"><h2>Your data access</h2><span class="cnt">${mine.length}</span></div>
      ${mine.length ? mine.map((x) => {
        const a = A(x.assetId), st = accessStatus(x);
        const when = st === 'Approved' ? `${x.expiresAt ? 'until ' + fmtDate(x.expiresAt) : 'no end date'} ${expiryPill(x)}` : st === 'Pending' ? `asked ${ago(x.createdAt)}` : ago(x.revokedAt || x.expiredAt || x.decidedAt || x.createdAt);
        return `<div class="row access-mine">${a ? alink(a) : '<span class="faint">(deleted)</span>'}<span class="faint small">${esc(x.level)}</span><span class="grow"></span>${st === 'Approved' ? `<span class="faint small">${x.provisioned ? 'Set up' : 'Not set up yet'}</span>` : ''}<span class="faint small">${when}</span>${pill(st, ACCESS_CLS[st])}${st === 'Pending' ? `<button class="btn sm ghost" data-act="access-withdraw" data-id="${esc(x.id)}">Withdraw</button>` : ''}</div>`;
      }).join('') : empty('You haven’t asked for access to anything yet. Open a table, column or report and choose Request access.')}
      <p class="faint small" style="margin:10px 0 0">${esc(ACCESS_NOTE)}</p></section>`;
  }
  const ACCESS_ACTIONS = {
    'request-access': (el) => { const a = A(el.dataset.id); if (a) accessForm(a); },
    'access-withdraw': (el) => {
      const x = (db.access || []).find((y) => y.id === el.dataset.id);
      if (!x || x.status !== 'Pending') { render(); return; }
      if (!confirm('Withdraw this access request?')) return;
      if (x.workflow) cancelRun(x);
      else { Object.assign(x, { status: 'Withdrawn', decidedAt: now() }); log(A(x.assetId), 'withdrew a request for access to', uname(x.requester)); }
      save(); toast('Request withdrawn'); render();
    },
    'access-provision': (el) => {
      const x = (db.access || []).find((y) => y.id === el.dataset.id), a = x && A(x.assetId);
      if (!x || !a) return;
      Object.assign(x, { provisioned: true, provisionedBy: db.currentUser, provisionedAt: now() });
      log(a, 'provisioned access to', uname(x.requester));
      notify([x.requester], `Your access to “${a.name}” is set up`, `#/asset/${a.id}/access`, 'outcome');
      save(); toast(`Recorded: ${uname(x.requester)}’s access is set up`); render();
    },
    'access-revoke': (el) => { const x = (db.access || []).find((y) => y.id === el.dataset.id); if (x) revokeForm(x); },
  };
  const ACCESS_FORMS = {
    access(f) {
      const fd = new FormData(f), a = A(f.dataset.id), purpose = String(fd.get('purpose') || '').trim();
      if (!a) return;
      if (purpose.length < 10) { toast('Say what the access is for, in at least 10 characters'); return; }
      if (myGrant(a.id) || myPending(a.id)) { closeModal(); toast('You already have access, or a request is waiting'); render(); return; }
      const wf = findWorkflow(a, 'access') || FALLBACK_ACCESS_WF;
      const stuck = activeSteps({ trigger: 'access', steps: wf.steps }, a).map((i) => wf.steps[i]).find((s) => !stepAssignees(s, a, { requester: db.currentUser }).length);
      if (stuck) { toast(`Nobody can approve this request yet: “${stuck.name}” has no one to go to. Ask a steward to set an owner for ${a.name}, then try again.`); return; }
      const acc = { id: uid('ax'), assetId: a.id, requester: db.currentUser, purpose: purpose.slice(0, 2000), level: ACCESS_LEVELS.includes(fd.get('level')) ? fd.get('level') : 'Read', durationDays: +fd.get('durationDays') || 0,
        status: 'Pending', createdAt: now(), decidedAt: null, decidedBy: null, expiresAt: null, provisioned: false, provisionedBy: null, provisionedAt: null, workflow: null, lastWorkflow: null, note: String(fd.get('note') || '').trim().slice(0, 2000) };
      db.access.unshift(acc);
      startWorkflow(acc, wf, 'access');
      log(a, 'requested access to', `${acc.level} ${durationText(acc)}`);
      save(); closeModal(); toast(acc.workflow ? `Request sent — ${acc.workflow.steps[acc.workflow.step].name} is next` : 'Request sent'); go(`#/asset/${a.id}/access`);
    },
    'access-revoke'(f) {
      const x = (db.access || []).find((y) => y.id === f.dataset.id), a = x && A(x.assetId), reason = String(new FormData(f).get('reason') || '').trim();
      if (!x || !a || !reason) return;
      Object.assign(x, { status: 'Revoked', revokedAt: now(), revokedBy: db.currentUser, revokeReason: reason });
      log(a, 'revoked access to', `${uname(x.requester)}: ${reason}`);
      notify([x.requester], `Your access to “${a.name}” was ended: ${reason}`, `#/asset/${a.id}/access`, 'outcome');
      save(); closeModal(); toast('Access revoked'); render();
    },
  };
