"""OpenID Connect plumbing for Google: authorization URL, code exchange, ID-token verification.

Everything that touches the network goes through `_http_json` / `_post_form` so tests can replace it. The ID token's
signature (against the provider's published keys), issuer, audience, expiry and our nonce are all checked here;
nothing about a user is trusted before that.
"""
import base64
import hashlib
import hmac
import json
import urllib.parse
import urllib.request
from dataclasses import dataclass

import jwt
from django.conf import settings
from django.core.cache import cache

PROVIDERS = {
    "google": {
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "jwks_url": "https://www.googleapis.com/oauth2/v3/certs",
        "issuers": ["https://accounts.google.com", "accounts.google.com"],
    },
}
HTTP_TIMEOUT = 10


class ProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Identity:
    provider: str
    subject: str
    email: str
    email_verified: bool
    first_name: str = ""
    last_name: str = ""


def client_id(provider: str) -> str:
    return getattr(settings, f"{provider.upper()}_OAUTH_CLIENT_ID", "") or ""


def enabled(provider: str) -> bool:
    if provider not in PROVIDERS:
        return False
    return bool(client_id("google") and settings.GOOGLE_OAUTH_CLIENT_SECRET)


def redirect_uri(provider: str) -> str:
    return f"{settings.SOCIAL_REDIRECT_BASE.rstrip('/')}/api/v1/auth/social/{provider}/callback/"


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def authorization_url(provider: str, *, state: str, nonce: str, verifier: str) -> str:
    params = {
        "client_id": client_id(provider), "redirect_uri": redirect_uri(provider), "response_type": "code",
        "state": state, "nonce": nonce,
    }
    params |= {"scope": "openid email profile", "code_challenge": pkce_challenge(verifier),
               "code_challenge_method": "S256", "prompt": "select_account"}
    return f"{PROVIDERS[provider]['auth_url']}?{urllib.parse.urlencode(params)}"


def client_secret(provider: str) -> str:
    return settings.GOOGLE_OAUTH_CLIENT_SECRET


# --- network (patched in tests) ------------------------------------------------------------------------------

def _http_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as r:  # noqa: S310 (fixed https provider URLs)
        return json.loads(r.read())


def _post_form(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:  # noqa: S310
        return json.loads(r.read())


def _jwks(provider: str, *, refresh: bool = False) -> list[dict]:
    key = f"social-jwks:{provider}"
    keys = None if refresh else cache.get(key)
    if keys is None:
        keys = _http_json(PROVIDERS[provider]["jwks_url"]).get("keys", [])
        cache.set(key, keys, 3600)
    return keys


# --- verification --------------------------------------------------------------------------------------------

def exchange_code(provider: str, code: str, verifier: str) -> str:
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(provider),
            "client_id": client_id(provider), "client_secret": client_secret(provider), "code_verifier": verifier}
    try:
        token = _post_form(PROVIDERS[provider]["token_url"], data).get("id_token")
    except Exception as e:  # network or a 4xx from the provider (bad / reused code)
        raise ProviderError("provider_error", "The sign-in provider rejected the request. Please try again.") from e
    if not token:
        raise ProviderError("provider_error", "The sign-in provider did not return an identity.")
    return token


def verify_id_token(provider: str, token: str, nonce: str) -> dict:
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        key = next((k for k in _jwks(provider) if k.get("kid") == kid), None) \
            or next((k for k in _jwks(provider, refresh=True) if k.get("kid") == kid), None)  # keys rotate
        if key is None:
            raise ProviderError("invalid_token", "Could not verify your sign-in.")
        claims = jwt.decode(
            token, jwt.PyJWK.from_dict(key).key, algorithms=["RS256"], audience=client_id(provider),
            issuer=PROVIDERS[provider]["issuers"], options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except ProviderError:
        raise
    except (jwt.PyJWTError, ValueError, KeyError) as e:
        raise ProviderError("invalid_token", "Could not verify your sign-in.") from e
    if not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
        raise ProviderError("invalid_token", "Could not verify your sign-in.")
    return claims


def identity_from_claims(provider: str, claims: dict) -> Identity:
    verified = claims.get("email_verified")
    return Identity(
        provider=provider, subject=str(claims["sub"]), email=(claims.get("email") or "").strip().lower(),
        email_verified=verified is True or str(verified).lower() == "true",
        first_name=(claims.get("given_name") or "")[:100],
        last_name=(claims.get("family_name") or "")[:100],
    )


def fetch_identity(provider: str, code: str, *, nonce: str, verifier: str) -> Identity:
    """Code -> verified identity. The single seam tests replace to avoid the network."""
    return identity_from_claims(provider, verify_id_token(provider, exchange_code(provider, code, verifier), nonce))
