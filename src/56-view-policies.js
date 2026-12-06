  /* ---------------- views: policies & privacy ---------------- */
  function vPolicies() {
    const policies = db.assets.filter((a) => a.type === 'Policy').sort(byName);
    const suggestions = [];
    db.assets.filter((a) => !isBiz(a)).forEach((a) => {
      out(a.id, 'represents').forEach((r) => {
        const t = A(r.target); if (!t) return;
        t.classifications.filter((c) => c === 'PII' || c === 'Sensitive').forEach((c) => { if (!a.classifications.includes(c)) suggestions.push([a, t, c]); });
      });
    });
    const ungoverned = db.assets.filter((a) => sensitive(a) && !governingPolicies(a).length);
    const found = detectedUnclassified();
    const clsCounts = CLASSIFICATIONS.map((c) => [c, db.assets.filter((a) => a.classifications.includes(c)).length]);
    return `<div class="page-head"><div><h1>Policies & Privacy</h1><p class="sub">Policies, classifications and automated checks for sensitive data exposure.</p></div>
      <div class="actions"><button class="btn primary" data-act="new-asset" data-type="Policy">${ic('plus')} New policy</button></div></div>
      <section class="card detect-card"><div class="card-h"><h2>${ic('search')} Detected in the data</h2><span class="cnt">${found.length}</span>${found.length > 1 ? '<button class="btn sm primary" data-act="classify-all">Classify all</button>' : ''}</div>
        <p class="faint small" style="margin-top:-6px">Scans check a sample of each column’s values, in memory and never stored, for emails, phone numbers, card numbers, IBANs, national IDs and IP addresses.</p>
        ${found.length ? found.map(([a, d]) => `<div class="row"><div class="grow" style="min-width:0">${alink(a)}<div class="faint small">${esc(d.type)} in ${esc(d.share)}% of sampled values</div></div><button class="btn sm" data-act="apply-cls" data-id="${esc(a.id)}" data-cls="${esc(d.suggest)}">Classify as ${d.suggest}</button></div>`).join('') : empty('Nothing unclassified looks like personal data. Scans keep checking.')}</section>
      <div class="grid-2">
        <section class="card"><div class="card-h"><h2>Classification suggestions</h2><span class="cnt">${suggestions.length}</span></div>
          <p class="faint small" style="margin-top:-6px">Assets that implement a sensitive business term but are not classified to match it.</p>
          ${suggestions.length ? suggestions.map(([a, t, c]) => `<div class="row"><div class="grow">${alink(a)}<div class="faint small">represents <a href="#/asset/${esc(t.id)}">${esc(t.name)}</a> (${esc(c)})</div></div><button class="btn sm" data-act="apply-cls" data-id="${esc(a.id)}" data-cls="${esc(c)}">Classify as ${esc(c)}</button></div>`).join('') : empty('Classifications are consistent with the glossary.')}</section>
        <section class="card"><div class="card-h"><h2>Sensitive data without a policy</h2><span class="cnt">${ungoverned.length}</span></div>
          <p class="faint small" style="margin-top:-6px">PII or sensitive assets with no policy governing them directly, via their term, or via their parent.</p>
          ${ungoverned.length ? ungoverned.map((a) => `<div class="row"><div class="grow">${alink(a)}</div><div class="chips">${a.classifications.map(chip).join('')}</div><button class="btn sm" data-act="add-rel" data-id="${esc(a.id)}" data-kind="governs|in">Link policy</button></div>`).join('') : empty('Every sensitive asset is covered by a policy.')}</section>
      </div>
      <div class="grid-2">
        <section class="card"><div class="card-h"><h2>Policies</h2><span class="cnt">${policies.length}</span></div>
          ${policies.map((p) => { const g = out(p.id, 'governs').map((r) => A(r.target)).filter(Boolean); return `<div class="row" style="align-items:flex-start"><div class="grow"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">${alink(p)} ${pill(p.status)}</div><div class="muted small" style="margin-top:3px">${esc(p.description)}</div><div class="faint small" style="margin-top:4px">Governs ${g.length} asset${g.length === 1 ? '' : 's'}${g.length ? ': ' + g.map((x) => esc(x.name)).join(', ') : ''}</div></div></div>`; }).join('') || empty('No policies yet.')}</section>
        <section class="card"><div class="card-h"><h2>Classifications</h2></div>${barRows(clsCounts.map(([c, n]) => [c, n, c === 'PII' || c === 'Sensitive' ? 'var(--bad)' : c === 'Financial' ? 'var(--info)' : '']))}
          <div style="margin-top:12px">${clsCounts.filter(([, n]) => n).map(([c]) => `<a class="btn sm" style="margin:0 6px 6px 0" href="#/catalog?cls=${encodeURIComponent(c)}">View ${esc(c)} assets</a>`).join('')}</div></section>
      </div>`;
  }
