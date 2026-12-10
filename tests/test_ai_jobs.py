"""AI bulk runs: the Message Batches lifecycle, spend reservation, settling, restarts, kill switches and who may start what. All offline, through the fake client."""
import json
import os
import re
import sqlite3
import threading
import time
import unittest
from unittest import mock

import helpers
from helpers import APIConnectionError, FakeResponse, FakeUsage, fake_ai, json_answer, run_ticks, sent_text
from fixtures_ai import GRACE, MARCUS, PRIYA, TOM, AiBase, classify_answer

import ai  # noqa: E402
import ai_features as F  # noqa: E402
import ai_jobs  # noqa: E402
import server  # noqa: E402
import store as store_mod  # noqa: E402
from store import Store  # noqa: E402

CHECK = server.permission_error


def classify_all(labels=('Financial',), model='claude-haiku-5-5', **kw):
    def answer(params):
        refs = re.findall(r'"ref": "(c\d+)"', params['messages'][0]['content'])
        return classify_answer(*[dict({'ref': r, 'labels': list(labels)}, **kw) for r in refs], model=model)
    return answer


class JobBase(AiBase):
    def start(self, acct=MARCUS, feature='classify', scope=None, dry=False):
        return ai_jobs.start(self.store, CHECK, acct, feature, scope if scope is not None else {}, dry)

    def job(self, jid):
        with self.store.db() as c:
            return dict(c.execute('SELECT * FROM ai_jobs WHERE id=?', (jid,)).fetchone())

    def reqs(self, jid):
        with self.store.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM ai_job_requests WHERE job_id=? ORDER BY custom_id', (jid,))]

    def go(self, fake, **kw):
        """Start a classify run and return (job id, remote id)."""
        code, body = self.start(**kw)
        self.assertEqual(code, 202, body)
        jid = body['job']['id']
        return jid, self.job(jid)['remote_id']

    def finish(self, fake, remote, answer=None, **kw):
        fake.end_batch(remote, answer or classify_all(), **kw)


