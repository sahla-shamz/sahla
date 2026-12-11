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


class TestAmenities(TransactionCase):
    """Tests for the amenities model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.amenity = cls.env['amenities'].create({
            'name': 'Wi-Fi',
            'amount': 200.0,
        })

    def test_create_amenity(self):
        """Verify amenity is created with correct name and amount."""
        self.assertEqual(self.amenity.name, 'Wi-Fi')
        self.assertEqual(self.amenity.amount, 200.0)

    def test_amenity_default_company(self):
        """Amenity should default to the current company."""
        self.assertEqual(self.amenity.company_id, self.env.company)

    def test_amenity_default_currency(self):
        """Amenity currency should default to the company currency."""
        self.assertEqual(self.amenity.currency_id, self.env.company.currency_id)

    def test_write_amenity_amount(self):
        """Update the amenity amount."""
        self.amenity.write({'amount': 350.0})
        self.assertEqual(self.amenity.amount, 350.0)

    def test_unlink_amenity(self):
        """Verify deletion of an amenity."""
        a_id = self.amenity.id
        self.amenity.unlink()
        self.assertFalse(self.env['amenities'].search([('id', '=', a_id)]))

    def test_amenity_zero_amount(self):
        """An amenity with zero amount should be valid."""
        amenity = self.env['amenities'].create({
            'name': 'Free Parking',
            'amount': 0.0,
        })
        self.assertEqual(amenity.amount, 0.0)
