# -*- coding: utf-8 -*-
import hashlib
import secrets
from datetime import timedelta

from odoo import api, fields, models

SCOPE_DOWNLOAD = "appstore.download"


class CylloOauthDownloadToken(models.Model):
    """Bearer token that lets a customer's server download apps as a Cyllo user.

    The login token (cyllo.oauth.token) is single use and is burned the moment
    the customer's database validates it, so it cannot authenticate later calls.
    This is a second, separate token, handed out in the same server-to-server
    validation response (never through the browser URL). It can do one thing:
    download apps. Stored hashed, short lived, revocable.
    """
    _name = "cyllo.oauth.download.token"
    _description = "Cyllo App Store Download Token"
    _order = "id desc"

    token_hash = fields.Char(required=True, index=True, copy=False)
    user_id = fields.Many2one("res.users", required=True, ondelete="cascade", index=True)
    redirect_uri = fields.Char(help="The login address this token was issued with.")
    scope = fields.Char(default=SCOPE_DOWNLOAD, required=True)
    expires_at = fields.Datetime(required=True, index=True)
    state = fields.Selection(
        [("issued", "Issued"), ("revoked", "Revoked")],
        default="issued", required=True, index=True)
    last_used = fields.Datetime()
    use_count = fields.Integer()

    _sql_constraints = [
        ("token_hash_unique", "unique(token_hash)", "Duplicate token."),
    ]

    @staticmethod
    def _hash(raw):
        return hashlib.sha256(raw.encode()).hexdigest()

    @api.model
    def _param(self, key, default):
        return self.env["ir.config_parameter"].sudo().get_param(
            "cyllo_oauth_provider." + key, default)

    @api.model
    def _enabled(self):
        return str(self._param("issue_download_token", "1")).strip().lower() \
            not in ("0", "false", "no", "")

    @api.model
    def _lifetime(self):
        try:
            seconds = int(self._param("download_token_lifetime", "3600"))
        except (TypeError, ValueError):
            seconds = 3600
        return min(max(60, seconds), 24 * 3600)

    @api.model
    def _issue(self, user, redirect_uri):
        """Create a token for `user`; return (raw_token, lifetime_seconds).
        The raw value is never stored. Older tokens of the same user for the
        same login address are revoked, so one instance holds one live token."""
        self.search([("user_id", "=", user.id), ("redirect_uri", "=", redirect_uri),
                     ("state", "=", "issued")]).write({"state": "revoked"})
        raw = secrets.token_urlsafe(32)
        ttl = self._lifetime()
        self.create({
            "token_hash": self._hash(raw),
            "user_id": user.id,
            "redirect_uri": (redirect_uri or "")[:500],
            "expires_at": fields.Datetime.now() + timedelta(seconds=ttl),
        })
        return raw, ttl

    @api.model
    def _check(self, raw, scope=SCOPE_DOWNLOAD):
        """The user a valid token belongs to, or an empty recordset."""
        none = self.env["res.users"]
        if not raw or len(raw) > 200:
            return none
        now = fields.Datetime.now()
        token = self.search([
            ("token_hash", "=", self._hash(raw)), ("state", "=", "issued"),
            ("scope", "=", scope), ("expires_at", ">", now)], limit=1)
        if not token or not token.user_id.active:
            return none
        token.write({"last_used": now, "use_count": token.use_count + 1})
        return token.user_id

    def action_revoke(self):
        self.sudo().filtered(lambda t: t.state == "issued").write({"state": "revoked"})

    @api.model
    def _cron_gc(self):
        cutoff = fields.Datetime.now() - timedelta(days=1)
        self.search([("expires_at", "<", cutoff)]).unlink()
