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
from odoo.exceptions import ValidationError
from .common import OccasionManagementCommon


class TestCateringBooking(OccasionManagementCommon):
    """Tests for the catering.booking model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.catering_booking = cls.env['catering.booking'].create({
            'partner_id': cls.partner.id,
            'start_date': cls.start_dt,
            'end_date': cls.end_dt,
            'platter_type_id': cls.platter_type.id,
            'guest_count': 50,
        })

    def test_create_catering_booking(self):
        """Verify catering booking is created in draft state."""
        self.assertEqual(self.catering_booking.state, 'draft')
        self.assertTrue(self.catering_booking.name)
        self.assertNotEqual(self.catering_booking.name, 'New')

    def test_create_auto_generates_sequence(self):
        """Each catering booking should get a unique sequence name."""
        cb2 = self.env['catering.booking'].create({
            'partner_id': self.partner_2.id,
            'start_date': self.start_dt_2,
            'end_date': self.end_dt_2,
            'platter_type_id': self.platter_type.id,
            'guest_count': 20,
        })
        self.assertNotEqual(self.catering_booking.name, cb2.name)

    def test_compute_total_amount(self):
        """total_amount = guest_count * amount_per_person."""
        expected = 50 * 350.0
        self.assertEqual(self.catering_booking.total_amount, expected)

    def test_compute_total_amount_zero_guests(self):
        """total_amount should be 0 with 0 guests."""
        self.catering_booking.write({'guest_count': 0})
        self.assertEqual(self.catering_booking.total_amount, 0.0)

    def test_compute_total_amount_update_platter(self):
        """Changing platter amount_per_person should update total."""
        self.platter_type.write({'amount_per_person': 500.0})
        self.assertEqual(self.catering_booking.total_amount, 50 * 500.0)

    def test_invalid_date_range_raises(self):
        """start_date > end_date should raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.env['catering.booking'].create({
                'partner_id': self.partner.id,
                'start_date': self.end_dt,
                'end_date': self.start_dt,
                'platter_type_id': self.platter_type.id,
                'guest_count': 10,
            })

    def test_action_confirm(self):
        """Confirming should set state to 'confirm'."""
        self.catering_booking.action_confirm()
        self.assertEqual(self.catering_booking.state, 'confirm')

    def test_venue_booking_link(self):
        """Catering booking should link to a venue booking."""
        booking = self.env['venue.booking'].create({
            'venue_id': self.venue.id,
            'partner_id': self.partner.id,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'date': self.start_dt.date(),
        })
        self.catering_booking.write({'venue_booking_id': booking.id})
        self.assertEqual(self.catering_booking.venue_booking_id, booking)

    def test_default_company(self):
        """Catering booking should default to current company."""
        self.assertEqual(self.catering_booking.company_id, self.env.company)

    def test_default_currency(self):
        """Currency should default to company currency."""
        self.assertEqual(self.catering_booking.currency_id, self.env.company.currency_id)

    def test_default_user(self):
        """user_id should default to current user."""
        self.assertEqual(self.catering_booking.user_id, self.env.user)
