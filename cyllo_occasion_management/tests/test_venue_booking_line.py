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
from .common import OccasionManagementCommon


class TestVenueBookingLine(OccasionManagementCommon):
    """Tests for the venue.booking.line model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.booking = cls.env['venue.booking'].create({
            'venue_id': cls.venue.id,
            'partner_id': cls.partner.id,
            'start_date': cls.start_dt,
            'end_date': cls.end_dt,
            'date': cls.start_dt.date(),
        })
        cls.booking_line = cls.env['venue.booking.line'].create({
            'venue_booking_id': cls.booking.id,
            'amenity_id': cls.amenity_decoration.id,
            'quantity': 2,
        })

    def test_create_booking_line(self):
        """Verify a booking line is created with correct amenity and quantity."""
        self.assertEqual(self.booking_line.amenity_id, self.amenity_decoration)
        self.assertEqual(self.booking_line.quantity, 2)

    def test_booking_line_default_state(self):
        """Default state should be 'pending'."""
        self.assertEqual(self.booking_line.state, 'pending')

    def test_booking_line_default_is_invoiced(self):
        """Default is_invoiced should be False."""
        self.assertFalse(self.booking_line.is_invoiced)

    def test_booking_line_default_is_included(self):
        """Default is_included should be False."""
        self.assertFalse(self.booking_line.is_included)

    def test_booking_line_amount_related(self):
        """Amount should come from the related amenity."""
        self.assertEqual(self.booking_line.amount, 1500.0)

    def test_booking_line_sub_total(self):
        """sub_total = quantity * amount."""
        self.assertEqual(self.booking_line.sub_total, 2 * 1500.0)

    def test_booking_line_sub_total_after_quantity_change(self):
        """Changing quantity should recompute sub_total."""
        self.booking_line.write({'quantity': 4})
        self.assertEqual(self.booking_line.sub_total, 4 * 1500.0)

    def test_allowed_amenity_ids_with_venue(self):
        """allowed_amenity_ids should match the venue's amenity lines."""
        venue_amenity_ids = self.venue.venue_line_ids.mapped('amenities_id')
        self.assertEqual(
            set(self.booking_line.allowed_amenity_ids.ids),
            set(venue_amenity_ids.ids),
        )

    def test_allowed_amenity_ids_without_venue(self):
        """When no venue, allowed_amenity_ids should include all amenities."""
        line = self.env['venue.booking.line'].new({
            'venue_booking_id': False,
        })
        line._compute_allowed_amenity_ids()
        all_amenities = self.env['amenities'].search([])
        self.assertEqual(
            set(line.allowed_amenity_ids.ids),
            set(all_amenities.ids),
        )

    def test_venue_type_id_related(self):
        """venue_type_id should be the venue's type from the parent booking."""
        self.assertEqual(self.booking_line.venue_type_id, self.venue_type)

    def test_included_amenity_line(self):
        """An included amenity line should have is_included=True."""
        line = self.env['venue.booking.line'].create({
            'venue_booking_id': self.booking.id,
            'amenity_id': self.amenity_projector.id,
            'quantity': 1,
            'is_included': True,
        })
        self.assertTrue(line.is_included)

    def test_default_quantity(self):
        """Default quantity should be 1."""
        line = self.env['venue.booking.line'].create({
            'venue_booking_id': self.booking.id,
            'amenity_id': self.amenity_sound.id,
        })
        self.assertEqual(line.quantity, 1)
