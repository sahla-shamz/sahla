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
from odoo.exceptions import ValidationError


class Venue(models.Model):
    """Model for managing the Venue that used to add new fields and
    functions to create the Venue"""
    _name = 'venue'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Venue'

    name = fields.Char(string="Name", help="Name of the venue type",
                       required=True)
    company_id = fields.Many2one('res.company', string='Company', required=True,
                                 default=lambda self: self.env.company)
    image = fields.Binary(string="Image", attachment=True,
                          related="venue_type_id.image",
                          help="This field holds the image used as "
                               "image for the event, limited to 1080x720px.")
    venue_type_id = fields.Many2one('venue.type',
                                    string='Venue Type', required=True,
                                    help='Used to choose the type of the '
                                         'particular venue')
    venue_location = fields.Char(string='Location', required=True,
                                 help='The venue location for Booking')
    capacity = fields.Integer(string='Capacity',
                              help='The capacity of the venue')
    seating = fields.Integer(string='Seating', help='The Seating of the venue')
    currency_id = fields.Many2one('res.currency', readonly=True,
                                  string='Currency',
                                  default=lambda self:self.env.company.currency_id,
                                  help='Currency field for booking Venue')
    venue_charge_hour = fields.Monetary(string='Charge Per Hour',
                                        help='The charge per hour of the venue',
                                        currency_field='currency_id')
    venue_charge_day = fields.Monetary(string='Charge Per Day',
                                    help='The charge per day of the venue',
                                    currency_field='currency_id')
    additional_charge_hour = fields.Monetary(string=' Additional Charge Per Hour',
                                          help='The charge per hour of the venue',
                                          currency_field='currency_id')
    additional_charge_day = fields.Monetary(string='Additional Charge Per Day',
                                         help='The charge per day of the venue',
                                         currency_field='currency_id')
    venue_count = fields.Integer(string="# of Events",
                                 compute='_compute_venue_count',
                                 help='Compute field for calculate the venue count')
    open_time = fields.Float(string=' Open Time', help='Open time of the venue')
    closed_time = fields.Float(string=' Close Time',
                               help='Close time of the venue')
    venue_line_ids = fields.One2many('venue.lines',
                                     'venue_id', string='Amenities',
                                     help='Amenities for the venue')
    price_subtotal = fields.Monetary(string='Total',
                                     help='Total price of the venue',
                                     currency_field='currency_id',
                                     compute='_compute_price_subtotal',
                                     readonly=True, store=True)

    @api.depends('venue_line_ids', 'venue_line_ids.sub_total')
    def _compute_price_subtotal(self):
        """Compute function for calculating the Amenities Price Subtotal"""
        self.price_subtotal = sum(
            item.sub_total for item in self.venue_line_ids)

    def _compute_venue_count(self):
        """Compute function for calculating the venue count"""
        for records in self:
            venues = self.env['venue.booking'].search([
                ('venue_id', '=', records.id)])
            records.venue_count = len(venues)

    @api.constrains('open_time', 'closed_time')
    def _check_time(self):
        for rec in self:
            if not (0 <= rec.open_time < 24):
                raise ValidationError("Start time must be between 00:00 and 23:59.")

            if not (0 <= rec.closed_time < 24):
                raise ValidationError("End time must be between 00:00 and 23:59.")

    def get_venue_type_action(self):
        """Get the venue type action for the venue bookings"""
        return self._get_action(
            'cyllo_occasion_management.venue_booking_action_view_kanban')
