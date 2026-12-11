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
from odoo import api, fields, models


class VenueLines(models.Model):
    """Model for managing the Venue lines"""
    _name = 'venue.lines'
    _description = 'Venue Lines'

    venue_id = fields.Many2one('venue', string='Venue Lines',
                               help='The relational field for the venue model')
    amenities_id = fields.Many2one('amenities', string='Amenities',
                                   help='The field used to link the '
                                        'amenities model')
    quantity = fields.Float(string="Quantity", default=1,
                            help="Quantity of the Amenities")
    currency_id = fields.Many2one('res.currency', readonly=True,
                                  default=lambda self:
                                  self.env.company.currency_id,
                                  string="Currency",
                                  help="The currency of the booking line")
    amount = fields.Monetary(string="Amount", help="Amount of the Amenities",
                          related='amenities_id.amount', currency_field='currency_id')
    sub_total = fields.Monetary(string="Subtotal", compute="_compute_sub_total",
                             readonly=True, help="Sub Total of the Values", currency_field='currency_id')


    @api.depends('quantity', 'amount')
    def _compute_sub_total(self):
        """Compute the Sub Total of the Venue values"""
        for item in self:
            item.sub_total = item.quantity * item.amount
