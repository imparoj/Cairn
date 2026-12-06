  /* ---- live data quality ---- */
  const CHECK_KINDS = { not_null: 'Column is populated', unique: 'Values are unique', regex: 'Values match a pattern', range: 'Values within a range', allowed: 'Values from an allowed list', freshness: 'Data loaded recently', row_count: 'Row count at least', sql: 'Custom SQL (returns a % score)' };
  const CHECK_FIELDS = { not_null: ['col'], unique: ['col'], regex: ['col', 'pattern'], range: ['col', 'min', 'max'], allowed: ['col', 'values'], freshness: ['col', 'hours'], row_count: ['min'], sql: ['sql'], '': [] };
  async function runChecksServer() {
    toast('Running checks against the live sources…');
    try {
      await runSync();
      const r = await api('POST', '/api/quality/run', {});
      await refreshNow();
      render();
      const manual = r.results.filter((x) => x.status === 'manual').length, errs = r.results.filter((x) => x.status === 'error').length;
      toast(`Ran ${r.ran} live check${r.ran === 1 ? '' : 's'}${r.incidents ? ` · ${r.incidents} incident${r.incidents > 1 ? 's' : ''} opened` : ''}${errs ? ` · ${errs} couldn’t run` : ''}${manual ? ` · ${manual} manual rule${manual > 1 ? 's' : ''} skipped` : ''}`);
    } catch (e) { toast(e.message); }
  }
  function checkFields(a) {
    const cols = a.type === 'Column' ? [] : childrenOf(a.id).filter((c) => c.type === 'Column').map((c) => c.name.split('.').pop());
    const linked = !!(a.source || (a.type === 'Column' && parentOf(a.id) && parentOf(a.id).source));
    return `<fieldset class="ck"><legend>Check that runs against the source</legend>
      ${linked ? '' : '<p class="faint small" style="margin:0">This asset isn’t linked to a scanned source yet, so checks can’t run. You can still save a manual rule.</p>'}
      <label>What to check<select name="ckind"><option value="">Manual — no automated check</option>${opts(Object.entries(CHECK_KINDS).filter(([k]) => k !== 'sql' || can('steward')), linked ? (a.type === 'Column' ? 'not_null' : 'row_count') : '')}</select></label>
      <label data-f="col">Column${a.type === 'Column' ? `<input value="${esc(a.name.split('.').pop())}" disabled>` : `<select name="ccol">${opts(cols)}</select>`}</label>
      <label data-f="pattern">Regular expression<input name="cpattern" placeholder="^[A-Z]{2}$"></label>
      <div class="row2" data-f="min"><label>Minimum<input name="cmin" placeholder="e.g. 0, 1900-01-01, today-13y"></label><label data-f="max">Maximum<input name="cmax" placeholder="e.g. 1000, today"></label></div>
      <label data-f="values">Allowed values (comma-separated)<input name="cvalues" placeholder="web, app, store"></label>
      <label data-f="hours">Maximum age (hours)<input name="chours" type="number" step="any" min="0.1" value="24"></label>
      <label data-f="sql">SQL returning one number from 0 to 100<textarea name="csql" rows="3" placeholder="SELECT 100.0 * SUM(amount >= 0) / COUNT(*) FROM &quot;sales.orders&quot;"></textarea></label>
      <div class="ck-test"><button type="button" class="btn sm" data-act="test-check" data-id="${esc(a.id)}">${ic('play')} Test against the source</button><span class="ck-result small"></span></div></fieldset>`;
  }
  function syncCheckFields(f) {
    if (!f || !f.ckind) return;
    const need = CHECK_FIELDS[f.ckind.value] || [];
    f.querySelectorAll('[data-f]').forEach((el) => { el.hidden = !need.includes(el.dataset.f) && !(el.dataset.f === 'min' && need.includes('max')); });
    const mx = f.querySelector('label[data-f="max"]'); if (mx) mx.hidden = !need.includes('max');
    const t = f.querySelector('.ck-test'); if (t) t.hidden = !f.ckind.value;
  }
  function readCheck(f) {
    if (!f.ckind || !f.ckind.value) return null;
    const k = f.ckind.value, c = { kind: k }, v = (n) => (f[n] ? String(f[n].value).trim() : '');
    if (f.ccol && v('ccol')) c.column = v('ccol');
    if (k === 'regex') c.pattern = v('cpattern');
    if (k === 'range' || k === 'row_count') { if (v('cmin')) c.min = v('cmin'); if (k === 'range' && v('cmax')) c.max = v('cmax'); }
    if (k === 'allowed') c.values = v('cvalues');
    if (k === 'freshness') c.hours = parseFloat(v('chours')) || 24;
    if (k === 'sql') c.sql = v('csql');
    return c;
  }
