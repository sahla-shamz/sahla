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


class TestCateringFoodCategory(TransactionCase):
    """Tests for the catering.food.category model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.food_category = cls.env['catering.food.category'].create({
            'name': 'Appetizers',
        })

    def test_create_food_category(self):
        """Verify a food category is created with the correct name."""
        self.assertEqual(self.food_category.name, 'Appetizers')

    def test_food_category_default_company(self):
        """Food category should default to the current company."""
        self.assertEqual(self.food_category.company_id, self.env.company)

    def test_food_category_products_empty(self):
        """product_ids should be empty by default."""
        self.assertFalse(self.food_category.product_ids)

    def test_food_category_with_products(self):
        """Assign products to a food category."""
        product = self.env['product.template'].create({
            'name': 'Samosa',
            'is_catering_product': True,
        })
        self.food_category.write({
            'product_ids': [(6, 0, [product.id])],
        })
        self.assertIn(product, self.food_category.product_ids)

    def test_write_food_category(self):
        """Update food category name."""
        self.food_category.write({'name': 'Soups'})
        self.assertEqual(self.food_category.name, 'Soups')

    def test_unlink_food_category(self):
        """Verify deletion of a food category."""
        fc_id = self.food_category.id
        self.food_category.unlink()
        self.assertFalse(self.env['catering.food.category'].search([('id', '=', fc_id)]))
