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


class TestVenue(OccasionManagementCommon):
    """Tests for the venue model."""

    def test_create_venue(self):
        """Verify venue created with correct basic fields."""
        self.assertEqual(self.venue.name, 'Grand Hall')
        self.assertEqual(self.venue.venue_location, 'Downtown')
        self.assertEqual(self.venue.capacity, 200)

    def test_venue_default_company(self):
        """Venue should default to the current company."""
        self.assertEqual(self.venue.company_id, self.env.company)

    def test_venue_default_currency(self):
        """Venue currency should default to the company currency."""
        self.assertEqual(self.venue.currency_id, self.env.company.currency_id)

    def test_venue_charges(self):
        """Verify charge fields are stored correctly."""
        self.assertEqual(self.venue.venue_charge_day, 5000.0)
        self.assertEqual(self.venue.venue_charge_hour, 800.0)
        self.assertEqual(self.venue.additional_charge_day, 500.0)
        self.assertEqual(self.venue.additional_charge_hour, 100.0)

    def test_venue_has_amenity_lines(self):
        """Venue should have the amenity lines created in setUp."""
        self.assertEqual(len(self.venue.venue_line_ids), 2)

    def test_venue_price_subtotal(self):
        """price_subtotal should be the sum of line sub_totals."""
        expected = (1 * 500.0) + (2 * 800.0)  # projector + sound
        self.assertEqual(self.venue.price_subtotal, expected)

    def test_venue_count_no_bookings(self):
        """venue_count should be 0 when no bookings exist."""
        self.venue._compute_venue_count()
        self.assertEqual(self.venue.venue_count, 0)

    def test_venue_count_with_bookings(self):
        """venue_count should reflect the number of bookings for the venue."""
        self.env['venue.booking'].create({
            'venue_id': self.venue.id,
            'partner_id': self.partner.id,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'date': self.start_dt.date(),
        })
        self.venue._compute_venue_count()
        self.assertEqual(self.venue.venue_count, 1)

    def test_valid_times(self):
        """Valid open/close times should not raise."""
        self.venue.write({'open_time': 0.0, 'closed_time': 23.5})

    def test_invalid_open_time(self):
        """open_time >= 24 should raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.venue.write({'open_time': 24.0})

    def test_invalid_closed_time(self):
        """closed_time >= 24 should raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.venue.write({'closed_time': 25.0})

    def test_negative_open_time(self):
        """Negative open_time should raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.venue.write({'open_time': -1.0})

    def test_venue_without_lines(self):
        """A venue with no amenity lines should have zero price_subtotal."""
        venue = self.env['venue'].create({
            'name': 'Empty Venue',
            'venue_location': 'Test Location',
            'venue_type_id': self.venue_type.id,
            'capacity': 100,
            'open_time': 9.0,
            'closed_time': 18.0,
            'venue_charge_day': 1000.0,
            'venue_charge_hour': 100.0,
            'additional_charge_day': 0.0,
            'additional_charge_hour': 0.0,
        })
        self.assertEqual(venue.price_subtotal, 0.0)
        self.assertFalse(venue.venue_line_ids)