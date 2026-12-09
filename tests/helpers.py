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
import types
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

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
    def __init__(self, input_tokens=100, output_tokens=50, cache_read_input_tokens=0, cache_creation_input_tokens=0, cache_5m=None, cache_1h=None):
        self.input_tokens, self.output_tokens = input_tokens, output_tokens
        self.cache_read_input_tokens, self.cache_creation_input_tokens = cache_read_input_tokens, cache_creation_input_tokens
        # the per-TTL breakdown the API reports; None (the default) means the response had none
        self.cache_creation = None if cache_5m is None and cache_1h is None else types.SimpleNamespace(
            ephemeral_5m_input_tokens=cache_5m or 0, ephemeral_1h_input_tokens=cache_1h or 0)


class FakeBlock:
    def __init__(self, type, text):
        self.type, self.text = type, text


class FakeResponse:
    def __init__(self, text='ok', stop_reason='end_turn', model='claude-opus-5-5', usage=None, thinking=False):
        self.content = ([FakeBlock('thinking', 'hmm')] if thinking else []) + [FakeBlock('text', text)]
        self.stop_reason, self.model, self.usage = stop_reason, model, usage or FakeUsage()


def json_answer(obj, **kw):
    """A response whose text is the JSON of `obj`, as a structured-output call returns it."""
    return FakeResponse(text=json.dumps(obj), **kw)


class FakeBatch:
    def __init__(self, id, requests):
        self.id, self.requests = id, list(requests)
        self.processing_status = 'in_progress'
        self.request_counts = types.SimpleNamespace(processing=len(self.requests), succeeded=0, errored=0, canceled=0, expired=0)
        self.expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
        self.ended_at = None
        self.results_list = []


class FakeBatchResult:
    def __init__(self, custom_id, type, message=None, error_type=None):
        self.custom_id = custom_id
        self.result = types.SimpleNamespace(type=type, message=message, error=types.SimpleNamespace(type=error_type) if error_type else None)


class FakeBatches:
    """client.messages.batches. create() records the requests and returns a FakeBatch 'in_progress'. Tests call
    fake.end_batch(id, answer=callable(params) -> FakeResponse | 'errored' | 'expired' | 'canceled') to end it; results() then
    yields one FakeBatchResult per request in reverse order (results come in any order)."""

    def __init__(self, owner):
        self.owner, self.batches, self._n = owner, {}, 0

    def create(self, requests):
        self.owner.batch_calls.append(('create', requests))
        if self.owner.create_raises:
            raise self.owner.create_raises
        self._n += 1
        b = FakeBatch(f'msgbatch_{self._n:04d}', requests)
        self.batches[b.id] = b
        return b

    def retrieve(self, batch_id):
        self.owner.batch_calls.append(('retrieve', batch_id))
        if self.owner.retrieve_raises:
            raise self.owner.retrieve_raises
        return self.batches[batch_id]

    def results(self, batch_id):
        self.owner.batch_calls.append(('results', batch_id))
        if self.owner.results_raises:
            raise self.owner.results_raises
        return iter(list(reversed(self.batches[batch_id].results_list)))

    def cancel(self, batch_id):
        self.owner.batch_calls.append(('cancel', batch_id))
        b = self.batches[batch_id]
        if b.processing_status == 'in_progress':
            b.processing_status = 'canceling'
        return b


class _Messages:
    def __init__(self, owner, beta):
        self.owner, self.beta = owner, beta
        if not beta:
            self.batches = FakeBatches(owner)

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
        self.batch_calls = []  # ('create' | 'retrieve' | 'results' | 'cancel', argument) in order
        self.create_raises = self.retrieve_raises = self.results_raises = None
        self.messages = _Messages(self, False)
        self.beta = _Beta(self)

    def end_batch(self, batch_id, answer=None, answered=None):
        """Finish a batch. `answer` is a callable taking a request's params and returning a FakeResponse, or one of the words 'errored',
        'expired', 'canceled'; it may also be a FakeResponse. `answered` limits how many requests (from the first) get it; the rest come back
        'canceled' (after a cancel) or 'expired'."""
        b = self.messages.batches.batches[batch_id]
        was_canceling = b.processing_status == 'canceling'
        out, counts = [], dict(processing=0, succeeded=0, errored=0, canceled=0, expired=0)
        for i, rq in enumerate(b.requests):
            cid = rq['custom_id']
            res = answer
            if answered is not None and i >= answered:
                res = 'canceled' if was_canceling else 'expired'
            if res is None:
                res = 'canceled' if was_canceling else FakeResponse()
            if callable(res) and not isinstance(res, FakeResponse):
                res = res(rq['params'])
            if isinstance(res, str):
                kind = {'errored': 'errored', 'expired': 'expired', 'canceled': 'canceled'}[res]
                out.append(FakeBatchResult(cid, kind, error_type='overloaded_error' if kind == 'errored' else None))
                counts[kind] += 1
            else:
                out.append(FakeBatchResult(cid, 'succeeded', message=res))
                counts['succeeded'] += 1
        b.results_list = out
        b.request_counts = types.SimpleNamespace(**counts)
        b.processing_status = 'ended'
        b.ended_at = datetime.now(timezone.utc)
        return b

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


def sent_text(fake):
    """json.dumps of every request sent through the fake, sync and batch, for egress assertions."""
    parts = [kw for kw in fake.calls]
    for name, arg in fake.batch_calls:
        if name == 'create':
            parts.extend(arg)
    return json.dumps(parts, default=str, ensure_ascii=False)


def run_ticks(store, n=1):
    """ai_jobs.tick with every open job's last_polled_at forced old, so the poll interval never gets in the way."""
    import ai_jobs
    for _ in range(n):
        with store.db() as c:
            c.execute("UPDATE ai_jobs SET last_polled_at=NULL WHERE status IN ('running','canceling','collecting')")
        ai_jobs.tick(store)


def temp_store():
    """(store, cleanup) on a fresh temp folder, for in-process tests."""
    from store import Store
    d = tempfile.mkdtemp(prefix='cairn-test-')
    return Store(os.path.join(d, 'data', 'cairn.db')), lambda: shutil.rmtree(d, ignore_errors=True)
