"""Cairn AI bulk runs: one Message Batches job per run, tracked on disk.

A bulk run (steward and up) plans its requests with `ai_features`, holds their worst-case cost against the monthly budget, sends them as one
batch at half the standard price, and then settles each result on its own: the real cost goes into `ai_calls` and the request row goes `done`
in the same transaction, which also releases that request's reservation. State is on disk (`ai_jobs`, `ai_job_requests`), so a restart picks
up where it left off. The scheduler thread calls `tick()` every 30 seconds; each open job is polled at most once every CAIRN_AI_POLL_SECONDS.

Prompts and answers are never stored: a request row holds only ids and the ref map needed to check an answer.

Python standard library only. The SDK is reached only through `ai.py`.
"""
import json
import sqlite3
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

import ai
import ai_features
import suggestions
from store import ROLE_LABEL, ROLES, new_id, now

JOB_STATES = ('submitting', 'running', 'canceling', 'collecting', 'done', 'failed', 'canceled', 'lost')
OPEN = ai.OPEN_JOB_STATES
COLLECT_PER_TICK = 500  # results settled per tick, so one tick never blocks the scheduler for long
FAIL_AFTER_EXPIRY_S = 6 * 3600  # still not ended this long after expires_at, and polls keep failing: give up
FAIL_AFTER_POLL_ERRORS = 10
NO_EXPIRY_DEADLINE_S = 25 * 3600  # a run with no expires_at is treated as expiring this long after it was created
SETTLE_ATTEMPTS = 3  # a result whose settling keeps raising is given up after this many tries in this process
SETTLE_FAILED_NOTE = 'Cairn could not process this result ({}); its worst-case cost has been counted.'
LOST_NOTE = 'Cairn stopped while sending this run; its worst-case cost has been counted.'
UNCERTAIN_NOTE = 'Anthropic may have received this run before the error ({}); its worst-case cost has been counted.'
_TICK_LOCK = threading.Lock()
_SETTLE_ERRORS = {}  # (job id, custom id) -> failed attempts to settle that result; only touched under _TICK_LOCK

poll_seconds, jobs_per_day, max_items = ai.poll_seconds, ai.jobs_per_day, ai.max_items


def _rank(acct):
    return ROLES.index(acct['role'])


def _iso_ts(s):
    """Seconds since the epoch for one of our ISO stamps (or the SDK's), or None."""
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError):
        return None


def _ago_stamp(seconds):
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


# ------------------------------------------------------------------ reading jobs
_SELECT = '''SELECT j.*, (SELECT COALESCE(SUM(r.est_usd), 0) FROM ai_job_requests r WHERE r.job_id = j.id AND r.state = 'pending') AS pending_usd
             FROM ai_jobs j'''


def _get(store, job_id):
    with store.db() as c:
        r = c.execute(_SELECT + ' WHERE j.id = ?', (job_id,)).fetchone()
    return dict(r) if r else None


def view(row, acct=None):
    """A job as the API shows it."""
    can = bool(acct) and row['status'] in ('running', 'canceling') and not row['cancel_requested'] and (row['created_by'] == acct['user_id'] or acct['role'] == 'admin')
    return {'id': row['id'], 'feature': row['feature'], 'featureLabel': ai.FEATURES[row['feature']]['label'], 'model': row['model'], 'status': row['status'],
            'createdAt': row['created_at'], 'createdBy': row['created_by'], 'scope': json.loads(row['scope'] or '{}'), 'items': row['items'],
            'requests': row['requests'], 'counts': json.loads(row['counts'] or '{}'), 'reservedUsd': round(float(row.get('pending_usd') or 0), 6),
            'costUsd': round(row['cost_usd'], 6), 'suggestions': row['suggestions'], 'invalid': row['invalid'], 'expiresAt': row['expires_at'],
            'endedAt': row['ended_at'], 'note': row['note'], 'canCancel': can}


def list_jobs(store, limit=20, acct=None):
    with store.db() as c:
        rows = [dict(r) for r in c.execute(_SELECT + ' ORDER BY j.created_at DESC, j.id DESC LIMIT ?', (max(1, min(100, int(limit))),))]
    return [view(r, acct) for r in rows]


