"""Data access requests: who may ask, decide, provision and revoke; expiry; the default workflow; the API; Ask Cairn."""
import os
import shutil
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from helpers import Client, bootstrapped_server
from test_alerts import Mock
import access  # noqa: E402
import server  # noqa: E402
from store import Store  # noqa: E402

HOOKS = {'CAIRN_ALERT_TEST_HOOKS': '1', 'CAIRN_ALLOW_LOCAL_WEBHOOKS': '1'}
PURPOSE = 'Monthly revenue reconciliation for the finance close'


def uid(p):
    return f'{p}_{uuid.uuid4().hex[:6]}'


def iso(**kw):
    return (datetime.now(timezone.utc) + timedelta(**kw)).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def run_for(steps, requester, step=None, wf='wf_access'):
    """The approval run the app starts with a request: a copy of the workflow's steps."""
    return {'id': uid('run'), 'wf': wf, 'name': 'Data access', 'trigger': 'access', 'step': step or 0, 'steps': steps, 'onReject': '', 'startedAt': iso(), 'by': requester, 'history': []}


def request(requester, asset='tb_fact', steps=None, **kw):
    acc = {'id': uid('ax'), 'assetId': asset, 'requester': requester, 'purpose': PURPOSE, 'level': 'Read', 'durationDays': 30, 'status': 'Pending',
           'createdAt': iso(), 'decidedAt': None, 'decidedBy': None, 'expiresAt': None, 'provisioned': False, 'provisionedBy': None,
           'provisionedAt': None, 'workflow': run_for(steps, requester) if steps else None, 'lastWorkflow': None, 'note': ''}
    return dict(acc, **kw)


def step_task(acc, assignee, step=0, **kw):
    run = acc.get('workflow') or {}
    return dict({'id': uid('tk'), 'type': 'Access', 'title': 'Access request', 'assetId': acc['assetId'], 'accessId': acc['id'],
                 'assignee': assignee, 'status': 'Open', 'createdAt': iso(), 'createdBy': acc['requester'], 'run': run.get('id'), 'wfStep': step, 'wfName': 'Data access', 'note': ''}, **kw)


def approved(acc, by, **kw):
    return dict(acc, **dict({'status': 'Approved', 'decidedAt': iso(), 'decidedBy': by, 'expiresAt': iso(days=30), 'workflow': None}, **kw))


