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


class TestPlatterType(OccasionManagementCommon):
    """Tests for the platter.type model and its line models."""

    # ==================== Platter Type ========================================

    def test_create_platter_type(self):
        """Verify platter type created with correct fields."""
        self.assertEqual(self.platter_type.name, 'Gold Platter')
        self.assertEqual(self.platter_type.amount_per_person, 350.0)

    def test_platter_type_default_company(self):
        """Platter type should default to current company."""
        self.assertEqual(self.platter_type.company_id, self.env.company)

    def test_platter_type_default_currency(self):
        """Currency should default to company currency."""
        self.assertEqual(self.platter_type.currency_id, self.env.company.currency_id)

    def test_platter_total_food_amount_no_lines(self):
        """total_food_amount should be 0 with no food lines."""
        self.assertEqual(self.platter_type.total_food_amount, 0.0)

    def test_create_platter_member_line(self):
        """Creating a member line should auto-fill employees from category."""
        member_line = self.env['platter.member.line'].create({
            'platter_id': self.platter_type.id,
            'category_id': self.catering_category.id,
        })
        self.assertEqual(
            set(member_line.employee_ids.ids),
            set(self.catering_category.employee_ids.ids),
        )

    def test_platter_member_line_count_compute(self):
        """Count should reflect number of employees."""
        employee1 = self.env['hr.employee'].create({
            'name': 'Employee 1',
        })
        employee2 = self.env['hr.employee'].create({
            'name': 'Employee 2',
        })
        member_line = self.env['platter.member.line'].create({
            'platter_id': self.platter_type.id,
            'category_id': self.catering_category.id,
            'employee_ids': [(6, 0, [employee1.id, employee2.id])],
        })
        self.assertEqual(member_line.count, 2)

    def test_platter_member_line_count_constraint(self):
        """count < number of employees should raise ValidationError."""
        member_line = self.env['platter.member.line'].create({
            'platter_id': self.platter_type.id,
            'category_id': self.catering_category.id,
        })
        with self.assertRaises(ValidationError):
            member_line.write({'count': 1})

    def test_platter_member_line_available_employees(self):
        """available_employee_ids should match the catering category's employees."""
        member_line = self.env['platter.member.line'].create({
            'platter_id': self.platter_type.id,
            'category_id': self.catering_category.id,
        })
        self.assertEqual(
            set(member_line.available_employee_ids.ids),
            set(self.catering_category.employee_ids.ids),
        )

    def test_create_platter_food_line(self):
        """Verify platter food line creation."""
        food_line = self.env['platter.food.line'].create({
            'platter_id': self.platter_type.id,
            'category_id': self.food_category.id,
        })
        self.assertEqual(food_line.platter_id, self.platter_type)
        self.assertEqual(food_line.category_id, self.food_category)

    def test_platter_total_food_amount_with_products(self):
        """total_food_amount should sum lst_price of food items in lines."""
        product = self.env['product.product'].create({
            'name': 'Spring Roll',
            'lst_price': 150.0,
            'is_catering_product': True,
            'catering_food_category_ids': [(6, 0, [self.food_category.id])],
        })
        product_2 = self.env['product.product'].create({
            'name': 'Soup',
            'lst_price': 100.0,
            'is_catering_product': True,
            'catering_food_category_ids': [(6, 0, [self.food_category.id])],
        })
        self.env['platter.food.line'].create({
            'platter_id': self.platter_type.id,
            'category_id': self.food_category.id,
            'food_ids': [(6, 0, [product.id, product_2.id])],
        })
        self.assertEqual(self.platter_type.total_food_amount, 250.0)

    def test_platter_food_line_unique_category_constraint(self):
        """Adding the same food category twice to a platter should raise."""
        self.env['platter.food.line'].create({
            'platter_id': self.platter_type.id,
            'category_id': self.food_category.id,
        })
        with self.assertRaises(Exception):
            self.env['platter.food.line'].create({
                'platter_id': self.platter_type.id,
                'category_id': self.food_category.id,
            })
