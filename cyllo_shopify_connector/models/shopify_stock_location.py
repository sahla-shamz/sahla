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


class StockLocation(models.Model):
    """Extend stock.location to map Shopify locations directly onto Cyllo stock locations.
    """

    _inherit = 'stock.location'

    shopify_location_gid = fields.Char(
        string='Shopify Location GID',
        index=True,
        copy=False,
        help="Shopify global ID for this location, "
             "e.g. gid://shopify/Location/88447090828.",
    )
    shopify_location_id = fields.Char(
        string='Shopify Location ID',
        copy=False,
        help='Numeric Shopify location ID extracted from the GID.',
    )
    shopify_instance_id = fields.Many2one(
        'shopify.configuration',
        string='Shopify Instance',
        ondelete='set null',
        index=True,
        copy=False,
        help='Shopify instance this location belongs to.',
    )

    _sql_constraints = [
        (
            'shopify_location_gid_instance_unique',
            'unique(shopify_location_gid, shopify_instance_id)',
            'A stock location with this Shopify GID already exists for '
            'the selected Shopify instance.',
        )
    ]