USERS = {'grace': 'u5', 'tom': 'u4', 'marcus': 'u2', 'sam': 'u6', 'priya': 'u1', 'elena': 'u3'}
# who the demo workflow offers each asset's first step to when Grace (a viewer) asks: the owning team's members, or the owner
FIRST_STEP = {'tb_fact': 'u2', 'tb_mart': 'u2', 'c_net': 'u2', 'tb_cust': 'u3', 'tb_ord': 'u3', 'tb_items': 'u3', 'tb_dimc': 'u3', 'rp_churn': 'u3',
              'tb_stgo': 'u1', 'tb_stgc': 'u1', 'p_pii': 'u6'}


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class Access(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = bootstrapped_server(env=HOOKS)
        cls.admin = Client(cls.srv)
        cls.admin.login('priya')
        cls.users = {}

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def client(self, who):
        if who not in self.users:
            c = Client(self.srv)
            self.assertEqual(c.login(who), 200)
            self.users[who] = c
        return self.users[who]

    def sync(self, who, changes, base=None):
        return self.client(who).call('POST', '/api/sync', {'changes': changes, 'baseRevs': base or {}})

    def ws(self, who='priya'):
        return self.client(who).call('GET', '/api/workspace')[1]['workspace']

    def item(self, aid, who='priya'):
        return next((x for x in self.ws(who)['access'] if x['id'] == aid), None)

    def steps(self, asset='tb_fact'):
        w = self.ws()
        wf = next(x for x in w['workflows'] if x['trigger'] == 'access' and x.get('active'))
        return wf['steps']

    def new(self, requester='grace', asset='tb_fact', **kw):
        return request(USERS[requester], asset, steps=self.steps(), **kw)

    def make(self, requester='grace', approver=None, asset='tb_fact', **kw):
        """A pending request with its first step assigned to `approver`, created the way the browser does it."""
        acc = self.new(requester, asset, **kw)
        task = step_task(acc, USERS[approver] if approver else FIRST_STEP[asset])
        st, r = self.sync(requester, {'access': {'upsert': [acc]}, 'tasks': {'upsert': [task]}})
        self.assertEqual(st, 200, r)
        return acc, task

    def sensitive_asset(self, **kw):
        """A fresh table holding personal data, owned by Finance Data, so the privacy step of the workflow applies to it."""
        a = dict(id=uid('as'), name='fin.payroll', type='Table', domainId='dm_edw', status='Candidate', description='', owner='u4', steward=None, classifications=['PII'], attrs={},
                 tier=None, certified=None, reviewers=[], followers=[], votes={'up': [], 'down': []}, versions=[], version=0.1, comments=[], createdAt=iso(), updatedAt=iso(), ownerTeam='tm_fin')
        a.update(kw)
        self.assertEqual(self.sync('tom', {'assets': {'upsert': [a]}})[0], 200)
        return a['id']

    # ---- asking
    def test_viewer_creates_own_pending_request_and_its_tasks(self):
        acc, task = self.make('grace')
        self.assertEqual(self.item(acc['id'])['status'], 'Pending')
        self.assertTrue(any(t['id'] == task['id'] for t in self.ws()['tasks']))

    def test_cannot_ask_for_someone_else_or_be_pre_approved(self):
        steps = self.steps()
        bad = {'someone else': request('u4', steps=steps), 'pre-approved': request('u5', steps=steps, status='Approved', decidedBy='u5', decidedAt=iso()),
               'provisioned': request('u5', steps=steps, provisioned=True), 'with an end date': request('u5', steps=steps, expiresAt=iso(days=5)),
               'short purpose': request('u5', steps=steps, purpose='because'), 'odd level': request('u5', steps=steps, level='Write'), 'odd duration': request('u5', steps=steps, durationDays=45),
               'boolean duration': request('u5', steps=steps, durationDays=False), 'huge purpose': request('u5', steps=steps, purpose='x' * 2001),
               'huge note': request('u5', steps=steps, note='x' * 2001), 'no such asset': request('u5', asset='nope', steps=steps), 'no run': request('u5'),
               'a run someone else wrote': request('u5', steps=[{'id': 's1', 'name': 'Me', 'assignee': 'user:u5', 'mode': 'any'}])}
        for name, acc in bad.items():
            with self.subTest(name):
                self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}})[0], 403)

    def test_viewer_cannot_create_access_tasks_for_other_peoples_requests(self):
        acc = self.new('tom')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u2')]}})[0], 200)
        self.assertEqual(self.sync('grace', {'tasks': {'upsert': [step_task(acc, 'u5')]}})[0], 403)

    def test_requester_cannot_route_their_own_request_to_themselves(self):
        acc = self.new('grace')
        st, r = self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u5')]}})
        self.assertEqual(st, 403)
        self.assertIn('can’t be given', r['error'])
        acc = self.new('tom')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u4')]}})[0], 403)

    def test_a_request_cannot_be_edited_into_something_else(self):
        acc, _ = self.make('grace')
        self.assertEqual(self.sync('grace', {'access': {'upsert': [dict(acc, level='Read and export')]}})[0], 403)
        self.assertEqual(self.sync('grace', {'access': {'upsert': [dict(acc, requester='u4')]}})[0], 403)

    # ---- routing is checked on the server (H1)
    def test_a_task_can_only_go_to_someone_the_workflow_offers_the_step_to(self):
        acc = self.new('grace')  # tb_fact belongs to Finance Data: Marcus and Grace, and Grace is the requester
        for who in ('u4', 'u6', 'u3', 'u1', 'u5', 'nobody'):
            with self.subTest(who):
                self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, who)]}})[0], 403)
        self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u2')]}})[0], 200)

    def test_an_editor_cannot_make_himself_the_approver(self):
        acc, _ = self.make('grace')
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [step_task(acc, 'u4')]}})[0], 403, 'no blanket rule lets an editor create access tasks')
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [step_task(acc, 'u2')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'access': {'upsert': [approved(acc, 'u4')]}})[0], 403)
        self.assertEqual(self.item(acc['id'])['status'], 'Pending')

    def test_a_forged_task_for_a_step_that_does_not_exist_is_refused(self):
        acc = self.new('grace')
        self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u2', step=5)]}})[0], 403)
        self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u2', run='run_forged')]}})[0], 403)

    def test_the_requester_alone_on_the_route_gets_the_owner_or_a_steward(self):
        mine = self.sensitive_asset(ownerTeam=None, owner='u4', classifications=[])  # Tom owns it and nobody else is on the route
        acc = self.new('tom', mine)
        self.assertEqual(self.sync('tom', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u4')]}})[0], 403)
        self.assertEqual(self.sync('tom', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u5')]}})[0], 403, 'a viewer is not a steward')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u2')]}})[0], 200)

    def test_without_an_access_workflow_the_owner_decides(self):
        w = next(x for x in self.ws()['workflows'] if x['trigger'] == 'access')
        in_force = w['steps']
        self.assertEqual(self.sync('priya', {'workflows': {'upsert': [dict(w, active=False)]}})[0], 200)
        try:
            builtin = [{'id': 's1', 'name': 'Owner approval', 'assignee': 'owner', 'mode': 'any', 'dueDays': 2}]
            acc = request('u5', 'tb_fact', steps=builtin)  # the owner is Tom
            self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u2')]}})[0], 403)
            self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, 'u4')]}})[0], 200)
            self.assertEqual(self.sync('grace', {'access': {'upsert': [request('u5', 'tb_fact', steps=in_force)]}})[0], 403, 'the workflow it claims is not the one in force')
        finally:
            self.assertEqual(self.sync('priya', {'workflows': {'upsert': [w]}})[0], 200)

    # ---- only the last step approves (H2)
    def test_an_earlier_step_holder_can_advance_or_deny_but_not_approve(self):
        asset = self.sensitive_asset()  # personal data: owner-team approval, then the Privacy Office
        acc, first = self.make('tom', 'marcus', asset=asset)
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2')]}, 'tasks': {'upsert': [dict(first, status='Done')]}})[0], 403)
        st, r = self.sync('marcus', {'access': {'upsert': [dict(acc, status='Denied', decidedAt=iso(), decidedBy='u2', workflow=None)]}, 'tasks': {'upsert': [dict(first, status='Done')]}})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.item(acc['id'])['status'], 'Denied')

    def test_a_request_for_personal_data_goes_through_the_privacy_step(self):
        asset = self.sensitive_asset()
        acc, first = self.make('tom', 'grace', asset=asset)  # Grace is a viewer on Finance Data
        second = step_task(acc, 'u6', step=1)
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [second]}})[0], 403, 'only the holder of step one opens step two')
        self.assertEqual(self.sync('grace', {'tasks': {'upsert': [step_task(acc, 'u4', step=1)]}})[0], 403, 'and only for someone the privacy step offers it to')
        st, r = self.sync('grace', {'tasks': {'upsert': [dict(first, status='Done', resolution='Approved'), second]}, 'access': {'upsert': [dict(acc, workflow=dict(acc['workflow'], step=1))]}})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.sync('grace', {'access': {'upsert': [approved(acc, 'u5')]}})[0], 403)
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2')]}})[0], 403)
        st, r = self.sync('sam', {'access': {'upsert': [approved(acc, 'u6')]}, 'tasks': {'upsert': [dict(second, status='Done', resolution='Approved')]}})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.item(acc['id'])['status'], 'Approved')

    def test_the_first_step_alone_decides_when_there_is_no_personal_data(self):
        acc, first = self.make('grace')
        self.assertFalse(self.item(acc['id'])['workflow']['steps'][1].get('onlyIfSensitive') is None)
        st, r = self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2')]}, 'tasks': {'upsert': [dict(first, status='Done')]}})
        self.assertEqual(st, 200, r)

    def test_the_request_cannot_change_the_steps_it_runs(self):
        acc, first = self.make('grace')
        short = dict(acc['workflow'], steps=[dict(acc['workflow']['steps'][0], assignee='user:u2')])
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [dict(acc, workflow=short)]}})[0], 403)

    # ---- tasks keep their identity (H3)
    def test_a_task_cannot_be_moved_to_another_request_or_step(self):
        mine, mine_task = self.make('tom', 'marcus')
        hers, _ = self.make('grace')
        for field, value in (('accessId', hers['id']), ('assetId', 'tb_mart'), ('run', 'run_x'), ('wfStep', 1), ('type', 'Approval'), ('assignee', 'u4')):
            with self.subTest(field):
                st, r = self.sync('grace', {'tasks': {'upsert': [dict(mine_task, **{field: value}, status='Done')]}})
                self.assertEqual(st, 403, r)
                st, r = self.sync('marcus', {'tasks': {'upsert': [dict(mine_task, **{field: value})]}})
                self.assertEqual(st, 403, r)
        self.assertEqual(next(t for t in self.ws()['tasks'] if t['id'] == mine_task['id'])['status'], 'Open')

    def test_the_requester_cannot_reassign_or_close_the_tasks_of_a_live_request(self):
        acc, task = self.make('grace')
        self.assertEqual(self.sync('grace', {'tasks': {'upsert': [dict(task, assignee='u5')]}})[0], 403)
        self.assertEqual(self.sync('grace', {'tasks': {'upsert': [dict(task, status='Done', resolution='Cancelled')]}})[0], 403, 'closing is only for withdrawing')
        self.assertEqual(self.sync('grace', {'access': {'upsert': [approved(acc, 'u5')]}})[0], 403)

    def test_an_editor_cannot_close_someone_elses_access_task(self):
        acc, task = self.make('grace')
        self.assertEqual(self.sync('tom', {'tasks': {'upsert': [dict(task, status='Done', resolution='Rejected')]}})[0], 403)

    # ---- deciding
    def test_someone_without_the_task_cannot_approve(self):
        acc, _ = self.make('grace')
        for who in ('tom', 'grace', 'elena', 'sam'):
            with self.subTest(who):
                st, r = self.sync(who, {'access': {'upsert': [approved(acc, USERS[who])]}})
                self.assertEqual(st, 403, r)

    def test_task_holder_approves_and_the_decision_is_recorded_in_their_name(self):
        acc, task = self.make('grace')
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [approved(acc, 'u1')]}})[0], 403, 'cannot record a decision as somebody else')
        st, r = self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2')]}, 'tasks': {'upsert': [dict(task, status='Done', resolution='Approved')]}})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.item(acc['id'])['status'], 'Approved')

    def test_admin_may_decide_without_a_task_and_denial_works_the_same_way(self):
        acc, _ = self.make('grace')
        st, r = self.sync('priya', {'access': {'upsert': [dict(acc, status='Denied', decidedAt=iso(), decidedBy='u1')]}})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.item(acc['id'])['status'], 'Denied')

    def test_a_decided_request_cannot_be_decided_again(self):
        acc, task = self.make('grace')
        self.sync('marcus', {'access': {'upsert': [dict(acc, status='Denied', decidedAt=iso(), decidedBy='u2')]}})
        self.assertEqual(self.sync('priya', {'access': {'upsert': [approved(acc, 'u1')]}})[0], 403)

    def test_access_cannot_be_granted_for_longer_than_asked(self):
        acc, _ = self.make('grace')
        st, r = self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2', expiresAt=iso(days=400))]}})
        self.assertEqual(st, 403, r)
        st, r = self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2', expiresAt=None)]}})
        self.assertEqual(st, 403, r)

    def test_a_little_clock_skew_is_allowed(self):
        acc, _ = self.make('grace')
        st, r = self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2', expiresAt=iso(days=31, hours=12))]}})
        self.assertEqual(st, 200, r)

    def test_a_viewer_on_the_owning_team_can_hold_a_step_but_not_edit_assets(self):
        acc, _ = self.make('tom', 'grace')
        a = next(x for x in self.ws()['assets'] if x['id'] == 'tb_fact')
        self.assertEqual(self.sync('grace', {'assets': {'upsert': [dict(a, certified=None, status='Deprecated')]}})[0], 403)

    # ---- withdrawing
    def test_requester_withdraws_a_pending_request_and_others_cannot(self):
        acc, task = self.make('grace')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [dict(acc, status='Withdrawn')]}})[0], 403)
        st, r = self.sync('grace', {'access': {'upsert': [dict(acc, status='Withdrawn', workflow=None)]}, 'tasks': {'upsert': [dict(task, status='Done', resolution='Cancelled')]}})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.item(acc['id'])['status'], 'Withdrawn')

    def test_requester_cannot_withdraw_something_already_approved(self):
        acc, _ = self.make('grace')
        self.sync('priya', {'access': {'upsert': [approved(acc, 'u1')]}})
        self.assertEqual(self.sync('grace', {'access': {'upsert': [dict(acc, status='Withdrawn')]}})[0], 403)

    # ---- provisioning and revoking
    def grant(self, requester='grace', asset='tb_fact'):
        acc = self.new(requester, asset)
        first = FIRST_STEP[asset] if requester == 'grace' else 'u2'
        self.assertEqual(self.sync(requester, {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, first)]}})[0], 200)
        grant = approved(acc, 'u1')
        self.assertEqual(self.sync('priya', {'access': {'upsert': [grant]}})[0], 200)
        return grant

    def test_owner_marks_provisioned_and_revokes_others_cannot(self):
        g = self.grant('grace', 'tb_fact')  # Tom (editor) owns analytics.fact_sales
        done = dict(g, provisioned=True, provisionedBy='u4', provisionedAt=iso())
        self.assertEqual(self.sync('grace', {'access': {'upsert': [dict(g, provisioned=True, provisionedBy='u5', provisionedAt=iso())]}})[0], 403)
        self.assertEqual(self.sync('tom', {'access': {'upsert': [dict(done, provisionedBy='u1')]}})[0], 403, 'recorded in your own name')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [dict(done, note='rewritten')]}})[0], 403, 'provisioning cannot also rewrite the note')
        st, r = self.sync('tom', {'access': {'upsert': [done]}})
        self.assertEqual(st, 200, r)
        self.assertTrue(self.item(g['id'])['provisioned'])
        revoked = dict(done, status='Revoked', revokedAt=iso(), revokedBy='u4', revokeReason='Project ended')
        self.assertEqual(self.sync('grace', {'access': {'upsert': [revoked]}})[0], 403, 'a viewer cannot revoke, not even their own access')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [dict(revoked, revokedBy='u1')]}})[0], 403, 'revoking is recorded in your own name')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [revoked]}})[0], 200)
        self.assertEqual(self.item(g['id'])['status'], 'Revoked')

    def test_an_editor_who_does_not_own_the_asset_cannot_provision(self):
        g = self.grant('grace', 'rp_churn')  # owned by Elena
        done = dict(g, provisioned=True, provisionedBy='u4', provisionedAt=iso())
        self.assertEqual(self.sync('tom', {'access': {'upsert': [done]}})[0], 403)
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [dict(done, provisionedBy='u2')]}})[0], 200, 'stewards can')

    def test_an_editor_cannot_become_the_owner_and_provision_in_one_batch(self):
        g = self.grant('grace', 'rp_churn')  # owned by Elena
        asset = next(x for x in self.ws()['assets'] if x['id'] == 'rp_churn')
        st, r = self.sync('tom', {'assets': {'upsert': [dict(asset, owner='u4', steward='u4')]}, 'access': {'upsert': [dict(g, provisioned=True, provisionedBy='u4', provisionedAt=iso())]}})
        self.assertEqual(st, 403, r)
        self.sync('priya', {'assets': {'upsert': [asset]}})

    def test_an_owning_team_lead_can_provision(self):
        g = self.grant('tom', 'c_net')  # owned by Tom; team Finance Data, led by Marcus (a steward by role)
        a = next(x for x in self.ws()['assets'] if x['id'] == 'c_net')
        self.assertEqual(a['ownerTeam'], 'tm_fin')
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [dict(g, provisioned=True, provisionedBy='u2', provisionedAt=iso())]}})[0], 200)

    def test_only_the_server_marks_access_expired(self):
        g = self.grant('grace', 'tb_mart')
        self.assertEqual(self.sync('priya', {'access': {'upsert': [dict(g, status='Expired')]}})[0], 403)

    def test_a_deleted_asset_ends_its_grants_but_keeps_the_records(self):
        asset = self.sensitive_asset(classifications=[], ownerTeam=None, owner='u2')
        acc = self.new('grace', asset)
        g_task = step_task(acc, 'u2')
        self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [g_task]}})[0], 200)
        granted = approved(acc, 'u2')
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [granted]}, 'tasks': {'upsert': [dict(g_task, status='Done')]}})[0], 200)
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [dict(granted, provisioned=True, provisionedBy='u2', provisionedAt=iso())]}})[0], 200)
        waiting = self.new('tom', asset)
        w_task = step_task(waiting, 'u2')
        self.assertEqual(self.sync('tom', {'access': {'upsert': [waiting]}, 'tasks': {'upsert': [w_task]}})[0], 200)
        done = self.item(granted['id'])
        ended = dict(done, status='Revoked', revokedAt=iso(), revokedBy='u2', revokeReason='Asset deleted')
        gone = {'assets': {'delete': [asset]}, 'tasks': {'delete': [w_task['id']]},
                'access': {'upsert': [ended, dict(waiting, status='Withdrawn', workflow=None, decidedAt=iso())]}}
        self.assertEqual(self.sync('tom', gone)[0], 403, 'an editor cannot delete assets or end other people’s access')
        self.assertEqual(self.sync('marcus', {'access': {'upsert': [dict(waiting, status='Withdrawn', workflow=None, decidedAt=iso())]}})[0], 403, 'withdrawing for someone else needs the asset to go')
        st, r = self.sync('marcus', gone)
        self.assertEqual(st, 200, r)
        self.assertEqual((self.item(granted['id'])['status'], self.item(waiting['id'])['status']), ('Revoked', 'Withdrawn'))
        st, r = self.client('marcus').call('GET', '/api/v1/access?status=Revoked&provisioned=true')
        row = next(x for x in r['access'] if x['id'] == granted['id'])
        self.assertEqual((row['provisioned'], row['revokeReason'], row['assetId']), (True, 'Asset deleted', asset))

    # ---- who sees which requests (M7)
    def test_people_see_only_the_requests_that_concern_them(self):
        acc, task = self.make('grace', asset='p_pii')  # Privacy Office: Sam leads it, Priya is a member; Grace asks
        ids = lambda who: {x['id'] for x in self.ws(who)['access']}
        for who in ('grace', 'sam', 'priya', 'elena', 'marcus'):
            self.assertIn(acc['id'], ids(who), who)
        self.assertNotIn(acc['id'], ids('tom'), 'Tom is neither the owner, a team member nor a holder')
        st, r = self.client('tom').call('GET', '/api/changes?since=0')
        self.assertNotIn(acc['id'], {x['id'] for x in r['changes'].get('access', {}).get('upsert', [])})
        st, r = self.client('tom').call('POST', '/api/assistant', {'question': 'Who has access to PII Handling Policy?', 'useModel': False})
        self.assertNotIn('Grace', r['answer'])
        st, r = self.client('sam').call('POST', '/api/assistant', {'question': 'Who has access to PII Handling Policy?', 'useModel': False})
        self.assertIn('Grace', r['answer'])
        mine = self.new('tom')
        self.sync('tom', {'access': {'upsert': [mine]}, 'tasks': {'upsert': [step_task(mine, 'u5')]}})
        self.assertIn(mine['id'], ids('grace'), 'a task holder sees the request')
        self.assertIn(mine['id'], ids('tom'))

    # ---- no-op writes and odd ids
    def test_an_unchanged_upsert_by_someone_with_no_rights_is_ignored(self):
        acc, task = self.make('tom', 'marcus')
        self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2')]}, 'tasks': {'upsert': [dict(task, status='Done')]}})
        _, before = self.admin.call('GET', '/api/workspace')
        cur = self.item(acc['id'])
        st, r = self.sync('grace', {'access': {'upsert': [cur]}})
        self.assertEqual((st, r['applied']), (200, 0))
        _, after = self.admin.call('GET', '/api/workspace')
        self.assertEqual(before['revs']['access'][acc['id']], after['revs']['access'][acc['id']])

    def test_item_ids_are_checked(self):
        for bad in ('has space', 'x' * 81, '', '../etc', 'a/b'):
            with self.subTest(bad):
                self.assertEqual(self.sync('tom', {'activity': {'upsert': [{'id': bad, 'at': iso(), 'user': 'u4', 'verb': 'x'}]}})[0], 403)
        self.assertEqual(self.sync('tom', {'activity': {'upsert': [{'id': 'ev_ok.1:a-b', 'at': iso(), 'user': 'u4', 'verb': 'x'}]}})[0], 200)

    # ---- expiry
    def step(self, what='access', **kw):
        st, r = self.admin.call('POST', '/api/alerts/run', dict(kw, what=what))
        self.assertEqual(st, 200, r)
        return r

    def test_expiry_ends_past_grants_and_warns_once_about_soon_ending_ones(self):
        self.step()  # clear anything left by other tests
        past, soon, later = (self.new('grace', a) for a in ('tb_cust', 'tb_ord', 'tb_items'))
        for acc, a in ((past, 'tb_cust'), (soon, 'tb_ord'), (later, 'tb_items')):
            self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [step_task(acc, FIRST_STEP[a])]}})[0], 200)
        self.assertEqual(self.sync('priya', {'access': {'upsert': [approved(past, 'u1', expiresAt=iso(hours=-2)), approved(soon, 'u1', expiresAt=iso(days=3)),
                                                                approved(later, 'u1', expiresAt=iso(days=20))]}})[0], 200)
        r = self.step()
        self.assertEqual((r['expired'], r['warned']), (1, 1))
        self.assertEqual(self.item(past['id'])['status'], 'Expired')
        self.assertEqual(self.item(soon['id'])['status'], 'Approved')
        self.assertTrue(self.item(soon['id'])['expiryWarnedAt'])
        self.assertNotIn('expiryWarnedAt', self.item(later['id']))
        mine = [n for n in self.ws('grace')['notifications'] if n['kind'] == 'activity']
        self.assertTrue(any('ended on' in n['text'] and len(n['text'].split('ended on ')[1]) == 10 for n in mine), [n['text'] for n in mine])
        self.assertTrue(any('ends in 3 days' in n['text'] for n in mine))
        tom = [n for n in self.ws('tom')['notifications'] if 'has ended' in n['text']]
        self.assertTrue(tom, 'the asset owner hears when access ends')
        again = self.step()
        self.assertEqual((again['expired'], again['warned']), (0, 0), 'ending and warning happen once')

    def test_expiry_tick_with_a_clock(self):
        d = tempfile.mkdtemp()
        try:
            st = Store(os.path.join(d, 'c.db'))
            st.write({'assets': {'upsert': [{'id': 'a1', 'name': 'orders', 'type': 'Table', 'owner': 'u4'}]},
                      'users': {'upsert': [{'id': 'u5', 'name': 'Grace'}, {'id': 'u4', 'name': 'Tom'}]},
                      'access': {'upsert': [approved(request('u5', asset='a1'), 'u1', expiresAt=iso(days=10))]}}, 'x')
            self.assertEqual(access.tick(st), (0, 0))
            self.assertEqual(access.tick(st, at=datetime.now(timezone.utc) + timedelta(days=5)), (0, 1))
            self.assertEqual(access.tick(st, at=datetime.now(timezone.utc) + timedelta(days=5)), (0, 0))
            self.assertEqual(access.tick(st, at=datetime.now(timezone.utc) + timedelta(days=11)), (1, 0))
            self.assertEqual(st.collections(['access'])['access'][0]['status'], 'Expired')
        finally:
            shutil.rmtree(d, ignore_errors=True)

    # ---- the default workflow
    def test_the_access_workflow_is_added_to_an_existing_workspace_once(self):
        d = tempfile.mkdtemp()
        try:
            st = Store(os.path.join(d, 'c.db'))
            defaults = server.load_defaults()
            self.assertFalse(access.seed_workflow(st, defaults), 'an empty demo workspace is left for the first-run seeding')
            st.write({'assets': {'upsert': [{'id': 'a1', 'name': 'orders', 'type': 'Table'}]},
                      'workflows': {'upsert': [{'id': 'wf_cert', 'trigger': 'certification', 'steps': [{'id': 's1'}], 'active': True}]}}, 'x')
            self.assertTrue(access.seed_workflow(st, defaults))
            wfs = {w['id']: w for w in st.collections(['workflows'])['workflows']}
            self.assertEqual(set(wfs), {'wf_cert', 'wf_access'})
            self.assertEqual([s['assignee'] for s in wfs['wf_access']['steps']], ['owner-team', 'role:steward'], 'the generic default asks a steward for the privacy review')
            self.assertTrue(wfs['wf_access']['steps'][1]['onlyIfSensitive'])
            self.assertFalse(access.seed_workflow(st, defaults))
            st.write({'workflows': {'delete': ['wf_access']}}, 'x')
            self.assertFalse(access.seed_workflow(st, defaults), 'an admin who removed it does not get it back')
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_workspace_with_no_assets_still_gets_the_workflow(self):
        d = tempfile.mkdtemp()
        try:
            st = Store(os.path.join(d, 'c.db'))
            self.assertTrue(access.seed_workflow(st, server.load_defaults(), allow_empty=True))
            self.assertEqual([w['id'] for w in st.collections(['workflows'])['workflows']], ['wf_access'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_workspaces_with_their_own_access_workflow_keep_it(self):
        d = tempfile.mkdtemp()
        try:
            st = Store(os.path.join(d, 'c.db'))
            st.write({'assets': {'upsert': [{'id': 'a1', 'name': 'orders', 'type': 'Table'}]},
                      'workflows': {'upsert': [{'id': 'wf_mine', 'trigger': 'access', 'steps': [{'id': 's1'}], 'active': True}]}}, 'x')
            self.assertFalse(access.seed_workflow(st, server.load_defaults()))
            self.assertEqual([w['id'] for w in st.collections(['workflows'])['workflows']], ['wf_mine'])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    # ---- API
    def test_api_lists_access_for_stewards_and_admins_only(self):
        g = self.grant('grace', 'tb_stgo')
        for who in ('grace', 'tom'):
            self.assertEqual(self.client(who).call('GET', '/api/v1/access')[0], 403, who)
        st, r = self.client('marcus').call('GET', '/api/v1/access?status=Approved&provisioned=false')
        self.assertEqual(st, 200)
        row = next(x for x in r['access'] if x['id'] == g['id'])
        self.assertEqual((row['asset'], row['level'], row['provisioned']), ('staging.stg_orders', 'Read', False))
        self.assertTrue(all(x['status'] == 'Approved' and not x['provisioned'] for x in r['access']))
        st, r = self.admin.call('GET', '/api/v1/access?status=Pending')
        self.assertTrue(all(x['status'] == 'Pending' for x in r['access']))

    def test_api_provisioning_follows_the_same_roles(self):
        g = self.grant('grace', 'tb_stgc')  # owned by Tom
        self.assertEqual(self.client('grace').call('POST', f'/api/v1/access/{g["id"]}', {'provisioned': True})[0], 403)
        self.assertEqual(self.client('elena').call('POST', f'/api/v1/access/{g["id"]}', {})[0], 400)
        self.assertEqual(self.client('elena').call('POST', f'/api/v1/access/{g["id"]}', {'provisioned': False})[0], 400)
        self.assertEqual(self.client('elena').call('POST', '/api/v1/access/nope', {'provisioned': True})[0], 404)
        st, r = self.client('tom').call('POST', f'/api/v1/access/{g["id"]}', {'provisioned': True})
        self.assertEqual((st, r['changed'], r['access']['provisionedBy']), (200, True, 'u4'))
        self.assertTrue(self.item(g['id'])['provisioned'])
        st, r = self.client('tom').call('POST', f'/api/v1/access/{g["id"]}', {'provisioned': True})
        self.assertEqual((st, r['changed']), (200, False))
        grace = [n for n in self.ws('grace')['notifications'] if 'is set up' in n['text']]
        self.assertTrue(grace)

    def test_api_cannot_provision_something_not_approved(self):
        acc, _ = self.make('grace')
        self.assertEqual(self.admin.call('POST', f'/api/v1/access/{acc["id"]}', {'provisioned': True})[0], 400)

    # ---- Ask Cairn
    def test_ask_cairn_answers_who_has_access_and_whether_you_do(self):
        self.grant('grace', 'tb_dimc')
        st, r = self.client('tom').call('POST', '/api/assistant', {'question': 'Who has access to analytics.dim_customer?', 'useModel': False})
        self.assertEqual((st, r['intent']), (200, 'access'))
        self.assertIn('Grace', r['answer'])
        self.assertIn('Read', r['answer'])
        self.assertEqual(r['asset'], 'tb_dimc')
        self.assertEqual(r['facts']['results'][0]['id'], 'tb_dimc')
        st, r = self.client('grace').call('POST', '/api/assistant', {'question': 'Do I have access to analytics.dim_customer?', 'useModel': False})
        self.assertTrue(r['answer'].startswith('Yes'), r['answer'])
        st, r = self.client('tom').call('POST', '/api/assistant', {'question': 'Do I have access to analytics.dim_customer?', 'useModel': False})
        self.assertTrue(r['answer'].startswith('No'), r['answer'])
        st, r = self.client('grace').call('POST', '/api/assistant', {'question': 'What access do I have?', 'useModel': False})
        self.assertEqual(r['intent'], 'access')
        self.assertIn('analytics.dim_customer', r['answer'])

    def test_ask_cairn_counts_access_tasks_in_whats_waiting(self):
        self.make('grace', asset='p_pii')
        st, r = self.client('sam').call('POST', '/api/assistant', {'question': "What's waiting for me?", 'useModel': False})
        self.assertIn('access request', r['answer'])

    # ---- alerts
    def test_access_events_reach_slack_with_names_taken_from_the_request(self):
        mock = Mock()
        try:
            st, r = self.admin.call('POST', '/api/alerts/destinations', {'name': 'acc', 'url': mock.url('acc'), 'events': ['access'], 'min_severity': 'Low', 'active': True})
            self.assertEqual(st, 200, r)
            acc = self.new('grace')
            task = step_task(acc, 'u2', title='FAKE TITLE from the browser')
            self.assertEqual(self.sync('grace', {'access': {'upsert': [acc]}, 'tasks': {'upsert': [task]}})[0], 200)
            self.step('dispatch')
            got = mock.got('acc')
            self.assertEqual(len(got), 1, got)
            self.assertTrue(got[0]['text'].startswith('[Cairn] Access requested: Access request: analytics.fact_sales for Grace'), got[0]['text'])
            self.assertNotIn('FAKE', got[0]['text'])
            self.assertEqual(self.sync('marcus', {'access': {'upsert': [approved(acc, 'u2')]}, 'tasks': {'upsert': [dict(task, status='Done')]}})[0], 200)
            self.step('dispatch')
            got = mock.got('acc')
            self.assertEqual(len(got), 2, got)
            self.assertIn('Access to analytics.fact_sales was approved for Grace', got[1]['text'])
            self.assertIn('By Marcus', got[1]['blocks'][1]['elements'][0]['text'])
            provisioned = dict(approved(acc, 'u2'), provisioned=True, provisionedBy='u2', provisionedAt=iso())
            self.assertEqual(self.sync('marcus', {'access': {'upsert': [provisioned]}})[0], 200)
            self.step('dispatch')
            self.assertEqual(len(mock.got('acc')), 2, 'editing a decided request says nothing new')
        finally:
            mock.stop()
            for d in self.admin.call('GET', '/api/alerts/destinations')[1]['destinations']:
                self.admin.call('DELETE', '/api/alerts/destinations/' + d['id'])

    def test_a_step_held_by_several_people_is_announced_once(self):
        mock = Mock()
        try:
            self.admin.call('POST', '/api/alerts/destinations', {'name': 'once', 'url': mock.url('once'), 'events': ['access'], 'min_severity': 'Low', 'active': True})
            acc = self.new('tom')  # Finance Data has two members, so two people hold step one
            tasks = [step_task(acc, 'u2'), step_task(acc, 'u5')]
            self.assertEqual(self.sync('tom', {'access': {'upsert': [acc]}, 'tasks': {'upsert': tasks}})[0], 200)
            self.step('dispatch')
            self.assertEqual(len(mock.got('once')), 1)
        finally:
            mock.stop()
            for d in self.admin.call('GET', '/api/alerts/destinations')[1]['destinations']:
                self.admin.call('DELETE', '/api/alerts/destinations/' + d['id'])


if __name__ == '__main__':
    unittest.main()
