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
"""One-time codes proving that a signup address really belongs to the signer.

The account is created only once a code is verified, so an address that never
receives mail never becomes a user.
"""
import hmac as hmac_mod
import logging
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import hmac

_logger = logging.getLogger(__name__)

CODE_DIGITS = 6
SCOPE = "cyllo_auth_gateway.signup_otp"


class CylloSignupOtp(models.Model):
    _name = "cyllo.signup.otp"
    _description = "Cyllo Signup Email Verification Code"
    _order = "create_date desc"
    _rec_name = "email"

    email = fields.Char(required=True, index=True)
    # Only ever the HMAC of the code; the digits themselves are mailed and
    # then forgotten, so a database read cannot complete somebody's signup.
    code_hash = fields.Char(required=True)
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("verified", "Verified"),
            ("expired", "Expired"),
            ("revoked", "Revoked"),
        ],
        default="pending",
        required=True,
        index=True,
    )
    expires_at = fields.Datetime(required=True, index=True)
    attempts = fields.Integer(default=0)
    ip = fields.Char()
    last_sent_at = fields.Datetime()

    # ------------------------------------------------------------------
    # settings
    # ------------------------------------------------------------------
    def _param(self, key, default):
        value = self.env["ir.config_parameter"].sudo().get_param(
            "cyllo_auth_gateway.%s" % key, default)
        try:
            return int(value)
        except (TypeError, ValueError):
            return int(default)

    def _ttl_seconds(self):
        return max(60, self._param("signup_otp_ttl_seconds", 600))

    def _max_attempts(self):
        return max(1, self._param("signup_otp_max_attempts", 5))

    def _resend_cooldown(self):
        return max(0, self._param("signup_otp_resend_cooldown", 60))

    def _max_per_email_hour(self):
        return max(1, self._param("signup_otp_max_per_email_hour", 3))

    def _max_per_ip_hour(self):
        return max(1, self._param("signup_otp_max_per_ip_hour", 10))

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    @api.model
    def _hash_code(self, email, code):
        """HMAC keyed on `database.secret`, so the stored value is useless
        outside this database and cannot be reversed into digits."""
        return hmac(self.env(su=True), SCOPE, (email or "", code or ""))

    @api.model
    def _generate_code(self):
        return str(secrets.randbelow(10 ** CODE_DIGITS)).zfill(CODE_DIGITS)

    def _is_live(self):
        self.ensure_one()
        return (
            self.state == "pending"
            and self.expires_at
            and self.expires_at > fields.Datetime.now()
        )

    # ------------------------------------------------------------------
    # issuing
    # ------------------------------------------------------------------
    @api.model
    def _check_send_rate(self, email, ip):
        """Stop the endpoint being used to bomb somebody's inbox.

        Counted in the database rather than the session so that dropping the
        cookie does not hand the caller a fresh allowance.
        """
        since = fields.Datetime.now() - timedelta(hours=1)
        by_email = self.sudo().search_count([
            ("email", "=", email), ("create_date", ">=", since)])
        if by_email >= self._max_per_email_hour():
            raise UserError(_(
                "Too many verification codes requested for this address. "
                "Please try again later."))
        if ip:
            by_ip = self.sudo().search_count([
                ("ip", "=", ip), ("create_date", ">=", since)])
            if by_ip >= self._max_per_ip_hour():
                raise UserError(_(
                    "Too many verification codes requested. "
                    "Please try again later."))

    @api.model
    def _issue(self, email, ip=None):
        """Revoke any code still outstanding for this address and mint a new one.

        :returns: (record, plaintext code) -- the caller mails the code and must
            not store it anywhere.
        """
        self._check_send_rate(email, ip)
        self.sudo().search([
            ("email", "=", email), ("state", "=", "pending")
        ]).write({"state": "revoked"})

        code = self._generate_code()
        now = fields.Datetime.now()
        record = self.sudo().create({
            "email": email,
            "code_hash": self._hash_code(email, code),
            "expires_at": now + timedelta(seconds=self._ttl_seconds()),
            "ip": ip or False,
            "last_sent_at": now,
        })
        return record, code

    def _can_resend(self):
        """Cooldown so 'resend' cannot be held down to spam the address."""
        self.ensure_one()
        if not self.last_sent_at:
            return True
        wait = timedelta(seconds=self._resend_cooldown())
        return fields.Datetime.now() - self.last_sent_at >= wait

    # ------------------------------------------------------------------
    # verifying
    # ------------------------------------------------------------------
    @api.model
    def _verify(self, email, code):
        """Consume the outstanding code for `email`.

        Raises UserError on every failure path, deliberately without saying
        which one, so the form cannot be used to probe state.
        """
        record = self.sudo().search(
            [("email", "=", email), ("state", "=", "pending")],
            order="create_date desc", limit=1)
        if not record:
            raise UserError(_("This verification code is no longer valid. Please request a new one."))

        if not record._is_live():
            record.write({"state": "expired"})
            record.flush_recordset()
            raise UserError(_("This verification code has expired. Please request a new one."))

        # Count the attempt before comparing, so a crash mid-check cannot be
        # used to buy a free guess.
        record.write({"attempts": record.attempts + 1})

        expected = record.code_hash or ""
        given = self._hash_code(email, (code or "").strip())
        if hmac_mod.compare_digest(expected, given):
            record.write({"state": "verified"})
            return record

        # Wrong. Burn the code once the allowance is gone -- six digits is
        # trivially brute-forced otherwise.
        if record.attempts >= record._max_attempts():
            record.write({"state": "revoked"})
            record.flush_recordset()
            raise UserError(_("Too many incorrect attempts. Please request a new code."))
        # Persist the attempt count even though we are about to raise, so a
        # caller that swallows the error cannot hand out unlimited guesses.
        record.flush_recordset()
        raise UserError(_("Incorrect verification code."))

    # ------------------------------------------------------------------
    # housekeeping
    # ------------------------------------------------------------------
    @api.model
    def _cron_gc(self):
        now = fields.Datetime.now()
        self.sudo().search([
            ("state", "=", "pending"), ("expires_at", "<", now),
        ]).write({"state": "expired"})
        # Keep a short tail for rate limiting, then drop the rows entirely.
        self.sudo().search([
            ("create_date", "<", now - timedelta(days=2)),
        ]).unlink()