class Governance(JobBase):
    def test_viewer_and_editor_cannot_start_bulk_runs(self):
        for acct in (GRACE, TOM):
            for dry in (False, True):
                with self.subTest(role=acct['role'], dry=dry), fake_ai() as fake:
                    code, body = ai_jobs.handle(self.store, CHECK, acct, 'POST', [], {}, {'feature': 'classify', 'scope': {}, 'dryRun': dry})
                    self.assertEqual(code, 403)
                    self.assertEqual(fake.batch_calls, [])

    def test_jobs_list_needs_steward(self):
        for acct in (GRACE, TOM):
            self.assertEqual(ai_jobs.handle(self.store, CHECK, acct, 'GET', [], {}, {})[0], 403)
        self.assertEqual(ai_jobs.handle(self.store, CHECK, MARCUS, 'GET', [], {}, {})[0], 200)

    def test_only_creator_or_admin_cancels(self):
        with fake_ai():
            jid, _ = self.go(None)
            other = dict(MARCUS, user_id='u3', email='elena@harbor.example', id='ac_elena')
            self.assertEqual(ai_jobs.cancel(self.store, other, jid)[0], 403)
            self.assertEqual(ai_jobs.handle(self.store, CHECK, TOM, 'POST', [jid, 'cancel'], {}, {})[0], 403)
            self.assertEqual(ai_jobs.cancel(self.store, MARCUS, 'jb_nope')[0], 404)
            code, body = ai_jobs.cancel(self.store, PRIYA, jid)
            self.assertEqual((code, body['job']['status']), (200, 'canceling'))
            self.assertEqual(ai_jobs.handle(self.store, CHECK, MARCUS, 'POST', [jid, 'poll'], {}, {})[0], 403)  # poll is admin only

    def test_cancel_a_finished_job_is_409(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote)
            run_ticks(self.store)
            self.assertEqual(ai_jobs.cancel(self.store, MARCUS, jid)[0], 409)

    def test_global_off_blocks_bulk_start(self):
        with mock.patch.dict(os.environ, {'CAIRN_AI': 'off'}), fake_ai() as fake:
            code, body = self.start()
        self.assertEqual((code, body['outcome']), (200, 'disabled'))
        self.assertEqual(fake.batch_calls, [])
        self.settings(enabled='auto')
        self.enable(classify=False)
        with fake_ai() as fake:
            self.assertEqual(self.start()[1]['outcome'], 'feature_disabled')
        self.assertEqual(self.start()[1]['outcome'], 'unavailable')  # no client at all

    def test_one_open_job_per_feature(self):
        with fake_ai():
            self.go(None)
            code, body = self.start()
            self.assertEqual((code, body['outcome']), (200, 'already_running'))
            self.assertEqual(self.start(feature='describe')[0], 200)  # another feature is fine (it may have nothing to do)

    def test_concurrent_starts_make_one_job(self):
        out, barrier = [], threading.Barrier(8)

        def worker():
            barrier.wait()
            out.append(self.start()[0])
        with fake_ai() as fake:
            ts = [threading.Thread(target=worker) for _ in range(8)]
            [t.start() for t in ts]
            [t.join() for t in ts]
        self.assertEqual(sorted(out), [200] * 7 + [202])
        self.assertEqual(len([c for c in fake.batch_calls if c[0] == 'create']), 1)

    def test_jobs_per_day_limit_survives_restart(self):
        with mock.patch.dict(os.environ, {'CAIRN_AI_JOBS_PER_DAY': '1'}), fake_ai():
            jid, _ = self.go(None)
            with self.store.db() as c:
                c.execute("UPDATE ai_jobs SET status='done' WHERE id=?", (jid,))
            self.assertEqual(self.start()[1]['outcome'], 'jobs_per_day')
            again = Store(self.store.path)
            code, body = ai_jobs.start(again, CHECK, MARCUS, 'classify', {})
            self.assertEqual(body['outcome'], 'jobs_per_day')
            self.assertFalse(ai.public_status(self.store)['bulk'] is False)  # still on at 1 a day
        with mock.patch.dict(os.environ, {'CAIRN_AI_JOBS_PER_DAY': '0'}), fake_ai():
            self.assertFalse(ai.public_status(self.store)['bulk'])

    def test_bulk_start_counts_one_hourly_call_and_dry_run_does_not(self):
        with mock.patch.dict(os.environ, {'CAIRN_AI_USER_LIMIT': '1'}), fake_ai():
            self.assertTrue(self.start(dry=True)[1]['dryRun'])
            self.assertTrue(self.start(dry=True)[1]['dryRun'])
            self.go(None)
            self.assertEqual(self.start(feature='describe')[1]['outcome'], 'rate_limited')

    def test_too_many_items_is_refused_with_the_count(self):
        with mock.patch.dict(os.environ, {'CAIRN_AI_JOB_MAX_ITEMS': '2'}), fake_ai() as fake:
            code, body = self.start()
        self.assertEqual((code, body['outcome']), (200, 'too_many_items'))
        self.assertGreater(body['items'], 2)
        self.assertEqual(fake.batch_calls, [])

    def test_dry_run_reports_items_and_estimate_without_side_effects(self):
        with fake_ai() as fake:
            code, body = self.start(dry=True)
        self.assertEqual(code, 200)
        self.assertTrue(body['ok'] and body['dryRun'])
        self.assertGreaterEqual(body['items'], 3)
        self.assertGreater(body['estimateUsd'], 0)
        self.assertEqual(body['model'], 'claude-haiku-5-5')
        self.assertFalse(body['samples'])
        self.assertEqual(fake.batch_calls, [])
        with self.store.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM ai_jobs').fetchone()[0], 0)

    def test_bad_scopes_are_400(self):
        with fake_ai():
            for scope in ({'domain': 'nope'}, {'domain': 'a', 'connection': 'b'}, {'assetIds': []}, {'assetIds': ['nope']}, {'colour': 1}, {'connection': 'nope'}):
                with self.subTest(scope=scope):
                    self.assertEqual(self.start(scope=scope)[0], 400)

    def test_scope_by_asset_ids(self):
        with fake_ai():
            code, body = self.start(scope={'assetIds': ['c_cid', 'c_dob', 'tb_cust']}, dry=True)
        self.assertEqual((body['items'], body['skipped']['type']), (2, 1))

    def test_nothing_to_do(self):
        with fake_ai():
            self.assertEqual(self.start(feature='describe')[1]['outcome'], 'nothing_to_do')  # everything in the demo has a description

    def test_bulk_skips_assets_with_pending_suggestions(self):
        from tests_support import mk
        mk(self.store, 'c_dob', 'classifications', 'PII')
        with fake_ai():
            body = self.start(scope={'assetIds': ['c_dob', 'c_cid']}, dry=True)[1]
        self.assertEqual((body['items'], body['skipped']['pending']), (1, 1))

    def test_job_view_shape(self):
        with fake_ai():
            body = self.start()[1]['job']
        self.assertEqual(set(body), {'id', 'feature', 'featureLabel', 'model', 'status', 'createdAt', 'createdBy', 'scope', 'items', 'requests', 'counts',
                                     'reservedUsd', 'costUsd', 'suggestions', 'invalid', 'expiresAt', 'endedAt', 'note', 'canCancel'})
        self.assertTrue(body['canCancel'] and body['reservedUsd'] > 0)
        self.assertEqual(ai_jobs.handle(self.store, CHECK, MARCUS, 'GET', [body['id']], {}, {})[1]['job']['id'], body['id'])


