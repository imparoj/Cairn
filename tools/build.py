"""Builds app.js from the files in src/, in file-name order.

The files share one closure (they are wrapped in a single function), so they can
use each other's functions and state without a bundler. app.js is the build output:
edit the files in src/, not app.js. The Cairn server rebuilds app.js automatically
when a source file changes; run this script yourself if you open index.html directly.

  python3 tools/build.py          # build
  python3 tools/build.py --check  # exit 1 if app.js is out of date
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src')
OUT = os.path.join(ROOT, 'app.js')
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


if __name__ == '__main__':
    if '--check' in sys.argv:
        with open(OUT, encoding='utf-8') as fh:
            ok = fh.read() == render()
        print('app.js is up to date' if ok else 'app.js is out of date: run python3 tools/build.py')
        sys.exit(0 if ok else 1)
    print('Built app.js from %d source files' % len(sources()) if build(force=True) else 'app.js already up to date')
