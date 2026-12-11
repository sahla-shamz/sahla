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


class TestCateringCategory(OccasionManagementCommon):
    """Tests for the catering.category model."""

    def test_create_catering_category(self):
        """Verify a catering category is created with the correct name."""
        self.assertEqual(self.catering_category.name, 'Kitchen Staff')

    def test_catering_category_default_company(self):
        """Catering category should default to the current company."""
        self.assertEqual(self.catering_category.company_id, self.env.company)

    def test_catering_category_employees(self):
        """Employees should be assigned correctly."""
        self.assertEqual(len(self.catering_category.employee_ids), 2)
        self.assertIn(self.employee, self.catering_category.employee_ids)
        self.assertIn(self.employee_2, self.catering_category.employee_ids)

    def test_update_employees(self):
        """Adding/removing employees should work."""
        new_employee = self.env['hr.employee'].create({'name': 'Chef Bob'})
        self.catering_category.write({
            'employee_ids': [(4, new_employee.id)],
        })
        self.assertEqual(len(self.catering_category.employee_ids), 3)

    def test_empty_employees(self):
        """A category can have no employees."""
        cat = self.env['catering.category'].create({
            'name': 'Empty Category',
        })
        self.assertEqual(len(cat.employee_ids), 0)
