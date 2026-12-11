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


class TestProductTemplate(TransactionCase):
    """Tests for the product.template extensions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.food_category = cls.env['catering.food.category'].create({
            'name': 'Main Course',
        })
        cls.product = cls.env['product.template'].create({
            'name': 'Grilled Chicken',
            'is_catering_product': True,
            'catering_food_category_ids': [(6, 0, [cls.food_category.id])],
        })

    def test_create_catering_product(self):
        """Verify catering product is created with correct flags."""
        self.assertTrue(self.product.is_catering_product)

    def test_catering_food_categories(self):
        """Product should be linked to the food category."""
        self.assertIn(self.food_category, self.product.catering_food_category_ids)

    def test_non_catering_product(self):
        """A non-catering product should have is_catering_product=False."""
        product = self.env['product.template'].create({
            'name': 'Office Chair',
        })
        self.assertFalse(product.is_catering_product)

    def test_product_multiple_categories(self):
        """A product can belong to multiple food categories."""
        cat2 = self.env['catering.food.category'].create({'name': 'Desserts'})
        self.product.write({
            'catering_food_category_ids': [(4, cat2.id)],
        })
        self.assertEqual(len(self.product.catering_food_category_ids), 2)

    def test_update_is_catering_product(self):
        """Toggling is_catering_product should work."""
        self.product.write({'is_catering_product': False})
        self.assertFalse(self.product.is_catering_product)
