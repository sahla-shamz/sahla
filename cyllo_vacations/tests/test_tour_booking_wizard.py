# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cyllo(<https://www.cyllo.com>)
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
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import common


class TestTourBookingWizard(common.TransactionCase):
    """Tests for creating bookings through the booking wizard."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({
            'tour_auto_create_lead': False,
            'tour_create_calendar_event': False,
            'tour_create_sale_order': False,
        })
        cls.partner = cls.env['res.partner'].create({
            'name': 'Mia Chen',
            'email': 'mia@example.com',
        })
        cls.package = cls.env['tour.package'].create({
            'name': 'Alpine Escape',
            'destination': 'Switzerland',
            'duration_days': 7,
            'base_price': 1000.0,
            'adult_price': 1000.0,
            'child_price': 500.0,
            'infant_price': 0.0,
        })

    def setUp(self):
        super().setUp()
        inquiry_model = type(self.env['tour.inquiry'])
        ack_patcher = patch.object(
            inquiry_model, '_send_acknowledgment_email')
        ack_patcher.start()
        self.addCleanup(ack_patcher.stop)

    def _create_wizard(self, **values):
        vals = {
            'package_id': self.package.id,
            'partner_id': self.partner.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 2,
        }
        vals.update(values)
        return self.env['tour.booking.wizard'].create(vals)

    def test_action_create_booking_without_inquiry(self):
        """The wizard creates a draft booking from its own values."""
        travel_date = fields.Date.today() + timedelta(days=14)
        wizard = self._create_wizard(
            travel_start_date=travel_date,
            num_adults=2,
            num_children=1,
            customer_notes='Double room please',
            special_requirements='Window seat',
        )

        action = wizard.action_create_booking()

        booking = self.env['tour.booking'].browse(action['res_id'])
        self.assertEqual(action['res_model'], 'tour.booking')
        self.assertEqual(action['target'], 'current')
        self.assertEqual(booking.partner_id, self.partner)
        self.assertEqual(booking.package_id, self.package)
        self.assertEqual(booking.travel_start_date, travel_date)
        self.assertEqual(booking.num_adults, 2)
        self.assertEqual(booking.num_children, 1)
        self.assertEqual(booking.customer_notes, 'Double room please')
        self.assertEqual(booking.special_requirements, 'Window seat')
        self.assertEqual(booking.state, 'draft')
        self.assertFalse(booking.inquiry_id)
        self.assertAlmostEqual(booking.price_total, 2500.0, places=2)

    def test_action_create_booking_from_inquiry(self):
        """Converting an inquiry copies its source and contact data."""
        preferred = fields.Date.today() + timedelta(days=20)
        inquiry = self.env['tour.inquiry'].create({
            'package_id': self.package.id,
            'partner_id': self.partner.id,
            'customer_name': self.partner.name,
            'customer_email': self.partner.email,
            'message': 'We want a guided trip.',
            'special_requirements': 'Vegetarian meals',
            'num_adults': 2,
            'preferred_date': preferred,
            'source': 'website',
        })
        wizard = self._create_wizard(
            inquiry_id=inquiry.id,
            travel_start_date=preferred,
            special_requirements='Vegetarian meals',
        )

        action = wizard.action_create_booking()

        booking = self.env['tour.booking'].browse(action['res_id'])
        self.assertEqual(booking.inquiry_id, inquiry)
        self.assertEqual(booking.source, 'website')
        self.assertEqual(booking.user_id, inquiry.user_id)
        self.assertEqual(inquiry.state, 'converted')
        self.assertEqual(inquiry.booking_id, booking)

    def test_action_create_booking_copies_inquiry_quotation(self):
        """An existing quotation is linked to the new booking."""
        inquiry = self.env['tour.inquiry'].create({
            'package_id': self.package.id,
            'partner_id': self.partner.id,
            'customer_name': self.partner.name,
            'customer_email': self.partner.email,
            'message': 'Please quote this tour.',
            'num_adults': 1,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
        })
        inquiry.write({'sale_order_id': sale_order.id})
        wizard = self._create_wizard(inquiry_id=inquiry.id, num_adults=1)

        action = wizard.action_create_booking()

        booking = self.env['tour.booking'].browse(action['res_id'])
        self.assertEqual(booking.sale_order_id, sale_order)

    def test_onchange_preferred_date_fills_empty_start_date(self):
        """A preferred date becomes the start date when none is set."""
        preferred = fields.Date.today() + timedelta(days=5)
        wizard = self.env['tour.booking.wizard'].new({
            'package_id': self.package.id,
            'partner_id': self.partner.id,
            'preferred_date': preferred,
        })

        wizard._onchange_preferred_date()

        self.assertEqual(wizard.travel_start_date, preferred)

    def test_onchange_preferred_date_keeps_existing_start_date(self):
        """An explicit start date is not overwritten by the preferred date."""
        start = fields.Date.today()
        preferred = start + timedelta(days=5)
        wizard = self.env['tour.booking.wizard'].new({
            'package_id': self.package.id,
            'partner_id': self.partner.id,
            'travel_start_date': start,
            'preferred_date': preferred,
        })

        wizard._onchange_preferred_date()

        self.assertEqual(wizard.travel_start_date, start)
