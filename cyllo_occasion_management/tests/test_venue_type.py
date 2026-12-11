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
from odoo.tests.common import TransactionCase


class TestVenueType(TransactionCase):
    """Tests for the venue.type model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.venue_type = cls.env['venue.type'].create({
            'name': 'Wedding Hall',
        })

    def test_create_venue_type(self):
        """Verify a venue type is created with the correct name."""
        self.assertEqual(self.venue_type.name, 'Wedding Hall')

    def test_create_venue_type_default_company(self):
        """Venue type should default to the current company."""
        self.assertEqual(self.venue_type.company_id, self.env.company)

    def test_write_venue_type(self):
        """Verify updating the name of a venue type."""
        self.venue_type.write({'name': 'Ballroom'})
        self.assertEqual(self.venue_type.name, 'Ballroom')

    def test_unlink_venue_type(self):
        """Verify deletion of a venue type record."""
        vt_id = self.venue_type.id
        self.venue_type.unlink()
        self.assertFalse(self.env['venue.type'].search([('id', '=', vt_id)]))

    def test_venue_type_image_field(self):
        """Image field should be empty by default."""
        self.assertFalse(self.venue_type.image)

    def test_duplicate_venue_type(self):
        """Ensure duplicate venue types with same name can coexist (no unique constraint)."""
        vt2 = self.env['venue.type'].create({'name': 'Wedding Hall'})
        self.assertTrue(vt2.exists())
        self.assertEqual(vt2.name, 'Wedding Hall')
