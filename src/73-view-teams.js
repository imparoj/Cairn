  /* ---------------- views: teams ---------------- */
  // A team is a named group of people. Assets can name one as their owning team, and workflow steps can
  // route to a team's members (see assigneeLabel and stepAssignees in the workflow engine).
  function T(id) { return (db.teams || []).find((t) => t.id === id); }
  function teamName(id) { const t = T(id); return t ? t.name : 'a deleted team'; }
  const isLead = (t) => !!t && (t.leads || []).includes(db.currentUser);
  const canEditMembers = (t) => can('steward') || isLead(t);
  const teamAssets = (t) => db.assets.filter((a) => a.ownerTeam === t.id).sort(byName);
  const teamTasks = (t) => db.tasks.filter((x) => x.status === 'Open' && x.teamId === t.id);
  const teamPeopleAll = (t) => [...new Set([...(t.leads || []), ...(t.members || [])])].filter((u) => U(u));
  const teamLink = (id) => (T(id) ? `<a href="#/teams/${esc(id)}">${esc(T(id).name)}</a>` : '<span class="faint">(deleted team)</span>');

  function vTeams() {
    const list = (db.teams || []).slice().sort((a, b) => a.name.localeCompare(b.name));
    return `<div class="page-head"><div><h1>Teams</h1><p class="sub">Groups of people who look after data together. A team can own assets and receive approval steps.</p></div>
      <div class="actions"><button class="btn primary" data-act="team-new">${ic('plus')} New team</button></div></div>
      ${list.length ? `<div class="team-grid">${list.map(teamCard).join('')}</div>` : `<section class="card">${empty('No teams yet. A steward can create one, for example “Finance Data”, and name it as the owning team of assets.')}</section>`}`;
  }
  function teamCard(t) {
    const people = teamPeopleAll(t), owned = teamAssets(t).length, open = teamTasks(t).length;
    return `<a class="card team-card" href="#/teams/${esc(t.id)}"><div class="card-h"><h2>${esc(t.name)}</h2></div>
      <p class="muted team-desc">${esc(t.description) || '<span class="faint">No description.</span>'}</p>
      <div class="team-people">${people.slice(0, 8).map((u) => `<span class="team-av${(t.leads || []).includes(u) ? ' lead' : ''}" title="${esc(uname(u))}${(t.leads || []).includes(u) ? ' (lead)' : ''}">${avatar(u)}</span>`).join('')}${people.length > 8 ? `<span class="faint small">+${people.length - 8}</span>` : ''}${people.length ? '' : '<span class="faint small">No members yet</span>'}</div>
      <div class="team-meta faint small"><span>${(t.leads || []).length ? 'Led by ' + t.leads.map(uname).map(esc).join(', ') : 'No lead'}</span><span>${owned} asset${owned === 1 ? '' : 's'}</span><span>${open} open task${open === 1 ? '' : 's'}</span></div></a>`;
  }
  function vTeam(id) {
    const t = T(id);
    if (!t) return vNotFound('That team no longer exists.');
    const assets = teamAssets(t), tasks = teamTasks(t), people = teamPeopleAll(t), steward = can('steward');
    const addable = db.users.filter((u) => !people.includes(u.id));
    const row = (u) => {
      const lead = (t.leads || []).includes(u);
      return `<div class="row">${person(u, true)}${lead ? '<span class="pill ok">Lead</span>' : ''}<span class="grow"></span>
        ${steward ? `<button class="btn sm ghost" data-act="team-lead-toggle" data-id="${esc(t.id)}" data-user="${esc(u)}">${lead ? 'Remove as lead' : 'Make lead'}</button>` : ''}
        ${lead && !steward ? '' : `<button class="xbtn" title="Remove from team" data-act="team-member-remove" data-id="${esc(t.id)}" data-user="${esc(u)}">×</button>`}</div>`;
    };
    return `<div class="crumbs"><a href="#/teams">Teams</a> / ${esc(t.name)}</div>
      <div class="page-head"><div><h1>${esc(t.name)}</h1><p class="sub">${esc(t.description) || 'No description yet.'}</p></div>
        <div class="actions"><button class="btn" data-act="team-edit" data-id="${esc(t.id)}">Edit</button><button class="btn danger" data-act="team-del" data-id="${esc(t.id)}">Delete</button></div></div>
      <div class="split"><div class="stack">
        <section class="card flush"><div class="card-h pad"><h2>Assets this team owns</h2><span class="cnt">${assets.length}</span></div>
          ${assets.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Name</th><th>Status</th><th>Tier</th><th>Owner</th></tr></thead><tbody>${assets.map((a) => `<tr data-href="#/asset/${esc(a.id)}"><td>${alink(a)}</td><td>${pill(a.status)}</td><td>${tierBadge(a.tier) || '<span class="faint">—</span>'}</td><td>${person(a.owner, true)}</td></tr>`).join('')}</tbody></table></div>` : empty('This team doesn’t own any assets yet. Choose it as the “Owning team” when you edit an asset.')}</section>
        <section class="card"><div class="card-h"><h2>Open tasks routed to this team</h2><span class="cnt">${tasks.length}</span></div>
          ${tasks.length ? tasks.map(taskFull).join('') : empty('Nothing is waiting on this team. Tasks appear here when a workflow step is routed to the team.')}</section>
      </div>
      <aside class="card"><div class="side-sec"><h4>People <span class="cnt">${people.length}</span></h4>${people.map(row).join('') || '<span class="faint small">No one yet.</span>'}
        ${canEditMembers(t) && addable.length ? `<div style="margin-top:10px"><select class="inp sm" data-act-change="team-add-member" data-id="${esc(t.id)}" aria-label="Add a person"><option value="">Add a person…</option>${opts(addable.map((u) => [u.id, `${u.name} · ${u.role}`]))}</select></div>` : ''}
        <p class="faint small" style="margin:10px 0 0">Leads can add and remove members. Stewards and admins can also change leads.</p></div></aside></div>`;
  }
  function teamForm(t) {
    const isNew = !t;
    t = t || { name: '', description: '', leads: [db.currentUser], members: [db.currentUser] };
    const box = (name, sel) => db.users.map((u) => `<label class="chk"><input type="checkbox" name="${name}" value="${esc(u.id)}" ${(sel || []).includes(u.id) ? 'checked' : ''}> ${esc(u.name)}</label>`).join('');
    openModal(`<form data-form="team" data-id="${isNew ? '' : esc(t.id)}" class="mform"><h2>${isNew ? 'New team' : 'Edit team'}</h2>
      <label>Name<input name="name" required maxlength="80" value="${esc(t.name)}" placeholder="e.g. Finance Data"></label>
      <label>What does this team look after?<textarea name="description" rows="2" maxlength="300">${esc(t.description)}</textarea></label>
      <fieldset class="mchoice"><legend>Leads <span class="faint">(can add and remove members)</span></legend>${box('leads', t.leads)}</fieldset>
      <fieldset class="mchoice"><legend>Members</legend>${box('members', t.members)}</fieldset>
      ${mActions(isNew ? 'Create team' : 'Save team')}</form>`);
  }
  const TEAM_ACTIONS = {
    'team-new': () => teamForm(null),
    'team-edit': (el) => teamForm(T(el.dataset.id)),
    'team-del': (el) => {
      const t = T(el.dataset.id), owned = teamAssets(t);
      const used = (db.workflows || []).filter((w) => (w.steps || []).some((s) => s.assignee === 'team:' + t.id));
      if (!confirm(`Delete the team “${t.name}”?${owned.length ? ` Its ${owned.length} asset${owned.length === 1 ? '' : 's'} will have no owning team.` : ''}${used.length ? ` ${used.map((w) => '“' + w.name + '”').join(' and ')} routes a step to this team; that step will go to the asset’s owner instead.` : ''}`)) return;
      owned.forEach((a) => { recordVersion(a, [{ field: 'ownerTeam', from: t.id, to: null }]); a.ownerTeam = null; a.updatedAt = now(); });
      db.teams = db.teams.filter((x) => x !== t);
      log(null, 'deleted the team', t.name);
      save(); toast('Team deleted'); go('#/teams');
    },
    'team-member-remove': (el) => {
      const t = T(el.dataset.id), u = el.dataset.user;
      t.members = (t.members || []).filter((x) => x !== u);
      if ((t.leads || []).includes(u)) t.leads = t.leads.filter((x) => x !== u);
      save(); toast(`${uname(u)} removed from ${t.name}`); render();
    },
    'team-lead-toggle': (el) => {
      const t = T(el.dataset.id), u = el.dataset.user, on = !(t.leads || []).includes(u);
      t.leads = on ? [...(t.leads || []), u] : t.leads.filter((x) => x !== u);
      if (on && !(t.members || []).includes(u)) t.members = [...(t.members || []), u];
      save(); toast(on ? `${uname(u)} now leads ${t.name}` : `${uname(u)} no longer leads ${t.name}`); render();
    },
  };
  const TEAM_CHANGE_ACTIONS = {
    'team-add-member': (sel) => {
      const t = T(sel.dataset.id), u = sel.value;
      if (!t || !u) return;
      t.members = [...(t.members || []), u];
      save(); toast(`${uname(u)} added to ${t.name}`); render();
    },
  };
  const TEAM_FORMS = {
    team(f) {
      const fd = new FormData(f), id = f.dataset.id, name = fd.get('name').trim();
      if (!name) return;
      if ((db.teams || []).some((x) => x.name.toLowerCase() === name.toLowerCase() && x.id !== id)) { toast('Another team already has that name'); return; }
      const leads = fd.getAll('leads'), members = [...new Set([...leads, ...fd.getAll('members')])];
      let t = id && T(id);
      if (t) Object.assign(t, { name, description: fd.get('description').trim(), leads, members });
      else { t = { id: uid('tm'), name, description: fd.get('description').trim(), leads, members, createdAt: now() }; db.teams.push(t); log(null, 'created the team', name); }
      save(); closeModal(); toast(id ? 'Team saved' : `Team “${name}” created`); go('#/teams/' + t.id);
    },
  };
