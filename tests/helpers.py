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
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
DEMO_PASSWORD = 'harbor-demo'

# In-process code never builds a real Anthropic client, and never picks up a developer's `ant auth login` profile or API key.
os.environ['CAIRN_AI_OFFLINE'] = '1'
for _k in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN'):
    os.environ.pop(_k, None)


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
        for k in [k for k in e if k.startswith('CAIRN_OIDC') or k in ('CAIRN_PUBLIC_URL', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')]:
            e.pop(k)
        e['CAIRN_AI_OFFLINE'] = '1'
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


# ---------------------------------------------------------------- AI fakes
# Named like the SDK's classes, so ai._classify treats them the same way without importing anthropic.
class APIConnectionError(Exception):
    pass


class APITimeoutError(APIConnectionError):
    pass


class APIStatusError(Exception):
    def __init__(self, status_code=500, msg='error'):
        super().__init__(msg)
        self.status_code = status_code


class RateLimitError(APIStatusError):
    def __init__(self):
        super().__init__(429, 'rate limited')


class AuthenticationError(APIStatusError):
    def __init__(self):
        super().__init__(401, 'unauthorized')


class FakeUsage:
    def __init__(self, input_tokens=100, output_tokens=50, cache_read_input_tokens=0, cache_creation_input_tokens=0):
        self.input_tokens, self.output_tokens = input_tokens, output_tokens
        self.cache_read_input_tokens, self.cache_creation_input_tokens = cache_read_input_tokens, cache_creation_input_tokens


class FakeBlock:
    def __init__(self, type, text):
        self.type, self.text = type, text


class FakeResponse:
    def __init__(self, text='ok', stop_reason='end_turn', model='claude-opus-5-5', usage=None, thinking=False):
        self.content = ([FakeBlock('thinking', 'hmm')] if thinking else []) + [FakeBlock('text', text)]
        self.stop_reason, self.model, self.usage = stop_reason, model, usage or FakeUsage()


class _Messages:
    def __init__(self, owner, beta):
        self.owner, self.beta = owner, beta

    def create(self, **kw):
        return self.owner._answer(dict(kw, beta=self.beta))


class _Beta:
    def __init__(self, owner):
        self.messages = _Messages(owner, True)


class FakeAnthropic:
    """Stands in for anthropic.Anthropic. `script` is a list of responses, exceptions or callables taking the request kwargs,
    used in order; the last one repeats. Every request is recorded in `calls` (with 'beta': True for client.beta.messages)."""

    def __init__(self, script=None, delay=0.0):
        self.script = list(script) if isinstance(script, (list, tuple)) else [script if script is not None else FakeResponse()]
        self.delay, self.calls, self._n, self._lock = delay, [], 0, threading.Lock()
        self.messages = _Messages(self, False)
        self.beta = _Beta(self)

    def _answer(self, kw):
        with self._lock:
            self.calls.append(kw)
            item = self.script[min(self._n, len(self.script) - 1)]
            self._n += 1
        if self.delay:
            time.sleep(self.delay)
        if callable(item) and not isinstance(item, (FakeResponse, BaseException)):
            item = item(kw)
        if isinstance(item, BaseException):
            raise item
        return item


@contextmanager
def fake_ai(script=None, delay=0.0):
    import ai
    fake = FakeAnthropic(script, delay)
    ai._reset_for_tests()
    ai._set_client_for_tests(fake)
    try:
        yield fake
    finally:
        ai._set_client_for_tests(None)
        ai._reset_for_tests()


def temp_store():
    """(store, cleanup) on a fresh temp folder, for in-process tests."""
    from store import Store
    d = tempfile.mkdtemp(prefix='cairn-test-')
    return Store(os.path.join(d, 'data', 'cairn.db')), lambda: shutil.rmtree(d, ignore_errors=True)
