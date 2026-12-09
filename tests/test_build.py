"""The app build: app.js must match src/ and parse as JavaScript."""
import os
import shutil
import subprocess
import unittest

import helpers
import build


class Build(unittest.TestCase):
    def test_dimensions_constant_matches_the_app(self):
        import re
        import suggestions
        with open(os.path.join(helpers.ROOT, 'src', '10-constants.js'), encoding='utf-8') as fh:
            js = fh.read()
        m = re.search(r'const DIMENSIONS = \[(.*?)\];', js)
        self.assertEqual(tuple(re.findall(r"'([^']+)'", m.group(1))), suggestions.DIMENSIONS)

    def test_app_js_matches_sources(self):
        with open(build.OUT, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), build.render(), 'app.js is out of date: run python3 tools/build.py')

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_app_js_parses(self):
        r = subprocess.run(['node', '--check', build.OUT], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_no_function_defined_twice(self):
        """Every source file shares one scope, so a duplicate name would silently override another."""
        import re
        seen = {}
        for f in build.sources():
            with open(os.path.join(build.SRC, f), encoding='utf-8') as fh:
                text = fh.read()
            for name in re.findall(r'^  (?:async )?function (\w+)|^  const (\w+) =', text, re.M):
                n = name[0] or name[1]
                self.assertNotIn(n, seen, f'{n} is defined in both {seen.get(n)} and {f}')
                seen[n] = f

    def test_index_references_existing_files(self):
        with open(os.path.join(helpers.ROOT, 'index.html'), encoding='utf-8') as fh:
            html = fh.read()
        for ref in ('styles.css', 'seed.js', 'app.js'):
            self.assertIn(ref + '?v=', html)
            self.assertTrue(os.path.exists(os.path.join(helpers.ROOT, ref)))


if __name__ == '__main__':
    unittest.main()
