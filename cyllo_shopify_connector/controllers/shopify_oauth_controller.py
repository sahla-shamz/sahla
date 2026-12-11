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
import logging
import requests
from werkzeug.exceptions import BadRequest
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

class ShopifyOAuthController(http.Controller):
    """Controller to handle Shopify OAuth flow."""

    @http.route('/shopify/oauth/callback', type='http', auth='public', csrf=False)
    def shopify_oauth_callback(self, **kwargs):
        """Handle Shopify OAuth callback and exchange authorization code for access token."""
        code = kwargs.get('code')
        state = kwargs.get('state') or ''
        error = kwargs.get('error')

        if error:
            _logger.warning("Shopify OAuth error: %s", error)
            return request.redirect('/web')

        try:
            wizard_id_string, nonce = state.split(':', 1)
            wizard_id = int(wizard_id_string)
        except (ValueError, AttributeError):
            raise BadRequest("Invalid state parameter.")

        wizard = request.env['shopify.token.wizard'].sudo().browse(wizard_id)
        if not wizard.exists() or wizard.status != 'pending' or wizard.state_token != nonce:
            raise BadRequest("Invalid or expired authorization request.")

        if not code:
            raise BadRequest("Missing authorization code from Shopify.")

        token_url = f"https://{wizard.shop_domain}/admin/oauth/access_token"
        try:
            response = requests.post(
                token_url,
                json={
                    'client_id': wizard.client_id,
                    'client_secret': wizard.client_secret,
                    'code': code,
                },
                timeout=30,
            )
            response.raise_for_status()
            access_token = response.json().get('access_token')
        except Exception as exception:
            _logger.error("Shopify token exchange failed: %s", exception)
            wizard.write({'status': 'draft', 'state_token': False})
            raise BadRequest("Could not exchange authorization code for a token.")

        if not access_token:
            wizard.write({'status': 'draft', 'state_token': False})
            raise BadRequest("Shopify did not return an access token.")

        wizard.write({
            'access_token': access_token,
            'status': 'done',
        })

        request.env['ir.config_parameter'].sudo().set_param(
            'cyllo_shopify_connector.last_generated_token', access_token
        )

        action = request.env.ref('cyllo_shopify_connector.action_shopify_token_wizard')
        redirect_url = (
            f"/web#action={action.id}&model=shopify.token.wizard"
            f"&view_type=form&id={wizard.id}"
        )
        return request.redirect(redirect_url)
