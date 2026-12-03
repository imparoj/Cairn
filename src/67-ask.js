  /* ---- Ask Cairn ---- */
  const ASK = { items: [], auto: '' };
  const ASK_EXAMPLES = ['What breaks if I drop analytics.fact_sales.net_amount?', 'Where does marts.customer_value.lifetime_value come from?', 'Does the Customer Churn Analysis report use personal data?', 'Which personal data has no policy?', 'What is failing right now?', 'Who owns analytics.dim_customer?'];
  function vAsk(q) {
    const head = `<div class="page-head"><div><h1>Ask Cairn</h1><p class="sub">Ask what a change would break, where data comes from, who owns it, or whether it can be trusted. Answers are computed from the catalog’s lineage, contracts, quality rules and ownership.</p></div></div>`;
    if (!API.on) return head + `<section class="card" style="text-align:center;padding:36px 18px">${ic('ask')}<h2 style="margin:8px 0 4px">Ask Cairn needs the Cairn server</h2><p class="muted">Start it with <code>python3 server/server.py</code> and open <code>http://localhost:8765</code>.</p></section>`;
    return head + `<section class="card ask-box"><form data-form="ask" class="ask-form"><input class="inp" name="q" required maxlength="500" placeholder="e.g. What breaks if I change the data type of crm.orders.order_date?" value="${esc(q.get('q') || '')}"><button class="btn primary">Ask</button></form>
      <div class="chips" style="margin-top:10px">${ASK_EXAMPLES.map((x) => `<button class="chip ask-chip" data-act="ask-chip" data-q="${esc(x)}">${esc(x)}</button>`).join('')}</div></section>
      <div id="askOut">${ASK.items.map(askCard).join('')}</div>`;
  }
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
  function askCard(it) {
    const r = it.res;
    if (!r) return `<section class="card ask-a"><div class="ask-q">${avatar(db.currentUser, true)}<b>${esc(it.q)}</b></div><div class="faint">${it.err ? esc(it.err) : 'Thinking…'}</div></section>`;
    const a = A(r.asset), f = r.facts || {};
    const seen = new Set();
    const imp = (f.impacted || f.upstream || []).map((x) => ({ ...x, a: A(x.id) })).filter((x) => x.a && !seen.has(x.id) && seen.add(x.id));
    const impTitle = f.upstream ? 'Upstream' : r.intent === 'privacy' ? (a ? 'Personal data involved' : 'Needs attention') : r.intent === 'quality' && !a ? 'Failing' : 'Downstream';
    const people = (f.people || []).filter((p) => U(p.id));
    return `<section class="card ask-a"><div class="ask-q">${avatar(db.currentUser, true)}<b>${esc(it.q)}</b>${r.intentLabel ? `<span class="pill grey">${esc(r.intentLabel)}</span>` : ''}${f.risk ? `<span class="pill ${f.risk === 'High' ? 'bad' : f.risk === 'Medium' ? 'warn' : 'ok'}">${esc(f.risk)} risk</span>` : ''}</div>
      <div class="md">${mdLite(r.answer)}</div>
      ${a || imp.length ? `<div class="ask-facts">${imp.length ? `<div><h4>${impTitle} (${imp.length})</h4>${imp.slice(0, 10).map((x) => `<div class="row">${alink(x.a)}<span class="grow"></span>${tierBadge(x.a.tier)}${x.a.classifications.filter((c) => c === 'PII' || c === 'Sensitive').map(chip).join('')}${x.hops ? `<span class="faint small">${x.hops} hop${x.hops > 1 ? 's' : ''}</span>` : ''}</div>`).join('')}${imp.length > 10 ? `<div class="faint small">+ ${imp.length - 10} more in the lineage view</div>` : ''}</div>` : ''}
        ${(f.contracts || []).length || people.length ? `<div>${(f.contracts || []).length ? `<h4>Data contracts</h4>${f.contracts.map((c) => `<div class="row">${alink(A(c.id))}<span class="grow"></span><span class="pill ${c.effect === 'breach' ? 'bad' : 'warn'}">${c.effect === 'breach' ? 'Would breach' : 'At risk'}</span></div>`).join('')}` : ''}
        ${people.length ? `<h4 style="margin-top:10px">People to tell</h4>${people.slice(0, 6).map((p) => `<div class="row">${person(p.id, true)}<span class="grow"></span><span class="faint small">${esc(p.roles.join(', '))}</span></div>`).join('')}` : ''}</div>` : ''}</div>
      ` : ''}<div class="card-h" style="margin:12px 0 0"><span class="faint small">${r.source === 'cairn' ? 'Answered by Cairn from catalog facts' : `Written by Claude (${esc(r.source)}) from catalog facts`}${r.note && r.source === 'cairn' ? ` · ${esc(r.note)}` : ''}</span>${a ? `<div class="actions">${alink(a)}<a class="btn sm" href="#/asset/${a.id}/lineage${a.type === 'Table' ? '?view=columns' : ''}">Open lineage</a>${f.counts && f.counts.impacted ? `<button class="btn sm" data-act="announce" data-id="${a.id}" data-kind="Change">${ic('megaphone')} Announce a change</button>` : ''}</div>` : r.intent === 'privacy' ? '<a class="btn sm" href="#/policies">Open Policies & Privacy</a>' : r.intent === 'quality' ? '<a class="btn sm" href="#/quality">Open Data Quality</a>' : ''}</div></section>`;
  }
  async function ask(question, assetId) {
    const it = { q: question };
    ASK.items.unshift(it);
    if (ASK.items.length > 12) ASK.items.length = 12;
    const out = $('#askOut'); if (out) { out.innerHTML = ASK.items.map(askCard).join(''); applyGates(out); }
    try { it.res = await api('POST', '/api/assistant', { question, assetId }); } catch (e) { it.err = e.message; }
    const o2 = $('#askOut'); if (o2) { o2.innerHTML = ASK.items.map(askCard).join(''); applyGates(o2); }
  }
  function autoAsk(q) {
    const question = q.get('q'), key = q.toString();
    if (!API.on || !question || ASK.auto === key) return;
    ASK.auto = key;
    ask(question, q.get('asset') || undefined);
  }
