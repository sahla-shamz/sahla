# -*- coding: utf-8 -*-
import hashlib
import secrets
from datetime import timedelta

from odoo import api, fields, models
import logging
_logger = logging.getLogger(__name__)


class CylloOauthToken(models.Model):
    _name = "cyllo.oauth.token"
    _description = "Cyllo OAuth Access Token"
    _order = "id desc"

    token_hash = fields.Char(required=True, index=True, copy=False)
    user_id = fields.Many2one("res.users", required=True, ondelete="cascade")
    redirect_uri = fields.Char(required=True, help="The only address this token may be validated for.")
    client_ref = fields.Char(string="Client ID (as sent)", help="Informational only, never trusted.")
    trusted = fields.Boolean(help="Address matched a trusted pattern (no confirmation was needed).")
    expires_at = fields.Datetime(required=True, index=True)
    state = fields.Selection(
        [("issued", "Issued"), ("consumed", "Consumed"), ("revoked", "Revoked")],
        default="issued", required=True, index=True)

    _sql_constraints = [
        ("token_hash_unique", "unique(token_hash)", "Duplicate token."),
    ]

    @staticmethod
    def _hash(raw):
        # Tokens are 256-bit random values, so a plain SHA-256 is enough.
        return hashlib.sha256(raw.encode()).hexdigest()

    @api.model
    def _param(self, key, default):
        return self.env["ir.config_parameter"].sudo().get_param(
            "cyllo_oauth_provider." + key, default)

    @api.model
    def _lifetime(self):
        try:
            return max(30, int(self._param("token_lifetime", "300")))
        except (TypeError, ValueError):
            return 300

    @api.model
    def _require_binding(self):
        return str(self._param("require_redirect_binding", "1")).strip().lower() \
            not in ("0", "false", "no", "")

    @api.model
    def _issue(self, user, redirect_uri, client_ref=None, trusted=False):
        """Create a token; return (raw_token, lifetime_seconds). Raw is never stored."""
        raw = secrets.token_urlsafe(32)
        ttl = self._lifetime()
        self.create({
            "token_hash": self._hash(raw),
            "user_id": user.id,
            "redirect_uri": redirect_uri,
            "client_ref": (client_ref or "")[:200],
            "trusted": trusted,
            "expires_at": fields.Datetime.now() + timedelta(seconds=ttl),
        })
        return raw, ttl

    @api.model
    def _consume(self, raw, redirect_uri=None):
        """Burn a valid token and return it, or an empty recordset.

        The token is marked consumed in one atomic UPDATE ... RETURNING, so it works
        once. If the caller's redirect_uri differs from the one the token was issued
        for, the token stays burned and nothing is returned: a stolen token replayed
        by another site is useless.
        """
        if not raw:
            return self.browse()
        self.env.cr.execute(
            "UPDATE %s SET state = 'consumed' "
            "WHERE token_hash = %%s AND state = 'issued' AND expires_at > %%s "
            "RETURNING id, redirect_uri" % self._table,
            (self._hash(raw), fields.Datetime.now()))
        row = self.env.cr.fetchone()
        if not row:
            _logger.info("OAuth tokeninfo: token unknown, already used, or expired")
            return self.browse()
        self.invalidate_model(["state"])
        if self._require_binding() and (not redirect_uri or redirect_uri != row[1]):
            _logger.info("OAuth tokeninfo: redirect_uri mismatch: got %r, expected %r",
                         redirect_uri, row[1])
            return self.browse()
        token = self.browse(row[0])
        if not token.user_id.active:
            return self.browse()
        return token

    @api.model
    def _cron_gc(self):
        cutoff = fields.Datetime.now() - timedelta(days=1)
        self.search([("create_date", "<", cutoff)]).unlink()
        self.env["cyllo.oauth.download.token"]._cron_gc()
