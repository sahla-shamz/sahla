"""Exercise the Cyllo Auth Gateway locally, end to end."""
import base64, json, re, sys, time, urllib.parse as up, requests

ODOO = 'http://localhost:8071'          # stands in for login.cyllo.com
SITE = 'http://127.0.0.1:9000'          # stands in for cyllo.com (Next.js)
USER, PWD = 'portal@cyllo.test', 'Test1234!'
fails = []

def check(label, got, want=True):
    ok = (got == want)
    if not ok: fails.append(f"{label}\n      got:  {got!r}\n      want: {want!r}")
    print(f"{'ok  ' if ok else 'FAIL'} {label} -> {got!r}")

def decode(tok):
    p = tok.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(p + '=' * (-len(p) % 4)))

def do_login(return_to, password=PWD):
    s = requests.Session()
    url = f'{ODOO}/login'
    if return_to is not None:
        url += '?return_to=' + up.quote(return_to, safe='')
    r = s.get(url); assert r.status_code == 200, r.status_code
    tok = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text)
    assert tok, 'no csrf_token on /login'
    data = {'login': USER, 'password': password, 'csrf_token': tok.group(1)}
    if return_to is not None: data['return_to'] = return_to
    return s, s.post(url, data=data, allow_redirects=False)

print("=== 1. branded pages render ===")
for path in ('/login', '/signup', '/reset-password'):
    check(f"GET {path}", requests.get(ODOO + path).status_code, 200)
check("login page has a CSRF token",
      'csrf_token' in requests.get(ODOO + '/login').text)

print("\n=== 2. bad credentials are refused ===")
_, bad = do_login(f'{SITE}/dashboard', password='WRONG')
check("wrong password re-renders (no redirect)", bad.status_code, 200)
check("shows an error", 'Wrong login/password' in bad.text)

print("\n=== 3. Odoo -> Next.js handoff (the main phase-1 flow) ===")
s, res = do_login(f'{SITE}/dashboard')
check("login redirects", res.status_code in (301, 302, 303))
loc = res.headers.get('Location', '')
check("redirects to the Next.js callback", loc.startswith(f'{SITE}/auth/odoo/callback'))
check("Referrer-Policy blocks token leak via Referer",
      res.headers.get('Referrer-Policy'), 'no-referrer')
qs = up.parse_qs(up.urlsplit(loc).query)
if 'token' not in qs:
    sys.exit(
        "\nNo token in the redirect. This flow needs the Next.js host to NOT be\n"
        "an Odoo host, otherwise Odoo just redirects to it directly. Set:\n"
        "    cyllo_auth_gateway.odoo_hosts = localhost\n"
        f"(current redirect was: {loc})")
token = qs['token'][0]
payload = decode(token)
print(f"     token payload: {json.dumps({k: payload[k] for k in ('iss','aud','sub','email','jti','return_to')}, indent=None)}")
check("audience is nextjs", payload['aud'], 'nextjs')
check("issuer is the login host", payload['iss'], 'http://localhost:8071')
check("return_to is carried inside the token", payload['return_to'], f'{SITE}/dashboard')
check("short lifetime", 0 < payload['exp'] - payload['iat'] <= 90)

print("\n=== 4. the site verifies the token (mock Next.js) ===")
cb = requests.get(loc)
check("callback accepts it", cb.status_code, 200)
body = cb.json()
check("identity delivered", body.get('email'), USER)
check("callback sees return_to", body.get('return_to'), f'{SITE}/dashboard')

print("\n=== 5. tampering is rejected ===")
bad_sig = token[:-4] + ('aaaa' if not token.endswith('aaaa') else 'bbbb')
check("tampered signature refused", requests.get(f'{SITE}/auth/odoo/callback?token={bad_sig}').status_code, 401)
h, p, sg = token.split('.')
forged = json.loads(base64.urlsafe_b64decode(p + '=' * (-len(p) % 4)))
forged['sub'] = '1'
newp = base64.urlsafe_b64encode(json.dumps(forged, sort_keys=True, separators=(',', ':')).encode()).rstrip(b'=').decode()
check("forged payload (sub=admin) refused",
      requests.get(f'{SITE}/auth/odoo/callback?token={h}.{newp}.{sg}').status_code, 401)

print("\n=== 6. replay: does the SAME nextjs token work twice? ===")
again = requests.get(loc)
print(f"     second use of the same token -> HTTP {again.status_code} {again.json().get('error','accepted')}")
print("     (blocked only because the MOCK keeps its own jti set --")
print("      Odoo exposes no /sso/nextjs/consume, so it cannot enforce this)")

print("\n=== 7. open-redirect: an unlisted return_to must be dropped ===")
s2, ev = do_login('https://evil.example.com/steal')
check("evil host not honoured", 'evil.example.com' not in ev.headers.get('Location', ''))
print(f"     fell back to: {ev.headers.get('Location','')[:70]}")

print("\n=== 8. logout ===")
lo = s.get(f'{ODOO}/logout', allow_redirects=False)
check("logout redirects", lo.status_code in (301, 302, 303))
me = s.get(f'{ODOO}/web/session/get_session_info', allow_redirects=False)
check("session really gone", me.status_code in (401, 302, 303, 400))

print()
if fails:
    print(f"{len(fails)} FAILURE(S):"); [print("  - " + f) for f in fails]; sys.exit(1)
print("AUTH GATEWAY FLOW OK")
