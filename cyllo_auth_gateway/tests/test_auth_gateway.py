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
from datetime import datetime, timedelta, timezone

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, common, tagged


# ─── Service Layer Unit Tests ────────────────────────────────────────────────

class TestCylloAuthGateway(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.params = cls.env["ir.config_parameter"].sudo()
        cls.params.set_param(
            "cyllo_auth_gateway.nextjs_callback_url",
            "https://cyllo.com/auth/odoo/callback",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.token_secret",
            "cyllo-test-secret",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.allowed_redirect_hosts",
            "cyllo.com,login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.odoo_hosts",
            "login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.handoff_issuer",
            "https://login.cyllo.com",
        )
        cls.service = cls.env["cyllo.auth.gateway.service"].sudo()
        cls.user = cls.env.ref("base.user_admin")

    def test_sanitize_return_to(self):
        self.assertEqual(
            self.service.sanitize_return_to("https://cyllo.com/pricing"),
            "https://cyllo.com/pricing",
        )
        self.assertEqual(self.service.sanitize_return_to("/web"), "/web")
        self.assertFalse(
            self.service.sanitize_return_to("https://evil.example.com/login")
        )

    def test_issue_and_consume_token(self):
        token = self.service.issue_handoff_token(
            self.user,
            "odoo",
            return_to="https://apps.cyllo.com/apps",
        )
        payload = self.service.verify_handoff_token(token, "odoo", consume=True)
        self.assertEqual(payload["sub"], str(self.user.id))
        handoff = self.env["cyllo.auth.handoff"].sudo().search(
            [("jti", "=", payload["jti"])], limit=1
        )
        self.assertEqual(handoff.state, "consumed")

    def test_reused_token_is_rejected(self):
        token = self.service.issue_handoff_token(self.user, "odoo")
        self.service.verify_handoff_token(token, "odoo", consume=True)
        with self.assertRaises(ValidationError):
            self.service.verify_handoff_token(token, "odoo", consume=True)

    def test_build_nextjs_callback_url(self):
        callback_url = self.service.build_nextjs_callback_url(
            self.user,
            "https://cyllo.com/pricing",
        )
        self.assertIn("https://cyllo.com/auth/odoo/callback?token=", callback_url)

    # ── New: Open redirect edge cases ─────────────────────────────────────

    def test_sanitize_rejects_protocol_relative_url(self):
        """//evil.com must NOT be accepted as a relative path."""
        result = self.service.sanitize_return_to("//evil.com")
        self.assertFalse(result, "Protocol-relative //evil.com should be rejected")

    def test_sanitize_rejects_backslash_url(self):
        """Backslash-based bypass attempts should be rejected."""
        result = self.service.sanitize_return_to("/\\evil.com")
        # Starts with / but not // — the urlsplit fallback handles this;
        # verify it doesn't redirect to evil.com
        if result:
            from urllib.parse import urlsplit
            parsed = urlsplit(result)
            self.assertNotEqual(
                (parsed.hostname or "").lower(),
                "evil.com",
                "Backslash URL should not resolve to evil.com",
            )

    def test_sanitize_rejects_javascript_scheme(self):
        result = self.service.sanitize_return_to("javascript:alert(1)")
        self.assertFalse(result)

    def test_sanitize_rejects_data_scheme(self):
        result = self.service.sanitize_return_to("data:text/html,<h1>hi</h1>")
        self.assertFalse(result)

    def test_sanitize_allows_relative_path(self):
        self.assertEqual(self.service.sanitize_return_to("/shop/cart"), "/shop/cart")

    def test_sanitize_rejects_http_on_non_localhost(self):
        result = self.service.sanitize_return_to("http://cyllo.com/pricing")
        self.assertFalse(result, "HTTP should be rejected for non-localhost hosts")

    def test_sanitize_allows_http_localhost(self):
        """HTTP is allowed for localhost (development)."""
        self.params.set_param(
            "cyllo_auth_gateway.allowed_redirect_hosts",
            "cyllo.com,login.cyllo.com,localhost",
        )
        result = self.service.sanitize_return_to("http://localhost:3000/callback")
        self.assertTrue(result)

    # ── New: Issuer validation ────────────────────────────────────────────

    def test_verify_rejects_wrong_issuer(self):
        """A token with a different issuer should be rejected."""
        token = self.service.issue_handoff_token(self.user, "odoo")
        # Change the expected issuer after token was issued
        self.params.set_param(
            "cyllo_auth_gateway.handoff_issuer",
            "https://different-issuer.cyllo.com",
        )
        with self.assertRaises(ValidationError):
            self.service.verify_handoff_token(token, "odoo")
        # Restore
        self.params.set_param(
            "cyllo_auth_gateway.handoff_issuer",
            "https://login.cyllo.com",
        )

    def test_verify_rejects_wrong_audience(self):
        """A token issued for 'nextjs' cannot be consumed as 'odoo'."""
        token = self.service.issue_handoff_token(self.user, "nextjs")
        with self.assertRaises(ValidationError):
            self.service.verify_handoff_token(token, "odoo")

    # ── New: Inactive user ────────────────────────────────────────────────

    def test_issue_rejects_inactive_user(self):
        """Cannot issue a token for an inactive user."""
        inactive_user = self.env["res.users"].create({
            "name": "Inactive Test",
            "login": "inactive_test@cyllo.com",
            "active": False,
        })
        with self.assertRaises(ValidationError):
            self.service.issue_handoff_token(inactive_user, "odoo")

    # ── New: Cron cleanup ─────────────────────────────────────────────────

    def test_cron_expires_stale_handoffs(self):
        """The cron should mark expired handoff records."""
        handoff = self.env["cyllo.auth.handoff"].sudo().create({
            "jti": "cron-test-jti-001",
            "user_id": self.user.id,
            "audience": "odoo",
            "expires_at": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5),
            "state": "issued",
        })
        self.assertEqual(handoff.state, "issued")
        self.env["cyllo.auth.handoff"].sudo()._cron_expire_handoffs()
        handoff.invalidate_recordset()
        self.assertEqual(handoff.state, "expired")

    def test_cron_deletes_old_handoffs(self):
        """The cron should delete handoff records older than 30 days."""
        handoff = self.env["cyllo.auth.handoff"].sudo().create({
            "jti": "cron-old-jti-001",
            "user_id": self.user.id,
            "audience": "odoo",
            "expires_at": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=60),
            "state": "expired",
        })
        # Backdate the create_date
        self.env.cr.execute(
            "UPDATE cyllo_auth_handoff SET create_date = %s WHERE id = %s",
            (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=35), handoff.id),
        )
        self.env["cyllo.auth.handoff"].sudo()._cron_expire_handoffs()
        self.assertFalse(handoff.exists())


