"""The configurable data model and workflows: defaults, admin-only changes, relation rules,
and who may record a workflow decision."""
import shutil
import unittest

from helpers import Client, bootstrapped_server


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class DataModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = bootstrapped_server()
        cls.admin = Client(cls.srv)
        cls.admin.login('priya')

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def client(self, who):
        c = Client(self.srv)
        self.assertEqual(c.login(who), 200)
        return c

    def ws(self, c=None):
        return (c or self.admin).call('GET', '/api/workspace')[1]

    def sync(self, c, changes):
        return c.call('POST', '/api/sync', {'changes': changes})

    # ---- defaults
    def test_defaults_are_loaded_on_first_run(self):
        w = self.ws()['workspace']
        names = {t['name'] for t in w['types']}
        self.assertTrue({'Business Term', 'Table', 'Pipeline', 'ML Model'} <= names)
        self.assertIn('produces', {r['id'] for r in w['reltypes']})
        self.assertEqual({x['id'] for x in w['workflows']}, {'wf_glossary', 'wf_ai', 'wf_cert', 'wf_access'})
        ids = {a['id'] for a in w['assets']}
        self.assertTrue({'pl_dbt', 'ml_churn'} <= ids)
        produced = {r['target'] for r in w['relations'] if r['type'] == 'produces' and r['source'] == 'pl_dbt'}
        self.assertIn('tb_fact', produced)

    def test_workspace_includes_roles_for_workflow_routing(self):
        roles = self.ws()['roles']
        self.assertEqual((roles['u1'], roles['u5']), ('admin', 'viewer'))

    def test_api_accepts_custom_types(self):
        st, r = self.admin.call('POST', '/api/v1/assets', {'name': 'Airflow: marketing sync', 'type': 'Pipeline', 'domainId': 'dm_edw'})
        self.assertEqual(st, 201)

    # ---- only admins change the model
    def test_only_admins_change_the_model(self):
        new_type = {'id': 'ty_test', 'name': 'Test Type', 'builtin': False, 'abbr': 'TT', 'color': '#123456', 'group': 'Technical', 'attributes': []}
        for who in ('marcus', 'tom', 'grace'):
            with self.subTest(who=who):
                self.assertEqual(self.sync(self.client(who), {'types': {'upsert': [new_type]}})[0], 403)
        self.assertEqual(self.sync(self.admin, {'types': {'upsert': [new_type]}})[0], 200)
        self.assertEqual(self.sync(self.client('marcus'), {'workflows': {'delete': ['wf_cert']}})[0], 403)

    def test_built_in_types_cannot_be_deleted_or_renamed(self):
        table = next(t for t in self.ws()['workspace']['types'] if t['id'] == 'Table')
        self.assertEqual(self.sync(self.admin, {'types': {'delete': ['Table']}})[0], 403)
        self.assertEqual(self.sync(self.admin, {'types': {'upsert': [dict(table, name='Dataset')]}})[0], 403)
        st, _ = self.sync(self.admin, {'types': {'upsert': [dict(table, attributes=table['attributes'] + [{'label': 'Retention', 'kind': 'text'}])]}})
        self.assertEqual(st, 200)  # adding details to a built-in type is fine

    def test_type_in_use_cannot_be_deleted(self):
        st, r = self.sync(self.admin, {'types': {'delete': ['ty_pipeline']}})
        self.assertEqual(st, 403)
        self.assertIn('still use', r['error'])

    # ---- relation rules
    def test_relation_types_limit_what_they_connect(self):
        ok = {'id': 'r_ok', 'type': 'produces', 'source': 'pl_dbt', 'target': 'tb_cust'}
        bad = {'id': 'r_bad', 'type': 'produces', 'source': 'pl_dbt', 'target': 'c_email'}
        backwards = {'id': 'r_back', 'type': 'produces', 'source': 'tb_cust', 'target': 'tb_ord'}
        unknown = {'id': 'r_unknown', 'type': 'teleports', 'source': 'tb_cust', 'target': 'tb_ord'}
        tom = self.client('tom')
        self.assertEqual(self.sync(tom, {'relations': {'upsert': [ok]}})[0], 200)
        for r in (bad, backwards, unknown):
            with self.subTest(r=r['id']):
                self.assertEqual(self.sync(tom, {'relations': {'upsert': [r]}})[0], 403)

    # ---- workflow decisions
    def test_viewer_can_record_a_step_only_when_assigned(self):
        grace, sam = self.client('grace'), self.client('sam')
        w = self.ws()['workspace']
        a = next(x for x in w['assets'] if x['id'] == 'rp_exec')
        steps = [{'id': 's1', 'name': 'Check', 'assignee': 'user:u5', 'mode': 'any'}]
        # a run must follow the workflow that is active for the asset, so set one up that sends the check to Grace
        wf = {'id': 'wf_t', 'name': 'Report check', 'trigger': 'certification', 'types': ['Report'], 'active': True, 'steps': steps, 'onReject': ''}
        self.assertEqual(self.sync(self.admin, {'workflows': {'upsert': [wf]}})[0], 200)
        run = {'id': 'run_t', 'wf': 'wf_t', 'name': 'Report check', 'trigger': 'certification', 'step': 0, 'steps': steps, 'onReject': '', 'startedAt': '2026-12-03', 'by': 'u2', 'history': []}
        task = {'id': 'tk_run_t', 'type': 'Approval', 'title': 'Check', 'assetId': 'rp_exec', 'assignee': 'u5', 'status': 'Open', 'run': 'run_t', 'wfStep': 0, 'createdAt': '2026-12-03', 'createdBy': 'u2'}
        self.assertEqual(self.sync(self.client('marcus'), {'assets': {'upsert': [dict(a, workflow=run)]}, 'tasks': {'upsert': [task]}})[0], 200)
        decided = dict(a, workflow=None, lastWorkflow=dict(run, outcome='Approved'), certified={'by': 'u5', 'at': '2026-12-03'})
        done = dict(task, status='Done', resolution='Approved')
        # Sam is a steward but holds no task here; as a steward he could certify anyway, so use a second viewer-like check:
        self.assertEqual(self.sync(grace, {'assets': {'upsert': [dict(decided, description='sneaky edit')]}, 'tasks': {'upsert': [done]}})[0], 403)
        self.assertEqual(self.sync(grace, {'assets': {'upsert': [decided]}, 'tasks': {'upsert': [done]}})[0], 200)
        self.assertTrue(next(x for x in self.ws()['workspace']['assets'] if x['id'] == 'rp_exec')['certified'])
        # once the task is closed, Grace can no longer change the certification
        self.assertEqual(self.sync(grace, {'assets': {'upsert': [dict(decided, certified=None)]}})[0], 403)

    def test_editor_without_task_cannot_approve(self):
        tom = self.client('tom')
        a = next(x for x in self.ws()['workspace']['assets'] if x['id'] == 'k_aov')
        under = dict(a, status='Under Review')
        self.assertEqual(self.sync(self.admin, {'assets': {'upsert': [under]}})[0], 200)
        st, r = self.sync(tom, {'assets': {'upsert': [dict(under, status='Accepted')]}})
        self.assertEqual(st, 403)


if __name__ == '__main__':
    unittest.main()
