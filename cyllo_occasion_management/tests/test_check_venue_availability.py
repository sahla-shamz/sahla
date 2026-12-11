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


class TestCheckVenueAvailability(OccasionManagementCommon):
    """Tests for the check.venue.availability transient wizard."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.wizard = cls.env['check.venue.availability'].create({
            'venue_id': cls.venue.id,
            'start_date': cls.start_dt,
            'end_date': cls.end_dt,
            'booking_type': 'day',
            'budget': 10000.0,
            'capacity': 100,
        })

    def test_create_wizard(self):
        """Wizard should be created with correct field values."""
        self.assertEqual(self.wizard.venue_id, self.venue)
        self.assertEqual(self.wizard.booking_type, 'day')
        self.assertEqual(self.wizard.budget, 10000.0)

    def test_search_venue_available(self):
        """When venue is available, should return a form action for venue.booking."""
        result = self.wizard.action_search_venue()
        self.assertEqual(result['res_model'], 'venue.booking')
        self.assertEqual(result['type'], 'ir.actions.act_window')
        self.assertEqual(
            result['context']['default_venue_id'], self.venue.id
        )

    def test_search_venue_unavailable_overlap(self):
        """When venue has overlapping confirmed bookings, should raise."""
        booking = self.env['venue.booking'].create({
            'venue_id': self.venue.id,
            'partner_id': self.partner.id,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'date': self.start_dt.date(),
        })
        booking.action_booking_confirm()
        with self.assertRaises(ValidationError):
            self.wizard.action_search_venue()

    def test_search_venue_capacity_exceeded(self):
        """When requested capacity exceeds venue capacity, should raise."""
        self.wizard.write({'capacity': 300})
        with self.assertRaises(ValidationError):
            self.wizard.action_search_venue()

    def test_search_venue_budget_exceeded_day(self):
        """When budget is less than day charges, should raise."""
        self.wizard.write({'budget': 100.0})
        with self.assertRaises(ValidationError):
            self.wizard.action_search_venue()

    def test_search_venue_budget_exceeded_hour(self):
        """When budget is less than hourly charges, should raise."""
        self.wizard.write({
            'booking_type': 'hour',
            'budget': 50.0,
        })
        with self.assertRaises(ValidationError):
            self.wizard.action_search_venue()

    def test_search_venue_zero_budget_skips_check(self):
        """When budget is 0, budget check should be skipped."""
        self.wizard.write({'budget': 0.0})
        result = self.wizard.action_search_venue()
        self.assertEqual(result['res_model'], 'venue.booking')

    def test_search_venue_context_defaults(self):
        """Returned action should carry correct default values in context."""
        result = self.wizard.action_search_venue()
        ctx = result['context']
        self.assertEqual(ctx['default_booking_type'], 'day')
        self.assertEqual(ctx['default_start_date'], self.start_dt)
        self.assertEqual(ctx['default_end_date'], self.end_dt)
