# -*- coding: utf-8 -*-
from odoo import api, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        """After a Cyllo login, keep the download token that came with the
        validation response, for this user. Never logged."""
        login = super()._auth_oauth_signin(provider, validation, params)
        raw = validation.get('download_token') if isinstance(validation, dict) else None
        cyllo = self.env.ref('auth_oauth.provider_openerp', raise_if_not_found=False)
        if raw and login and cyllo and provider == cyllo.id:
            user = self.sudo().search([('login', '=', login)], limit=1)
            if user:
                self.env['cyllo.store.token']._store(
                    user, raw, validation.get('download_expires_in'))
        return login
