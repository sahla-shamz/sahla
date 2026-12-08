# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2026-TODAY Cyllo(<https://www.cyllo.com>)
#    Author: Cyllo(<https://www.cyllo.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from odoo import _, fields, models
from odoo.exceptions import ValidationError
from odoo.http import request


class CylloAuthGatewayService(models.AbstractModel):
    _name = "cyllo.auth.gateway.service"
    _description = "Cyllo Auth Gateway Service"

    def _get_param(self, key, default=None):
        return self.env["ir.config_parameter"].sudo().get_param(key, default)

    def _split_csv(self, value, default=""):
        raw_value = value or default
        return [item.strip().lower() for item in raw_value.split(",") if item.strip()]

    def get_allowed_redirect_hosts(self):
        value = self._get_param(
            "cyllo_auth_gateway.allowed_redirect_hosts",
            "cyllo.com,login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )
        return self._split_csv(value)

    def get_odoo_hosts(self):
        value = self._get_param(
            "cyllo_auth_gateway.odoo_hosts",
            "login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )
        return self._split_csv(value)

    def get_nextjs_callback_url(self):
        return self._get_param("cyllo_auth_gateway.nextjs_callback_url", "").strip()

    def get_handoff_issuer(self):
        issuer = self._get_param("cyllo_auth_gateway.handoff_issuer", "").strip()
        if issuer:
            return issuer
        try:
            httprequest = request.httprequest
        except RuntimeError:
            httprequest = None
        if httprequest:
            return request.httprequest.host_url.rstrip("/")
        return "login.cyllo.com"

    def get_default_post_login_url(self):
        callback = self.get_nextjs_callback_url()
        if callback:
            parts = urlsplit(callback)
            return urlunsplit((parts.scheme, parts.netloc, "/", "", ""))
        return "/web"

    def get_token_secret(self):
        secret = self._get_param("cyllo_auth_gateway.token_secret", "")
        if not secret:
            raise ValidationError(
                _("Set the Cyllo auth token secret before using the website handoff.")
            )
        return secret.encode("utf-8")

    def get_token_lifetime_seconds(self):
        value = self._get_param("cyllo_auth_gateway.token_lifetime_seconds", "90")
        try:
            lifetime = int(value)
        except (TypeError, ValueError):
            lifetime = 90
        return max(30, lifetime)

    def _is_allowed_host(self, host):
        return bool(host and host.lower() in self.get_allowed_redirect_hosts())

    def _is_allowed_scheme(self, scheme, host):
        if scheme == "https":
            return True
        return scheme == "http" and host in {"localhost", "127.0.0.1"}

    def sanitize_return_to(self, return_to, default=""):
        if not return_to:
            return default
        return_to = return_to.strip()
        if return_to.startswith("/") and not return_to.startswith("//"):
            return return_to
        parts = urlsplit(return_to)
        host = (parts.hostname or "").lower()
        if not host or not self._is_allowed_host(host):
            return default
        if not self._is_allowed_scheme(parts.scheme, host):
            return default
        return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))

    def sanitize_mailed_redirect(self, return_to):
        """Destination safe to embed in an outgoing email.

        Same allowlist as sanitize_return_to, but stated separately because the
        result is mailed out rather than used inside the current response: it
        survives in an inbox, so it must never be attacker-chosen. Returns ""
        when the target is not one of our own hosts, which simply drops the
        redirect and leaves the default post-reset behaviour in place.
        """
        return self.sanitize_return_to(return_to)

    def is_odoo_target(self, target, strict=False):
        if not target:
            return False
        if target.startswith("/"):
            return not strict
        parts = urlsplit(target)
        return (parts.hostname or "").lower() in self.get_odoo_hosts()

    def should_handoff_to_nextjs(self, target):
        if not target:
            return bool(self.get_nextjs_callback_url())
        if target.startswith("/"):
            return False
        parts = urlsplit(target)
        host = (parts.hostname or "").lower()
        return bool(host and host not in self.get_odoo_hosts())

    def _base64url_encode(self, value):
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")

    def _base64url_decode(self, value):
        padding = "=" * (-len(value) % 4)
        return base64.urlsafe_b64decode((value + padding).encode("ascii"))

    def _json_dumps(self, payload):
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def _append_query(self, url, params):
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query.update({key: value for key, value in params.items() if value is not None})
        return urlunsplit((
            parts.scheme,
            parts.netloc,
            parts.path,
            urlencode(query),
            parts.fragment,
        ))

    def issue_handoff_token(self, user, audience, return_to=None, target_url=None):
        if not user.active:
            raise ValidationError(
                _("Cannot issue a handoff token for an inactive user.")
            )
        now_dt = datetime.now(timezone.utc).replace(tzinfo=None)
        now = int(now_dt.timestamp())
        expires_at = now_dt + timedelta(seconds=self.get_token_lifetime_seconds())
        record = self.env["cyllo.auth.handoff"].sudo().create({
            "jti": secrets.token_urlsafe(18),
            "user_id": user.id,
            "audience": audience,
            "expires_at": expires_at,
            "return_to": return_to or False,
            "target_url": target_url or False,
        })
        payload = {
            "iss": self.get_handoff_issuer(),
            "aud": audience,
            "sub": str(user.id),
            "email": user.login,
            "name": user.name,
            "iat": now,
            "exp": int(expires_at.timestamp()),
            "jti": record.jti,
        }
        if return_to:
            payload["return_to"] = return_to
        if target_url:
            payload["target_url"] = target_url

        header = {"alg": "HS256", "typ": "JWT"}
        signing_input = ".".join([
            self._base64url_encode(self._json_dumps(header)),
            self._base64url_encode(self._json_dumps(payload)),
        ])
        signature = hmac.new(
            self.get_token_secret(),
            signing_input.encode("ascii"),
            hashlib.sha256,
        ).digest()
        return "%s.%s" % (signing_input, self._base64url_encode(signature))

    def verify_handoff_token(self, token, audience, consume=False):
        try:
            header_b64, payload_b64, signature_b64 = token.split(".")
        except ValueError as exc:
            raise ValidationError(_("Malformed handoff token.")) from exc

        signing_input = "%s.%s" % (header_b64, payload_b64)
        expected_signature = self._base64url_encode(
            hmac.new(
                self.get_token_secret(),
                signing_input.encode("ascii"),
                hashlib.sha256,
            ).digest()
        )
        if not hmac.compare_digest(expected_signature, signature_b64):
            raise ValidationError(_("Invalid handoff token signature."))

        payload = json.loads(self._base64url_decode(payload_b64).decode("utf-8"))
        expected_issuer = self.get_handoff_issuer()
        if expected_issuer and payload.get("iss") != expected_issuer:
            raise ValidationError(_("Unexpected handoff token issuer."))
        if payload.get("aud") != audience:
            raise ValidationError(_("Unexpected handoff audience."))

        handoff = self.env["cyllo.auth.handoff"].sudo().search(
            [("jti", "=", payload.get("jti"))], limit=1
        )
        if not handoff:
            raise ValidationError(_("Unknown handoff token."))
        if handoff.state != "issued":
            raise ValidationError(_("This handoff token is no longer valid."))

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if handoff.expires_at < now or int(payload.get("exp", 0)) < int(now.timestamp()):
            handoff.write({"state": "expired"})
            raise ValidationError(_("This handoff token has expired."))
        if str(handoff.user_id.id) != payload.get("sub"):
            raise ValidationError(_("Token subject mismatch."))

        if consume:
            handoff.action_mark_consumed()
        return payload

    def build_nextjs_callback_url(self, user, return_to=None):
        callback_url = self.get_nextjs_callback_url()
        if not callback_url:
            raise ValidationError(_("Set the Next.js callback URL before using this flow."))
        target = self.sanitize_return_to(return_to)
        token = self.issue_handoff_token(user, "nextjs", return_to=target)
        return self._append_query(callback_url, {"token": token})

    def build_odoo_handoff_url(self, user, target_url):
        target = self.sanitize_return_to(target_url)
        if not self.is_odoo_target(target, strict=True):
            raise ValidationError(_("Only Odoo subdomains can consume Odoo handoff tokens."))
        parts = urlsplit(target)
        consume_url = urlunsplit((parts.scheme, parts.netloc, "/sso/odoo/consume", "", ""))
        token = self.issue_handoff_token(
            user,
            "odoo",
            return_to=target,
            target_url=target,
        )
        return self._append_query(consume_url, {"token": token})

    def establish_user_session(self, user):
        if request.session.uid == user.id:
            request.update_env(user=user.id)
            request.session.touch()
            return
        request.session.logout(keep_db=True)
        request.session.update({
            "pre_uid": user.id,
            "pre_login": user.login,
        })
        request.session.finalize(request.env(user=user.id))
        request.update_env(user=user.id)