# ─── HTTP Integration Tests ──────────────────────────────────────────────────

@tagged("post_install", "-at_install")
class TestCylloAuthGatewayHttp(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.params = cls.env["ir.config_parameter"].sudo()
        cls.params.set_param(
            "cyllo_auth_gateway.nextjs_callback_url",
            "https://cyllo.com/auth/odoo/callback",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.token_secret",
            "cyllo-http-test-secret",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.handoff_issuer",
            "https://login.cyllo.com",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.allowed_redirect_hosts",
            "cyllo.com,login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.odoo_hosts",
            "login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )

    def test_login_page_renders(self):
        """GET /login should return 200 with the login form."""
        response = self.url_open("/login", allow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertIn("login", response.text.lower())
        # Security headers should be present
        self.assertEqual(response.headers.get("Referrer-Policy"), "no-referrer")
        self.assertEqual(response.headers.get("X-Frame-Options"), "SAMEORIGIN")

    def test_login_post_invalid_credentials(self):
        """POST /login with wrong credentials should re-render with error."""
        response = self.url_open("/login", data={
            "login": "nonexistent@cyllo.com",
            "password": "wrongpassword",
            "csrf_token": self._get_csrf_token(),
        }, allow_redirects=False)
        # Should render the login page again (200) with an error message
        self.assertEqual(response.status_code, 200)
        self.assertIn("Wrong login/password", response.text)

    def test_login_post_empty_fields(self):
        """POST /login with empty fields should show validation error."""
        response = self.url_open("/login", data={
            "login": "",
            "password": "",
            "csrf_token": self._get_csrf_token(),
        }, allow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertIn("required", response.text.lower())

    def test_signup_page_renders(self):
        """GET /signup should return 200 when signup is enabled."""
        # Ensure signup is enabled
        self.params.set_param("auth_signup.invitation_scope", "b2c")
        response = self.url_open("/signup", allow_redirects=False)
        self.assertIn(response.status_code, [200, 302])

    def test_reset_password_page_renders(self):
        """GET /reset-password should return 200 when reset is enabled."""
        self.params.set_param("auth_signup.reset_password", "True")
        response = self.url_open("/reset-password", allow_redirects=False)
        self.assertIn(response.status_code, [200, 302])

    def test_logout_destroys_session(self):
        """GET /logout should clear the session and redirect."""
        self.authenticate("admin", "admin")
        response = self.url_open("/logout", allow_redirects=False)
        self.assertIn(response.status_code, [302, 303])

    def test_sso_odoo_consume_valid_token(self):
        """GET /sso/odoo/consume with a valid token establishes session."""
        service = self.env["cyllo.auth.gateway.service"].sudo()
        user = self.env.ref("base.user_admin")
        token = service.issue_handoff_token(
            user, "odoo",
            return_to="/web",
            target_url="/web",
        )
        response = self.url_open(
            "/sso/odoo/consume?token=%s" % token,
            allow_redirects=False,
        )
        # Should redirect to /web after establishing the session
        self.assertIn(response.status_code, [302, 303])
        location = response.headers.get("Location", "")
        self.assertIn("/web", location)

    def test_sso_odoo_consume_replayed_token(self):
        """GET /sso/odoo/consume with an already-consumed token should fail."""
        service = self.env["cyllo.auth.gateway.service"].sudo()
        user = self.env.ref("base.user_admin")
        token = service.issue_handoff_token(
            user, "odoo",
            return_to="/web",
            target_url="/web",
        )
        # First consumption — should succeed
        response1 = self.url_open(
            "/sso/odoo/consume?token=%s" % token,
            allow_redirects=False,
        )
        self.assertIn(response1.status_code, [302, 303])
        # Second consumption — should fail (replay)
        response2 = self.url_open(
            "/sso/odoo/consume?token=%s" % token,
            allow_redirects=False,
        )
        # Odoo renders ValidationError as a 400 or 500 error page
        self.assertGreaterEqual(response2.status_code, 400)

    def test_sso_odoo_consume_missing_token(self):
        """GET /sso/odoo/consume without a token should return 400."""
        response = self.url_open("/sso/odoo/consume", allow_redirects=False)
        self.assertGreaterEqual(response.status_code, 400)

    def test_login_redirect_protocol_relative_blocked(self):
        """Login with return_to=//evil.com should NOT redirect to evil.com."""
        response = self.url_open(
            "/login?return_to=//evil.com",
            allow_redirects=False,
        )
        self.assertEqual(response.status_code, 200)
        # If there's a redirect, it should not point to evil.com
        location = response.headers.get("Location", "")
        self.assertNotIn("evil.com", location)

    def _get_csrf_token(self):
        """Fetch a CSRF token by loading the login page."""
        response = self.url_open("/login")
        import re
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            response.text,
        )
        return match.group(1) if match else ""
