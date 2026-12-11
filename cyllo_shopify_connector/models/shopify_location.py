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


class ShopifyLocation(models.Model):
    """Stores Shopify locations imported from the Shopify API.
    """

    _name = 'shopify.location'
    _description = 'Shopify Location'
    _order = 'name'

    name = fields.Char(
        string='Shopify Location Name',
        required=True,
        readonly=True,
        help='The display name of this location in Shopify.',
    )
    shopify_location_gid = fields.Char(
        string='Shopify Location GID',
        index=True,
        copy=False,
        readonly=True,
        help='Shopify global ID for this location, '
             'e.g. gid://shopify/Location/88447090828.',
    )
    shopify_location_id = fields.Char(
        string='Shopify Location ID',
        copy=False,
        readonly=True,
        help='Numeric Shopify location ID extracted from the GID.',
    )
    shopify_instance_id = fields.Many2one(
        'shopify.configuration',
        string='Shopify Instance',
        required=True,
        ondelete='cascade',
        index=True,
        copy=False,
    )
    cyllo_location_id = fields.Many2one(
        'stock.location',
        string='Cyllo Location',
        domain=[('usage', '=', 'internal')],
        ondelete='set null',
        help='Select the Cyllo internal stock location that maps to this '
             'Shopify location. Inventory quantities will be applied here '
             'during Import Inventory.',
    )
    operation_type_id = fields.Many2one(
        'stock.picking.type',
        string='Cyllo Operation Type',
        ondelete='set null',
        help='Select the Cyllo operation type that maps to this '
             'Shopify location.',
    )
    active = fields.Boolean(
        string='Active in Shopify',
        default=True,
        help='Reflects whether this location is active in Shopify. '
             'Inactive locations are automatically archived and excluded '
             'from inventory sync.',
    )

    _sql_constraints = [
        (
            'shopify_location_gid_instance_unique',
            'unique(shopify_location_gid, shopify_instance_id)',
            'A Shopify location with this GID already exists for the '
            'selected Shopify instance.',
        )
    ]
