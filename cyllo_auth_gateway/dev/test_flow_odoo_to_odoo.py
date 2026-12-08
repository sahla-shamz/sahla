"""Odoo -> Odoo one-time-token handoff (the cookie-less fallback).

localhost and 127.0.0.1 are two distinct hostnames that both allow plain
http, so they stand in for login.cyllo.com and apps.cyllo.com locally.
The session cookie is host-scoped, so arriving authenticated on the second
host proves the TOKEN did the work, not a shared cookie.
"""
import re, sys, urllib.parse as up, requests

A = 'http://localhost:8071'      # issuing host
B = 'http://127.0.0.1:8071'      # target host
USER, PWD = 'portal@cyllo.test', 'Test1234!'
fails = []

def check(label, got, want=True):
    ok = (got == want)
    if not ok: fails.append(f"{label}: got {got!r} want {want!r}")
    print(f"{'ok  ' if ok else 'FAIL'} {label} -> {got!r}")

def authed_session():
    s = requests.Session()
    r = s.get(f'{A}/web/login')
    tok = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text).group(1)
    s.post(f'{A}/web/login', data={'login': USER, 'password': PWD, 'csrf_token': tok},
           allow_redirects=False)
    return s

def is_authed(sess, base):
    """/my is auth='user': 200 = recognised, redirect = anonymous."""
    return sess.get(f'{base}/my', allow_redirects=False).status_code == 200

s = authed_session()
check("authenticated on host A", is_authed(s, A))

print("\n=== the cookie is host-scoped, so host B does not know us ===")
fresh = requests.Session()
fresh.cookies.update({'session_id': s.cookies.get('session_id')})
# requests keys cookies per-domain; a brand-new client on B has nothing
plain = requests.Session()
check("host B sees an anonymous visitor", is_authed(plain, B), False)

print("\n=== /sso/odoo/start mints a one-time token for host B ===")
r = s.get(f'{A}/sso/odoo/start?target=' + up.quote(f'{B}/my', safe=''),
          allow_redirects=False)
check("start redirects", r.status_code in (301, 302, 303))
loc = r.headers.get('Location', '')
check("points at host B's consume endpoint", '/sso/odoo/consume' in loc and '127.0.0.1' in loc)
check("Referrer-Policy set", r.headers.get('Referrer-Policy'), 'no-referrer')
token = up.parse_qs(up.urlsplit(loc).query).get('token', [''])[0]
print(f"     -> {loc[:78]}...")

print("\n=== host B consumes it and issues its own session ===")
b = requests.Session()
consume = b.get(loc, allow_redirects=False)
check("consume redirects", consume.status_code in (301, 302, 303))
check("lands on the requested target", consume.headers.get('Location', '').endswith('/my'))
check("now authenticated on host B (via token, not cookie)", is_authed(b, B))

print("\n=== replay is refused (Odoo-side, enforced) ===")
b2 = requests.Session()
replay = b2.get(loc, allow_redirects=False)
check("second use rejected", replay.status_code >= 400)
check("and grants no session", is_authed(b2, B), False)
print(f"     replay -> HTTP {replay.status_code}")

print("\n=== a non-Odoo target is refused ===")
r = s.get(f'{A}/sso/odoo/start?target=' + up.quote('https://evil.example.com/x', safe=''),
          allow_redirects=False)
check("forbidden or no handoff", r.status_code in (403, 400) or 'evil' not in r.headers.get('Location',''))

print()
if fails:
    print(f"{len(fails)} FAILURE(S):"); [print("  - " + f) for f in fails]; sys.exit(1)
print("ODOO->ODOO HANDOFF OK")
