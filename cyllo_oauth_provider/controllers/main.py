# -*- coding: utf-8 -*-
import logging
from urllib.parse import quote, urlencode, urlsplit

from markupsafe import escape

from odoo import http
from odoo.http import request

from ..tools import redirect_uri_valid

_logger = logging.getLogger(__name__)

NO_STORE = [("Cache-Control", "no-store"), ("Pragma", "no-cache")]
PAGE_HEADERS = NO_STORE + [
    ("Content-Type", "text/html; charset=utf-8"),
    ("X-Frame-Options", "DENY"),                       # nobody may frame the confirm button
    ("Content-Security-Policy", "frame-ancestors 'none'"),
]

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Cyllo login</title>
<style>
 body{font-family:system-ui,sans-serif;background:#f4f5f7;margin:0;padding:48px 16px;color:#222}
 .card{max-width:440px;margin:0 auto;background:#fff;border-radius:10px;padding:28px;box-shadow:0 2px 12px rgba(0,0,0,.08)}
 h1{font-size:20px;margin:0 0 12px}
 .host{font-weight:700;word-break:break-all;background:#f0f0f0;padding:2px 6px;border-radius:4px}
 .warn{font-size:14px;color:#666;margin:14px 0 22px}
 button{font-size:15px;padding:10px 18px;border-radius:6px;border:1px solid #ccc;background:#fff;cursor:pointer;margin-right:8px}
 button.go{background:#714b67;color:#fff;border-color:#714b67}
</style></head><body><div class="card">%s</div></body></html>"""


class CylloOAuthProvider(http.Controller):

    def _plain(self, message, status=400):
        # Never redirect when the redirect_uri is untrusted/invalid.
        return request.make_response(
            message, headers=[("Content-Type", "text/plain; charset=utf-8")] + NO_STORE,
            status=status)

    def _page(self, inner_html, status=200):
        return request.make_response(PAGE % inner_html, headers=PAGE_HEADERS, status=status)

    def _confirm_page(self, redirect_uri, user, params):
        hidden = "".join(
            '<input type="hidden" name="%s" value="%s"/>' % (escape(k), escape(v))
            for k, v in params.items() if v is not None)
        inner = (
            "<h1>Log in with your Cyllo account?</h1>"
            "<p>You are signed in as <b>%s</b> (%s).</p>"
            "<p>The site <span class=\"host\">%s</span> wants to log you in with this account.</p>"
            "<p class=\"warn\">Only continue if you opened this from a login page you "
            "recognise and you trust this address.</p>"
            '<form method="post" action="/oauth2/auth">'
            '<input type="hidden" name="csrf_token" value="%s"/>%s'
            '<button class="go" type="submit" name="confirm" value="1">Continue</button>'
            '<button type="submit" name="cancel" value="1">Cancel</button>'
            "</form>"
        ) % (escape(user.name), escape(user.login),
             escape(urlsplit(redirect_uri).netloc), request.csrf_token(), hidden)
        return self._page(inner)

    @http.route("/oauth2/auth", type="http", auth="public", methods=["GET", "POST"], sitemap=False)
    def authorize(self, client_id=None, redirect_uri=None, response_type=None,
                  scope=None, state=None, confirm=None, cancel=None, **kw):
        # client_id is NOT used for trust (it is visible and forgeable). It is only logged.
        if not redirect_uri_valid(redirect_uri):
            _logger.warning("OAuth authorize rejected: client=%s redirect=%s",
                            client_id, redirect_uri)
            return self._plain("Invalid redirect_uri.")
        if response_type != "token":
            return self._plain("Only response_type=token is supported.")

        is_post = request.httprequest.method == "POST"
        if not request.session.uid:
            if is_post:
                return self._plain("Session expired, please start again.")
            # Not logged in on this server: log in, then come back to this URL.
            back = quote(request.httprequest.full_path.rstrip("?"), safe="")
            return request.redirect("/web/login?redirect=" + back)

        if cancel:
            return self._page("<h1>Login cancelled</h1><p>No access was given. "
                              "You can close this page.</p>")

        trusted = request.env["cyllo.oauth.trusted.uri"].sudo()._is_trusted(redirect_uri)
        if not trusted and not (is_post and confirm):
            params = {"client_id": client_id, "redirect_uri": redirect_uri,
                      "response_type": response_type, "scope": scope, "state": state}
            return self._confirm_page(redirect_uri, request.env.user, params)

        raw, ttl = request.env["cyllo.oauth.token"].sudo()._issue(
            request.env.user, redirect_uri, client_ref=client_id, trusted=trusted)
        _logger.info("OAuth token issued: user=%s client=%s redirect=%s trusted=%s",
                     request.env.user.login, client_id, redirect_uri, trusted)
        params = {
            "access_token": raw,
            "token_type": "bearer",
            "expires_in": ttl,
            "scope": scope or "userinfo",
        }
        if state:
            params["state"] = state  # echoed back untouched
        response = request.redirect(redirect_uri + "#" + urlencode(params), local=False)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @http.route("/oauth2/tokeninfo", type="http", auth="public", methods=["GET", "POST"], csrf=False, sitemap=False)
    def tokeninfo(self, access_token=None, redirect_uri=None, **kw):
        token = request.env["cyllo.oauth.token"].sudo()._consume(access_token, redirect_uri)
        if not token:
            _logger.info("OAuth tokeninfo refused (unknown, used, expired or wrong redirect_uri)")
            return request.make_json_response(
                {"error": "invalid_token"},
                headers=NO_STORE + [("WWW-Authenticate", 'Bearer error="invalid_token"')],
                status=400)
        user = token.user_id
        payload = {
            "user_id": user._get_cyllo_oauth_uuid(),
            "email": user.email or user.login,
            "name": user.name,
        }
        # A second token for server-to-server app downloads. It travels in this
        # validation response (never in the browser URL) and is a different,
        # low-privilege value: the login token above is already burned.
        downloads = request.env["cyllo.oauth.download.token"].sudo()
        if downloads._enabled():
            raw, ttl = downloads._issue(user, token.redirect_uri)
            payload["download_token"] = raw
            payload["download_expires_in"] = ttl
        return request.make_json_response(payload, headers=NO_STORE)
