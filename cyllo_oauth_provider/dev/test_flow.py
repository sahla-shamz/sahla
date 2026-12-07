#!/usr/bin/env python3
"""Exercise the provider over HTTP (no customer database needed).

    python dev/test_flow.py [http://127.0.0.1:8070]

Needs `requests`, plus the data from dev/setup_provider.py
(test user Alice and the trusted pattern http://localhost:*/auth_oauth/signin).
"""
import re
import sys
from urllib.parse import parse_qs, urlsplit

import requests

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8070").rstrip("/")
CB = "/auth_oauth/signin"
TRUSTED = "http://localhost:8069" + CB            # matches the localhost pattern
UNKNOWN = "https://customer.example.com" + CB     # valid but not trusted -> confirmation
STATE = '{"d":"customer_db","p":1}'
CLIENT_ID = "any-database-uuid-1234"              # accepted as-is, only logged


def params(redirect, **kw):
    p = {"client_id": CLIENT_ID, "redirect_uri": redirect, "response_type": "token",
         "scope": "userinfo", "state": STATE}
    p.update(kw)
    return p


def check(label, ok):
    print(("PASS  " if ok else "FAIL  ") + label)
    if not ok:
        check.failed = True


check.failed = False
s = requests.Session()


def token_from(resp):
    frag = parse_qs(urlsplit(resp.headers.get("Location", "")).fragment)
    return frag.get("access_token", [""])[0], frag


def tokeninfo(token, redirect=None):
    p = {"access_token": token}
    if redirect is not None:
        p["redirect_uri"] = redirect
    return requests.get(BASE + "/oauth2/tokeninfo", params=p)


# --- login -----------------------------------------------------------------
r = s.get(BASE + "/oauth2/auth", params=params(TRUSTED), allow_redirects=False)
check("anonymous -> redirected to /web/login",
      r.status_code in (302, 303) and "/web/login" in r.headers.get("Location", ""))
page = s.get(BASE + "/web/login").text
csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', page).group(1)
r = s.post(BASE + "/web/login", allow_redirects=False, data={
    "login": "alice@example.com", "password": "alice-pass-123", "csrf_token": csrf})
check("login works", r.status_code in (302, 303))

# --- trusted address: straight through --------------------------------------
r = s.get(BASE + "/oauth2/auth", params=params(TRUSTED), allow_redirects=False)
tok, frag = token_from(r)
check("trusted address: redirected with #access_token, no confirmation",
      r.headers.get("Location", "").startswith(TRUSTED + "#") and bool(tok))
check("state returned unchanged", frag.get("state") == [STATE])

r = tokeninfo(tok, TRUSTED)
info = r.json() if r.ok else {}
check("tokeninfo with the right redirect_uri returns user_id/email/name",
      r.ok and info.get("email") == "alice@example.com" and info.get("user_id") and info.get("name"))
print("      ", info)
check("replay of the same token is rejected", tokeninfo(tok, TRUSTED).status_code == 400)

# --- token binding -----------------------------------------------------------
tok, _ = token_from(s.get(BASE + "/oauth2/auth", params=params(TRUSTED), allow_redirects=False))
check("token used from ANOTHER address is rejected",
      tokeninfo(tok, "https://evil.example" + CB).status_code == 400)
check("...and that attempt burns it (the real site can no longer use it either)",
      tokeninfo(tok, TRUSTED).status_code == 400)
tok, _ = token_from(s.get(BASE + "/oauth2/auth", params=params(TRUSTED), allow_redirects=False))
check("token with NO redirect_uri is rejected (binding is on)", tokeninfo(tok).status_code == 400)
check("garbage token is rejected", tokeninfo("garbage", TRUSTED).status_code == 400)

# --- unknown address: confirmation screen ------------------------------------
r = s.get(BASE + "/oauth2/auth", params=params(UNKNOWN), allow_redirects=False)
check("unknown address: confirmation page, no redirect, no token",
      r.status_code == 200 and "Location" not in r.headers and "Continue" in r.text)
check("confirmation page cannot be framed", r.headers.get("X-Frame-Options") == "DENY")
m = re.search(r'name="csrf_token"\s+value="([^"]+)"', r.text)
csrf = m.group(1) if m else ""

r = s.post(BASE + "/oauth2/auth", allow_redirects=False,
           data=dict(params(UNKNOWN), confirm="1"))
check("confirm WITHOUT csrf token is refused", r.status_code in (400, 403))
r = s.post(BASE + "/oauth2/auth", allow_redirects=False,
           data=dict(params(UNKNOWN), confirm="1", csrf_token=csrf))
tok, _ = token_from(r)
check("confirm with csrf -> redirected to the unknown address with a token",
      r.headers.get("Location", "").startswith(UNKNOWN + "#") and bool(tok))
check("that token validates only for that address",
      tokeninfo(tok, UNKNOWN).ok)
r = s.post(BASE + "/oauth2/auth", allow_redirects=False,
           data=dict(params(UNKNOWN), cancel="1", csrf_token=csrf))
check("cancel -> no redirect, no token", r.status_code == 200 and "Location" not in r.headers)

# --- client_id is not trusted or required ------------------------------------
r = s.get(BASE + "/oauth2/auth", params=params(TRUSTED, client_id=""), allow_redirects=False)
check("empty client_id still works (it is not used for trust)", "#access_token=" in r.headers.get("Location", ""))

# --- hostile redirect_uri values: plain 400, never a redirect ----------------
for bad in ("https://evil.example/other/path",
            "http://customer.example.com" + CB,
            "http://localhost:8069.evil.example" + CB,
            "http://localhost:8069@evil.example" + CB,
            "https://customer.example.com" + CB + "?x=1",
            "javascript:alert(1)"):
    r = s.get(BASE + "/oauth2/auth", params=params(bad), allow_redirects=False)
    check("bad redirect_uri gets 400, no redirect: " + bad,
          r.status_code == 400 and "Location" not in r.headers)
r = s.get(BASE + "/oauth2/auth", params=params(TRUSTED, response_type="code"), allow_redirects=False)
check("response_type=code gets 400 (only token supported)", r.status_code == 400)

sys.exit(1 if check.failed else 0)
