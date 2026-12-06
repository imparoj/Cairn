  /* ---------------- workflow ---------------- */
  function closeApprovals(assetId, resolution) {
    db.tasks.filter((t) => t.assetId === assetId && t.status === 'Open' && t.type === 'Approval').forEach((t) => Object.assign(t, { status: 'Done', resolution, closedAt: now() }));
  }
  function workflow(a, op) {
    if (a.workflow && (op === 'approve' || op === 'reject')) { const t = myRunTask(a); if (t) decideAndSave(t, op === 'approve'); else toast('This step is waiting on someone else'); return; }
    if (op === 'submit') {
      const wf = findWorkflow(a, 'approval'), miss = missingRequired(a);
      if (miss.length) { toast(`Fill in the required detail${miss.length > 1 ? 's' : ''} first: ${miss.join(', ')}`); return; }
      if (wf) {
        const prev = a.status; a.status = 'Under Review'; a.updatedAt = now();
        recordVersion(a, [{ field: 'status', from: prev, to: 'Under Review' }]);
        startWorkflow(a, wf, 'approval'); log(a, 'submitted for review', wf.name);
        save(); toast(a.workflow ? `Submitted — ${a.workflow.steps[a.workflow.step].name} is next` : `${a.name} was approved`); render(); return;
      }
    }
    if ((op === 'reopen' || op === 'deprecate') && a.workflow) cancelRun(a);
    const next = { submit: 'Under Review', approve: 'Accepted', reject: 'Rejected', deprecate: 'Deprecated', reopen: 'Candidate' }[op];
    const verb = { submit: 'submitted for review', approve: 'approved', reject: 'rejected', deprecate: 'deprecated', reopen: 'reopened' }[op];
    const pending = db.tasks.find((t) => t.assetId === a.id && t.status === 'Open' && t.type === 'Approval');
    if ((op === 'approve' || op === 'reject') && pending && !canDecide(pending)) { toast(`Only ${uname(pending.assignee)} or another reviewer can decide this`); return; }
    if (op === 'deprecate' && !confirm(`Deprecate “${a.name}”? It will remain in the catalog but be marked as no longer in use.`)) return;
    const prev = a.status;
    a.status = next; a.updatedAt = now();
    const changes = [{ field: 'status', from: prev, to: next }];
    if (next !== 'Accepted' && a.certified) { changes.push({ field: 'certified', from: 'Certified', to: 'Not certified' }); a.certified = null; }
    recordVersion(a, changes, op === 'approve');
    if (op === 'submit') {
      const pool = (a.reviewers && a.reviewers.length ? a.reviewers : [a.owner]).filter(Boolean);
      const roles = API.roles || {};  // never yourself: another reviewer, else a steward or admin, else anyone else (the server holds to the same rule)
      const staff = db.users.find((u) => u.id !== db.currentUser && RANK[roles[u.id]] >= RANK.steward);
      const approver = pool.find((u) => u !== db.currentUser && U(u)) || (staff && staff.id) || (db.users.find((u) => u.id !== db.currentUser) || me()).id;
      db.tasks.unshift({ id: uid('tk'), type: 'Approval', title: `Approve “${a.name}”`, assetId: a.id, assignee: approver, status: 'Open', createdAt: now(), createdBy: db.currentUser, note: `Review the ${a.type.toLowerCase()} and approve it for enterprise use.` });
      notify([approver], `${me().name} asked you to approve “${a.name}”`, '#/asset/' + a.id, 'approval');
    }
    if (op === 'approve' || op === 'reject') {
      closeApprovals(a.id, op === 'approve' ? 'Approved' : 'Rejected');
      notify([pending && pending.createdBy, a.owner, ...a.followers], `“${a.name}” was ${op === 'approve' ? 'approved' : 'rejected'} by ${me().name}`, '#/asset/' + a.id, 'outcome');
    }
    log(a, verb);
    save(); toast(`${a.name}: ${next}`); render();
  }
  function runChecks() {
    let opened = 0;
    db.rules.forEach((r) => {
      const wasPassing = r.results.length ? rulePass(r) : true;
      const last = r.results[r.results.length - 1];
      const base = last ? last.pass : Math.min(100, r.threshold + 1.2);
      const d = last ? new Date(last.date + 'T12:00:00') : new Date(Date.now() - 864e5);
      d.setDate(d.getDate() + 1);
      const v = Math.max(80, Math.min(100, base + (Math.random() - 0.52) * (r.threshold >= 99.5 ? 0.4 : 1.4)));
      r.results.push({ date: d.toISOString().slice(0, 10), pass: +v.toFixed(2) });
      if (r.results.length > 30) r.results.shift();
      if (wasPassing && !rulePass(r)) {
        const a = A(r.assetId);
        if (a && !db.tasks.some((t) => t.status === 'Open' && t.ruleId === r.id)) {
          opened++;
          const sev = a.tier === 1 ? 'Critical' : a.tier === 2 ? 'High' : 'Medium';
          db.tasks.unshift({ id: uid('tk'), type: 'Issue', title: `Rule failing: ${r.name}`, ruleId: r.id, assetId: a.id, assignee: a.steward || a.owner || db.currentUser, severity: sev, stage: 'New', status: 'Open', createdAt: now(), createdBy: db.currentUser, note: `Latest result ${lastRes(r).toFixed(2)}% is below the ${r.threshold}% threshold.` });
          log(a, 'opened an incident on', `rule “${r.name}” started failing`);
          notify([a.steward || a.owner, ...a.followers], `${sev} incident: “${r.name}” is failing on ${a.name}`, '#/quality?tab=incidents', 'incident');
        }
      }
    });
    save(); toast(`Ran ${db.rules.length} checks${opened ? ` · ${opened} incident${opened > 1 ? 's' : ''} opened` : ''}`); render();
  }
  /* Remove assets and everything that only exists for them: relations, rules, incidents and tasks, announcements,
     access requests, and their place in data products. One place, so deleting one asset and deleting a hundred behave alike. */
  function removeAssets(ids) {
    // Access records stay: granted access becomes Revoked so scripts can still take the database permission away, and waiting requests are withdrawn.
    (db.access || []).filter((x) => ids.has(x.assetId)).forEach((x) => {
      const a = A(x.assetId), ts = now();
      if (x.status === 'Approved') {
        Object.assign(x, { status: 'Revoked', revokedAt: ts, revokedBy: db.currentUser, revokeReason: 'Asset deleted' });
        notify([x.requester, a && a.owner], `${uname(x.requester)}’s access to “${a ? a.name : 'an asset'}” ended because the asset was deleted${x.provisioned ? '. The database permission may need removing' : ''}`, '#/settings', 'outcome');
      } else if (x.status === 'Pending') Object.assign(x, { status: 'Withdrawn', workflow: null, lastWorkflow: Object.assign({}, x.workflow, { endedAt: ts, outcome: 'Cancelled' }), decidedAt: ts });
    });
    db.assets = db.assets.filter((x) => !ids.has(x.id));
    db.relations = db.relations.filter((r) => !ids.has(r.source) && !ids.has(r.target));
    db.rules = db.rules.filter((r) => !ids.has(r.assetId));
    db.tasks = db.tasks.filter((t) => !ids.has(t.assetId));
    db.announcements = db.announcements.filter((n) => !ids.has(n.assetId));
    db.products.forEach((p) => (p.assets = p.assets.filter((x) => !ids.has(x))));
  }
  function deleteAsset(a) {
    if (!confirm(`Delete “${a.name}”? Its relations, quality rules, incidents and announcements will also be removed. This cannot be undone.`)) return;
    const kids = descendants(a.id);
    const ids = new Set([a.id]);
    if (kids.length && confirm(`Also delete its ${kids.length} child asset(s)?`)) kids.forEach((k) => ids.add(k.id));
    removeAssets(ids);
    log(a, 'deleted');
    db.activity[0].assetId = null;
    save(); toast('Asset deleted'); go('#/catalog');
  }

  function importGlossary(text) {
    const rows = parseCSV(text);
    if (rows.length < 2) { toast('That CSV has no rows'); return; }
    const head = rows[0].map((h) => h.trim().toLowerCase());
    const col = (r, k) => { const i = head.indexOf(k); return i >= 0 ? (r[i] || '').trim() : ''; };
    if (!head.includes('name')) { toast('The CSV needs a "name" column'); return; }
    const findTerm = (n) => db.assets.find((a) => isBiz(a) && a.name.toLowerCase() === n.toLowerCase());
    const defDomain = suggestDomain('Business Term');
    let created = 0, updated = 0; const parents = [];
    rows.slice(1).forEach((r) => {
      const name = col(r, 'name'); if (!name) return;
      const type = /kpi/i.test(col(r, 'type')) ? 'KPI' : 'Business Term';
      const dom = db.domains.find((d) => d.name.toLowerCase() === col(r, 'glossary').toLowerCase());
      const steward = db.users.find((u) => u.name.toLowerCase() === col(r, 'steward').toLowerCase());
      const def = col(r, 'definition'), syn = col(r, 'synonyms');
      let t = findTerm(name);
      if (t) {
        const changes = [];
        if (def && def !== t.description) { changes.push({ field: 'description', from: t.description, to: def }); t.description = def; }
        if (syn && syn !== t.attrs.Synonyms) { const before = Object.assign({}, t.attrs); t.attrs.Synonyms = syn; changes.push({ field: 'attrs', from: before, to: Object.assign({}, t.attrs) }); }
        if (changes.length) { recordVersion(t, changes); t.updatedAt = now(); updated++; }
      } else {
        t = { id: uid('as'), name, type, domainId: dom ? dom.id : defDomain, status: 'Candidate', description: def, owner: db.currentUser, steward: steward ? steward.id : null, classifications: [], attrs: syn ? { Synonyms: syn } : {}, tier: null, certified: null, reviewers: [db.currentUser], followers: [], votes: { up: [], down: [] }, versions: [], version: 0.1, comments: [], createdAt: now(), updatedAt: now() };
        db.assets.push(t); created++;
      }
      if (col(r, 'parent')) parents.push([t, col(r, 'parent')]);
    });
    parents.forEach(([t, pn]) => { const p = findTerm(pn); if (p && p !== t && !inc(t.id, 'contains').length) db.relations.push({ id: uid('r'), type: 'contains', source: p.id, target: t.id }); });
    log(null, 'imported glossary terms', `${created} new, ${updated} updated`);
    save(); toast(`Imported ${created} new and updated ${updated} term${updated === 1 ? '' : 's'}`); render();
  }
  function download(name, text, type) {
    const blob = new Blob([text], { type }), url = URL.createObjectURL(blob), el = document.createElement('a');
    el.href = url; el.download = name; document.body.appendChild(el); el.click(); el.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const csvCell = (v) => { const s = String(v == null ? '' : v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  const toggle = (arr, v) => { const i = arr.indexOf(v); if (i >= 0) arr.splice(i, 1); else arr.push(v); return i < 0; };
