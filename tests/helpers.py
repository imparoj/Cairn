"""Shared test helpers: run a real Cairn server on a free port with a throwaway data folder."""
import http.cookiejar
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
DEMO_PASSWORD = 'harbor-demo'


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def seed_workspace():
    """The demo workspace as the browser would send it on first run (seed.js + migrations)."""
    node = shutil.which('node')
    if not node:
        return None
    script = r"""
      global.window = {}; require(process.argv[1] + '/seed.js');
      const d = window.CairnSeed(); d.version = 3;
      process.stdout.write(JSON.stringify(d));"""
    out = subprocess.run([node, '-e', script, ROOT], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class Server:
    def __init__(self, env=None, args=None, tls=False):
        self.dir = tempfile.mkdtemp(prefix='cairn-test-')
        self.port = free_port()
        self.scheme = 'https' if tls else 'http'
        e = dict(os.environ, CAIRN_DATA_DIR=os.path.join(self.dir, 'data'), CAIRN_QUIET='1')
        for k in [k for k in e if k.startswith('CAIRN_OIDC') or k in ('CAIRN_PUBLIC_URL', 'ANTHROPIC_API_KEY')]:
            e.pop(k)
        e['CAIRN_DEMO_AUTOSEED'] = '0'  # most tests load their own workspace through /api/bootstrap; the ones about start-up ask for it
        e.update(env or {})
        cmd = [sys.executable, os.path.join(ROOT, 'server', 'server.py'), '--port', str(self.port)] + (args or [])
        self.proc = subprocess.Popen(cmd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.url = f'{self.scheme}://localhost:{self.port}'
        ctx = ssl._create_unverified_context() if tls else None
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + '/api/health', timeout=1, context=ctx)
                return
            except Exception:
                if self.proc.poll() is not None:
                    raise RuntimeError('Server exited: ' + self.proc.stdout.read())
                time.sleep(0.1)
        raise RuntimeError('Server did not start')

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        if self.proc.stdout:
            self.proc.stdout.close()
        shutil.rmtree(self.dir, ignore_errors=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Client:
    def __init__(self, server, token=None, follow=True, csrf=True):
        self.base = server.url
        handlers = [urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())]
        if server.scheme == 'https':
            handlers.append(urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
        if not follow:
            handlers.append(NoRedirect())
        self.op = urllib.request.build_opener(*handlers)
        self.token, self.csrf = token, csrf
        self.last_headers = {}

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        h = {'Content-Type': 'application/json'}
        if self.csrf:
            h['X-Cairn'] = '1'
        if self.token:
            h['Authorization'] = 'Bearer ' + self.token
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with self.op.open(req) as r:
                self.last_headers = dict(r.headers)
                raw = r.read()
                return r.status, (json.loads(raw) if raw and 'json' in r.headers.get('Content-Type', '') else raw)
        except urllib.error.HTTPError as e:
            self.last_headers = dict(e.headers)
            raw = e.read()
            try:
                return e.code, json.loads(raw or b'{}')
            except ValueError:
                return e.code, raw

    def login(self, who, password=DEMO_PASSWORD):
        return self.call('POST', '/api/login', {'email': f'{who}@harbor.example', 'password': password})[0]


def bootstrapped_server(**kw):
    """A server whose workspace is loaded and whose demo sources have been scanned and checked."""
    ws = seed_workspace()
    if ws is None:
        return None
    srv = Server(**kw)
    c = Client(srv)
    assert c.login('priya') == 200
    st, r = c.call('POST', '/api/bootstrap', {'workspace': ws})
    assert st == 200, r
    return srv
