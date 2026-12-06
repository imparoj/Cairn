"""Single sign-on with OpenID Connect (Okta, Microsoft Entra ID, Google Workspace, Auth0, Keycloak…).

Authorization-code flow with PKCE, for a confidential client:
  1. /api/sso/start     → redirect to the identity provider with state + PKCE challenge
  2. provider           → redirects back to /api/sso/callback?code=…&state=…
  3. Cairn exchanges the code for tokens directly with the provider over verified TLS,
     reads the user's email from the userinfo endpoint and signs them in.

Configure with environment variables:
  CAIRN_OIDC_ISSUER         e.g. https://dev-123.okta.com  (its /.well-known/openid-configuration is used)
  CAIRN_OIDC_CLIENT_ID
  CAIRN_OIDC_CLIENT_SECRET
  CAIRN_PUBLIC_URL          the address people use to reach Cairn, e.g. https://cairn.example.com
  CAIRN_OIDC_LABEL          button text, e.g. "Okta" (default: "single sign-on")
  CAIRN_OIDC_NEW_USER_ROLE  optional: create a sign-in with this role (viewer/editor) for unknown
                            people who authenticate; leave unset to admit only existing sign-ins
  CAIRN_OIDC_ALLOWED_DOMAINS optional: comma-separated email domains allowed to sign in
"""
import base64
import hashlib
import json
import os
import secrets
import ssl
import threading
import time
import urllib.parse
import urllib.request

STATE_TTL = 600
MAX_STATES = 1000  # sign-ins in progress at once; the oldest are forgotten beyond this


class SSOError(Exception):
    pass


def _local(url):
    host = urllib.parse.urlparse(url).hostname or ''
    return host in ('localhost', '127.0.0.1', '::1')


class OIDC:
    def __init__(self, env=None):
        env = env if env is not None else os.environ
        self.issuer = (env.get('CAIRN_OIDC_ISSUER') or '').rstrip('/')
        self.client_id = env.get('CAIRN_OIDC_CLIENT_ID') or ''
        self.client_secret = env.get('CAIRN_OIDC_CLIENT_SECRET') or ''
        self.public_url = (env.get('CAIRN_PUBLIC_URL') or '').rstrip('/')
        self.label = env.get('CAIRN_OIDC_LABEL') or 'single sign-on'
        self.new_user_role = env.get('CAIRN_OIDC_NEW_USER_ROLE') or ''
        self.domains = [d.strip().lower() for d in (env.get('CAIRN_OIDC_ALLOWED_DOMAINS') or '').split(',') if d.strip()]
        self._meta = None
        self._states = {}
        self._lock = threading.Lock()
        self.ctx = ssl.create_default_context()

    @property
    def enabled(self):
        return bool(self.issuer and self.client_id and self.client_secret)

    def problems(self):
        out = []
        if self.enabled and not self.issuer.startswith('https://') and not _local(self.issuer):
            out.append('CAIRN_OIDC_ISSUER must use https://')
        if self.new_user_role and self.new_user_role not in ('viewer', 'editor'):
            out.append('CAIRN_OIDC_NEW_USER_ROLE may only be viewer or editor')
        return out

    def redirect_uri(self, fallback_base):
        return (self.public_url or fallback_base.rstrip('/')) + '/api/sso/callback'

    # ---- HTTP helpers (TLS certificates are verified)
    def _get(self, url, headers=None):
        req = urllib.request.Request(url, headers=dict({'Accept': 'application/json'}, **(headers or {})))
        with urllib.request.urlopen(req, timeout=10, context=None if url.startswith('http://') else self.ctx) as r:
            return json.loads(r.read())

    def _post_form(self, url, fields):
        data = urllib.parse.urlencode(fields).encode()
        req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=10, context=None if url.startswith('http://') else self.ctx) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise SSOError(f'The identity provider refused the sign-in ({e.code}).')

    def metadata(self):
        if self._meta is None:
            m = self._get(self.issuer + '/.well-known/openid-configuration')
            for k in ('authorization_endpoint', 'token_endpoint', 'userinfo_endpoint'):
                if not m.get(k):
                    raise SSOError(f'The identity provider does not publish {k}.')
                if not m[k].startswith('https://') and not _local(m[k]):
                    raise SSOError(f'{k} must use https://')
            self._meta = m
        return self._meta

    # ---- flow
    def start(self, base_url):
        """Returns (the identity provider's address to send the browser to, the state). The caller also hands the state to the
        browser in a cookie that the callback must present, which binds the sign-in to the browser that began it."""
        if not self.enabled:
            raise SSOError('Single sign-on is not configured.')
        m = self.metadata()
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        with self._lock:
            now = time.time()
            self._states = {k: v for k, v in self._states.items() if now - v[1] < STATE_TTL}
            while len(self._states) >= MAX_STATES:  # whoever starts sign-ins in a loop can't grow this without limit
                del self._states[min(self._states, key=lambda k: self._states[k][1])]
            self._states[state] = (verifier, now, self.redirect_uri(base_url))
        q = {'response_type': 'code', 'client_id': self.client_id, 'redirect_uri': self.redirect_uri(base_url), 'scope': 'openid email profile',
             'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'}
        return m['authorization_endpoint'] + ('&' if '?' in m['authorization_endpoint'] else '?') + urllib.parse.urlencode(q), state

    def finish(self, code, state):
        """Returns (email, display name) for the person who authenticated."""
        with self._lock:
            entry = self._states.pop(state or '', None)
        if not entry or time.time() - entry[1] > STATE_TTL:
            raise SSOError('That sign-in link has expired. Please try again.')
        if not code:
            raise SSOError('The identity provider did not return a sign-in code.')
        verifier, _, redirect = entry
        m = self.metadata()
        tok = self._post_form(m['token_endpoint'], {'grant_type': 'authorization_code', 'code': code, 'redirect_uri': redirect,
                                                   'client_id': self.client_id, 'client_secret': self.client_secret, 'code_verifier': verifier})
        access = tok.get('access_token')
        if not access:
            raise SSOError('The identity provider did not return an access token.')
        info = self._get(m['userinfo_endpoint'], {'Authorization': 'Bearer ' + access})
        email = (info.get('email') or '').strip().lower()
        if not email:
            raise SSOError('Your identity provider did not share an email address with Cairn.')
        # An identity provider that says the address is not verified is refused (false, or the string "false", which some send).
        # A provider that doesn't report email_verified at all is accepted: many don't, and the account must already exist or
        # CAIRN_OIDC_NEW_USER_ROLE be set. Restrict CAIRN_OIDC_ALLOWED_DOMAINS if you don't trust the provider's addresses.
        verified = info.get('email_verified')
        if verified is False or (isinstance(verified, str) and verified.strip().lower() == 'false'):
            raise SSOError('Your email address is not verified with the identity provider.')
        if self.domains and email.rsplit('@', 1)[-1] not in self.domains:
            raise SSOError('Your email domain is not allowed to sign in to Cairn.')
        return email, (info.get('name') or email.split('@')[0]).strip()[:120]