class Spend(JobBase):
    def test_bulk_start_refused_when_estimate_exceeds_cap(self):
        self.settings(monthlyCapUsd=0.0000001)
        with fake_ai() as fake:
            code, body = self.start()
        self.assertEqual(body['outcome'], 'cap_reached')
        self.assertEqual(fake.batch_calls, [])
        with self.store.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM ai_jobs').fetchone()[0], 0)

    def test_pending_job_requests_count_against_sync_calls(self):
        with fake_ai() as fake:
            jid, _ = self.go(fake)
            held = ai.month_usage(self.store)['jobsReservedUsd']
            self.assertGreater(held, 0)
            self.settings(monthlyCapUsd=held + 0.0001)  # room for the job, none for anything else
            r = ai.complete(self.store, feature='ask', actor=None, system='x', messages=[{'role': 'user', 'content': 'hi'}])
        self.assertEqual(r.outcome, 'cap_reached')

    def test_job_reservation_survives_restart(self):
        with fake_ai() as fake:
            self.go(fake)
            before = ai.month_usage(self.store)['jobsReservedUsd']
            again = Store(self.store.path)
            self.assertEqual(ai.month_usage(again)['jobsReservedUsd'], before)
            self.settings(monthlyCapUsd=before + 0.0001)
            self.assertEqual(ai.complete(again, feature='ask', actor=None, system='x', messages=[{'role': 'user', 'content': 'hi'}]).outcome, 'cap_reached')

    def test_settled_request_cannot_settle_again(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote)
            run_ticks(self.store)
        with self.store.db() as c:
            with self.assertRaises(sqlite3.DatabaseError):
                c.execute("UPDATE ai_job_requests SET outcome='x'")

    def test_collect_is_idempotent(self):
        with fake_ai(delay=0) as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote, classify_all(), )
            run_ticks(self.store)
            n, cost = len(self.calls()), self.job(jid)['cost_usd']
            ai_jobs.collect(self.store, self.job(jid))
            ai_jobs.collect(self.store, self.job(jid))
        self.assertEqual(len(self.calls()), n)
        self.assertEqual(self.job(jid)['cost_usd'], cost)
        self.assertEqual(n, len(self.reqs(jid)))

    def test_collect_resumes_after_a_crash(self):
        real = F.apply_output
        n = {'i': 0}

        def flaky(*a, **kw):
            n['i'] += 1
            if n['i'] == 3:
                raise RuntimeError('boom')
            return real(*a, **kw)
        with fake_ai() as fake, mock.patch.object(F, 'apply_output', flaky), mock.patch('traceback.print_exc'):
            with mock.patch.object(F, 'CLASSIFY_CHUNK', 1):
                jid, remote = self.go(fake)
            self.assertGreater(len(self.reqs(jid)), 4)
            self.finish(fake, remote)
            run_ticks(self.store)
            pending = [r for r in self.reqs(jid) if r['state'] != 'done']
            self.assertEqual(len(pending), 1, 'the one that failed rolled back and waits for the next tick; the others were settled')
            self.assertEqual(self.job(jid)['status'], 'collecting')
            run_ticks(self.store)
        self.assertEqual(self.job(jid)['status'], 'done')
        self.assertTrue(all(r['state'] == 'done' for r in self.reqs(jid)))
        self.assertEqual(len(self.calls()), len(self.reqs(jid)))

    def test_recover_marks_submitting_jobs_lost_at_worst_case(self):
        with fake_ai() as fake:
            plan = F.plan_bulk(self.store, 'classify', {}, ai.effective(self.store))
        est = [r.prepared.est_usd for r in plan['requests']]

        def insert(c):
            c.execute("INSERT INTO ai_jobs(id,created_at,created_by,feature,model,status,items,requests,reserved_usd) VALUES('jb_x',?,?,?,?,?,?,?,?)",
                      (store_mod.now(), 'u2', 'classify', 'claude-haiku-5-5', 'submitting', 1, len(est), sum(est)))
            for n, e in enumerate(est):
                c.execute("INSERT INTO ai_job_requests(job_id,custom_id,asset_ids,refs,prompt_chars,est_usd) VALUES('jb_x',?,?,?,?,?)", (f'jb_x-{n}', '[]', '{}', 1, e))
        self.assertTrue(ai.reserve_job(self.store, sum(est), 25, insert))
        self.assertEqual(ai_jobs.recover(self.store), 1)
        job = self.job('jb_x')
        self.assertEqual(job['status'], 'lost')
        self.assertAlmostEqual(job['cost_usd'], sum(est), places=6)
        self.assertEqual(self.audited('ai.job_lost')[0]['target'], 'jb_x')
        self.assertEqual(ai.month_usage(self.store)['jobsReservedUsd'], 0)
        self.assertAlmostEqual(ai.month_usage(self.store)['spentUsd'], sum(est), places=5)

    def test_batch_create_failure_releases_reservation(self):
        with fake_ai() as fake:
            fake.create_raises = helpers.APIStatusError(400, 'bad request')  # a refusal: surely no batch was made
            code, body = self.start()
        self.assertEqual((code, body['outcome']), (200, 'batch_error'))
        job = self.job(next(iter({r['job_id'] for r in self._all_requests()})))
        self.assertEqual((job['status'], job['cost_usd']), ('failed', 0))
        self.assertTrue(all(r['outcome'] == 'not_sent' for r in self._all_requests()))
        self.assertEqual(ai.month_usage(self.store)['jobsReservedUsd'], 0)
        self.assertEqual(ai.month_usage(self.store)['spentUsd'], 0)
        self.assertTrue(self.audited('ai.job_failed'))

    def _all_requests(self):
        with self.store.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM ai_job_requests')]

    def test_estimate_is_at_least_the_real_cost(self):
        self.enable(rules=True)
        eff = ai.effective(self.store)
        for f, ids in (('classify', ['c_cid', 'c_dob']), ('describe', ['c_cid', 'tb_cust']), ('glossary', ['c_cid']), ('rules', ['c_cid', 'tb_fact'])):
            for batch in (False, True):
                for r in F.build_requests(self.store, f, ids, eff, batch=batch):
                    p = r.prepared
                    n = p.prompt_chars // 2  # the worst case: every input token written to the cache
                    real = ai.cost_usd(p.model, FakeUsage(0, p.params['max_tokens'], cache_creation_input_tokens=n, cache_1h=n if batch else None,
                                                          cache_5m=None if batch else n), batch=batch)
                    with self.subTest(f=f, batch=batch):
                        self.assertGreaterEqual(p.est_usd, real)

    def test_errored_expired_canceled_cost_nothing(self):
        for word in ('errored', 'expired', 'canceled'):
            with self.subTest(word), fake_ai() as fake:
                self.setUp()
                jid, remote = self.go(fake)
                self.finish(fake, remote, word)
                run_ticks(self.store)
                job = self.job(jid)
                self.assertEqual((job['cost_usd'], job['suggestions']), (0, 0))
                self.assertTrue(all(r['outcome'] == word for r in self.reqs(jid)))
                self.assertEqual(job['status'], 'done')
                self.assertEqual(ai.month_usage(self.store)['spentUsd'], 0)


