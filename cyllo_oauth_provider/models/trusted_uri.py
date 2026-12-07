# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from ..tools import pattern_error, redirect_uri_trusted


class CylloOauthTrustedUri(models.Model):
    _name = "cyllo.oauth.trusted.uri"
    _description = "Cyllo OAuth Trusted Callback Address"

    name = fields.Char(required=True)
    pattern = fields.Char(
        required=True,
        help="Callback address pattern, e.g. https://*.cyllo.com/auth_oauth/signin "
             "or https://erp.acme.com/auth_oauth/signin. Addresses that match are "
             "logged in without a confirmation screen.")
    active = fields.Boolean(default=True)

    @api.constrains("pattern")
    def _check_pattern(self):
        for rec in self:
            error = pattern_error(rec.pattern)
            if error:
                raise ValidationError(error)

    @api.model
    def _is_trusted(self, uri):
        return redirect_uri_trusted(uri, self.search([]).mapped("pattern"))
