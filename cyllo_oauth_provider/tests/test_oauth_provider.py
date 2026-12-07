# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import common, tagged

from ..tools import pattern_error, redirect_uri_trusted, redirect_uri_valid

PATTERNS = [
    "https://*.cyllo.com/auth_oauth/signin",
    "http://localhost:*/auth_oauth/signin",
]
CB = "/auth_oauth/signin"


@tagged("post_install", "-at_install", "cyllo_oauth_provider")
class TestRedirectRules(common.BaseCase):

    def test_trusted(self):
        for uri in ("https://acme.cyllo.com" + CB, "http://localhost:8069" + CB):
            self.assertTrue(redirect_uri_trusted(uri, PATTERNS), uri)

    def test_valid_but_not_trusted(self):
        uri = "https://erp.acme.com" + CB
        self.assertTrue(redirect_uri_valid(uri))
        self.assertFalse(redirect_uri_trusted(uri, PATTERNS))

    def test_invalid(self):
        for uri in (
            "https://evil.com/x.cyllo.com" + CB,
            "https://acme.cyllo.com/other",
            "https://acme.cyllo.com" + CB + "?next=//evil.com",
            "https://acme.cyllo.com" + CB + "#frag",
            "https://user@acme.cyllo.com" + CB,
            "http://acme.cyllo.com" + CB,
            "http://localhost:8069@evil.com" + CB,
            "http://localhost:8069\\@evil.com" + CB,
            "javascript:alert(1)", "", None,
        ):
            self.assertFalse(redirect_uri_valid(uri), uri)

    def test_wildcard_is_one_label(self):
        for uri in ("https://a.b.cyllo.com" + CB, "https://acme.cyllo.com.evil.com" + CB,
                    "http://localhost.evil.com" + CB):
            self.assertFalse(redirect_uri_trusted(uri, PATTERNS), uri)

    def test_pattern_rules(self):
        self.assertIsNone(pattern_error("https://*.cyllo.com" + CB))
        self.assertIsNone(pattern_error("https://erp.acme.com" + CB))
        self.assertIsNone(pattern_error("http://localhost:*" + CB))
        for bad in ("https://*" + CB, "https://*.com" + CB, "https://a*.cyllo.com" + CB,
                    "http://*.cyllo.com" + CB, "https://x.com/other", "ftp://x.com" + CB):
            self.assertIsNotNone(pattern_error(bad), bad)


@tagged("post_install", "-at_install", "cyllo_oauth_provider")
class TestToken(common.TransactionCase):

    def setUp(self):
        super().setUp()
        self.user = self.env.ref("base.user_admin")
        self.Token = self.env["cyllo.oauth.token"]
        self.uri = "https://erp.acme.com" + CB

    def test_single_use(self):
        raw, _ = self.Token._issue(self.user, self.uri)
        self.assertTrue(self.Token._consume(raw, self.uri))
        self.assertFalse(self.Token._consume(raw, self.uri))

    def test_wrong_or_missing_redirect_burns_token(self):
        raw, _ = self.Token._issue(self.user, self.uri)
        self.assertFalse(self.Token._consume(raw, "https://evil.com" + CB))
        self.assertFalse(self.Token._consume(raw, self.uri), "a failed attempt burns the token")
        raw, _ = self.Token._issue(self.user, self.uri)
        self.assertFalse(self.Token._consume(raw, None))

    def test_binding_can_be_switched_off(self):
        self.env["ir.config_parameter"].set_param(
            "cyllo_oauth_provider.require_redirect_binding", "0")
        raw, _ = self.Token._issue(self.user, self.uri)
        self.assertTrue(self.Token._consume(raw, None))

    def test_raw_token_not_stored(self):
        raw, _ = self.Token._issue(self.user, self.uri)
        self.assertFalse(self.Token.search([("token_hash", "=", raw)]))

    def test_expired(self):
        raw, _ = self.Token._issue(self.user, self.uri)
        self.Token.search([("token_hash", "=", self.Token._hash(raw))]).expires_at = (
            fields.Datetime.now() - timedelta(seconds=1))
        self.assertFalse(self.Token._consume(raw, self.uri))

    def test_unknown_and_empty(self):
        self.assertFalse(self.Token._consume("nope", self.uri))
        self.assertFalse(self.Token._consume(None, self.uri))

    def test_uuid_is_stable(self):
        first = self.user._get_cyllo_oauth_uuid()
        self.assertEqual(first, self.user._get_cyllo_oauth_uuid())


@tagged("post_install", "-at_install", "cyllo_oauth_provider")
class TestTrustedModel(common.TransactionCase):

    def test_default_pattern_and_validation(self):
        Trusted = self.env["cyllo.oauth.trusted.uri"]
        self.assertTrue(Trusted._is_trusted("https://acme.cyllo.com" + CB))
        self.assertFalse(Trusted._is_trusted("https://erp.acme.com" + CB))
        with self.assertRaises(ValidationError):
            Trusted.create({"name": "bad", "pattern": "https://*.com" + CB})
