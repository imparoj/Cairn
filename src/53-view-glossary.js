  /* ---------------- views: glossary ---------------- */
  let gl = { q: '', domain: '' };
  function vGlossary(q) {
    gl = { q: '', domain: q.get('domain') || '' };
    const gdoms = db.domains.filter((d) => db.assets.some((a) => isBiz(a) && a.domainId === d.id));
    return `<div class="page-head"><div><h1>Business Glossary</h1><p class="sub">Shared, approved definitions for the language of the business.</p></div>
      <div class="actions"><button class="btn" data-act="gl-export">${ic('download')} Export CSV</button><button class="btn" data-act="gl-import" title="Columns: name, type, glossary, definition, synonyms, parent, steward">Import CSV</button><button class="btn primary" data-act="new-asset" data-type="Business Term">${ic('plus')} New term</button></div></div>
      <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px"><div class="cat-search" style="flex:1;min-width:240px;margin:0">${ic('search')}<input id="glq" placeholder="Search terms and definitions…"></div>
      <select class="inp" id="gl-dom" style="width:220px"><option value="">All glossaries</option>${opts(gdoms.map((d) => [d.id, d.name]), gl.domain)}</select></div>
      <div id="gl-body"></div>`;
  }
  function termCard(t, depth) {
    const syn = t.attrs.Synonyms;
    const kids = depth < 4 && !gl.q ? childrenOf(t.id).filter(isBiz).sort(byName) : [];
    const p = parentOf(t.id);
    return `<article class="term" style="margin-left:${depth * 22}px">${depth ? '<span class="branch"></span>' : ''}<div class="term-h">${typeBadge(t.type)}<a href="#/asset/${esc(t.id)}">${esc(t.name)}</a>${pill(t.status)}${certBadge(t)}${t.classifications.map(chip).join('')}<span class="grow"></span><span style="display:inline-flex;gap:2px" title="Reviewers">${(t.reviewers || []).map((u) => avatar(u, true)).join('')}</span></div><p>${esc(t.description)}</p>
      <div class="faint small">${esc((D(t.domainId) || {}).name || '')}${gl.q && p && isBiz(p) ? ' · under ' + esc(p.name) : ''} · Steward: ${esc(uname(t.steward))}${syn ? ' · Synonyms: ' + esc(syn) : ''}${t.attrs.Formula ? ' · Formula: <code>' + esc(t.attrs.Formula) + '</code>' : ''}</div></article>${kids.map((k) => termCard(k, depth + 1)).join('')}`;
  }
  function renderGloss() {
    const el = $('#gl-body'); if (!el) return;
    let terms = db.assets.filter((a) => isBiz(a) && (!gl.domain || a.domainId === gl.domain) && (!gl.q || matchText(a, gl.q)));
    if (!gl.q) terms = terms.filter((t) => { const p = parentOf(t.id); return !p || !isBiz(p); });
    terms.sort(byName);
    const groups = {};
    terms.forEach((t) => { const L = /[a-z]/i.test(t.name[0]) ? t.name[0].toUpperCase() : '#'; (groups[L] = groups[L] || []).push(t); });
    const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split('');
    el.innerHTML = `<div class="letters">${letters.map((L) => `<button data-act="gl-jump" data-l="${L}" ${groups[L] ? '' : 'disabled'}>${L}</button>`).join('')}</div>
      ${terms.length ? Object.keys(groups).sort().map((L) => `<div class="gl-letter" id="gl-${L}">${L}</div>${groups[L].map((t) => termCard(t, 0)).join('')}`).join('') : empty('No terms match your search.')}`;
  }
