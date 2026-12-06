"""Builds app.js from the files in src/, in file-name order.

The files share one closure (they are wrapped in a single function), so they can
use each other's functions and state without a bundler. app.js is the build output:
edit the files in src/, not app.js. The Cairn server rebuilds app.js automatically
when a source file changes; run this script yourself if you open index.html directly.

  python3 tools/build.py          # build
  python3 tools/build.py --check  # exit 1 if app.js or seed.json is out of date

It also writes seed.json: the demo company (seed.js plus the app's own upgrades of a first-release workspace, taken from
src/00-storage.js), so a server can load the demo with plain Python. That step runs Node, so it is part of the build and
never of running Cairn. The dates in it are relative to a fixed day (SEED_DAY); the server moves them to the day it starts.
"""
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src')
OUT = os.path.join(ROOT, 'app.js')
SEED_OUT = os.path.join(ROOT, 'seed.json')
SEED_DAY = '2026-01-01'  # the day "today" is while seed.json is generated, so the file only changes when the seed does
HEADER = ("/* Cairn — an open data catalog & governance workbench. Single-page app, no dependencies.\n"
          "   GENERATED FILE: built from src/*.js by tools/build.py. Edit the files in src/. */\n"
          "(function () {\n  'use strict';\n\n")
FOOTER = "})();\n"


def sources():
    return sorted(f for f in os.listdir(SRC) if f.endswith('.js'))


def render():
    parts = []
    for f in sources():
        with open(os.path.join(SRC, f), encoding='utf-8') as fh:
            parts.append(fh.read().rstrip('\n') + '\n')
    return HEADER + '\n'.join(parts) + FOOTER


def stale():
    if not os.path.exists(OUT):
        return True
    built = os.path.getmtime(OUT)
    return any(os.path.getmtime(os.path.join(SRC, f)) > built for f in sources()) or os.path.getmtime(SRC) > built


def build(force=False):
    """Rebuild app.js if any source changed. Returns True if it was rewritten."""
    if not force and not stale():
        return False
    text = render()
    try:
        with open(OUT, encoding='utf-8') as fh:
            if fh.read() == text:
                os.utime(OUT, None)
                return False
    except FileNotFoundError:
        pass
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(tmp, OUT)
    return True


SEED_SCRIPT = r"""
  const fs = require('fs'), root = process.argv[1];
  const RealDate = Date, FIXED = new RealDate(process.argv[2] + 'T12:00:00Z').getTime();
  global.Date = class extends RealDate {  // "now" is a fixed moment, so the output doesn't depend on when it is built
    constructor(...a) { if (a.length) super(...a); else super(FIXED); }
    static now() { return FIXED; }
  };
  global.window = {}; require(root + '/seed.js');
  // the app's own upgrade of a first-release workspace (tiers, certification, followers, notifications...), taken from the source
  const src = fs.readFileSync(root + '/src/00-storage.js', 'utf8');
  const a = src.indexOf('function migrate(d) {'), tail = 'd.version = 2;\n  }', b = src.indexOf(tail, a) + tail.length;
  const migrate = new Function(src.slice(a, b) + '; return migrate;')();
  process.stdout.write(JSON.stringify(migrate(window.CairnSeed())));
"""


def render_seed():
    """The demo workspace as JSON text, from seed.js and the upgrades in src/00-storage.js. Needs Node. None if Node is missing."""
    node = shutil.which('node')
    if not node:
        return None
    r = subprocess.run([node, '-e', SEED_SCRIPT, ROOT, SEED_DAY], capture_output=True, text=True, timeout=60, env=dict(os.environ, TZ='UTC'))
    if r.returncode != 0:
        raise RuntimeError('Could not build the demo seed: ' + r.stderr.strip()[:300])
    return json.dumps(json.loads(r.stdout), ensure_ascii=False, indent=1) + '\n'


def seed_current():
    """True/False if seed.json matches what render_seed makes; None when that can't be told (no Node)."""
    text = render_seed()
    if text is None:
        return None
    try:
        with open(SEED_OUT, encoding='utf-8') as fh:
            return fh.read() == text
    except FileNotFoundError:
        return False


if __name__ == '__main__':
    if '--check' in sys.argv:
        with open(OUT, encoding='utf-8') as fh:
            ok = fh.read() == render()
        print('app.js is up to date' if ok else 'app.js is out of date: run python3 tools/build.py')
        seed = seed_current()
        if seed is None:
            print('seed.json not checked (Node is not installed)')
        else:
            print('seed.json is up to date' if seed else 'seed.json is out of date: run python3 tools/build.py')
        sys.exit(0 if ok and seed is not False else 1)
    print('Built app.js from %d source files' % len(sources()) if build(force=True) else 'app.js already up to date')
    text = render_seed()
    if text is None:
        print('seed.json not rebuilt (Node is not installed)')
    else:
        with open(SEED_OUT, 'w', encoding='utf-8') as fh:
            fh.write(text)
        print('Built seed.json')
