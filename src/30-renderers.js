  /* ---------------- small renderers ---------------- */
  const typeBadge = (t, lg) => { const m = TYPE_META[t] || { color: '#777', abbr: '?' }; return `<span class="tb${lg ? ' lg' : ''}" style="--t:${esc(m.color)}" title="${esc(t)}">${esc(m.abbr)}</span>`; };
  const pill = (s, cls) => `<span class="pill ${esc(cls || STATUS_CLS[s] || 'grey')}">${esc(s)}</span>`;
  const chip = (c) => `<span class="chip ${esc(c)}">${esc(c)}</span>`;
  const tierBadge = (t) => { const n = [1, 2, 3, 4].includes(Number(t)) ? Number(t) : 0; return n ? `<span class="tier t${n}" title="Criticality tier ${n}">T${n} · ${esc(TIERS[n])}</span>` : ''; };
  const certBadge = (a) => (a.certified ? `<span class="cert" title="Certified by ${esc(uname(a.certified.by))} on ${fmtDate(a.certified.at)}">${ic('cert')}Certified</span>` : '');
  const scoreChip = (v) => (v == null ? '<span class="faint">—</span>' : `<span class="score ${scoreCls(v)}">${v.toFixed(1)}%</span>`);
  const initials = (n) => n.split(/\s+/).map((p) => p[0]).slice(0, 2).join('').toUpperCase();
  function avatar(uidv, sm) {
    const u = U(uidv); if (!u) return '';
    const idx = db.users.indexOf(u) % AVATAR_COLORS.length;
    return `<span class="avatar${sm ? ' sm' : ''}" style="--a:${AVATAR_COLORS[idx]}" title="${esc(u.name)}">${esc(initials(u.name))}</span>`;
  }
  const person = (uidv, sm) => { const u = U(uidv); return u ? `<span class="person">${avatar(uidv, sm)}<span>${esc(u.name)}</span></span>` : '<span class="faint">Unassigned</span>'; };
  const alink = (a) => (a ? `<a class="alink" href="#/asset/${esc(a.id)}">${typeBadge(a.type)}<span class="ellipsis">${esc(a.name)}</span>${a.certified ? `<span class="cert-dot" title="Certified">${ic('cert')}</span>` : ''}</a>` : '<span class="faint">(deleted)</span>');
  const empty = (t) => `<div class="empty">${esc(t)}</div>`;
  function spark(vals, thr, w = 110, h = 28, color) {
    if (vals.length < 2) return '';
    const hasThr = thr != null;
    const lo = Math.min(...vals, hasThr ? thr : Infinity), hi = Math.max(...vals, hasThr ? thr : -Infinity);
    const pad = (hi - lo) * 0.08 || 0.3;
    const x = (i) => (i / (vals.length - 1)) * (w - 4) + 2, y = (v) => h - 3 - ((v - lo + pad) / (hi - lo + pad * 2)) * (h - 6);
    const d = vals.map((v, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1)).join('');
    const last = vals[vals.length - 1], col = !hasThr ? 'var(--accent)' : last >= thr ? 'var(--ok)' : 'var(--bad)';
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="max-width:100%;height:auto" aria-hidden="true">${hasThr ? `<line x1="0" x2="${w}" y1="${y(thr)}" y2="${y(thr)}" stroke="var(--border-strong)" stroke-dasharray="3 3"/>` : ''}<path d="${d}" fill="none" stroke="${color || 'var(--accent)'}" stroke-width="1.6"/><circle cx="${x(vals.length - 1)}" cy="${y(last)}" r="3" fill="${col}"/></svg>`;
  }
  function barRows(rows, fmt) {
    const max = Math.max(...rows.map((r) => r[1]), 1);
    return rows.map(([l, v, color]) => `<div class="barrow"><span class="ellipsis">${esc(l)}</span><span class="bar"><i style="width:${(v / max) * 100}%;${color ? 'background:' + color : ''}"></i></span><span class="v">${fmt ? fmt(v) : v}</span></div>`).join('');
  }
  const opts = (list, sel) => list.map((o) => { const [v, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(v)}"${String(v) === String(sel) ? ' selected' : ''}>${esc(l)}</option>`; }).join('');
  const userOpts = (sel, allowNone) => (allowNone ? `<option value="">— Unassigned —</option>` : '') + opts(db.users.map((u) => [u.id, `${u.name} · ${u.role}`]), sel);
  const domainOpts = (sel) => db.communities.map((c) => `<optgroup label="${esc(c.name)}">${opts(db.domains.filter((d) => d.communityId === c.id).map((d) => [d.id, d.name]), sel)}</optgroup>`).join('');
  const tierOpts = (sel) => `<option value="">— Not set —</option>` + opts(Object.entries(TIERS).map(([k, v]) => [k, `Tier ${k} · ${v}`]), sel);
  function assetOpts(excludeId, sel, filter) {
    return Object.keys(TYPE_META).map((t) => {
      const list = db.assets.filter((a) => a.type === t && a.id !== excludeId && (!filter || filter(a))).sort(byName);
      return list.length ? `<optgroup label="${esc(t)}">${opts(list.map((a) => [a.id, a.name]), sel)}</optgroup>` : '';
    }).join('');
  }
  function wordDiff(a, b) {
    const x = String(a || '').split(/(\s+)/), y = String(b || '').split(/(\s+)/);
    if (x.length * y.length > 200000) return `<del>${esc(a)}</del> <ins>${esc(b)}</ins>`;
    const n = x.length, m = y.length, L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    let i = 0, j = 0, o = '';
    while (i < n && j < m) {
      if (x[i] === y[j]) { o += esc(x[i]); i++; j++; }
      else if (L[i + 1][j] >= L[i][j + 1]) o += `<del>${esc(x[i++])}</del>`;
      else o += `<ins>${esc(y[j++])}</ins>`;
    }
    while (i < n) o += `<del>${esc(x[i++])}</del>`;
    while (j < m) o += `<ins>${esc(y[j++])}</ins>`;
    return o;
  }
  const activeAnnouncements = (assetId) => db.announcements.filter((n) => (!assetId || n.assetId === assetId) && n.start <= today() && n.end >= today());
