"""Bulk editing: the public bulk route, and the server's handling of large batches from the app."""
import shutil
import time
import unittest
import uuid

from helpers import Client, bootstrapped_server


def uid(p):
    return f'{p}_{uuid.uuid4().hex[:8]}'


def asset(i, **kw):
    return dict({'id': uid('as'), 'name': f'bulk.table_{i}', 'type': 'Table', 'domainId': 'dm_edw', 'status': 'Candidate', 'description': '', 'owner': 'u4',
                 'steward': None, 'classifications': [], 'attrs': {}, 'tier': None, 'certified': None, 'reviewers': [], 'followers': [], 'votes': {'up': [], 'down': []},
                 'versions': [], 'version': 0.1, 'comments': [], 'createdAt': '2026-01-01T00:00:00Z', 'updatedAt': '2026-01-01T00:00:00Z'}, **kw)


@unittest.skipUnless(shutil.which('node'), 'node is needed to build the demo workspace')
class Bulk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = bootstrapped_server()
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

    def sync(self, who, changes):
        return self.client(who).call('POST', '/api/sync', {'changes': changes})

    def make(self, n, who='tom', **kw):
        items = [asset(i, **kw) for i in range(n)]
        st, r = self.sync(who, {'assets': {'upsert': items}})
        self.assertEqual(st, 200, r)
        return [x['id'] for x in items]

    def get(self, aid):
        return self.admin.call('GET', f'/api/v1/assets/{aid}')[1]['asset']

    def bulk(self, who, ids, change):
        return self.client(who).call('POST', '/api/v1/assets/bulk', {'ids': ids, 'set': change})

    # ---- the API
    def test_bulk_update_versions_every_asset(self):
        ids = self.make(3)
        st, r = self.bulk('tom', ids, {'owner': 'u2', 'tier': 2, 'ownerTeam': 'tm_fin', 'classifications_add': ['PII', 'Financial']})
        self.assertEqual(st, 200, r)
        self.assertEqual((r['updated'], r['unchanged'], r['notFound']), (3, 0, 0))
        for aid in ids:
            a = self.get(aid)
            self.assertEqual((a['owner'], a['tier'], a['ownerTeam'], a['classifications']), ('u2', 2, 'tm_fin', ['PII', 'Financial']))
            self.assertEqual(a['version'], 0.2)
            v = a['versions'][-1]
            self.assertEqual((v['user'], sorted(c['field'] for c in v['changes'])), ('u4', ['classifications', 'owner', 'ownerTeam', 'tier']))
        st, r = self.admin.call('GET', '/api/workspace')
        mine = [e for e in r['workspace']['activity'] if e['verb'] == 'bulk updated']
        self.assertEqual(len(mine), 1, 'one summary entry, not one per asset')
        self.assertIn('3 assets', mine[0]['detail'])

    def test_unchanged_assets_are_skipped_and_missing_ones_reported(self):
        ids = self.make(2, owner='u2')
        st, r = self.bulk('tom', ids + ['no_such', ids[0]], {'owner': 'u2'})
        self.assertEqual(st, 200)
        self.assertEqual((r['updated'], r['unchanged'], r['notFound']), (0, 2, 1))
        self.assertEqual([x['result'] for x in r['results']], ['unchanged', 'unchanged', 'not_found'], 'a repeated id counts once')
        self.assertEqual(self.get(ids[0])['version'], 0.1)

    def test_remove_classifications(self):
        ids = self.make(2, classifications=['PII', 'Sensitive'])
        self.assertEqual(self.bulk('tom', ids, {'classifications_remove': ['PII', 'Public']})[0], 403, 'taking off PII needs a steward')
        st, r = self.bulk('marcus', ids, {'classifications_remove': ['PII', 'Public']})
        self.assertEqual((st, r['updated']), (200, 2))
        self.assertEqual(self.get(ids[0])['classifications'], ['Sensitive'])
        st, r = self.bulk('marcus', ids, {'classifications_add': ['Sensitive'], 'classifications_remove': ['PII']})
        self.assertEqual(r['unchanged'], 2)
        st, r = self.bulk('tom', ids, {'classifications_remove': ['Public']})  # other classifications stay with editors
        self.assertEqual(st, 200)

    def test_clearing_values(self):
        ids = self.make(1, tier=1, steward='u3')
        st, r = self.bulk('marcus', ids, {'tier': None, 'steward': None})
        self.assertEqual((st, r['updated']), (200, 1))
        a = self.get(ids[0])
        self.assertEqual((a['tier'], a['steward']), (None, None))

    def test_viewer_cannot_bulk_edit(self):
        ids = self.make(1)
        self.assertEqual(self.bulk('grace', ids, {'tier': 3})[0], 403)
        self.assertEqual(self.get(ids[0])['tier'], None)

    def test_editor_cannot_certify_or_change_other_fields(self):
        ids = self.make(1)
        for field in ('certified', 'status', 'name', 'description', 'delete'):
            with self.subTest(field):
                st, r = self.bulk('tom', ids, {field: 'x'})
                self.assertEqual(st, 400)
                self.assertIn('can’t be changed in bulk', r['error'])

    def test_validation(self):
        ids = self.make(1)
        self.assertEqual(self.bulk('tom', ids, {'tier': 9})[0], 400)
        self.assertEqual(self.bulk('tom', ids, {'owner': 'u99'})[0], 400)
        self.assertEqual(self.bulk('tom', ids, {'ownerTeam': 'tm_nope'})[0], 400)
        self.assertEqual(self.bulk('tom', ids, {'classifications_add': 'PII'})[0], 400)
        self.assertEqual(self.bulk('tom', ids, {})[0], 400)
        self.assertEqual(self.bulk('tom', [], {'tier': 1})[0], 400)
        self.assertEqual(self.bulk('tom', 'x', {'tier': 1})[0], 400)
        self.assertEqual(self.bulk('tom', [1, 2], {'tier': 1})[0], 400)

    def test_at_most_500_ids(self):
        st, r = self.bulk('tom', [f'x{i}' for i in range(501)], {'tier': 1})
        self.assertEqual(st, 400)
        self.assertIn('500', r['error'])
        st, r = self.bulk('tom', [f'x{i}' for i in range(500)], {'tier': 1})
        self.assertEqual((st, r['notFound']), (200, 500))

    def test_five_hundred_assets_in_one_call(self):
        ids = self.make(500)
        t0 = time.time()
        st, r = self.bulk('tom', ids, {'tier': 3, 'classifications_add': ['Confidential']})
        self.assertEqual((st, r['updated']), (200, 500))
        self.assertLess(time.time() - t0, 10)
        self.assertEqual(self.get(ids[-1])['tier'], 3)

    def test_single_edit_accepts_the_owning_team(self):
        ids = self.make(1)
        st, r = self.client('tom').call('POST', f'/api/v1/assets/{ids[0]}', {'ownerTeam': 'tm_plat'})
        self.assertEqual((st, r['changed']), (200, ['ownerTeam']))
        self.assertEqual(self.client('tom').call('POST', f'/api/v1/assets/{ids[0]}', {'ownerTeam': 'tm_nope'})[0], 400)

    # ---- large batches from the app
    def test_sync_of_a_200_asset_batch_by_an_editor_is_quick(self):
        items = [asset(i) for i in range(200)]
        t0 = time.time()
        self.assertEqual(self.sync('tom', {'assets': {'upsert': items}})[0], 200)
        created = time.time() - t0
        edited = [dict(a, owner='u2', tier=2, classifications=['PII'], ownerTeam='tm_fin') for a in items]
        activity = {'id': uid('ev'), 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'user': 'u4', 'assetId': None, 'assetName': '', 'verb': 'bulk updated', 'detail': '200 assets: owner'}
        t0 = time.time()
        st, r = self.sync('tom', {'assets': {'upsert': edited}, 'activity': {'upsert': [activity]}})
        self.assertEqual((st, r['applied']), (200, 201))
        self.assertLess(created, 5)
        self.assertLess(time.time() - t0, 5)
        self.assertEqual(self.get(items[199]['id'])['owner'], 'u2')

    def test_a_viewer_cannot_sync_a_large_edit(self):
        ids = self.make(5)
        st, ws = self.admin.call('GET', '/api/workspace')
        mine = [dict(a, tier=4) for a in ws['workspace']['assets'] if a['id'] in ids]
        self.assertEqual(self.sync('grace', {'assets': {'upsert': mine}})[0], 403)

    def test_deleting_assets_needs_a_steward_and_takes_their_relations_with_them(self):
        items = [asset(i) for i in range(30)]
        self.assertEqual(self.sync('tom', {'assets': {'upsert': items}})[0], 200)
        ids = [x['id'] for x in items]
        rels = [{'id': uid('r'), 'type': 'related', 'source': ids[i], 'target': ids[i + 1]} for i in range(29)]
        rules = [{'id': uid('q'), 'name': 'r', 'assetId': ids[0], 'dimension': 'Validity', 'threshold': 98, 'results': []}]
        tasks = [{'id': uid('tk'), 'type': 'Issue', 'title': 'x', 'assetId': ids[1], 'assignee': 'u4', 'status': 'Open', 'createdAt': '2026-01-01T00:00:00Z'}]
        self.assertEqual(self.sync('tom', {'relations': {'upsert': rels}, 'rules': {'upsert': rules}, 'tasks': {'upsert': tasks}})[0], 200)
        gone = {'assets': {'delete': ids}, 'relations': {'delete': [r['id'] for r in rels]}, 'rules': {'delete': [r['id'] for r in rules]}, 'tasks': {'delete': [t['id'] for t in tasks]}}
        st, r = self.sync('tom', gone)
        self.assertEqual(st, 403)
        self.assertIn('Only stewards and admins can delete assets', r['error'])
        t0 = time.time()
        st, r = self.sync('marcus', gone)
        self.assertEqual(st, 200, r)
        self.assertLess(time.time() - t0, 5)
        w = self.admin.call('GET', '/api/workspace')[1]['workspace']
        self.assertFalse({a['id'] for a in w['assets']} & set(ids))
        self.assertFalse({x['id'] for x in w['relations']} & {r['id'] for r in rels})
        self.assertFalse({x['id'] for x in w['tasks']} & {t['id'] for t in tasks})


if __name__ == '__main__':
    unittest.main()
