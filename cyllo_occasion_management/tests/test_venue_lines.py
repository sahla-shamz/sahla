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


class TestVenueLines(OccasionManagementCommon):
    """Tests for the venue.lines model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.venue_line = cls.env['venue.lines'].create({
            'venue_id': cls.venue.id,
            'amenities_id': cls.amenity_decoration.id,
            'quantity': 3,
        })

    def test_create_venue_line(self):
        """Verify a venue line is created with the correct amenity and quantity."""
        self.assertEqual(self.venue_line.amenities_id, self.amenity_decoration)
        self.assertEqual(self.venue_line.quantity, 3)

    def test_venue_line_amount_related(self):
        """Amount should be pulled from the related amenity."""
        self.assertEqual(self.venue_line.amount, 1500.0)

    def test_venue_line_sub_total(self):
        """sub_total should equal quantity * amount."""
        self.assertEqual(self.venue_line.sub_total, 3 * 1500.0)

    def test_venue_line_sub_total_update_quantity(self):
        """Updating quantity should recompute sub_total."""
        self.venue_line.write({'quantity': 5})
        self.assertEqual(self.venue_line.sub_total, 5 * 1500.0)

    def test_venue_line_default_quantity(self):
        """Default quantity should be 1."""
        line = self.env['venue.lines'].create({
            'venue_id': self.venue.id,
            'amenities_id': self.amenity_projector.id,
        })
        self.assertEqual(line.quantity, 1)

    def test_venue_line_currency(self):
        """Currency should default to the company currency."""
        self.assertEqual(self.venue_line.currency_id, self.env.company.currency_id)
