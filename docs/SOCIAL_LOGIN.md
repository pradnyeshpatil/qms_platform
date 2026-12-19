# Social sign-in (Google)

Code: `backend/apps/social_auth/`, `frontend/src/features/auth/Social.tsx`. Tests: `backend/tests/test_social_auth.py`, `frontend/src/features/auth/social.test.tsx`.

## What it does

"Continue with Google" on the login page, "Sign up with ..." on the register page, and a matching option on the invitation page.

| Where | Result |
|---|---|
| Login | Signs in the user whose email the provider has **verified**. No account for that email: the page says so (nothing is created). |
| Register | Needs a company name and workspace first. Creates the company, a password-less Company Admin (email marked verified) and the usual trial. An email that already has an account is refused ("sign in instead"). |
| Invitation | Accepts the invitation without choosing a password, but only when the provider's verified email **is the invited address**. |

Platform staff can never use it (they keep their own sign-in). Accounts created this way have no password; they can set one with "Forgot your password".

## Security rules (all covered by tests)

* OpenID Connect authorization-code flow. PKCE is used. The ID token is verified here: signature against the provider's published keys, issuer, audience, expiry and our own nonce. `alg: none` and unknown key ids are refused; rotated keys are re-fetched once.
* `state` is signed and expires in 10 minutes. A short-lived cookie ties the flow to the browser that started it (login-CSRF defence); a missing or wrong cookie is refused.
* The provider's `sub` identifies a returning user, not the email, so a changed email does not matter and cannot be used to take over an account.
* An unverified provider email is never used to find or create anything.
* **Pre-hijack defence:** if an account with a password exists for that address but its email was never verified, the first social sign-in removes the password (and so ends every session of that account). Whoever registered it first with a password can no longer get in.
* Errors send the browser back to the originating page with `?social_error=<code>`; messages live in `Social.tsx`.

## Turn on Google

1. Google Cloud Console, **APIs & Services > Credentials > Create credentials > OAuth client ID**, type **Web application**. (First time: configure the consent screen, scopes `openid`, `email`, `profile`.)
2. **Authorized redirect URI:** `http://localhost:5173/api/v1/auth/social/google/callback/` for local work, plus your real domain's equivalent in production. The path must match exactly, including the trailing slash.
3. Put the client ID and secret in the backend environment as `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`, then restart the backend. The button appears on its own.

The redirect goes through the Vite proxy (`/api` is forwarded to Django), so the callback and the session cookie share the `localhost:5173` origin.

## Not done

Linking or unlinking a provider from an account page, MFA for company users, and other providers (Microsoft, Apple). Apple was dropped for now: it needs a paid developer account and a public HTTPS domain.

Verified live against Google locally (sign-up and login). The automated tests fake the network at one seam (`providers.fetch_identity`) and verify real signed tokens.
