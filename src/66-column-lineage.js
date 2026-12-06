  /* ---- column-level lineage ---- */
  function linViewSeg(base, cur, q) {
    const qq = new URLSearchParams(q.toString()); qq.delete('view');
    const qc = new URLSearchParams(qq.toString()); qc.set('view', 'columns');
    return `<div class="seg"><a href="${base}${qq.toString() ? '?' + qq : ''}" class="${cur === 'tables' ? 'on' : ''}">Tables</a><a href="${base}?${qc}" class="${cur === 'columns' ? 'on' : ''}">Columns</a></div>`;
  }
  function columnLineageCard(a, up, down, base) {
    const trace = A(parseHash().q.get('col'));
    const g = columnLineageSVG(a.id, up, down, trace && trace.id);
    const q = new URLSearchParams(); if (up !== 3) q.set('up', up); if (down !== 3) q.set('down', down);
    return `<section class="card"><div class="card-h"><h2>Column lineage</h2><div class="actions">${linViewSeg(base, 'columns', q)}${depthControls(base + '?view=columns', up, down).replace(/data-base="[^"]*"/g, `data-base="${base}"`)}</div></div>
      ${trace ? `<div class="trace-bar">Tracing <b>${esc(trace.name)}</b> · ${g.traceUp} upstream and ${g.traceDown} downstream column${g.traceDown === 1 ? '' : 's'} <span class="grow"></span><a class="btn sm" href="#/asset/${esc(trace.id)}">Open column</a><button class="btn sm ghost" data-act="col-trace" data-id="">Clear</button></div>` : ''}
      ${g.edges ? `<div class="lin-wrap">${g.svg}</div><p class="faint small" style="margin:10px 0 0">${g.tables} tables · ${g.edges} column links. Click a column to trace where it comes from and where it goes; hover a link to see the SQL. Dashed links transform the data.</p>` : empty('No column-level lineage recorded around this table. Scan a source that has SQL models or views to harvest it.')}</section>`;
  }
  function columnLineageSVG(focusId, upDepth, downDepth, traceId) {
    const level = new Map([[focusId, 0]]);
    walk(focusId, 'up', upDepth).forEach((d, id) => level.set(id, -d));
    walk(focusId, 'down', downDepth).forEach((d, id) => { if (!level.has(id)) level.set(id, d); });
    const tables = [...level.keys()].map(A).filter((x) => x && x.type === 'Table');
    const colTable = new Map();
    tables.forEach((t) => childrenOf(t.id).filter((c) => c.type === 'Column').forEach((c) => colTable.set(c.id, t.id)));
    const edges = db.relations.filter((r) => r.type === 'feeds' && colTable.has(r.source) && colTable.has(r.target) && colTable.get(r.source) !== colTable.get(r.target));
    const used = new Set(edges.flatMap((r) => [r.source, r.target]));
    const TW = 236, RH = 22, HD = 34, GX = 110, GY = 22, PD = 20;
    const colsOf = (t) => childrenOf(t.id).filter((c) => c.type === 'Column' && (t.id === focusId || used.has(c.id)));
    const shown = tables.filter((t) => t.id === focusId || colsOf(t).length);
    const layer = layerLevels(shown.map((t) => t.id), level);
    const levels = [...new Set(shown.map((t) => layer.get(t.id)))].sort((x, y) => x - y);
    const pos = new Map(), rowPos = new Map();
    let H = 0;
    levels.forEach((l, ci) => {
      let y = PD;
      shown.filter((t) => layer.get(t.id) === l).sort(byName).forEach((t) => {
        const cols = colsOf(t), h = HD + cols.length * RH + 8;
        pos.set(t.id, { x: PD + ci * (TW + GX), y, h, cols });
        cols.forEach((c, i) => rowPos.set(c.id, { x: PD + ci * (TW + GX), y: y + HD + i * RH + RH / 2 }));
        y += h + GY;
      });
      H = Math.max(H, y);
    });
    const W = levels.length * (TW + GX) - GX + PD * 2;
    let lit = null, tUp = 0, tDown = 0;
    if (traceId) {
      const u = walk(traceId, 'up', 50), d = walk(traceId, 'down', 50);
      tUp = [...u.keys()].filter((i) => (A(i) || {}).type === 'Column').length; tDown = [...d.keys()].filter((i) => (A(i) || {}).type === 'Column').length;
      lit = new Set([traceId, ...u.keys(), ...d.keys()]);
    }
    const edgeSvg = edges.filter((r) => rowPos.has(r.source) && rowPos.has(r.target)).sort((x, y) => (lit ? (lit.has(x.source) && lit.has(x.target)) - (lit.has(y.source) && lit.has(y.target)) : 0)).map((r) => {
      const s = rowPos.get(r.source), t = rowPos.get(r.target);
      const x1 = s.x + TW, x2 = t.x - 5, mx = (x1 + x2) / 2;
      const hl = colTable.get(r.source) === focusId || colTable.get(r.target) === focusId;
      const kind = r.transform && r.transform !== 'direct' ? ` (${r.transform})` : '';
      const tr = lit ? (lit.has(r.source) && lit.has(r.target) ? ' trace' : ' dim') : hl ? ' hl' : '';
      return `<path class="cl-edge${tr}${r.transform && r.transform !== 'direct' ? ' derived' : ''}" d="M${x1} ${s.y} C${mx} ${s.y} ${mx} ${t.y} ${x2} ${t.y}"><title>${esc((A(r.source) || {}).name)} → ${esc((A(r.target) || {}).name)}${kind}${r.expr ? '\n' + esc(r.expr) : ''}</title></path>`;
    }).join('');
    const trunc = (x, n) => (x.length > n ? x.slice(0, n - 1) + '…' : x);
    const boxes = [...pos.entries()].map(([id, p]) => {
      const t = A(id);
      return `<g class="cl-table${id === focusId ? ' focus' : ''}" transform="translate(${p.x},${p.y})"><rect class="box" width="${TW}" height="${p.h}" rx="8"/><rect width="${TW}" height="${HD - 6}" rx="8" class="hd"/>
        <g data-act="lin-go" data-id="${id}" style="cursor:pointer"><title>${esc(t.name)}</title><text x="12" y="19" font-weight="600">${esc(trunc(t.name, 30))}</text></g>
        ${p.cols.map((c, i) => `<g class="cl-col${lit ? (lit.has(c.id) ? ' on' : ' dim') : ''}${c.id === traceId ? ' me' : ''}" data-act="col-trace" data-id="${esc(c.id === traceId ? '' : c.id)}" transform="translate(0,${HD + i * RH})"><title>${esc(c.name)}${c.attrs['Data type'] ? ' · ' + esc(c.attrs['Data type']) : ''}</title><rect width="${TW}" height="${RH}" class="hit"/><circle cx="12" cy="${RH / 2}" r="3" fill="${sensitive(c) ? 'var(--bad)' : TYPE_META.Column.color}"/><text x="22" y="${RH / 2 + 4}">${esc(trunc(c.name.split('.').pop(), 24))}</text><text x="${TW - 10}" y="${RH / 2 + 4}" text-anchor="end" class="ty">${esc(String(c.attrs['Data type'] || '').toLowerCase().slice(0, 12))}</text></g>`).join('')}</g>`;
    }).join('');
    return { svg: `<svg width="${W}" height="${H + PD}" viewBox="0 0 ${W} ${H + PD}" role="img" aria-label="Column lineage graph">${edgeSvg}${boxes}</svg>`, tables: pos.size, edges: edges.length, traceUp: tUp, traceDown: tDown };
  }
