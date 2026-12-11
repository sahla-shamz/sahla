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
from odoo.addons.cyllo_occasion_management.tests.common import OccasionManagementCommon


class TestVenueBookingInherit(OccasionManagementCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env['fleet.vehicle.model.brand'].create({
            'name': 'Test Brand',
        })
        cls.model = cls.env['fleet.vehicle.model'].create({
            'name': 'Test Model',
            'brand_id': cls.brand.id,
        })
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'model_id': cls.model.id,
            'license_plate': 'TEST-123',
            'max_capacity': 50,
            'daily_charge': 100.0,
        })
        cls.booking = cls.env['venue.booking'].create({
            'venue_id': cls.venue.id,
            'partner_id': cls.partner.id,
            'start_date': cls.start_dt,
            'end_date': cls.end_dt,
            'date': cls.start_dt.date(),
            'booking_type': 'day',
            'guest_count': 30,
        })

    def test_transport_count_warning(self):
        """Test warning when transport booking count is less than guests."""
        self.booking.guest_count = 30
        self.booking.transport_count = 20
        self.booking._compute_transport_warning()
        self.assertIn(
            "Need more transport bookings",
            self.booking.transport_warning
        )
    def test_action_create_transport_booking(self):
        """Test the action to create a transport booking from venue booking."""
        action = self.booking.action_create_transport_booking()
        self.assertEqual(action['res_model'], 'transport.booking')
        self.assertEqual(action['context']['default_venue_booking_id'], self.booking.id)

    def test_action_view_transport_booking(self):
        """Test the action to view transport bookings from venue booking."""
        action = self.booking.action_view_transport_booking()
        self.assertEqual(action['res_model'], 'transport.booking')

    def test_action_booking_invoice_create_with_transport(self):
        """Test if transport charges are included in the generated invoice."""
        transport = self.env['transport.booking'].create({
            'vehicle_id': self.vehicle.id,
            'booked_capacity': 30,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'venue_booking_id': self.booking.id,
        })
        self.booking.action_booking_confirm()
        self.booking.action_booking_invoice_create()
        invoice = self.env['account.move'].search([('invoice_origin', '=', self.booking.ref)])
        self.assertTrue(invoice)
        transport_line = invoice.invoice_line_ids.filtered(lambda l: 'Transport charge' in l.name)
        self.assertTrue(transport_line)
