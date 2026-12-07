# -*- coding: utf-8 -*-
"""Pure helpers (no Odoo imports) so they can be unit tested on their own."""
import re
from urllib.parse import urlsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1"}
REQUIRED_PATH = "/auth_oauth/signin"   # the only callback path auth_oauth uses
_BAD_CHARS = "\\\r\n\t "
_LOCAL_PORT_WILDCARD = re.compile(r"(localhost|127\.0\.0\.1):\*")


def _split(uri, check_port=True):
    try:
        parts = urlsplit(uri)
        if check_port:
            parts.port  # raises ValueError on a bad port
    except ValueError:
        return None
    return parts


def redirect_uri_valid(uri):
    """Is this a redirect_uri we would ever send a token to (trusted or not)?

    https only (plain http only for localhost), the callback path only, and no
    userinfo / query / fragment / backslash tricks.
    """
    if not uri or not isinstance(uri, str) or len(uri) > 2000:
        return False
    if any(c in uri for c in _BAD_CHARS):
        return False
    parts = _split(uri)
    if parts is None:
        return False
    host = (parts.hostname or "").lower()
    if not host or parts.username or parts.password or parts.query or parts.fragment:
        return False
    if parts.path != REQUIRED_PATH:
        return False
    return parts.scheme == "https" or (parts.scheme == "http" and host in LOCAL_HOSTS)


def pattern_error(pattern):
    """Return a message if `pattern` is not an acceptable trusted pattern, else None."""
    pattern = (pattern or "").strip()
    if not pattern or any(c in pattern for c in _BAD_CHARS):
        return "Empty pattern or forbidden characters."
    parts = _split(pattern, check_port=False)
    if parts is None:
        return "Not a valid URL."
    if parts.username or parts.password or parts.query or parts.fragment:
        return "No user info, query or fragment allowed."
    if parts.path != REQUIRED_PATH:
        return "Path must be exactly %s." % REQUIRED_PATH
    if parts.scheme not in ("http", "https"):
        return "Scheme must be https (http only for localhost)."
    if parts.scheme == "http" and (parts.hostname or "") not in LOCAL_HOSTS:
        return "Plain http is only allowed for localhost / 127.0.0.1."
    netloc = parts.netloc.lower()
    if "*" in netloc:
        ok_local = _LOCAL_PORT_WILDCARD.fullmatch(netloc)
        ok_domain = (netloc.startswith("*.") and "*" not in netloc[1:]
                     and ":" not in netloc and netloc.count(".") >= 2)
        if not (ok_local or ok_domain):
            return ("Wildcard is only allowed as '*.example.com' (two labels after it) "
                    "or as a localhost port.")
    return None


def _netloc_regex(netloc_pattern):
    # '*' stands for exactly one DNS label / port number: [a-z0-9-]+ (no dots).
    parts = [re.escape(p) for p in netloc_pattern.lower().split("*")]
    return re.compile("[a-z0-9-]+".join(parts))


def redirect_uri_trusted(uri, patterns):
    """True if `uri` is valid AND matches a trusted pattern.

    Scheme and path must be equal; '*' in the host matches a single label, so
    https://*.cyllo.com/auth_oauth/signin matches https://acme.cyllo.com/... but
    not https://evil.com/x.cyllo.com/... nor https://a.b.cyllo.com/...
    """
    if not redirect_uri_valid(uri):
        return False
    parts = urlsplit(uri)
    for pattern in patterns:
        pat = _split(pattern.strip(), check_port=False)
        if pat is None or pat.scheme != parts.scheme or pat.path != parts.path:
            continue
        if _netloc_regex(pat.netloc).fullmatch(parts.netloc.lower()):
            return True
    return False
