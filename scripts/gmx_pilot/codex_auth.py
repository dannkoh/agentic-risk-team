"""Credentials for the user-supplied Codex subscription transport.

Adapted from the supplied handover, using only the standard library. This is
transport authentication, not a Codex agent or a substitute for API billing.
No credentials are loaded or refreshed merely by constructing this object.
The adjacent lock coordinates our experiment processes; the Codex app need not
honour that lock, so an independently changed auth file is never overwritten.
"""
from __future__ import annotations

import base64
import contextlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

CODEX_RESPONSES_URL = 'https://chatgpt.com/backend-api/codex/responses'
CODEX_OAUTH_TOKEN_URL = 'https://auth.openai.com/oauth/token'
CODEX_OAUTH_CLIENT_ID = 'app_EMoamEEZ73f0CkXaXp7hrann'
CODEX_ORIGINATOR = 'codex_cli_rs'


class CodexSubscriptionAuthError(RuntimeError):
    """Safe diagnostic; credentials and authentication response bodies omitted."""


class NoRedirects(HTTPRedirectHandler):
    """Never forward bearer credentials, or a refresh body, through redirects."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class CodexSubscriptionCredentials:
    access_token: str = field(repr=False)
    account_id: str = field(repr=False)
    fedramp: bool = False


def _decode_jwt_payload(token):
    if not isinstance(token, str):
        raise CodexSubscriptionAuthError('Codex auth contains an invalid JWT.')
    try:
        part = token.split('.')[1]
        value = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
    except (IndexError, ValueError, UnicodeError):
        raise CodexSubscriptionAuthError('Codex auth contains an invalid JWT.') from None
    if not isinstance(value, dict):
        raise CodexSubscriptionAuthError('Codex JWT payload must be an object.')
    return value


class CodexAuthStore:
    def __init__(self, codex_home=None, *, refresh_margin_s=300, opener=None):
        configured = codex_home or os.environ.get('CODEX_HOME')
        self.codex_home = Path(configured).expanduser() if configured else Path.home()/'.codex'
        self.auth_path = self.codex_home/'auth.json'
        self.lock_path = self.codex_home/'.gmx-auth-refresh.lock'
        if type(refresh_margin_s) not in (int, float) or not math.isfinite(refresh_margin_s) or refresh_margin_s < 0:
            raise ValueError('refresh_margin_s must be a finite nonnegative number.')
        self.refresh_margin_s = refresh_margin_s
        self._thread_lock = threading.Lock()
        self._opener = opener or build_opener(NoRedirects())

    def _load(self):
        try:
            raw = self.auth_path.read_bytes()
            payload = json.loads(raw)
        except (OSError, ValueError):
            raise CodexSubscriptionAuthError('Cannot read Codex auth.json; sign in to Codex.') from None
        if not isinstance(payload, dict) or str(payload.get('auth_mode', '')).lower() != 'chatgpt':
            raise CodexSubscriptionAuthError('Codex subscription transport requires ChatGPT authentication.')
        if not isinstance(payload.get('tokens'), dict):
            raise CodexSubscriptionAuthError('Codex auth.json has no token data.')
        return payload, raw

    @staticmethod
    def _credentials(payload):
        tokens = payload['tokens']
        access, account = tokens.get('access_token'), tokens.get('account_id')
        if not isinstance(access, str) or not access or not isinstance(account, str) or not account:
            raise CodexSubscriptionAuthError('Codex auth.json lacks an access token or account identifier.')
        id_token = tokens.get('id_token')
        auth_claims = _decode_jwt_payload(id_token).get('https://api.openai.com/auth', {}) if id_token else {}
        return CodexSubscriptionCredentials(access, account,
            isinstance(auth_claims, dict) and auth_claims.get('chatgpt_account_is_fedramp') is True)

    def _needs_refresh(self, access_token):
        expiration = _decode_jwt_payload(access_token).get('exp')
        if expiration is None:
            return False
        if type(expiration) not in (int, float) or not math.isfinite(expiration):
            raise CodexSubscriptionAuthError('Codex access-token expiration is invalid.')
        return expiration <= time.time() + self.refresh_margin_s

    @contextlib.contextmanager
    def _process_lock(self):
        # This implementation runs on the project's Unix host. Do not silently
        # lose inter-process exclusion on an unsupported platform.
        import fcntl
        with self.lock_path.open('a+b') as handle:
            os.chmod(self.lock_path, 0o600)
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _persist(self, payload, original):
        try:
            if self.auth_path.read_bytes() != original:
                raise CodexSubscriptionAuthError('Codex authentication changed during refresh; it was not overwritten. Reconcile by signing in again if needed.')
            descriptor, name = tempfile.mkstemp(prefix='.gmx-auth-', suffix='.tmp', dir=self.codex_home)
            temporary = Path(name)
            try:
                with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
                    json.dump(payload, handle, separators=(',', ':'))
                    handle.write('\n')
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(temporary, 0o600)
                # The compare above reduces races with the app but cannot make
                # a non-cooperating writer participate in our advisory lock.
                os.replace(temporary, self.auth_path)
            finally:
                temporary.unlink(missing_ok=True)
        except OSError:
            raise CodexSubscriptionAuthError('Could not persist refreshed Codex authentication.') from None

    def _refresh(self, payload, original):
        refresh = payload['tokens'].get('refresh_token')
        if not isinstance(refresh, str) or not refresh:
            raise CodexSubscriptionAuthError('Codex refresh token is missing; sign in to Codex again.')
        request = Request(CODEX_OAUTH_TOKEN_URL, method='POST',
            headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
            data=json.dumps({'client_id': os.environ.get('CODEX_APP_SERVER_LOGIN_CLIENT_ID', CODEX_OAUTH_CLIENT_ID),
                             'grant_type': 'refresh_token', 'refresh_token': refresh}).encode())
        # Refresh-token rotation may have succeeded despite a lost response.
        # Avoid automatic retries with a possibly consumed refresh token.
        try:
            with self._opener.open(request, timeout=30) as response:
                refreshed = json.load(response)
        except HTTPError as error:
            status = error.code
            error.close()
            raise CodexSubscriptionAuthError(f'Codex token refresh failed with HTTP {status}; sign in again if required.') from None
        except (URLError, OSError, ValueError):
            raise CodexSubscriptionAuthError('Codex token refresh failed or returned invalid JSON; no automatic refresh retry.') from None
        if not isinstance(refreshed, dict) or not isinstance(refreshed.get('access_token'), str) or not refreshed['access_token']:
            raise CodexSubscriptionAuthError('Codex refresh did not return a new access token; previous credentials were not overwritten.')
        for key in ('access_token', 'id_token', 'refresh_token'):
            value = refreshed.get(key)
            if isinstance(value, str) and value:
                payload['tokens'][key] = value
        updated = self._credentials(payload)
        if self._needs_refresh(updated.access_token):
            raise CodexSubscriptionAuthError('Codex refresh returned an already-expiring access token; credentials were not overwritten.')
        payload['last_refresh'] = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        self._persist(payload, original)
        return updated

    def credentials(self):
        with self._thread_lock:
            payload, original = self._load()
            current = self._credentials(payload)
            if not self._needs_refresh(current.access_token):
                return current
            with self._process_lock():
                payload, original = self._load()
                current = self._credentials(payload)
                if not self._needs_refresh(current.access_token):
                    return current
                return self._refresh(payload, original)
