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
from odoo.exceptions import ValidationError
from odoo.tests import common


class TestTourInquiry(common.TransactionCase):
    """Tests for the tour inquiry workflow and its conversions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({'tour_auto_create_lead': False})
        cls.package = cls.env['tour.package'].create({
            'name': 'Kyoto Autumn',
            'destination': 'Japan',
            'duration_days': 6,
            'base_price': 1200.0,
            'adult_price': 1200.0,
            'child_price': 600.0,
            'infant_price': 0.0,
        })
        cls.per_package = cls.env['tour.package'].create({
            'name': 'Private Island',
            'destination': 'Maldives',
            'duration_days': 4,
            'price_type': 'per_package',
            'base_price': 5000.0,
        })

    def setUp(self):
        super().setUp()
        inquiry_model = type(self.env['tour.inquiry'])
        ack_patcher = patch.object(
            inquiry_model, '_send_acknowledgment_email')
        ack_patcher.start()
        self.addCleanup(ack_patcher.stop)
        quote_patcher = patch.object(
            inquiry_model, '_send_quotation_email')
        quote_patcher.start()
        self.addCleanup(quote_patcher.stop)

    def _create_inquiry(self, **values):
        vals = {
            'package_id': self.package.id,
            'customer_name': 'Ava Patel',
            'customer_email': 'ava@example.com',
            'customer_phone': '+1 555 0100',
            'message': 'We would like a family trip.',
            'num_adults': 2,
        }
        vals.update(values)
        return self.env['tour.inquiry'].create(vals)

    def test_inquiry_gets_reference_and_customer(self):
        """An inquiry gets a sequence reference and a linked partner."""
        inquiry = self._create_inquiry()

        self.assertTrue(inquiry.name)
        self.assertNotEqual(inquiry.name, 'New')
        self.assertEqual(inquiry.partner_id.name, 'Ava Patel')
        self.assertEqual(inquiry.partner_id.email, 'ava@example.com')
        self.assertEqual(inquiry.state, 'new')
        self.assertEqual(inquiry.user_id, self.env.user)
        self.assertEqual(inquiry.total_persons, 2)

    def test_inquiry_reuses_an_existing_partner(self):
        """Matching the email address reuses the existing customer."""
        partner = self.env['res.partner'].create({
            'name': 'Existing Customer',
            'email': 'existing@example.com',
        })

        inquiry = self._create_inquiry(
            customer_name='Existing Customer',
            customer_email='existing@example.com',
        )

        self.assertEqual(inquiry.partner_id, partner)

    def test_estimated_price_per_person(self):
        """The estimate covers adults and children for per person tours."""
        inquiry = self._create_inquiry(num_adults=2, num_children=1)

        self.assertAlmostEqual(inquiry.estimated_price, 3000.0, places=2)

    def test_estimated_price_per_package(self):
        """A per package tour ignores the number of travellers."""
        inquiry = self._create_inquiry(
            package_id=self.per_package.id,
            num_adults=3,
        )

        self.assertAlmostEqual(inquiry.estimated_price, 5000.0, places=2)

    def test_action_in_progress_and_reject(self):
        """The inquiry can move through its non-quotation statuses."""
        inquiry = self._create_inquiry()

        inquiry.action_in_progress()
        self.assertEqual(inquiry.state, 'in_progress')

        inquiry.action_reject()
        self.assertEqual(inquiry.state, 'rejected')

    def test_action_quote_creates_a_quotation(self):
        """Requesting a quote creates a draft sale order."""
        preferred = fields.Date.today() + timedelta(days=15)
        inquiry = self._create_inquiry(preferred_date=preferred)

        result = inquiry.action_quote()

        self.assertEqual(result['type'], 'ir.actions.client')
        self.assertEqual(result['tag'], 'display_notification')
        self.assertEqual(inquiry.state, 'quoted')
        self.assertTrue(inquiry.sale_order_id)
        self.assertEqual(inquiry.sale_order_id.partner_id, inquiry.partner_id)
        self.assertEqual(inquiry.sale_order_id.client_order_ref, inquiry.name)
        self.assertEqual(len(inquiry.sale_order_id.order_line), 1)
        self.assertEqual(
            inquiry.sale_order_id.order_line.product_uom_qty, 2)
        self.assertEqual(
            inquiry.sale_order_id.order_line.price_unit, 1200.0)

    def test_action_quote_is_idempotent(self):
        """Quoting an inquiry twice does not create a second sale order."""
        inquiry = self._create_inquiry()

        inquiry.action_quote()
        sale_order = inquiry.sale_order_id
        inquiry.action_quote()

        self.assertEqual(inquiry.sale_order_id, sale_order)
        self.assertEqual(
            self.env['sale.order'].search_count([
                ('client_order_ref', '=', inquiry.name),
            ]),
            1,
        )

    def test_action_convert_to_booking_returns_wizard(self):
        """Converting opens the booking wizard with prefilled values."""
        preferred = fields.Date.today() + timedelta(days=10)
        inquiry = self._create_inquiry(
            preferred_date=preferred,
            num_adults=2,
            num_children=1,
        )

        action = inquiry.action_convert_to_booking()

        self.assertEqual(action['res_model'], 'tour.booking.wizard')
        self.assertEqual(action['target'], 'new')
        self.assertEqual(action['context']['default_inquiry_id'], inquiry.id)
        self.assertEqual(action['context']['default_package_id'],
                         self.package.id)
        self.assertEqual(action['context']['default_num_adults'], 2)
        self.assertEqual(action['context']['default_num_children'], 1)
        self.assertEqual(action['context']['default_preferred_date'],
                         preferred)

    def test_action_create_booking_direct(self):
        """An inquiry can be converted to a booking without the wizard."""
        preferred = fields.Date.today() + timedelta(days=20)
        inquiry = self._create_inquiry(
            preferred_date=preferred,
            source='phone',
            special_requirements='Vegetarian meals',
        )

        action = inquiry.action_create_booking_direct()

        booking = self.env['tour.booking'].browse(action['res_id'])
        self.assertEqual(action['res_model'], 'tour.booking')
        self.assertEqual(inquiry.state, 'converted')
        self.assertEqual(inquiry.booking_id, booking)
        self.assertEqual(booking.inquiry_id, inquiry)
        self.assertEqual(booking.partner_id, inquiry.partner_id)
        self.assertEqual(booking.travel_start_date, preferred)
        self.assertEqual(booking.source, 'phone')
        self.assertEqual(booking.special_requirements, 'Vegetarian meals')
        self.assertEqual(booking.state, 'draft')

    def test_action_create_booking_direct_is_rejected_twice(self):
        """An inquiry cannot produce a second booking."""
        inquiry = self._create_inquiry()
        inquiry.action_create_booking_direct()

        with self.assertRaises(ValidationError):
            inquiry.action_create_booking_direct()

    def test_view_actions_require_linked_documents(self):
        """Smart buttons raise when their target document is missing."""
        inquiry = self._create_inquiry()

        with self.assertRaises(ValidationError):
            inquiry.action_view_lead()
        with self.assertRaises(ValidationError):
            inquiry.action_view_sale_order()
        with self.assertRaises(ValidationError):
            inquiry.action_view_booking()

    def test_onchange_partner_copies_contact_details(self):
        """Selecting a customer fills the contact fields."""
        partner = self.env['res.partner'].create({
            'name': 'Noah Kim',
            'email': 'noah@example.com',
            'phone': '+1 555 0111',
            'mobile': '+1 555 0112',
        })
        inquiry = self._create_inquiry()

        inquiry.partner_id = partner
        inquiry._onchange_partner_id()

        self.assertEqual(inquiry.customer_name, 'Noah Kim')
        self.assertEqual(inquiry.customer_email, 'noah@example.com')
        self.assertEqual(inquiry.customer_phone, '+1 555 0111')
        self.assertEqual(inquiry.customer_mobile, '+1 555 0112')
