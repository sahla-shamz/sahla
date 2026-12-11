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
from unittest.mock import patch
from odoo.tests.common import TransactionCase


class TestResConfigSettings(TransactionCase):
    """Tests for the res.config.settings extensions."""

    def setUp(self):
        """Reset config parameters before each test."""
        super().setUp()
        params = self.env['ir.config_parameter'].sudo()
        params.set_param(
            'cyllo_occasion_management.is_extra',
            False
        )
        params.set_param(
            'cyllo_occasion_management.extra_amount',
            0.0
        )
        params.set_param(
            'cyllo_occasion_management.is_fleet_integrated',
            False
        )

    def test_default_is_extra_false(self):
        """is_extra should default to False."""
        settings = self.env['res.config.settings'].create({})
        self.assertFalse(settings.is_extra)

    def test_set_is_extra(self):
        """Setting is_extra should persist via config_parameter."""
        with patch.object(
                type(self.env['ir.module.module']),
                'button_immediate_install',
                return_value=True), \
             patch.object(
                type(self.env['ir.module.module']),
                'button_immediate_uninstall',
                return_value=True):
            settings = self.env['res.config.settings'].create({
                'is_extra': True,
                'extra_amount': 1500.0,
            })
            settings.set_values()
        param = self.env['ir.config_parameter'].sudo().get_param(
            'cyllo_occasion_management.is_extra'
        )
        self.assertEqual(param, 'True')

    def test_set_extra_amount(self):
        """Setting extra_amount should persist via config_parameter."""
        with patch.object(
                type(self.env['ir.module.module']),
                'button_immediate_install',
                return_value=True), \
             patch.object(
                type(self.env['ir.module.module']),
                'button_immediate_uninstall',
                return_value=True):
            settings = self.env['res.config.settings'].create({
                'is_extra': True,
                'extra_amount': 2500.0,
            })
            settings.set_values()
        param = self.env['ir.config_parameter'].sudo().get_param(
            'cyllo_occasion_management.extra_amount'
        )
        self.assertEqual(float(param), 2500.0)

    def test_default_currency(self):
        """Currency should default to the company currency."""
        settings = self.env['res.config.settings'].create({})
        self.assertEqual(
            settings.currency_id,
            self.env.company.currency_id
        )

    def test_is_fleet_integrated_default(self):
        """is_fleet_integrated should default to False."""
        settings = self.env['res.config.settings'].create({})
        self.assertFalse(settings.is_fleet_integrated)