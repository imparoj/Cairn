  /* ---- Ask Cairn: the front door ---- */
  // The first page people see. One box that both searches the catalog (as you type) and asks
  // questions (on Enter), a few suggestions picked for whoever is signed in, and a slim strip of
  // what needs attention. Asking turns the page into a conversation; New conversation clears it.
  const ASK = { items: [], auto: '', context: null, sel: -1, hits: [], seq: 0 };
  const firstName = () => esc((me().name || '').split(' ')[0]);
  function greeting() { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'; }
  function frontSuggestions() {
    const mine = db.tasks.filter((t) => t.status === 'Open' && t.assignee === db.currentUser);
    const watched = new Set(db.assets.filter((a) => (a.followers || []).includes(db.currentUser) || a.owner === db.currentUser || a.steward === db.currentUser).map((a) => a.id));
    const failing = db.rules.filter((r) => r.results.length && !rulePass(r) && A(r.assetId));
    const fail = failing.find((r) => watched.has(r.assetId)) || failing[0];
    const byName = (n) => db.assets.find((a) => a.name === n);
    const out = [];
    if (mine.length) out.push(['tasks', `${mine.length} task${mine.length === 1 ? '' : 's'} waiting for you`, 'What’s waiting for me?']);
    if (fail) out.push(['quality', `“${fail.name}” is failing: what’s affected?`, `What breaks if ${A(fail.assetId).name} changes?`]);
    if (watched.size) out.push(['history', 'What changed in assets I follow?', 'What changed this week?']);
    const found = detectedUnclassified().length;
    if (found && can('editor')) out.push(['policies', `${found} column${found === 1 ? '' : 's'} look like personal data`, 'Which personal data has no policy?']);
    else if (can('steward')) out.push(['policies', 'Which personal data has no policy?', 'Which personal data has no policy?']);
    const rev = byName('marts.revenue_monthly.net_revenue');
    if (rev) out.push(['lineage', 'Where does monthly revenue come from?', `Where does ${rev.name} come from?`]);
    out.push(['search', 'Show me customer tables', 'Show me customer tables']);
    return out.slice(0, 4);
  }
  function attentionStrip() {
    const mine = db.tasks.filter((t) => t.status === 'Open' && t.assignee === db.currentUser);
    const soon = mine.filter((t) => t.dueAt && (new Date(t.dueAt) - Date.now()) / 864e5 <= 1).length;
    const failing = db.rules.filter((r) => r.results.length && !rulePass(r)).length;
    const anns = activeAnnouncements().length;
    const tile = (href, label, val, sub, cls) => `<a class="front-tile" href="${href}"><span class="lbl">${label}</span><span class="val ${cls || ''}">${val}${sub ? ` <span class="sub ${cls || ''}">${sub}</span>` : ''}</span></a>`;
    return tile('#/tasks', 'Your tasks', mine.length, soon ? `${soon} due soon` : '', soon ? 'warn' : '')
      + tile('#/quality', 'Failing checks', failing, '', failing ? 'bad' : 'ok')
      + tile('#/overview', 'Announcements', anns, '', '');
  }
  function askBox(q, big) {
    return `<form data-form="ask" class="askbox${big ? ' big' : ''}" autocomplete="off"><div class="askbox-in">
      <input id="askq" name="q" maxlength="500" placeholder="${big ? 'Ask anything, or search by name' : 'Ask a follow-up, or search by name'}" value="${esc(q && q.get('q') && !ASK.items.length ? q.get('q') : '')}" aria-label="Ask Cairn or search">
      <button class="askbox-go" aria-label="Ask">${ic('send')}</button></div>
      <div id="askSuggest" class="suggest ask-suggest hidden"></div>
      ${big ? '<div class="askbox-hint">Type a name to jump to it · ask a question and press Enter</div>' : ''}</form>`;
  }
  function vFront(q) {
    if (!ASK.items.length) {
      return `${aurora()}<div class="front"><div class="front-hero">
        <div class="front-mark">${cairnMark(88)}</div>
        <h1 class="front-greet">${greeting()}, <span class="front-name">${firstName()}</span></h1>
        <p class="sub">What do you want to know about your data?</p>
        ${askBox(q, true)}
        <div class="front-chips">${frontSuggestions().map(([icn, label, question]) => `<button class="front-chip" data-act="ask-chip" data-q="${esc(question)}">${ic(icn)}<span>${esc(label)}</span></button>`).join('')}</div>
        <div class="front-strip">${attentionStrip()}</div>
        <a class="front-link" href="#/overview">See the workspace overview →</a></div></div>`;
    }
    return `${aurora()}<div class="front convo"><div class="convo-head"><h1 class="convo-title">Ask Cairn</h1><span class="grow"></span><a class="btn sm ghost" href="#/overview">Overview</a><button class="btn sm" data-act="ask-new">New conversation</button></div>
      <div id="askOut">${ASK.items.map(askCard).join('')}</div>
      <div class="convo-box">${askBox(q, false)}</div></div>`;
  }
  const vAsk = vFront;
  function mdLite(t) {
    return esc(t).split(/\n{2,}/).map((block) => {
      const lines = block.split('\n');
      const inline = (x) => x.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code>$1</code>');
      if (lines.every((l) => /^\s*[-•]\s/.test(l))) return `<ul>${lines.map((l) => `<li>${inline(l.replace(/^\s*[-•]\s/, ''))}</li>`).join('')}</ul>`;
      const first = lines.findIndex((l) => /^\s*[-•]\s/.test(l));
      if (first > 0 && lines.slice(first).every((l) => /^\s*[-•]\s/.test(l))) return `<p>${inline(lines.slice(0, first).join(' '))}</p><ul>${lines.slice(first).map((l) => `<li>${inline(l.replace(/^\s*[-•]\s/, ''))}</li>`).join('')}</ul>`;
      return `<p>${inline(lines.join('<br>'))}</p>`;
    }).join('');
  }
  /* a task inside an answer, with the buttons to act on it right there */
  function askTaskRow(t) {
    const a = A(t.assetId);
    let acts = '';
    if (t.status !== 'Open') acts = pill(t.resolution || 'Done', t.resolution === 'Rejected' || t.resolution === 'Declined' ? 'bad' : 'ok');
    else if (t.type === 'Issue') acts = `<a class="btn sm" href="#/quality?tab=incidents">Open incident</a>`;
    else if (!canDecide(t)) acts = `<span class="faint small">Waiting on ${esc(uname(t.assignee))}</span>`;
    else if (t.type === 'Suggestion') acts = `<button class="btn sm" data-act="task" data-op="decline" data-id="${esc(t.id)}">Decline</button><button class="btn sm primary" data-act="task" data-op="accept" data-id="${esc(t.id)}">Accept</button>`;
    else if (t.run) acts = `<button class="btn sm" data-act="wf-decide" data-op="reject" data-id="${esc(t.id)}">${t.type === 'Access' ? 'Deny' : 'Reject'}</button><button class="btn sm primary" data-act="wf-decide" data-op="approve" data-id="${esc(t.id)}">Approve</button>`;
    else acts = `<button class="btn sm" data-act="task" data-op="reject" data-id="${esc(t.id)}">Reject</button><button class="btn sm primary" data-act="task" data-op="approve" data-id="${esc(t.id)}">Approve</button>`;
    return `<div class="row ask-task"><span class="pill ${TASK_CLS[t.type] || 'info'}">${esc(TASK_LABEL[t.type] || t.type)}</span><div class="grow" style="min-width:0"><div class="ellipsis" style="font-weight:500">${esc(t.title)}</div><div class="faint small">${a ? alink(a) : ''} ${dueLabel(t)}</div></div><div class="actions">${acts}</div></div>`;
  }
  function askCard(it) {
    const r = it.res;
    const qline = `<div class="ask-q"><span class="ask-you">${esc(it.q)}</span></div>`;
    if (!r) return `<section class="ask-a">${qline}<div class="ask-body"><div class="faint">${it.err ? esc(it.err) : '<span class="dots">Thinking</span>'}</div></div></section>`;
    const a = A(r.asset), f = r.facts || {};
    const seen = new Set();
    const imp = (f.results || f.impacted || f.upstream || []).map((x) => ({ ...x, a: A(x.id) })).filter((x) => x.a && !seen.has(x.id) && seen.add(x.id));
    const impTitle = f.results ? (r.intent === 'access' ? 'Asset' : 'Results') : r.intent === 'changes' ? 'Changed' : f.upstream ? 'Upstream' : r.intent === 'privacy' ? (a ? 'Personal data involved' : 'Needs attention') : r.intent === 'quality' && !a ? 'Failing' : 'Downstream';
    const people = (f.people || []).filter((p) => U(p.id));
    const tasks = (f.tasks || []).map((id) => db.tasks.find((t) => t.id === id)).filter(Boolean);
    return `<section class="ask-a">${qline}<div class="ask-body">
      <div class="ask-meta">${r.intentLabel ? `<span class="pill grey">${esc(r.intentLabel)}</span>` : ''}${f.risk ? `<span class="pill ${f.risk === 'High' ? 'bad' : f.risk === 'Medium' ? 'warn' : 'ok'}">${esc(f.risk)} risk</span>` : ''}</div>
      <div class="md">${mdLite(r.answer)}</div>
      ${tasks.length ? `<div class="ask-tasks">${tasks.map(askTaskRow).join('')}</div>` : ''}
      ${a || imp.length ? `<div class="ask-facts${f.contracts && f.contracts.length || people.length ? '' : ' one'}">${imp.length ? `<div><h4>${impTitle} (${imp.length})</h4>${imp.slice(0, 10).map((x) => `<div class="row">${alink(x.a)}<span class="grow"></span>${tierBadge(x.a.tier)}${x.a.classifications.filter((c) => c === 'PII' || c === 'Sensitive').map(chip).join('')}${x.hops ? `<span class="faint small">${x.hops} hop${x.hops > 1 ? 's' : ''}</span>` : ''}</div>`).join('')}${imp.length > 10 ? `<div class="faint small">+ ${imp.length - 10} more</div>` : ''}</div>` : ''}
        ${(f.contracts || []).length || people.length ? `<div>${(f.contracts || []).length ? `<h4>Data contracts</h4>${f.contracts.map((c) => `<div class="row">${alink(A(c.id))}<span class="grow"></span><span class="pill ${c.effect === 'breach' ? 'bad' : 'warn'}">${c.effect === 'breach' ? 'Would breach' : 'At risk'}</span></div>`).join('')}` : ''}
        ${people.length ? `<h4 style="margin-top:10px">People to tell</h4>${people.slice(0, 6).map((p) => `<div class="row">${person(p.id, true)}<span class="grow"></span><span class="faint small">${esc(p.roles.join(', '))}</span></div>`).join('')}` : ''}</div>` : ''}</div>` : ''}
      <div class="ask-foot"><span class="faint small">${r.source === 'cairn' ? 'Answered by Cairn from catalog facts' : r.source === 'local' ? 'Catalog search in this browser' : `Written by Claude (${esc(r.source)}) from catalog facts`}</span>
        <span class="actions">${a ? `${alink(a)}<a class="btn sm" href="#/asset/${esc(a.id)}/lineage${a.type === 'Table' ? '?view=columns' : ''}">Open lineage</a>${f.counts && f.counts.impacted ? `<button class="btn sm" data-act="announce" data-id="${esc(a.id)}" data-kind="Change">${ic('megaphone')} Announce a change</button>` : ''}` : r.intent === 'privacy' ? '<a class="btn sm" href="#/policies">Open Policies & Privacy</a>' : r.intent === 'quality' ? '<a class="btn sm" href="#/quality">Open Data Quality</a>' : r.intent === 'tasks' ? '<a class="btn sm" href="#/tasks">Open Tasks</a>' : ''}</span></div></div></section>`;
  }
  function paintConversation(scroll) {
    if (!$('#askOut')) { render(); }
    const out = $('#askOut');
    if (!out) return;
    out.innerHTML = ASK.items.map(askCard).join('');
    applyGates(out);
    if (scroll) { const last = out.lastElementChild; if (last) last.scrollIntoView({ block: 'start', behavior: 'smooth' }); }
  }
  async function ask(question, assetId) {
    question = (question || '').trim();
    if (!question) return;
    const it = { q: question };
    ASK.items.push(it);
    if (ASK.items.length > 20) ASK.items.shift();
    hideAskSuggest();
    if (parseHash().parts[0] !== 'home' && parseHash().parts[0] !== 'ask') go('#/home'); else paintConversation(true);
    if (!API.on) {
      const hits = db.assets.filter((a) => matchText(a, question.replace(/^(show( me)?|find|list|search( for)?)\s+/i, ''))).slice(0, 12);
      it.res = { intent: 'find', intentLabel: 'Search', source: 'local', answer: `Answering questions needs the Cairn server (\`python3 server/server.py\`). ${hits.length ? `Here’s what matches in the catalog:` : 'Nothing in the catalog matches those words.'}`, facts: { results: hits.map((a) => ({ id: a.id })) } };
    } else {
      try { it.res = await api('POST', '/api/assistant', { question, assetId, contextAsset: ASK.context || undefined }); } catch (e) { it.err = e.message; }
      if (it.res && it.res.asset) ASK.context = it.res.asset;
    }
    paintConversation(true);
    const box = $('#askq'); if (box) box.focus();
  }
  function autoAsk(q) {
    const question = q.get('q'), key = q.toString();
    if (!question || ASK.auto === key) return;
    ASK.auto = key;
    ask(question, q.get('asset') || undefined);
  }

  /* type-ahead: matching assets appear under the box; Enter on one opens it, plain Enter asks */
  function hideAskSuggest() { const s = $('#askSuggest'); if (s) s.classList.add('hidden'); ASK.sel = -1; ASK.hits = []; }
  function showAskSuggest(text) {
    const s = $('#askSuggest');
    if (!s) return;
    const t = text.trim();
    if (t.length < 2 || /\?$/.test(t) || t.split(/\s+/).length > 5) { hideAskSuggest(); return; }
    const mine = ++ASK.seq;
    const draw = (hits) => {
      if (mine !== ASK.seq) return;
      ASK.hits = hits.slice(0, 5); ASK.sel = -1;
      if (!ASK.hits.length) { s.classList.add('hidden'); return; }
      s.innerHTML = ASK.hits.map((a, i) => `<a href="#/asset/${esc(a.id)}" data-i="${i}">${typeBadge(a.type)}<span class="ellipsis">${esc(a.name)}</span><span class="sub">${esc((D(a.domainId) || {}).name || '')}</span></a>`).join('')
        + `<div class="ask-sugg-foot faint small">Press Enter to ask “${esc(t)}”</div>`;
      s.classList.remove('hidden');
    };
    if (!API.on) { draw(db.assets.filter((a) => matchText(a, t))); return; }
    clearTimeout(showAskSuggest._t);
    showAskSuggest._t = setTimeout(() => api('GET', '/api/search?limit=8&q=' + encodeURIComponent(t)).then((r) => draw(r.hits.map((h) => A(h.id)).filter(Boolean))).catch(() => {}), 120);
  }
  document.addEventListener('input', (e) => { if (e.target.id === 'askq') showAskSuggest(e.target.value); });
  document.addEventListener('keydown', (e) => {
    if (e.target.id !== 'askq') return;
    const s = $('#askSuggest'), items = s ? [...s.querySelectorAll('a')] : [];
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && items.length) {
      e.preventDefault();
      if (e.key === 'ArrowDown') ASK.sel = ASK.sel + 1 >= items.length ? -1 : ASK.sel + 1;
      else ASK.sel = ASK.sel - 1 < -1 ? items.length - 1 : ASK.sel - 1;
      items.forEach((it, i) => it.classList.toggle('hl', i === ASK.sel));
    } else if (e.key === 'Enter' && ASK.sel >= 0 && items[ASK.sel]) {
      e.preventDefault(); const h = items[ASK.sel].getAttribute('href'); hideAskSuggest(); go(h);
    } else if (e.key === 'Escape') hideAskSuggest();
  });
  document.addEventListener('focusout', (e) => { if (e.target.id === 'askq') setTimeout(hideAskSuggest, 180); });
