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
import secrets
import urllib.parse

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class ShopifyTokenWizard(models.TransientModel):
    _name = 'shopify.token.wizard'
    _description = 'Shopify Access Token Generator'

    shop_domain = fields.Char(
        string='Shop Domain', required=True,
        placeholder='yourstore.myshopify.com',
        help='Your Shopify store domain, without https:// or trailing slash.',
    )
    client_id = fields.Char(string='Client ID', required=True)
    client_secret = fields.Char(string='Client Secret', required=True)
    state_token = fields.Char(string='State Token', readonly=True, copy=False)
    access_token = fields.Char(
        string='Access Token', readonly=True, copy=False,
        help='Non-expiring offline access token returned by Shopify. '
             'Copy this into the Password field on your Shopify instance.',
    )
    status = fields.Selection(
        [('draft', 'Draft'), ('pending', 'Awaiting Authorization'), ('done', 'Token Generated')],
        string='Status', default='draft', readonly=True, copy=False,
    )

    @api.model
    def _clean_domain(self, domain):
        domain = (domain or '').strip().lower()
        domain = domain.replace('https://', '').replace('http://', '')
        return domain.rstrip('/')

    def action_generate_token(self):
        self.ensure_one()
        shop = self._clean_domain(self.shop_domain)
        if not shop:
            raise ValidationError(_("Please enter a valid shop domain."))

        nonce = secrets.token_urlsafe(24)
        self.write({
            'shop_domain': shop,
            'state_token': nonce,
            'status': 'pending',
            'access_token': False,
        })

        base_url = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url', '').rstrip('/')
        redirect_uri = f"{base_url}/shopify/oauth/callback"
        state = f"{self.id}:{nonce}"

        params = {
            'client_id': self.client_id,
            'redirect_uri': redirect_uri,
            'state': state,
        }
        authorize_url = (
            f"https://{shop}/admin/oauth/authorize?"
            f"{urllib.parse.urlencode(params)}"
        )

        return {
            'type': 'ir.actions.act_url',
            'url': authorize_url,
            'target': 'self',
        }

    def action_reset(self):
        self.ensure_one()
        self.write({
            'state_token': False,
            'access_token': False,
            'status': 'draft',
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'shopify.token.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
