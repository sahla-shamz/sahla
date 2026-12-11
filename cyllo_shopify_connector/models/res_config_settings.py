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
from odoo import models, fields


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    shopify_instance_id = fields.Many2one(
        comodel_name='shopify.configuration',
        string='Select Shopify Store',
        help='Choose the Shopify instance you want to configure. '
             'All settings below apply to the selected store.',
        config_parameter='cyllo_shopify_connector.shopify_instance_id',
    )

    shopify_cyllo_to_shopify = fields.Boolean(
        string='Cyllo to Shopify Operations',
        help='Enable synchronisation of records from Cyllo to Shopify.',
        config_parameter='cyllo_shopify_connector.shopify_cyllo_to_shopify',
    )

    shopify_shopify_to_cyllo = fields.Boolean(
        string='Shopify to Cyllo Operations',
        default=True,
        help='Enable synchronisation of records from Shopify to Cyllo.',
        config_parameter='cyllo_shopify_connector.shopify_shopify_to_cyllo',
    )