class Lifecycle(JobBase):
    def test_job_runs_end_to_end_offline(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            run_ticks(self.store)
            self.assertEqual(self.job(jid)['status'], 'running')
            self.finish(fake, remote, classify_all(labels=['Financial'], usage=None) if False else classify_all())
            run_ticks(self.store)
        job = self.job(jid)
        self.assertEqual(job['status'], 'done')
        self.assertGreater(job['suggestions'], 0)
        self.assertEqual(len(self.suggs()), job['suggestions'])
        self.assertTrue(all(s['created_by'] == 'u2' and s['call_id'] for s in self.suggs()))
        self.assertEqual({r['job_id'] for r in self.calls()}, {jid})
        self.assertAlmostEqual(sum(r['cost_usd'] for r in self.calls()), job['cost_usd'], places=6)
        batch_price = (100 * 0.10 + 50 * 0.50) / 1e6 / 2
        self.assertAlmostEqual(self.calls()[0]['cost_usd'], batch_price, places=6)
        self.assertEqual([a['target'] for a in self.audited('ai.job_start')], [jid])
        self.assertEqual([a['target'] for a in self.audited('ai.job_done')], [jid])
        self.assertEqual(ai.month_usage(self.store)['jobsReservedUsd'], 0)

    def test_results_matched_by_custom_id_not_order(self):
        with fake_ai() as fake, mock.patch.object(F, 'CLASSIFY_CHUNK', 3):
            jid, remote = self.go(fake)
            self.finish(fake, remote)  # the fake returns results in reverse order
            run_ticks(self.store)
        names = {s['asset_id'] for s in self.suggs()}
        self.assertTrue(names)
        for r in self.reqs(jid):
            self.assertEqual(r['outcome'], 'ok')
        # every suggestion is about an asset of the request whose answer made it
        with self.store.db() as c:
            for row in c.execute('SELECT s.asset_id, r.asset_ids FROM suggestions s JOIN ai_job_requests r ON r.call_id = s.call_id'):
                self.assertIn(row['asset_id'], json.loads(row['asset_ids']))

    def test_poll_respects_interval(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            ai_jobs.tick(self.store)
            ai_jobs.tick(self.store)
            self.assertEqual(len([c for c in fake.batch_calls if c[0] == 'retrieve']), 1)
            ai_jobs.tick(self.store, now_fn=lambda: time.time() + 120)
            self.assertEqual(len([c for c in fake.batch_calls if c[0] == 'retrieve']), 2)

    def test_poll_errors_then_fail_after_expiry(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            fake.retrieve_raises = APIConnectionError('down')
            run_ticks(self.store)
            self.assertEqual((self.job(jid)['status'], self.job(jid)['poll_errors']), ('running', 1))
            with self.store.db() as c:
                c.execute("UPDATE ai_jobs SET poll_errors=9, expires_at='2020-01-01T00:00:00+00:00' WHERE id=?", (jid,))
            run_ticks(self.store)
        job = self.job(jid)
        self.assertEqual(job['status'], 'failed')
        self.assertAlmostEqual(job['cost_usd'], sum(r['est_usd'] for r in self.reqs(jid)), places=6)
        self.assertTrue(all(r['outcome'] == 'lost' for r in self.reqs(jid)))
        self.assertTrue(self.audited('ai.job_failed'))

    def test_cancel_then_partial_results_are_settled(self):
        with fake_ai() as fake, mock.patch.object(F, 'CLASSIFY_CHUNK', 2):
            jid, remote = self.go(fake)
            self.assertEqual(ai_jobs.cancel(self.store, MARCUS, jid)[0], 200)
            self.assertIn(('cancel', remote), fake.batch_calls)
            self.finish(fake, remote, classify_all(), answered=2)
            run_ticks(self.store)
        job = self.job(jid)
        outcomes = [r['outcome'] for r in self.reqs(jid)]
        self.assertEqual((job['status'], outcomes.count('ok'), outcomes.count('canceled')), ('canceled', 2, len(outcomes) - 2))
        self.assertGreater(job['suggestions'], 0)

    def test_kill_switch_cancels_running_jobs(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            with mock.patch.dict(os.environ, {'CAIRN_AI': 'off'}):
                run_ticks(self.store)
            self.assertIn(('cancel', remote), fake.batch_calls)
        job = self.job(jid)
        self.assertEqual((job['status'], job['cancel_requested']), ('canceling', 1))
        self.assertEqual([a['actor'] for a in self.audited('ai.job_cancel')], ['system'])

    def test_feature_off_cancels_its_job(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.enable(classify=False)
            run_ticks(self.store)
            self.assertIn(('cancel', remote), fake.batch_calls)
            self.finish(fake, remote, classify_all(), answered=1)
            run_ticks(self.store)
        self.assertEqual(self.job(jid)['status'], 'canceled')

    def test_egress_lowered_cancels_a_job_that_sent_samples(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            with self.store.db() as c:
                c.execute("UPDATE ai_jobs SET egress='samples' WHERE id=?", (jid,))
            run_ticks(self.store)  # egress is still metadata: that is lower than what the job sent
            self.assertIn(('cancel', remote), fake.batch_calls)

    def test_reset_discards_job_results(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.assertEqual(ai_jobs.cancel_all(self.store, 'the workspace was replaced'), 1)
            self.assertIn(('cancel', remote), fake.batch_calls)
            self.finish(fake, remote)
            run_ticks(self.store)
        job = self.job(jid)
        self.assertEqual((job['status'], job['suggestions'], job['discard']), ('canceled', 0, 1))
        self.assertEqual(self.suggs(), [])
        self.assertGreater(job['cost_usd'], 0)  # results were paid for, so they are settled

    def test_batch_requests_never_carry_fallbacks_or_stream(self):
        self.enable(rules=True)
        with fake_ai() as fake:
            self.go(fake)
            self.patch('c_odate', description='')
            ai_jobs.cancel_all(self.store, 'x')
            fake.batch_calls.clear()
            run_ticks(self.store)
        eff = ai.effective(self.store)
        for f in ('classify', 'describe', 'glossary'):
            for r in F.build_requests(self.store, f, ['c_cid', 'c_odate'], eff, batch=True):
                for k in ('fallbacks', 'betas', 'stream', 'speed', 'thinking', 'tools', 'tool_choice', 'temperature'):
                    self.assertNotIn(k, r.prepared.params)

    def test_batch_requests_use_one_hour_cache_and_valid_custom_ids(self):
        with fake_ai() as fake:
            jid, _ = self.go(fake)
        reqs = [c[1] for c in fake.batch_calls if c[0] == 'create'][0]
        for r in reqs:
            self.assertRegex(r['custom_id'], r'^[a-zA-Z0-9_-]{1,64}$')
            self.assertTrue(r['custom_id'].startswith(jid + '-'))
            for k in ('fallbacks', 'betas', 'stream', 'speed', 'thinking', 'tools', 'tool_choice', 'temperature'):
                self.assertNotIn(k, r['params'])
            self.assertEqual(r['params']['system'][-1]['cache_control'], {'type': 'ephemeral', 'ttl': '1h'})
            self.assertGreaterEqual(r['params']['max_tokens'], 1)

    def test_refused_batch_item_makes_no_suggestion(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote, FakeResponse('', stop_reason='refusal', model='claude-haiku-5-5'))
            run_ticks(self.store)
        self.assertEqual(self.suggs(), [])
        self.assertTrue(all(r['outcome'] == 'refused' for r in self.reqs(jid)))
        self.assertGreater(self.job(jid)['cost_usd'], 0)

    def test_invalid_json_in_a_batch_item_makes_no_suggestion(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote, FakeResponse('nope', model='claude-haiku-5-5'))
            run_ticks(self.store)
        self.assertEqual(self.suggs(), [])
        self.assertTrue(all(r['outcome'] == 'invalid_output' for r in self.reqs(jid)))

    def test_ai_jobs_and_requests_cannot_be_deleted(self):
        with fake_ai():
            self.go(None)
        with self.store.db() as c:
            for table in ('ai_jobs', 'ai_job_requests'):
                with self.assertRaises(sqlite3.DatabaseError):
                    c.execute(f'DELETE FROM {table}')

    def test_schema_migrates_a_phase0_database(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(__import__('shutil').rmtree, d, True)
        path = os.path.join(d, 'cairn.db')
        phase0 = store_mod.SCHEMA[:store_mod.SCHEMA.index('CREATE TABLE IF NOT EXISTS ai_jobs')]
        con = sqlite3.connect(path)
        con.executescript(phase0)
        con.execute("INSERT INTO ai_calls(at, actor, feature, model, outcome, cost_usd) VALUES('2026-01-01T00:00:00.000Z','u1','ask','claude-opus-5-5','ok',0.5)")
        con.commit()
        con.close()
        s = Store(path)
        Store(path)  # and again: idempotent
        with s.db() as c:
            self.assertIn('job_id', {r[1] for r in c.execute('PRAGMA table_info(ai_calls)')})
            row = c.execute('SELECT * FROM ai_calls').fetchone()
            self.assertEqual((row['cost_usd'], row['job_id']), (0.5, None))
            with self.assertRaises(sqlite3.DatabaseError):
                c.execute('UPDATE ai_calls SET cost_usd=0')
            c.execute('SELECT 1 FROM ai_jobs')

    def test_poll_now_is_admin_and_works(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote)
            code, body = ai_jobs.handle(self.store, CHECK, PRIYA, 'POST', [jid, 'poll'], {}, {})
        self.assertEqual((code, body['job']['status']), (200, 'done'))


class FollowUps(JobBase):
    """Low-severity follow-ups from the Phase 0 and Phase 1 security reviews."""

    def test_a_result_that_keeps_failing_to_settle_is_given_up_and_releases_its_budget(self):
        with fake_ai() as fake, mock.patch.object(F, 'CLASSIFY_CHUNK', 2):
            jid, remote = self.go(fake)
            n = len(self.reqs(jid))
            self.assertGreater(n, 1)
            self.finish(fake, remote)
            bad = self.reqs(jid)[0]['custom_id']
            real = ai_jobs._settle_result

            def settle(store, job, row, res, ws):
                if row['custom_id'] == bad:
                    raise RuntimeError('boom')
                return real(store, job, row, res, ws)
            with mock.patch.object(ai_jobs, '_settle_result', settle), mock.patch('traceback.print_exc'):
                for attempt in range(1, ai_jobs.SETTLE_ATTEMPTS):
                    run_ticks(self.store)
                    self.assertEqual(self.job(jid)['status'], 'collecting', f'still retrying after {attempt} failed attempt(s)')
                    self.assertEqual([r['state'] for r in self.reqs(jid) if r['custom_id'] == bad], ['pending'])
                self.assertGreater(ai.month_usage(self.store)['jobsReservedUsd'], 0)
                run_ticks(self.store)
        job = self.job(jid)
        self.assertEqual(job['status'], 'done')
        row = next(r for r in self.reqs(jid) if r['custom_id'] == bad)
        self.assertEqual((row['state'], row['outcome']), ('done', 'errored'))
        call = next(c for c in self.calls() if c['id'] == row['call_id'])
        self.assertEqual((call['outcome'], call['job_id']), ('errored', jid))
        self.assertAlmostEqual(call['cost_usd'], row['est_usd'], places=9)  # it succeeded at Anthropic, so it was billed: the worst case is counted
        self.assertEqual(ai.month_usage(self.store)['jobsReservedUsd'], 0)
        self.assertEqual(sum(1 for r in self.reqs(jid) if r['outcome'] == 'ok'), n - 1)
        self.assertTrue(self.audited('ai.job_settle_failed'))

    def test_many_results_that_fail_to_settle_are_given_up_together(self):
        # each tick tries every result, so a run whose results all fail is given up after SETTLE_ATTEMPTS ticks, not that many per result
        with fake_ai() as fake, mock.patch.object(F, 'CLASSIFY_CHUNK', 1):
            jid, remote = self.go(fake)
            self.assertGreater(len(self.reqs(jid)), 2)
            self.finish(fake, remote)

            def settle(*a):
                raise RuntimeError('boom')
            with mock.patch.object(ai_jobs, '_settle_result', settle), mock.patch('traceback.print_exc'):
                run_ticks(self.store, ai_jobs.SETTLE_ATTEMPTS)
        self.assertEqual(self.job(jid)['status'], 'done')
        self.assertEqual({(r['state'], r['outcome']) for r in self.reqs(jid)}, {('done', 'errored')})
        self.assertEqual(ai.month_usage(self.store)['jobsReservedUsd'], 0)

    def test_a_run_without_an_expiry_still_reaches_the_give_up_path(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            fake.retrieve_raises = APIConnectionError('down')
            with self.store.db() as c:
                c.execute("UPDATE ai_jobs SET poll_errors=9, expires_at=NULL, created_at='2026-01-01T00:00:00.000Z' WHERE id=?", (jid,))
            run_ticks(self.store)
            self.assertEqual(self.job(jid)['status'], 'failed')
            self.assertEqual(ai.month_usage(self.store)['jobsReservedUsd'], 0)
            jid2, _ = self.go(fake)
            with self.store.db() as c:  # created an hour ago: within the 25-hour fallback, so it keeps trying
                c.execute("UPDATE ai_jobs SET poll_errors=9, expires_at=NULL, created_at=? WHERE id=?", (ai_jobs._ago_stamp(3600), jid2))
            run_ticks(self.store)
            self.assertEqual(self.job(jid2)['status'], 'running')

    def test_daily_run_limit_holds_under_concurrent_starts(self):
        features = ('classify', 'describe', 'glossary')
        self.patch('c_dob', description='')
        with fake_ai():
            for f in features:  # each has something to do, so only the daily limit can stop it
                self.assertTrue(self.start(feature=f, dry=True)[1].get('ok'), f)
        out, barrier = [], threading.Barrier(len(features))
        real = F.plan_bulk

        def slow_plan(*a, **k):
            time.sleep(0.2)  # every start passes the early check before any of them reserves
            return real(*a, **k)

        def worker(f):
            barrier.wait()
            out.append(self.start(feature=f))
        with mock.patch.dict(os.environ, {'CAIRN_AI_JOBS_PER_DAY': '1'}), mock.patch.object(F, 'plan_bulk', slow_plan), fake_ai():
            ts = [threading.Thread(target=worker, args=(f,)) for f in features]
            [t.start() for t in ts]
            [t.join() for t in ts]
        self.assertEqual(sorted(code for code, _ in out), [200, 200, 202])
        self.assertEqual(sorted(b.get('outcome', 'started') for _, b in out), ['jobs_per_day', 'jobs_per_day', 'started'])
        with self.store.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM ai_jobs').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()


class ReviewFixes(JobBase):
    """Bugs found in review of the Phase 1 implementation; each test failed before its fix."""

    def test_uncertain_create_failure_charges_the_worst_case(self):
        # A timeout (or dropped connection, or 5xx) may come after Anthropic accepted the batch, which is then billed. Charging nothing
        # would let spend pass the cap; charge the worst case instead, as recover() does for a run interrupted while being sent.
        for exc in (helpers.APITimeoutError('slow'), APIConnectionError('reset'), helpers.APIStatusError(503, 'unavailable')):
            with self.subTest(type(exc).__name__), fake_ai() as fake:
                self.setUp()
                fake.create_raises = exc
                code, body = self.start()
                self.assertEqual((code, body['outcome']), (200, 'batch_error'))
                with self.store.db() as c:
                    jid = c.execute('SELECT id FROM ai_jobs').fetchone()[0]
                reqs = self.reqs(jid)
                est = sum(r['est_usd'] for r in reqs)
                self.assertGreater(est, 0)
                self.assertTrue(all(r['outcome'] == 'lost' for r in reqs))
                job = self.job(jid)
                self.assertEqual(job['status'], 'failed')
                self.assertAlmostEqual(job['cost_usd'], est, places=6)
                u = ai.month_usage(self.store)
                self.assertEqual(u['jobsReservedUsd'], 0)
                self.assertAlmostEqual(u['spentUsd'], est, places=5)

    def test_batch_create_turns_off_sdk_retries(self):
        # a retried create after a timeout can make a second batch that is billed but never tracked
        seen = []
        with fake_ai() as fake:
            fake.with_options = lambda **kw: (seen.append(kw), fake)[1]
            self.assertEqual(self.start()[0], 202)
        self.assertEqual(seen, [{'max_retries': 0}])

    def test_cancel_racing_the_scheduler_does_not_reopen_a_finished_job(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote)
            real = ai.batch_cancel

            def slow_cancel(store, rid):  # the scheduler collects and finishes the run while the cancel call is out
                run_ticks(self.store)
                return real(store, rid)
            with mock.patch.object(ai, 'batch_cancel', slow_cancel):
                code, body = ai_jobs.cancel(self.store, MARCUS, jid)
        self.assertEqual(code, 409, body)
        job = self.job(jid)
        self.assertEqual((job['status'], job['cancel_requested']), ('done', 0))
        self.assertTrue(job['suggestions'] > 0)

    def test_reset_while_collecting_makes_no_suggestions(self):
        # collect() works from a copy of the job taken when the tick began; a reset or import that lands mid-collection must still stop
        # every later result from making suggestions
        real = ai_jobs._settle_result
        fired = []

        def reset_first(store, job, row, res, ws):
            if not fired:
                fired.append(ai_jobs.cancel_all(store, 'the workspace was replaced'))
            return real(store, job, row, res, ws)
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote)
            with mock.patch.object(ai_jobs, '_settle_result', reset_first):
                run_ticks(self.store)
        self.assertEqual(fired, [1])
        job = self.job(jid)
        self.assertEqual((job['status'], job['discard'], job['suggestions']), ('canceled', 1, 0))
        self.assertEqual(self.suggs(), [])
        self.assertGreater(job['cost_usd'], 0)

    def test_a_request_is_settled_once_even_when_settled_twice(self):
        with fake_ai() as fake:
            jid, remote = self.go(fake)
            self.finish(fake, remote)
            job = self.job(jid)
            res = next(iter(ai.batch_results(self.store, remote)))
            row = next(r for r in self.reqs(jid) if r['custom_id'] == res['custom_id'])
            ws = ai_jobs.suggestions._load(self.store)
            ai_jobs._settle_result(self.store, job, row, res, ws)
            after_one = (len(self.calls()), len(self.suggs()), self.job(jid)['cost_usd'], self.job(jid)['suggestions'])
            with self.assertRaises(sqlite3.IntegrityError):
                ai_jobs._settle_result(self.store, job, row, res, ws)
        self.assertEqual((len(self.calls()), len(self.suggs()), self.job(jid)['cost_usd'], self.job(jid)['suggestions']), after_one)

    def test_sync_reservation_reads_spend_and_held_runs_in_one_snapshot(self):
        # A result settling between "spent this month" and "held by open runs" moves its cost from the second figure to the first. Read
        # in two statements, it is seen in neither and the cap can be passed. Here every held request settles between the two reads.
        with fake_ai() as fake:
            jid, _ = self.go(fake)
        held = ai.month_usage(self.store)['jobsReservedUsd']
        cap = held + 0.0005
        real_db, state = self.store.db, {'armed': True}
        store = self.store

        class Conn:
            def __init__(self, c):
                self.c = c

            def execute(self, *a):
                cur = self.c.execute(*a)
                if state['armed']:
                    state['armed'] = False
                    ai_jobs._settle_all_pending(store, self_job(), 'lost', 'failed', 'settled mid-read', cost=True)
                return cur

            def __getattr__(self, k):
                return getattr(self.c, k)

        def self_job():
            with real_db() as c:
                return dict(c.execute('SELECT * FROM ai_jobs WHERE id=?', (jid,)).fetchone())

        from contextlib import contextmanager

        @contextmanager
        def racy_db():
            with real_db() as c:
                yield Conn(c) if state['armed'] else c
        with mock.patch.object(self.store, 'db', racy_db):
            tok = ai._reserve(self.store, 0.001, cap)
        self.assertFalse(state['armed'])
        self.assertIsNone(tok, 'a settle between two reads let a call past the cap')
