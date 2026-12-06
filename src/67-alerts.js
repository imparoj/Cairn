  /* ---- email and Slack alerts (server only) ---- */
  const ALERT = { status: null, dests: [], deliveries: [] };
  const ALERT_KINDS = [
    ['approval', 'Approvals waiting for me'], ['incident', 'Incidents on things I own or steward'], ['assignment', 'Tasks assigned to me'],
    ['mention', 'Mentions'], ['overdue', 'Overdue reminders'], ['outcome', 'Outcomes of my requests'],
    ['comment', 'Comments on things I follow'], ['announcement', 'Announcements on things I follow'], ['schema', 'Schema changes'], ['activity', 'Other activity'],
  ];
  const ALERT_EVENTS = [['incident', 'Incidents'], ['approval', 'Review requests'], ['outcome', 'Approvals, rejections and certifications'], ['schema', 'Schema changes'], ['announcement', 'Announcements'], ['access', 'Data access requests and decisions']];
  const ALERT_EVENT_LABEL = Object.fromEntries(ALERT_EVENTS);
  const PREVIEW_NOTE = 'Email is in preview mode: messages are saved, not sent. Set CAIRN_SMTP_HOST to send real email (see docs/DEPLOY.md).';

  const alertPrefsHtml = (p) => `<h4 style="margin:18px 0 4px">Email alerts</h4>
    <p class="faint small" style="margin:0 0 8px">Cairn emails ${esc(API.me.email)}${ALERT.status && ALERT.status.email.mode === 'file' ? '. Email is in preview mode, so messages are saved but not sent' : ''}.</p>
    <div class="row"><div class="grow"><b>Send me</b><div class="faint small">A daily summary arrives at ${String(ALERT.status ? ALERT.status.digestHourUtc : 8).padStart(2, '0')}:00 UTC.</div></div>
      <select class="inp sm" data-act-change="alert-prefs" name="mode">${opts([['immediate', 'Alerts immediately'], ['digest', 'A daily summary'], ['off', 'No email']], p.mode)}</select></div>
    <div class="alert-kinds${p.mode === 'off' ? ' off' : ''}">${ALERT_KINDS.map(([k, l]) => `<label class="chk"><input type="checkbox" data-act-change="alert-prefs" data-kind="${k}" ${p.kinds[k] ? 'checked' : ''} ${p.mode === 'off' ? 'disabled' : ''}> ${esc(l)}</label>`).join('')}</div>
    <div class="actions" style="margin-top:10px"><button class="btn sm" data-act="alert-test-email">Send test email</button></div>`;
  function loadAlertPrefs() {
    const el = $('#alertPrefs'); if (!el) return;
    Promise.all([api('GET', '/api/alerts/prefs'), api('GET', '/api/alerts/status')]).then(([r, st]) => {
      ALERT.status = st;
      const box = $('#alertPrefs'); if (box) box.innerHTML = alertPrefsHtml(r.prefs);
    }).catch((e) => { el.innerHTML = empty(e.message); });
  }

  const slackCardHtml = () => `<section class="card" style="margin-top:16px"><div class="card-h"><h2>Slack alerts</h2><button class="btn sm" data-act="slack-add">+ Add Slack channel</button></div>
      <p class="faint small" style="margin-top:-4px">Post incidents, review requests and other events to a Slack channel. Each channel picks what it hears about.</p>
      <div id="slackList"><div class="empty">Loading…</div></div>
      <h4 style="margin-top:16px">Recent deliveries</h4><div id="alertNotice"></div><div id="deliveryList"><div class="empty">Loading…</div></div></section>`;
  const slackRowHtml = (d) => `<div class="row${d.active ? '' : ' off'}"><div class="grow" style="min-width:0"><b>${esc(d.name)}</b>
      <div class="faint small ellipsis"><code>${esc(d.url)}</code>${d.last ? ` · last message ${d.last.status === 'sent' ? 'sent' : d.last.status === 'failed' ? 'failed' : 'queued'} ${ago(d.last.at)}` : ''}</div>
      <div class="chips" style="margin-top:4px">${d.events.map((e) => `<span class="chip">${esc(ALERT_EVENT_LABEL[e] || e)}</span>`).join('')}${d.events.includes('incident') && d.min_severity !== 'Low' ? `<span class="chip">${esc(d.min_severity)} and above</span>` : ''}</div></div>
      <label class="chk small"><input type="checkbox" data-act-change="slack-active" data-id="${esc(d.id)}" ${d.active ? 'checked' : ''}> On</label>
      <button class="btn sm ghost" data-act="slack-test" data-id="${esc(d.id)}">Send test</button><button class="btn sm ghost" data-act="slack-edit" data-id="${esc(d.id)}">Edit</button><button class="btn sm ghost danger" data-act="slack-del" data-id="${esc(d.id)}">Remove</button></div>`;
  function deliveriesHtml(list) {
    return list.map((x) => {
      const cls = x.status === 'sent' ? 'ok' : x.status === 'failed' ? 'bad' : 'grey', label = x.status === 'pending' ? (x.attempts ? 'Retrying' : 'Queued') : x.status === 'sent' ? 'Sent' : 'Failed';
      const subj = x.preview ? `<button class="linkish" data-act="mail-preview" data-id="${esc(x.id)}">${esc(x.subject)}</button>` : esc(x.subject);
      return `<div class="row"><span class="chip delivery-ch">${x.channel === 'slack' ? 'Slack' : 'Email'}</span><div class="grow" style="min-width:0"><div class="ellipsis">${subj}</div>
        <div class="faint small ellipsis">${esc(x.target || '')} · ${ago(x.sent_at || x.created_at)}${x.last_error ? ` · <span class="bad">${esc(x.last_error)}</span>` : ''}</div></div>${pill(label, cls)}</div>`;
    }).join('') || empty('Nothing sent yet.');
  }
  function loadAlertAdmin() {
    if (!can('admin')) return;
    Promise.all([api('GET', '/api/alerts/destinations'), api('GET', '/api/alerts/deliveries?limit=30'), api('GET', '/api/alerts/status')]).then(([d, dl, st]) => {
      ALERT.dests = d.destinations; ALERT.status = st;
      const sl = $('#slackList'); if (sl) sl.innerHTML = d.destinations.map(slackRowHtml).join('') || empty('No Slack channels yet.');
      const dv = $('#deliveryList'); if (dv) dv.innerHTML = deliveriesHtml(dl.deliveries);
      const nt = $('#alertNotice'); if (nt) nt.innerHTML = st.email.mode === 'file' ? `<div class="notice small"><div class="grow">${esc(PREVIEW_NOTE)} Click an email below to read it.</div></div>` : '';
      const sec = $('#slackList'); if (sec) applyGates(sec);
    }).catch((e) => toast(e.message));
  }
  function slackForm(d) {
    const ev = d ? d.events : ['incident', 'approval'];
    openModal(`<form data-form="slack" ${d ? `data-id="${esc(d.id)}"` : ''} class="mform"><h2>${d ? 'Edit Slack channel' : 'Add Slack channel'}</h2>
      <label>Name<input name="name" required maxlength="80" value="${esc(d ? d.name : '')}" placeholder="e.g. #data-incidents"></label>
      <label>Webhook URL<input name="url" type="text" autocomplete="off" ${d ? '' : 'required'} placeholder="${d ? esc(d.url) + ' (leave blank to keep)' : 'https://hooks.slack.com/services/…'}"><span class="faint small">In Slack: Apps → Incoming Webhooks → Add to a channel, then paste the URL here.</span></label>
      <fieldset class="mchoice"><legend>Send to this channel</legend>${ALERT_EVENTS.map(([k, l]) => `<label class="chk"><input type="checkbox" name="events" value="${k}" ${ev.includes(k) ? 'checked' : ''}> ${esc(l)}</label>`).join('')}</fieldset>
      <label>Minimum severity for incidents<select name="min_severity">${opts([['Low', 'Low and above'], ['Medium', 'Medium and above'], ['High', 'High and above'], ['Critical', 'Critical only']], d ? d.min_severity : 'Low')}</select></label>
      ${mActions(d ? 'Save channel' : 'Add Slack channel')}</form>`);
  }
  function showResult(r, okText) {
    toast(r.ok ? okText : `Couldn’t send: ${r.error || 'unknown error'}`);
    loadAlertAdmin();
  }
  const ALERT_ACTIONS = {
    'slack-add': () => slackForm(null),
    'slack-edit': (el) => slackForm(ALERT.dests.find((d) => d.id === el.dataset.id)),
    'slack-test': (el) => { toast('Sending a test message…'); api('POST', '/api/alerts/test', { channel: 'slack', id: el.dataset.id }).then((r) => showResult(r, 'Test message sent to Slack')).catch((e) => toast(e.message)); },
    'slack-del': (el) => {
      const d = ALERT.dests.find((x) => x.id === el.dataset.id);
      if (!confirm(`Remove the Slack channel “${d.name}”? Cairn stops posting to it.`)) return;
      api('DELETE', '/api/alerts/destinations/' + d.id, {}).then(() => { toast('Slack channel removed'); loadAlertAdmin(); }).catch((e) => toast(e.message));
    },
    'alert-test-email': () => { toast('Sending a test email…'); api('POST', '/api/alerts/test', { channel: 'email' }).then((r) => showResult(r, r.mode === 'file' ? 'Test email saved in preview mode' : `Test email sent to ${API.me.email}`)).catch((e) => toast(e.message)); },
    'mail-preview': (el) => api('GET', '/api/alerts/mail/' + el.dataset.id).then((m) => openModal(`<div class="mform"><h2>${esc(m.subject)}</h2>
      <dl class="kv" style="grid-template-columns:60px 1fr;margin:0"><dt>To</dt><dd>${esc(m.to)}</dd><dt>From</dt><dd>${esc(m.from)}</dd></dl><pre class="mail-pre">${esc(m.text)}</pre>
      <div class="m-actions"><button type="button" class="btn primary" data-act="close-modal">Close</button></div></div>`)).catch((e) => toast(e.message)),
  };
  const ALERT_CHANGE_ACTIONS = {
    'alert-prefs': (t) => {
      const box = $('#alertPrefs'), kinds = {};
      box.querySelectorAll('input[data-kind]').forEach((i) => { kinds[i.dataset.kind] = i.checked; });
      api('POST', '/api/alerts/prefs', { mode: box.querySelector('select[name=mode]').value, kinds }).then((r) => { toast('Alert settings saved'); box.innerHTML = alertPrefsHtml(r.prefs); }).catch((e) => { toast(e.message); loadAlertPrefs(); });
    },
    'slack-active': (t) => {
      const d = ALERT.dests.find((x) => x.id === t.dataset.id);
      api('POST', '/api/alerts/destinations', { id: d.id, name: d.name, events: d.events, min_severity: d.min_severity, active: t.checked }).then(() => { toast(t.checked ? 'Channel turned on' : 'Channel turned off'); loadAlertAdmin(); }).catch((e) => { toast(e.message); loadAlertAdmin(); });
    },
  };
  const ALERT_FORMS = {
    slack(f) {
      const fd = new FormData(f);
      api('POST', '/api/alerts/destinations', { id: f.dataset.id || undefined, name: fd.get('name'), url: fd.get('url') || undefined, events: fd.getAll('events'), min_severity: fd.get('min_severity'), active: true })
        .then(() => { closeModal(); toast(f.dataset.id ? 'Slack channel saved' : 'Slack channel added'); loadAlertAdmin(); }).catch((e) => toast(e.message));
    },
  };