# ------------------------------------------------------------------ starting a run
class _OverDailyLimit(Exception):
    pass


def _refuse(outcome, note, **extra):
    return 200, dict({'ok': False, 'outcome': outcome, 'note': note}, **extra)


def start(store, check, acct, feature, scope, dry_run=False):
    """Plan, price, reserve and send one bulk run. Returns (status, body). See docs/design/ai-phase1.md section 5.4."""
    if _rank(acct) < ROLES.index('steward'):
        return 403, {'error': 'Bulk runs need the Steward role or higher.'}
    if feature not in ai.FEATURES or not ai.FEATURES[feature].get('configurable'):
        return 400, {'error': f'Unknown AI feature “{str(feature)[:40]}”'}
    if not ai.FEATURES[feature].get('bulk'):
        return 400, {'error': f'“{feature}” can only be suggested one asset at a time'}
    eff = ai.effective(store)
    if not eff['enabled']:
        if ai._killed() or eff['mode'] == 'off':
            return _refuse('disabled', 'An admin has turned off Claude for this workspace.')
        return _refuse('unavailable', ai.NO_CREDENTIALS)
    if not eff['features'][feature]['enabled']:
        return _refuse('feature_disabled', 'An admin has turned off Claude for this feature.')
    client, reason = ai._get_client()
    if client is None:
        return _refuse('unavailable', reason)
    uid = acct['user_id']
    if ai._user_limit() > 0:
        with ai._LIMIT_LOCK:
            blocked = ai._limiter().blocked(uid)
        if blocked:
            return _refuse('rate_limited', 'You’ve used Claude a lot in the last hour. Try again later.')
    limit = jobs_per_day()
    today_sql = 'SELECT COUNT(*) FROM ai_jobs WHERE created_by = ? AND created_at >= ?'
    with store.db() as c:
        today = c.execute(today_sql, (uid, _ago_stamp(24 * 3600))).fetchone()[0]
        open_job = c.execute(f"SELECT created_by, created_at FROM ai_jobs WHERE feature = ? AND status IN ({','.join('?' * len(OPEN))})", (feature,) + OPEN).fetchone()
    per_day = lambda: _refuse('jobs_per_day', 'Bulk runs are turned off on this server.' if limit == 0 else f'You can start {limit} bulk runs a day; try again later.')
    if today >= limit:
        return per_day()
    if open_job:
        return _refuse('already_running', f'A run for this is already in progress (started by {open_job["created_by"]} at {open_job["created_at"]}).')
    try:
        plan = ai_features.plan_bulk(store, feature, scope, eff)
    except ValueError as e:
        return 400, {'error': str(e)}
    skipped = plan['skipped']
    if plan['items'] > max_items():
        return _refuse('too_many_items', f'That is {plan["items"]} assets and one run can take {max_items()}. Narrow the scope.', items=plan['items'], max=max_items(), skipped=skipped)
    reqs = plan['requests']
    if not plan['items'] or not reqs:
        return _refuse('nothing_to_do', plan.get('note') or 'Nothing in that scope needs this.', skipped=skipped)
    est_total = sum(r.prepared.est_usd for r in reqs)
    model = reqs[0].prepared.model
    samples = any(r.prepared.samples_included for r in reqs)
    cap = eff['monthlyCapUsd']
    if dry_run:
        u = ai.month_usage(store)
        return 200, {'ok': True, 'dryRun': True, 'items': plan['items'], 'requests': len(reqs), 'estimateUsd': round(est_total, 6),
                     'remainingUsd': round(max(0.0, cap - u['spentUsd'] - u['reservedUsd'] - u['jobsReservedUsd']), 6), 'skipped': skipped, 'model': model,
                     'samples': samples}
    if ai._user_limit() > 0:
        with ai._LIMIT_LOCK:
            ai._limiter().fail(uid)  # a bulk run counts as one call on the hourly limit
    job_id = new_id('jb')
    rows = [(f'{job_id}-{n}', r) for n, r in enumerate(reqs, 1)]

    def insert(c):
        # counted again here, in the reservation's transaction under the store lock, so runs started at the same moment can't pass it together
        if c.execute(today_sql, (uid, _ago_stamp(24 * 3600))).fetchone()[0] >= limit:
            raise _OverDailyLimit()
        c.execute('''INSERT INTO ai_jobs(id, created_at, created_by, created_email, feature, model, egress, scope, status, items, requests, reserved_usd)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                  (job_id, now(), uid, acct.get('email'), feature, model, 'samples' if samples else 'metadata', json.dumps(scope or {}), 'submitting',
                   plan['items'], len(reqs), est_total))
        for cid, r in rows:
            c.execute('INSERT INTO ai_job_requests(job_id, custom_id, asset_ids, refs, prompt_chars, est_usd, samples) VALUES(?,?,?,?,?,?,?)',
                      (job_id, cid, json.dumps(r.asset_ids), json.dumps(r.refs), r.prepared.prompt_chars, r.prepared.est_usd, int(r.prepared.samples_included)))
    try:
        fits = ai.reserve_job(store, est_total, cap, insert)
    except sqlite3.IntegrityError:
        return _refuse('already_running', 'A run for this is already in progress.')
    except _OverDailyLimit:
        return per_day()
    if not fits:
        ai._cap_notice(store, ai._month_bounds()[0])
        return _refuse('cap_reached', 'This month’s AI budget is used up, or this run could cost more than what is left.', estimateUsd=round(est_total, 6))
    remote_id, info, err = ai.batch_create(store, [{'custom_id': cid, 'params': r.prepared.params} for cid, r in rows])
    if err or not remote_id:
        if (info or {}).get('uncertain'):  # the batch may exist and be billed: charge the worst case, like recover()
            _settle_all_pending(store, _get(store, job_id), 'lost', 'failed', UNCERTAIN_NOTE.format(err), cost=True)
        else:
            _settle_all_pending(store, _get(store, job_id), 'not_sent', 'failed', err or 'The batch was not accepted', cost=False)
        store.audit(acct['email'], 'ai.job_failed', job_id, err or '')
        return _refuse('batch_error', err or 'The batch was not accepted')
    with store.lock, store.db() as c:
        c.execute('''UPDATE ai_jobs SET status = CASE WHEN cancel_requested = 1 THEN 'canceling' ELSE 'running' END, remote_id = ?, expires_at = ?, counts = ?
                     WHERE id = ? AND status = 'submitting' ''', (remote_id, info.get('expiresAt'), json.dumps(info.get('counts') or {}), job_id))
        cancelled = c.execute('SELECT cancel_requested FROM ai_jobs WHERE id = ?', (job_id,)).fetchone()[0]
    if cancelled:  # a reset or import landed while the batch was being sent
        ai.batch_cancel(store, remote_id)
    store.audit(acct['email'], 'ai.job_start', job_id, {'feature': feature, 'items': plan['items'], 'requests': len(reqs), 'estimateUsd': round(est_total, 6)})
    return 202, {'ok': True, 'job': view(_get(store, job_id), acct)}


# ------------------------------------------------------------------ settling
def _settle_all_pending(store, job, outcome, status, note, cost):
    """Settle every request still pending as `outcome`. `cost` True charges each one its worst-case estimate (we can't know what was
    billed), False charges nothing. Then the job gets `status` and `note`."""
    total = 0.0
    with store.lock, store.db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM ai_job_requests WHERE job_id = ? AND state = 'pending'", (job['id'],))]
        for r in rows:
            amount = r['est_usd'] if cost else 0.0
            call_id = ai._record(store, actor={'user_id': job['created_by'], 'email': job['created_email']}, feature=job['feature'], model=job['model'], served=None,
                                 egress='samples' if r['samples'] else 'metadata', usage=None, cost=amount, asset_ids=json.loads(r['asset_ids']), outcome=outcome,
                                 detail=note, duration_ms=None, prompt_chars=r['prompt_chars'], job_id=job['id'], c=c)
            _mark_done(c, job['id'], r['custom_id'], outcome, call_id)
            total += amount
        c.execute('UPDATE ai_jobs SET status = ?, note = ?, cost_usd = cost_usd + ?, ended_at = COALESCE(ended_at, ?) WHERE id = ?', (status, note, total, now(), job['id']))
    return total


def _mark_done(c, job_id, custom_id, outcome, call_id):
    """Settle one request row. Raises when it was not pending, so the whole transaction (its ai_calls row and any suggestions) rolls back:
    a request is settled once, whoever else got there first."""
    cur = c.execute("UPDATE ai_job_requests SET state = 'done', outcome = ?, call_id = ? WHERE job_id = ? AND custom_id = ? AND state = 'pending'",
                    (outcome, call_id, job_id, custom_id))
    if cur.rowcount != 1:
        raise sqlite3.IntegrityError(f'request {custom_id} is already settled')


def recover(store):
    """At start-up: runs still 'submitting' died between writing their rows and recording the remote id. Cairn can't find such a batch again,
    so each is charged at its worst case and marked lost."""
    with store.db() as c:
        jobs = [dict(r) for r in c.execute("SELECT * FROM ai_jobs WHERE status = 'submitting'")]
    for j in jobs:
        _settle_all_pending(store, j, 'lost', 'lost', LOST_NOTE, cost=True)
        store.audit('system', 'ai.job_lost', j['id'], {'feature': j['feature']})
    return len(jobs)


def _fail(store, job, note):
    _settle_all_pending(store, job, 'lost', 'failed', note, cost=True)
    store.audit('system', 'ai.job_failed', job['id'], note)


def _kill_reason(job, eff):
    if not eff['enabled']:
        return 'Claude was turned off'
    if not eff['features'][job['feature']]['enabled']:
        return 'This feature was turned off'
    if job['egress'] == 'samples' and eff['egress'] == 'metadata':
        return 'Sample values may no longer be sent to Claude'
    return None


def _deadline(job):
    """When the run expires: Anthropic's expires_at, or, when that was never recorded, 25 hours after the run was created (a batch
    expires after 24), so every run can reach the give-up path."""
    exp = _iso_ts(job['expires_at'])
    if exp is None:
        made = _iso_ts(job['created_at'])
        exp = made + NO_EXPIRY_DEADLINE_S if made is not None else 0.0  # no usable stamp at all: already past its deadline
    return exp


def _poll_failed(store, job, err, now_ts):
    errors = job['poll_errors'] + 1
    exp = _deadline(job)
    if exp is not None and now_ts > exp + FAIL_AFTER_EXPIRY_S and errors >= FAIL_AFTER_POLL_ERRORS:
        _fail(store, job, f'Cairn could not reach Anthropic about this run after it expired: {err}')
        return
    with store.lock, store.db() as c:
        c.execute('UPDATE ai_jobs SET poll_errors = ?, note = ?, last_polled_at = ? WHERE id = ?', (errors, err, now(), job['id']))


def _step(store, job, eff, now_fn, force=False):
    if job['status'] == 'running' and not job['cancel_requested']:
        why = _kill_reason(job, eff)
        if why:
            err = ai.batch_cancel(store, job['remote_id'])
            with store.lock, store.db() as c:
                if err:
                    c.execute('UPDATE ai_jobs SET note = ? WHERE id = ?', (f'{why}, but the run could not be canceled yet: {err}', job['id']))
                else:
                    c.execute("UPDATE ai_jobs SET cancel_requested = 1, status = 'canceling', note = ? WHERE id = ? AND status = 'running'",
                              (why + ', so the run was canceled', job['id']))
            if not err:
                store.audit('system', 'ai.job_cancel', job['id'], why)
            job = _get(store, job['id'])
    if job['status'] in ('running', 'canceling'):
        last = _iso_ts(job['last_polled_at']) if job['last_polled_at'] else None
        if not force and last is not None and now_fn() - last < poll_seconds():
            return
        info, err = ai.batch_retrieve(store, job['remote_id'])
        if err:
            _poll_failed(store, job, err, now_fn())
            return
        with store.lock, store.db() as c:
            if info['status'] == 'ended':
                c.execute("UPDATE ai_jobs SET status = 'collecting', ended_at = ?, counts = ?, last_polled_at = ?, poll_errors = 0 WHERE id = ?",
                          (info.get('endedAt') or now(), json.dumps(info['counts']), now(), job['id']))
            else:
                c.execute('UPDATE ai_jobs SET counts = ?, last_polled_at = ?, poll_errors = 0 WHERE id = ?', (json.dumps(info['counts']), now(), job['id']))
        if info['status'] != 'ended':
            return
        job = _get(store, job['id'])
    if job['status'] == 'collecting':
        collect(store, job, now_fn)


def tick(store, now_fn=time.time):
    """Called by the scheduler every 30 seconds. Never raises."""
    try:
        with _TICK_LOCK:
            eff = ai.effective(store)
            with store.db() as c:
                jobs = [dict(r) for r in c.execute("SELECT * FROM ai_jobs WHERE status IN ('running','canceling','collecting') ORDER BY created_at")]
            for j in jobs:
                try:
                    _step(store, j, eff, now_fn)
                except Exception:  # noqa: BLE001 - one bad job must not stop the others
                    traceback.print_exc()
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def poll_one(store, job_id, now_fn=time.time):
    """Admin 'check now': the same work as tick, for one job, ignoring the poll interval."""
    with _TICK_LOCK:
        job = _get(store, job_id)
        if job and job['status'] in ('running', 'canceling', 'collecting'):
            try:
                _step(store, job, ai.effective(store), now_fn, force=True)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        return _get(store, job_id)


def collect(store, job, now_fn=time.time):
    """Settle the results of an ended batch, each in its own transaction."""
    ws = suggestions._load(store)
    with store.db() as c:
        pending = {r['custom_id']: dict(r) for r in c.execute("SELECT * FROM ai_job_requests WHERE job_id = ? AND state = 'pending'", (job['id'],))}
    settled, exhausted = 0, True
    try:
        for res in ai.batch_results(store, job['remote_id']):
            row = pending.get(res.get('custom_id'))
            if row is None:
                continue  # not this job's, or already settled
            if settled >= COLLECT_PER_TICK:
                exhausted = False
                break
            try:
                _settle_result(store, job, row, res, ws)
            except Exception as e:  # noqa: BLE001 - one result that can't be settled must not hold the run (and its budget) forever
                traceback.print_exc()
                if not _settle_failed(store, job, row, res, e):
                    exhausted = False  # tried again next tick; the others are settled meanwhile, so N bad results give up in SETTLE_ATTEMPTS ticks, not N times that
                    continue
            pending.pop(row['custom_id'])
            settled += 1
    except ai.BatchError as e:
        _poll_failed(store, _get(store, job['id']), str(e), now_fn())
        store.flush_hooks()
        return
    store.flush_hooks()
    if exhausted and pending:  # in no result line: expected never to happen
        _settle_all_pending(store, _get(store, job['id']), 'lost', 'collecting', 'Some requests had no result; their worst-case cost has been counted.', cost=True)
        pending = {}
    if exhausted and not pending:
        _finish(store, _get(store, job['id']))


def _settle_result(store, job, row, res, ws):
    msg, typ = res.get('message'), res.get('type')
    with store.lock, store.db() as c:
        usage, served, cost, data, detail = None, None, 0.0, None, res.get('error_type')
        if typ == 'succeeded' and msg is not None:
            outcome, _text, data, note = ai.read_response(msg, ai_features.SCHEMAS[job['feature']])
            served, cost = ai._served_cost(job['model'], msg, batch=True, ttl='1h')
            usage = getattr(msg, 'usage', None)
            detail = note
        else:
            outcome = typ if typ in ('errored', 'canceled', 'expired') else 'errored'
        call_id = ai._record(store, actor={'user_id': job['created_by'], 'email': job['created_email']}, feature=job['feature'], model=job['model'], served=served,
                             egress='samples' if row['samples'] else 'metadata', usage=usage, cost=cost, asset_ids=json.loads(row['asset_ids']), outcome=outcome,
                             detail=detail, duration_ms=None, prompt_chars=row['prompt_chars'], job_id=job['id'], c=c)
        made = invalid = 0
        # read now, inside this transaction: a reset or import may have set it after this tick took its copy of the job
        discard = c.execute('SELECT discard FROM ai_jobs WHERE id = ?', (job['id'],)).fetchone()[0]
        if outcome == 'ok' and not discard:
            made, invalid = ai_features.apply_output(store, job['feature'], data, json.loads(row['refs']), json.loads(row['asset_ids']), model=served or job['model'],
                                                     call_id=call_id, created_by=job['created_by'], c=c, ws=ws)
        _mark_done(c, job['id'], row['custom_id'], outcome, call_id)
        c.execute('UPDATE ai_jobs SET suggestions = suggestions + ?, invalid = invalid + ?, cost_usd = cost_usd + ? WHERE id = ?', (made, invalid, cost, job['id']))


def _settle_failed(store, job, row, res, err):
    """Settling this result raised. Count the failure; after SETTLE_ATTEMPTS, settle the request as 'errored' on its own: no suggestions,
    charged its worst-case estimate when Anthropic says it succeeded (it was billed, and we can't read what for), nothing otherwise.
    That releases its reservation and lets the run finish. Returns True when the request is no longer pending."""
    key = (job['id'], row['custom_id'])
    _SETTLE_ERRORS[key] = _SETTLE_ERRORS.get(key, 0) + 1
    if _SETTLE_ERRORS[key] < SETTLE_ATTEMPTS:
        return False
    note = SETTLE_FAILED_NOTE.format(type(err).__name__) if res.get('type') == 'succeeded' else f'Cairn could not process this result ({type(err).__name__}).'
    amount = row['est_usd'] if res.get('type') == 'succeeded' else 0.0
    with store.lock, store.db() as c:
        if c.execute("SELECT 1 FROM ai_job_requests WHERE job_id = ? AND custom_id = ? AND state = 'pending'", (job['id'], row['custom_id'])).fetchone() is None:
            _SETTLE_ERRORS.pop(key, None)
            return True  # settled after all, by whoever got there first
        call_id = ai._record(store, actor={'user_id': job['created_by'], 'email': job['created_email']}, feature=job['feature'], model=job['model'], served=None,
                             egress='samples' if row['samples'] else 'metadata', usage=None, cost=amount, asset_ids=json.loads(row['asset_ids']), outcome='errored',
                             detail=note, duration_ms=None, prompt_chars=row['prompt_chars'], job_id=job['id'], c=c)
        _mark_done(c, job['id'], row['custom_id'], 'errored', call_id)
        c.execute('UPDATE ai_jobs SET cost_usd = cost_usd + ? WHERE id = ?', (amount, job['id']))
    _SETTLE_ERRORS.pop(key, None)
    store.audit('system', 'ai.job_settle_failed', job['id'], {'request': row['custom_id'], 'error': type(err).__name__})
    return True


def _finish(store, job):
    status = 'canceled' if job['cancel_requested'] else 'done'
    with store.lock, store.db() as c:
        c.execute('UPDATE ai_jobs SET status = ?, ended_at = COALESCE(ended_at, ?) WHERE id = ?', (status, now(), job['id']))
    j = _get(store, job['id'])
    store.audit('system', 'ai.job_done', job['id'], {'suggestions': j['suggestions'], 'invalid': j['invalid'], 'costUsd': round(j['cost_usd'], 6),
                                                    'counts': json.loads(j['counts'] or '{}'), 'status': status})


# ------------------------------------------------------------------ cancelling
def cancel(store, acct, job_id, reason='canceled by a person'):
    job = _get(store, job_id)
    if job is None:
        return 404, {'error': 'No run with that id'}
    if job['created_by'] != acct['user_id'] and acct['role'] != 'admin':
        return 403, {'error': 'Only the person who started a run, or an admin, can cancel it.'}
    if job['status'] not in ('running', 'canceling'):
        return 409, {'error': 'This run is not in progress.' if job['status'] not in OPEN else 'This run can’t be canceled right now. Try again in a moment.'}
    err = ai.batch_cancel(store, job['remote_id'])
    if err:
        return 502, {'error': err}
    with store.lock, store.db() as c:
        # only while it is still in flight: the scheduler may have moved it on (or finished it) during the call above
        moved = c.execute("UPDATE ai_jobs SET cancel_requested = 1, status = 'canceling', note = ? WHERE id = ? AND status IN ('running', 'canceling')",
                          (reason, job_id)).rowcount
    if not moved:
        return 409, {'error': 'This run finished before it could be canceled.'}
    store.audit(acct['email'], 'ai.job_cancel', job_id, reason)
    return 200, {'job': view(_get(store, job_id), acct)}


def discard_open(store, reason):
    """In one transaction, mark every open run discard, so no result settled from now on makes a suggestion. Returns those runs, for
    cancel_remote(). Makes no network call, so a caller may hold the store lock around it."""
    marks = f"({','.join('?' * len(OPEN))})"
    with store.lock, store.db() as c:
        jobs = [dict(r) for r in c.execute(f'SELECT * FROM ai_jobs WHERE status IN {marks}', OPEN)]
        c.execute(f"""UPDATE ai_jobs SET cancel_requested = 1, discard = 1, note = ?,
                      status = CASE WHEN status = 'running' THEN 'canceling' ELSE status END WHERE status IN {marks}""", (f'Canceled: {reason}',) + OPEN)
    return jobs


def cancel_remote(store, jobs, reason):
    """Ask Anthropic to cancel the runs discard_open() marked, and audit each."""
    for j in jobs:
        if j['remote_id'] and j['status'] in ('running', 'canceling'):
            ai.batch_cancel(store, j['remote_id'])
        store.audit('system', 'ai.job_cancel', j['id'], reason)
    return len(jobs)


def cancel_all(store, reason):
    """Reset and import: mark every open run discard, so results are settled for cost but make no suggestions; only then ask Anthropic to
    cancel them."""
    return cancel_remote(store, discard_open(store, reason), reason)


# ------------------------------------------------------------------ routes
def handle(store, check, acct, verb, parts, q, data):
    """/api/ai/jobs*, steward and up. Returns (status, body)."""
    if _rank(acct) < ROLES.index('steward'):
        return 403, {'error': 'Bulk runs need the Steward role or higher.'}
    route = (verb, tuple(['id'] + list(parts[1:]) if parts else []))
    if route == ('POST', ()):
        if not isinstance(data, dict) or not isinstance(data.get('feature'), str):
            return 400, {'error': 'Send the feature'}
        scope = data.get('scope', {})
        if scope is None:
            scope = {}
        if not isinstance(scope, dict) or ('dryRun' in data and not isinstance(data['dryRun'], bool)):
            return 400, {'error': 'scope must be an object and dryRun true or false'}
        return start(store, check, acct, data['feature'], scope, bool(data.get('dryRun')))
    if route == ('GET', ()):
        try:
            limit = max(1, min(100, int(q['limit']))) if q.get('limit') not in (None, '') else 20
        except ValueError:
            return 400, {'error': '“limit” must be a whole number'}
        return 200, {'jobs': list_jobs(store, limit, acct)}
    if route == ('GET', ('id',)):
        job = _get(store, parts[0])
        return (200, {'job': view(job, acct)}) if job else (404, {'error': 'No run with that id'})
    if route == ('POST', ('id', 'cancel')):
        return cancel(store, acct, parts[0])
    if route == ('POST', ('id', 'poll')):
        if acct['role'] != 'admin':
            return 403, {'error': f'This needs the Admin role. You are signed in as {ROLE_LABEL[acct["role"]]}.'}
        if _get(store, parts[0]) is None:
            return 404, {'error': 'No run with that id'}
        return 200, {'job': view(poll_one(store, parts[0]), acct)}
    return 404, {'error': 'Unknown AI route'}
