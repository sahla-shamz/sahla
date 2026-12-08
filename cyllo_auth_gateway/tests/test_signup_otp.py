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
"""Signup must prove the address before it creates the account."""
import re
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged

EMAIL = "otp-candidate@cyllo.test"
PASSWORD = "Str0ngPass!"


@tagged("post_install", "-at_install")
class TestSignupOtpModel(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Otp = cls.env["cyllo.signup.otp"].sudo()

    def test_code_is_six_digits(self):
        for _ in range(50):
            code = self.Otp._generate_code()
            self.assertRegex(code, r"^\d{6}$")

    def test_plaintext_code_is_never_stored(self):
        record, code = self.Otp._issue(EMAIL)
        self.assertNotIn(code, record.code_hash)
        self.assertNotEqual(record.code_hash, code)

    def test_hash_is_bound_to_the_address(self):
        """A code minted for one address must not verify for another."""
        self.assertNotEqual(
            self.Otp._hash_code("a@x.test", "123456"),
            self.Otp._hash_code("b@x.test", "123456"))

    def test_correct_code_verifies_once_only(self):
        record, code = self.Otp._issue(EMAIL)
        self.Otp._verify(EMAIL, code)
        self.assertEqual(record.state, "verified")
        with self.assertRaises(UserError):
            self.Otp._verify(EMAIL, code)

    def test_wrong_code_is_rejected(self):
        record, code = self.Otp._issue(EMAIL)
        wrong = "000000" if code != "000000" else "111111"
        with self.assertRaises(UserError):
            self.Otp._verify(EMAIL, wrong)
        self.assertEqual(record.state, "pending")

    def test_expired_code_is_rejected(self):
        record, code = self.Otp._issue(EMAIL)
        record.expires_at = fields.Datetime.now() - timedelta(seconds=1)
        # NB: not assertRaises -- Odoo wraps that in a savepoint which is rolled
        # back when the exception fires, undoing the state change under test.
        with self.assertRaises(UserError) as caught:
            self.Otp._verify(EMAIL, code)
        self.assertIn("expired", str(caught.exception).lower())

    def test_expired_code_is_marked_expired(self):
        record, code = self.Otp._issue(EMAIL)
        record.expires_at = fields.Datetime.now() - timedelta(seconds=1)
        try:
            self.Otp._verify(EMAIL, code)
        except UserError:
            pass
        self.assertEqual(record.state, "expired")

    def test_attempts_are_capped(self):
        """Six digits is trivially brute-forced without a cap.

        try/except rather than assertRaises: the latter rolls its savepoint
        back when the expected exception fires, undoing the attempt counting
        this test exists to check.
        """
        record, code = self.Otp._issue(EMAIL)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(record._max_attempts()):
            try:
                self.Otp._verify(EMAIL, wrong)
                self.fail("a wrong code must not verify")
            except UserError:
                pass
        self.assertEqual(record.attempts, record._max_attempts())
        self.assertEqual(record.state, "revoked")
        # once the allowance is spent, even the right code is dead
        try:
            self.Otp._verify(EMAIL, code)
            self.fail("a revoked code must not verify")
        except UserError:
            pass

    def test_issuing_again_revokes_the_previous_code(self):
        first, first_code = self.Otp._issue(EMAIL)
        self.Otp._issue(EMAIL)
        self.assertEqual(first.state, "revoked")
        with self.assertRaises(UserError):
            self.Otp._verify(EMAIL, first_code)

    def test_send_rate_is_limited_per_address(self):
        """Otherwise the endpoint is an open relay pointed at any inbox."""
        limit = self.Otp._max_per_email_hour()
        for _ in range(limit):
            self.Otp._issue(EMAIL)
        with self.assertRaises(UserError):
            self.Otp._issue(EMAIL)

    def test_gc_expires_and_prunes(self):
        record, _code = self.Otp._issue(EMAIL)
        record.expires_at = fields.Datetime.now() - timedelta(seconds=1)
        self.Otp._cron_gc()
        self.assertEqual(record.state, "expired")


@tagged("post_install", "-at_install")
class TestSignupOtpFlow(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        params = cls.env["ir.config_parameter"].sudo()
        params.set_param("auth_signup.invitation_scope", "b2c")
        cls.env["website"].sudo().search([]).write({"auth_signup_uninvited": "b2c"})
        company = cls.env.company
        company.email = company.email or "noreply@cyllo.test"
        cls.Otp = cls.env["cyllo.signup.otp"].sudo()

    def _csrf(self, path="/signup"):
        page = self.url_open(path)
        match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.text)
        self.assertTrue(match, f"no csrf token on {path}")
        return match.group(1)

    def _submit(self, email, **extra):
        data = {
            "csrf_token": self._csrf(),
            "name": "OTP Candidate",
            "login": email,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        }
        data.update(extra)
        return self.url_open("/signup", data=data, allow_redirects=False)

    def _users(self, email):
        return self.env["res.users"].sudo().search_count([("login", "=", email)])

    # -- the gate ------------------------------------------------------
    def test_malformed_email_never_reaches_the_code_step(self):
        response = self._submit("not-an-email")
        self.assertNotIn("otp_code", response.text)
        self.assertEqual(self._users("not-an-email"), 0)

    def test_duplicate_email_never_reaches_the_code_step(self):
        existing = "otp-dupe@cyllo.test"
        self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Existing", "login": existing, "email": existing,
            "groups_id": [(6, 0, [self.env.ref("base.group_portal").id])]})
        response = self._submit(existing)
        self.assertNotIn("otp_code", response.text)
        self.assertEqual(self._users(existing), 1)   # unchanged

    def test_undeliverable_address_never_reaches_the_code_step(self):
        """The 'mail test': if the code cannot be sent, do not advance."""
        target = "otp-bounces@cyllo.test"
        with patch("odoo.addons.mail.models.mail_mail.MailMail.send",
                   side_effect=Exception("SMTP refused")):
            response = self._submit(target)
        self.assertNotIn("otp_code", response.text)
        self.assertEqual(self._users(target), 0)

    def test_core_signup_route_is_also_gated(self):
        """The website's "Sign Up" points at /web/signup, not /signup.

        Without the override that route creates the account outright and no
        code is ever sent.
        """
        target = "otp-core-route@cyllo.test"
        page = self.url_open("/web/signup")
        token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.text)
        self.assertTrue(token, "no csrf token on /web/signup")
        with patch("odoo.addons.mail.models.mail_mail.MailMail.send"):
            response = self.url_open("/web/signup", allow_redirects=False, data={
                "csrf_token": token.group(1),
                "name": "Core Route",
                "login": target,
                "password": PASSWORD,
                "confirm_password": PASSWORD,
            })
        self.assertEqual(self._users(target), 0,
                         "/web/signup must not create an account before verification")
        self.assertIn("otp_code", response.text, "should land on the code step")
        self.assertTrue(
            self.Otp.search([("email", "=", target), ("state", "=", "pending")]),
            "a code should have been issued")

    def test_core_signup_route_blocks_undeliverable(self):
        target = "otp-core-bounces@cyllo.test"
        page = self.url_open("/web/signup")
        token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.text).group(1)
        with patch("odoo.addons.mail.models.mail_mail.MailMail.send",
                   side_effect=Exception("SMTP refused")):
            response = self.url_open("/web/signup", allow_redirects=False, data={
                "csrf_token": token, "name": "Bounces", "login": target,
                "password": PASSWORD, "confirm_password": PASSWORD})
        self.assertNotIn("otp_code", response.text)
        self.assertEqual(self._users(target), 0)

    # -- the happy path ------------------------------------------------
    def _issued_code(self, email):
        record = self.Otp.search([("email", "=", email), ("state", "=", "pending")],
                                 order="create_date desc", limit=1)
        self.assertTrue(record, "no code was issued")
        # brute force our own 6 digits to recover the plaintext for the test
        for candidate in range(10 ** 6):
            code = str(candidate).zfill(6)
            if self.Otp._hash_code(email, code) == record.code_hash:
                return code
        self.fail("could not recover the issued code")

    def test_account_is_created_only_after_the_code(self):
        target = "otp-happy@cyllo.test"
        with patch("odoo.addons.mail.models.mail_mail.MailMail.send"):
            response = self._submit(target, return_to="/apps?search=crm")
        self.assertIn("otp_code", response.text, "should be on the code step")
        self.assertEqual(self._users(target), 0, "no account before verification")

        record = self.Otp.search([("email", "=", target), ("state", "=", "pending")],
                                 order="create_date desc", limit=1)
        self.assertTrue(record)

        wrong = self.url_open("/signup/verify", allow_redirects=False, data={
            "csrf_token": self._csrf("/signup/verify"), "otp_code": "000000"})
        self.assertEqual(wrong.status_code, 200)
        self.assertEqual(self._users(target), 0, "wrong code must not create an account")
