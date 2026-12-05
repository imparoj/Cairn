"""Teams and groups: demo seeding, who may create and change them, the owning team on assets."""
import os
import shutil
import tempfile
import unittest
import uuid

from helpers import Client, bootstrapped_server
import access  # noqa: E402
import server  # noqa: E402
from store import Store  # noqa: E402


def uid(p):
    return f'{p}_{uuid.uuid4().hex[:6]}'


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class Teams(unittest.TestCase):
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
        return (c or self.admin).call('GET', '/api/workspace')[1]['workspace']

    def sync(self, c, changes):
        return c.call('POST', '/api/sync', {'changes': changes})

    def team(self, tid):
        return next(t for t in self.ws()['teams'] if t['id'] == tid)

    # ---- demo seeding
    def test_demo_teams_are_seeded(self):
        w = self.ws()
        by = {t['name']: t for t in w['teams']}
        self.assertLessEqual({'Finance Data', 'Customer Data', 'Privacy Office', 'Data Platform'}, set(by))
        self.assertEqual((by['Finance Data']['leads'], by['Finance Data']['members']), (['u2'], ['u2', 'u5']))
        self.assertEqual((by['Privacy Office']['leads'], by['Privacy Office']['members']), (['u6'], ['u6', 'u1']))
        owners = {a['id']: a.get('ownerTeam') for a in w['assets']}
        self.assertEqual((owners['tb_fact'], owners['c_email'], owners['p_pii'], owners['db_edw'], owners['pl_dbt']),
                         ('tm_fin', 'tm_cust', 'tm_priv', 'tm_plat', 'tm_plat'))

    def test_the_demo_access_workflow_routes_privacy_review_to_the_privacy_office(self):
        wf = next(w for w in self.ws()['workflows'] if w['trigger'] == 'access')
        self.assertEqual([s['assignee'] for s in wf['steps']], ['owner-team', 'team:tm_priv'])
        self.assertTrue(wf['steps'][1]['onlyIfSensitive'])

    def test_seeding_runs_once_and_only_for_the_demo(self):
        d = tempfile.mkdtemp()
        try:
            st = Store(os.path.join(d, 'c.db'))
            defaults = server.load_defaults()
            st.write({'assets': {'upsert': [{'id': 'tb_fact', 'name': 'f', 'type': 'Table'}, {'id': 't_netrev', 'name': 'n', 'type': 'Business Term'}]}}, 'x')
            self.assertTrue(access.seed_demo_teams(st, defaults))
            self.assertEqual(len(st.collections(['teams'])['teams']), 4)
            self.assertEqual(st.get('assets', 't_netrev')['ownerTeam'], 'tm_fin')
            self.assertFalse(access.seed_demo_teams(st, defaults))
            st.write({'teams': {'delete': [t['id'] for t in st.collections(['teams'])['teams']]}}, 'x')
            self.assertFalse(access.seed_demo_teams(st, defaults), 'a workspace that deleted its teams does not get them back')
            other = Store(os.path.join(d, 'o.db'))
            other.write({'assets': {'upsert': [{'id': 'a1', 'name': 'a', 'type': 'Table'}]}}, 'x')
            self.assertFalse(access.seed_demo_teams(other, defaults))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    # ---- permissions
    def test_steward_creates_and_deletes_teams_editor_cannot(self):
        t = {'id': uid('tm'), 'name': 'Sales Data', 'description': '', 'members': ['u3'], 'leads': ['u3'], 'createdAt': '2026-01-01T00:00:00Z'}
        for who in ('tom', 'grace'):
            self.assertEqual(self.sync(self.client(who), {'teams': {'upsert': [t]}})[0], 403, who)
        self.assertEqual(self.sync(self.client('marcus'), {'teams': {'upsert': [t]}})[0], 200)
        self.assertEqual(self.sync(self.client('tom'), {'teams': {'delete': [t['id']]}})[0], 403)
        self.assertEqual(self.sync(self.client('elena'), {'teams': {'delete': [t['id']]}})[0], 200)

    def test_steward_can_change_everything_about_a_team(self):
        t = dict(self.team('tm_plat'))
        st, _ = self.sync(self.client('sam'), {'teams': {'upsert': [dict(t, name='Data Platform team', leads=['u4', 'u1'])]}})
        self.assertEqual(st, 200)
        self.sync(self.admin, {'teams': {'upsert': [t]}})

    def test_lead_changes_members_but_not_leads_or_name(self):
        t = self.team('tm_cust')
        tom = self.client('tom')  # an editor who leads Data Platform (Elena, who leads Customer Data, is a steward anyway)
        plat = self.team('tm_plat')
        self.assertEqual(plat['leads'], ['u4'])
        st, _ = self.sync(tom, {'teams': {'upsert': [dict(plat, members=['u4', 'u1', 'u5'])]}})
        self.assertEqual(st, 200)
        self.assertEqual(self.team('tm_plat')['members'], ['u4', 'u1', 'u5'])
        st, r = self.sync(tom, {'teams': {'upsert': [dict(plat, members=['u4', 'u5'], leads=['u4', 'u5'])]}})
        self.assertEqual(st, 403, r)
        self.assertEqual(self.sync(tom, {'teams': {'upsert': [dict(plat, name='Mine now')]}})[0], 403)
        self.assertEqual(self.sync(tom, {'teams': {'upsert': [dict(plat, leads=[])]}})[0], 403)
        self.assertEqual(self.sync(tom, {'teams': {'upsert': [dict(plat, description='x')]}})[0], 403)
        # a lead of one team cannot touch another team
        self.assertEqual(self.sync(tom, {'teams': {'upsert': [dict(t, members=['u3', 'u4', 'u5'])]}})[0], 403)
        # a plain member cannot change members
        self.assertEqual(self.sync(self.client('grace'), {'teams': {'upsert': [dict(self.team('tm_fin'), members=['u2'])]}})[0], 403)
        self.sync(self.admin, {'teams': {'upsert': [plat]}})

    def test_team_must_have_a_name_and_people_lists(self):
        t = {'id': uid('tm'), 'name': ' ', 'members': [], 'leads': []}
        self.assertEqual(self.sync(self.client('marcus'), {'teams': {'upsert': [t]}})[0], 403)
        self.assertEqual(self.sync(self.client('marcus'), {'teams': {'upsert': [dict(t, name='X', members='u1')]}})[0], 403)

    def test_team_rules_on_the_server(self):
        marcus = self.client('marcus')
        base = {'id': uid('tm'), 'name': 'Rules Team', 'description': '', 'members': ['u3'], 'leads': ['u3'], 'createdAt': '2026-01-01T00:00:00Z'}
        self.assertEqual(self.sync(marcus, {'teams': {'upsert': [dict(base, members=['u3', 'u99'])]}})[0], 403, 'members must be real people')
        self.assertEqual(self.sync(marcus, {'teams': {'upsert': [dict(base, leads=['u99'], members=['u99'])]}})[0], 403)
        self.assertEqual(self.sync(marcus, {'teams': {'upsert': [dict(base, leads=['u3'], members=['u4'])]}})[0], 403, 'a lead must be a member')
        self.assertEqual(self.sync(marcus, {'teams': {'upsert': [dict(base, name='finance data')]}})[0], 403, 'names are unique, ignoring case')
        self.assertEqual(self.sync(marcus, {'teams': {'upsert': [base, dict(base, id=uid('tm'))]}})[0], 403, 'and within one batch')
        self.assertEqual(self.sync(marcus, {'teams': {'upsert': [base]}})[0], 200)
        self.assertEqual(self.sync(marcus, {'teams': {'upsert': [dict(base, description='renamed nothing')]}})[0], 200, 'a team may keep its own name')

    def test_an_asset_may_name_a_team_created_in_the_same_batch(self):
        a = next(x for x in self.ws()['assets'] if x['id'] == 'tb_items')
        team = {'id': uid('tm'), 'name': 'Brand New', 'description': '', 'members': ['u4'], 'leads': ['u4'], 'createdAt': '2026-01-01T00:00:00Z'}
        st, r = self.sync(self.client('marcus'), {'teams': {'upsert': [team]}, 'assets': {'upsert': [dict(a, ownerTeam=team['id'])]}})
        self.assertEqual(st, 200, r)

    # ---- approval status (M1) and stale writes (M2)
    def test_only_stewards_or_the_assigned_approver_can_mark_an_asset_accepted(self):
        cand = next(x for x in self.ws()['assets'] if x['status'] == 'Candidate' and not x.get('workflow'))
        self.assertEqual(self.sync(self.client('tom'), {'assets': {'upsert': [dict(cand, status='Accepted')]}})[0], 403)
        self.assertEqual(self.sync(self.client('marcus'), {'assets': {'upsert': [dict(cand, status='Accepted')]}})[0], 200)
        self.sync(self.admin, {'assets': {'upsert': [cand]}})

    def test_a_stale_write_comes_back_as_a_conflict_not_a_refusal(self):
        a = next(x for x in self.ws()['assets'] if x['id'] == 'tb_items')
        rev = self.admin.call('GET', '/api/workspace')[1]['revs']['assets']['tb_items']
        self.assertEqual(self.sync(self.client('marcus'), {'assets': {'upsert': [dict(a, tier=3)]}})[0], 200)
        grace = self.client('grace')  # a viewer's edit would be refused if it were checked; it is stale, so it is a conflict
        st, r = grace.call('POST', '/api/sync', {'changes': {'assets': {'upsert': [dict(a, tier=1)]}}, 'baseRevs': {'assets': {'tb_items': rev}}})
        self.assertEqual(st, 200, r)
        self.assertEqual([c['id'] for c in r['conflicts']], ['tb_items'])

    # ---- owning team on assets
    def test_editor_sets_the_owning_team_viewer_cannot(self):
        a = next(x for x in self.ws()['assets'] if x['id'] == 'tb_ord')
        st, _ = self.sync(self.client('tom'), {'assets': {'upsert': [dict(a, ownerTeam='tm_plat')]}})
        self.assertEqual(st, 200)
        self.assertEqual(next(x for x in self.ws()['assets'] if x['id'] == 'tb_ord')['ownerTeam'], 'tm_plat')
        st, r = self.sync(self.client('grace'), {'assets': {'upsert': [dict(a, ownerTeam='tm_fin')]}})
        self.assertEqual(st, 403)
        st, r = self.sync(self.client('tom'), {'assets': {'upsert': [dict(a, ownerTeam='tm_nope')]}})
        self.assertEqual(st, 403)
        self.assertIn('no longer exists', r['error'])

    def test_search_index_and_api_summary_carry_the_team(self):
        st, r = self.admin.call('GET', '/api/v1/assets/tb_fact')
        self.assertEqual(r['asset']['ownerTeam'], 'tm_fin')
        st, r = self.admin.call('GET', '/api/v1/assets?q=fact_sales')
        self.assertEqual(r['assets'][0]['ownerTeam'], 'tm_fin')

    def test_ask_cairn_mentions_the_owning_team(self):
        st, r = self.admin.call('POST', '/api/assistant', {'question': 'Who owns analytics.fact_sales?', 'useModel': False})
        self.assertEqual(st, 200)
        self.assertIn('Finance Data', r['answer'])


if __name__ == '__main__':
    unittest.main()
