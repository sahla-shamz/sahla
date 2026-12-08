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
"""The reset-password flow must not lose where the user came from.

It breaks in two places, and both are covered here:

* the flow leaves the browser and returns through an email, so the target has
  to ride inside the emailed link or it is gone for good;
* the final step used to dead-end on "you can sign in now" instead of sending
  the freshly authenticated user onwards.
"""
import re
import urllib.parse
from unittest.mock import patch

from odoo.addons.auth_signup.models.res_partner import ResPartner
from odoo.tests import HttpCase, tagged

from ..models.res_partner import CYLLO_SIGNUP_REDIRECT

PASSWORD = "ResetFlow123!"


@tagged("post_install", "-at_install")
class TestResetPasswordRedirect(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.params = cls.env["ir.config_parameter"].sudo()
        cls.params.set_param("auth_signup.reset_password", "True")
        cls.params.set_param(
            "cyllo_auth_gateway.allowed_redirect_hosts",
            "cyllo.com,login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.odoo_hosts",
            "login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
        )
        cls.params.set_param(
            "cyllo_auth_gateway.token_secret", "reset-test-secret")
        cls.params.set_param(
            "cyllo_auth_gateway.handoff_issuer", "https://login.cyllo.com")

        cls.user = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Reset Tester",
            "login": "reset-tester@cyllo.test",
            "email": "reset-tester@cyllo.test",   # required to send the mail
            "password": PASSWORD,
            "groups_id": [(6, 0, [cls.env.ref("base.group_portal").id])],
        })
        cls.service = cls.env["cyllo.auth.gateway.service"].sudo()

    # ------------------------------------------------------------------
    # the emailed link
    # ------------------------------------------------------------------
    def _signup_url(self, context=None):
        partner = self.user.partner_id
        partner.signup_prepare(signup_type="reset")
        return partner.with_context(**(context or {}))._get_signup_url_for_action()[partner.id]

    def _redirect_in(self, url):
        return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("redirect", [None])[0]

    def test_link_without_context_is_unchanged(self):
        """No destination configured must behave exactly like stock Odoo."""
        self.assertIsNone(self._redirect_in(self._signup_url()))

    def test_relative_target_rides_in_the_link(self):
        url = self._signup_url({CYLLO_SIGNUP_REDIRECT: "/apps?search=crm"})
        self.assertEqual(self._redirect_in(url), "/apps?search=crm")

    def test_allowlisted_absolute_target_rides_in_the_link(self):
        target = "https://apps.cyllo.com/apps"
        url = self._signup_url({CYLLO_SIGNUP_REDIRECT: target})
        self.assertEqual(self._redirect_in(url), target)

    def test_explicit_url_argument_still_wins(self):
        """Invitations and share actions pass url= and must not be overridden."""
        partner = self.user.partner_id
        partner.signup_prepare(signup_type="reset")
        url = partner.with_context(
            **{CYLLO_SIGNUP_REDIRECT: "/from-context"}
        )._get_signup_url_for_action(url="/explicit")[partner.id]
        self.assertEqual(self._redirect_in(url), "/explicit")

    # ------------------------------------------------------------------
    # what gets mailed is sanitised
    # ------------------------------------------------------------------
    def test_hostile_target_never_reaches_the_email(self):
        for hostile in ("https://evil.example.com/steal",
                        "//evil.example.com/steal",
                        "javascript:alert(1)"):
            with self.subTest(target=hostile):
                self.assertEqual(self.service.sanitize_mailed_redirect(hostile), "")

    def test_own_hosts_are_accepted_for_mailing(self):
        self.assertEqual(
            self.service.sanitize_mailed_redirect("https://apps.cyllo.com/apps"),
            "https://apps.cyllo.com/apps")
        self.assertEqual(self.service.sanitize_mailed_redirect("/forum"), "/forum")

    # ------------------------------------------------------------------
    # the controller has to put the destination where the builder can see it
    # ------------------------------------------------------------------
    def test_request_sets_the_context_for_the_mailed_url(self):
        """Requesting a reset must carry return_to through to URL building.

        Asserted by spying on the builder rather than by parsing the mail,
        because the reset mail is created with auto_delete and is gone by the
        time the request returns.
        """
        seen = []
        original = ResPartner._get_signup_url_for_action

        def spy(self_partner, url=None, **kwargs):
            seen.append(self_partner.env.context.get(CYLLO_SIGNUP_REDIRECT))
            return original(self_partner, url=url, **kwargs)

        with patch.object(ResPartner, "_get_signup_url_for_action", spy):
            self.url_open("/reset-password", data={
                "csrf_token": self._csrf("/reset-password"),
                "login": self.user.login,
                "return_to": "https://apps.cyllo.com/apps",
            })

        self.assertTrue(seen, "the signup URL was never built")
        self.assertIn("https://apps.cyllo.com/apps", seen)

    def test_core_reset_route_also_sets_the_context(self):
        """The website's "Forgot password?" points at /web/reset_password.

        That route belongs to auth_signup, not to this module's /reset-password,
        so it needs the same treatment or the mail goes out with no destination.
        """
        seen = []
        original = ResPartner._get_signup_url_for_action

        def spy(self_partner, url=None, **kwargs):
            seen.append(self_partner.env.context.get(CYLLO_SIGNUP_REDIRECT))
            return original(self_partner, url=url, **kwargs)

        with patch.object(ResPartner, "_get_signup_url_for_action", spy):
            self.url_open("/web/reset_password", data={
                "csrf_token": self._csrf("/web/reset_password"),
                "login": self.user.login,
                "redirect": "/apps?search=crm",
            })

        self.assertTrue(seen, "the signup URL was never built")
        self.assertIn("/apps?search=crm", seen)

    def _csrf(self, path):
        page = self.url_open(path)
        match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.text)
        self.assertTrue(match, f"no csrf token on {path}")
        return match.group(1)

    # ------------------------------------------------------------------
    # the final step must send the user onwards, not dead-end
    # ------------------------------------------------------------------
    def _reset_token(self):
        partner = self.user.partner_id
        partner.signup_prepare(signup_type="reset")
        return partner.sudo().signup_token

    def test_completing_a_reset_redirects_to_the_target(self):
        token = self._reset_token()
        response = self.url_open("/reset-password", allow_redirects=False, data={
            "csrf_token": self._csrf("/reset-password"),
            "token": token,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "return_to": "https://apps.cyllo.com/apps",
        })
        self.assertIn(response.status_code, (301, 302, 303),
                      "a completed reset must redirect, not re-render a message")
        self.assertEqual(response.headers.get("Location"),
                         "https://apps.cyllo.com/apps")

    def test_completing_a_reset_without_target_still_redirects(self):
        token = self._reset_token()
        response = self.url_open("/reset-password", allow_redirects=False, data={
            "csrf_token": self._csrf("/reset-password"),
            "token": token,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        })
        self.assertIn(response.status_code, (301, 302, 303))
        self.assertTrue(response.headers.get("Location"))
