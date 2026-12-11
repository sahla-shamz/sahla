# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cyllo(<https://www.cyllo.com>)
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
import logging
from odoo import _, api, fields, models
from odoo.exceptions import AccessDenied, UserError
from urllib.parse import urlencode
from odoo.http import request

_logger = logging.getLogger(__name__)



class ResUsers(models.Model):
    _inherit = "res.users"

    auto_edit = fields.Boolean(
        string="Auto Edit Fields", default=True, help="Enable to make fields auto edit")
    odoobot_state = fields.Selection(string="CylloBot Status")

    @api.model
    def action_systray_view_account(self):
        """This is the action to view user form"""
        return self.sudo().env.ref('cyllo_base.action_view_my_account').read()[
            0]

    def action_reset_password(self):
        """ Allow users to reset their own password without AccessError on signup_type """
        if len(self) == 1 and self.env.user.id == self.id:
            return super(ResUsers, self.sudo()).action_reset_password()
        return super().action_reset_password()

    @api.model
    def _set_cyllo_mail_templates_noupdate_false(self):
        """Set noupdate to False for Cyllo auth_signup and portal mail templates to allow XML updates"""
        imds = self.env['ir.model.data'].search([
            ('name', 'in', [
                'set_password_email',
                'mail_template_user_signup_account_created',
                'reset_password_email',
                'mail_template_data_portal_welcome',
            ]),
        ])
        imds.write({'noupdate': False})

    @api.model
    def _set_cyllo_mail_templates_noupdate_true(self):
        """Restore noupdate to True for Cyllo auth_signup and portal mail templates"""
        imds = self.env['ir.model.data'].search([
            ('name', 'in', [
                'set_password_email',
                'mail_template_user_signup_account_created',
                'reset_password_email',
                'mail_template_data_portal_welcome',
            ]),
        ])
        imds.write({'noupdate': True})

    def _register_hook(self):
        super()._register_hook()
        cls = type(self)
        original = getattr(cls, "_auth_oauth_rpc", None)
        if original is None or getattr(original, "_cyllo_wrapped", False):
            return  # auth_oauth not installed, or already wrapped

        def _auth_oauth_rpc(rec, endpoint, access_token):
            provider = rec.env.ref("auth_oauth.provider_openerp", raise_if_not_found=False)
            if (provider and endpoint and "redirect_uri=" not in endpoint
                    and endpoint == provider.sudo().validation_endpoint):
                try:
                    redirect_uri = request.httprequest.url_root + "auth_oauth/signin"
                except (RuntimeError, AttributeError):
                    redirect_uri = None  # not inside a web request
                if redirect_uri:
                    sep = "&" if "?" in endpoint else "?"
                    endpoint = endpoint + sep + urlencode({"redirect_uri": redirect_uri})
            return original(rec, endpoint, access_token)

        _auth_oauth_rpc._cyllo_wrapped = True
        cls._auth_oauth_rpc = _auth_oauth_rpc
        _logger.info("cyllo_base: auth_oauth validation call wrapped")


    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        cyllo = self.env.ref("auth_oauth.provider_openerp", raise_if_not_found=False)
        if cyllo and provider == cyllo.id:
            self._cyllo_link_existing_user(provider, validation)
        return super()._auth_oauth_signin(provider, validation, params)

    @api.model
    def _cyllo_link_existing_user(self, provider, validation):
        oauth_uid = validation.get("user_id")
        email = (validation.get("email") or "").strip()
        if not oauth_uid or not email:
            return
        users = self.sudo()
        if users.search_count([("oauth_uid", "=", oauth_uid),
                               ("oauth_provider_id", "=", provider)]):
            return   # already linked: normal flow
        candidates = users.search([("login", "in", list({email, email.lower()}))])
        if len(candidates) != 1 or candidates.oauth_uid:
            return   # no match, ambiguous, or linked to another identity
        # if candidates.has_group("base.group_system"):
        #     _logger.warning(
        #         "OAuth: %s exists but is an administrator and is not linked to Cyllo; "
        #         "link it manually (OAuth Provider + OAuth User ID).", email)
        #     return
        candidates.write({"oauth_provider_id": provider, "oauth_uid": oauth_uid})
        _logger.info("OAuth: linked existing user %s to Cyllo id %s", email, oauth_uid)

class CheckIdentity(models.TransientModel):
    _inherit = 'res.users.identitycheck'

    def _check_identity(self):
        try:
            self.create_uid._check_credentials(
                self.password, {'interactive': True}
            )
        except AccessDenied:
            raise UserError(
                _("Incorrect Password, try again or click on Forgot Password to reset your password.")
            )
