#!/usr/bin/env python3
"""Mock of the cyllo.com Next.js callback.

Doubles as reference logic for the real callback: this is exactly what the
Next.js side has to do with the token Odoo hands it.
"""
import base64, hashlib, hmac, json, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit, parse_qs

SECRET = sys.argv[1].encode()
ISSUER = sys.argv[2]
PORT = int(sys.argv[3])
SEEN_JTI = set()          # Next.js must keep its own replay store: Odoo
                          # exposes no endpoint to consume a 'nextjs' token.

def b64url_decode(v):
    return base64.urlsafe_b64decode(v + "=" * (-len(v) % 4))

def verify(token):
    """Return (payload, None) or (None, reason)."""
    try:
        header_b64, payload_b64, sig_b64 = token.split(".")
    except ValueError:
        return None, "malformed token"

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected = base64.urlsafe_b64encode(
        hmac.new(SECRET, signing_input, hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    if not hmac.compare_digest(expected, sig_b64):
        return None, "bad signature"

    header = json.loads(b64url_decode(header_b64))
    if header.get("alg") != "HS256":
        return None, f"unexpected alg {header.get('alg')!r}"

    p = json.loads(b64url_decode(payload_b64))
    if p.get("iss") != ISSUER:
        return None, f"bad issuer {p.get('iss')!r}"
    if p.get("aud") != "nextjs":
        return None, f"bad audience {p.get('aud')!r}"
    if int(p.get("exp", 0)) < int(time.time()):
        return None, "expired"
    jti = p.get("jti")
    if not jti:
        return None, "missing jti"
    if jti in SEEN_JTI:
        return None, "REPLAY: jti already used"
    SEEN_JTI.add(jti)
    return p, None

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        parts = urlsplit(self.path)
        if parts.path != "/auth/odoo/callback":
            self.send_response(404); self.end_headers(); return
        token = (parse_qs(parts.query).get("token") or [""])[0]
        payload, err = verify(token)
        body = json.dumps(
            {"ok": False, "error": err} if err else
            {"ok": True, "sub": payload["sub"], "email": payload.get("email"),
             "name": payload.get("name"), "return_to": payload.get("return_to", ""),
             "jti": payload["jti"], "ttl_left": int(payload["exp"] - time.time())},
            indent=2).encode()
        print(f"[callback] {'OK  ' if not err else 'FAIL'} {err or payload.get('email')}",
              flush=True)
        self.send_response(200 if not err else 401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass

print(f"mock next.js callback listening on http://127.0.0.1:{PORT}"
      f"/auth/odoo/callback (issuer={ISSUER})", flush=True)
HTTPServer(("127.0.0.1", PORT), H).serve_forever()
