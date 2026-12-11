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
from unittest.mock import patch

from odoo import fields
from odoo.tests import tagged
from odoo.addons.base.tests.common import HttpCaseWithUserPortal


@tagged('post_install', '-at_install')
class TestPortalRoutes(HttpCaseWithUserPortal):
    """HTTP tests for the customer portal booking and inquiry pages."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({
            'tour_auto_create_lead': False,
            'tour_create_calendar_event': False,
            'tour_create_sale_order': False,
        })
        cls.package = cls.env['tour.package'].create({
            'name': 'Lisbon City Break',
            'destination': 'Portugal',
            'duration_days': 3,
            'base_price': 900.0,
            'adult_price': 900.0,
            'state': 'published',
            'is_published': True,
        })
        cls.other_partner = cls.env['res.partner'].create({
            'name': 'Another Customer',
            'email': 'another.customer@example.com',
        })

    def setUp(self):
        super().setUp()
        inquiry_model = type(self.env['tour.inquiry'])
        ack_patcher = patch.object(
            inquiry_model, '_send_acknowledgment_email')
        ack_patcher.start()
        self.addCleanup(ack_patcher.stop)
        booking_model = type(self.env['tour.booking'])
        confirm_patcher = patch.object(
            booking_model, '_send_booking_confirmation')
        confirm_patcher.start()
        self.addCleanup(confirm_patcher.stop)
        cancel_patcher = patch.object(
            booking_model, '_send_booking_cancellation')
        cancel_patcher.start()
        self.addCleanup(cancel_patcher.stop)
        self.authenticate('portal', 'portal')
        self.booking = self._create_booking(self.partner_portal)
        self.other_booking = self._create_booking(self.other_partner)
        self.inquiry = self._create_inquiry(self.partner_portal)
        self.other_inquiry = self._create_inquiry(self.other_partner)

    def _create_booking(self, partner):
        return self.env['tour.booking'].create({
            'partner_id': partner.id,
            'package_id': self.package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 2,
        })

    def _create_inquiry(self, partner):
        return self.env['tour.inquiry'].create({
            'partner_id': partner.id,
            'package_id': self.package.id,
            'customer_name': partner.name,
            'customer_email': partner.email,
            'message': 'Please share more details.',
            'num_adults': 1,
        })

    def _csrf_token(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        marker = 'name="csrf_token" value="'
        token = response.text.partition(marker)[2].partition('"')[0]
        self.assertTrue(token, 'No CSRF token found on %s' % url)
        return token

    def test_portal_home_lists_tour_entries(self):
        """The portal home shows the tour documents entries."""
        response = self.url_open('/my')

        self.assertEqual(response.status_code, 200)
        self.assertIn('Tour Bookings', response.text)
        self.assertIn('Tour Inquiries', response.text)

    def test_portal_booking_list_shows_only_own_bookings(self):
        """A customer only sees their own bookings in the portal list."""
        response = self.url_open('/my/bookings')

        self.assertEqual(response.status_code, 200)
        self.assertIn(self.booking.name, response.text)
        self.assertNotIn(self.other_booking.name, response.text)

    def test_portal_booking_detail_shows_own_booking(self):
        """A customer can open their own booking detail."""
        response = self.url_open('/my/bookings/%s' % self.booking.id)

        self.assertEqual(response.status_code, 200)
        self.assertIn(self.booking.name, response.text)

    def test_portal_booking_detail_hides_other_booking(self):
        """A customer is redirected away from another customer's booking."""
        response = self.url_open(
            '/my/bookings/%s' % self.other_booking.id,
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn('/my', response.headers['Location'])

    def test_portal_confirm_booking(self):
        """A customer can confirm their own draft booking."""
        token = self._csrf_token('/my/bookings/%s' % self.booking.id)

        response = self.url_open(
            '/my/bookings/%s/confirm' % self.booking.id,
            data={'csrf_token': token},
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn('message=confirmed', response.headers['Location'])
        self.booking.invalidate_recordset(['state'])
        self.assertEqual(self.booking.state, 'confirmed')

    def test_portal_cancel_booking(self):
        """A customer can cancel their own booking."""
        token = self._csrf_token('/my/bookings/%s' % self.booking.id)

        response = self.url_open(
            '/my/bookings/%s/cancel' % self.booking.id,
            data={'csrf_token': token},
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn('message=cancelled', response.headers['Location'])
        self.booking.invalidate_recordset(['state'])
        self.assertEqual(self.booking.state, 'cancel')

    def test_portal_cannot_confirm_another_customer_booking(self):
        """Another customer's booking cannot be confirmed via the portal."""
        token = self._csrf_token('/my/bookings/%s' % self.booking.id)

        response = self.url_open(
            '/my/bookings/%s/confirm' % self.other_booking.id,
            data={'csrf_token': token},
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn('/my', response.headers['Location'])
        self.other_booking.invalidate_recordset(['state'])
        self.assertEqual(self.other_booking.state, 'draft')

    def test_portal_inquiry_list_shows_only_own_inquiries(self):
        """A customer only sees their own inquiries in the portal list."""
        response = self.url_open('/my/inquiries')

        self.assertEqual(response.status_code, 200)
        self.assertIn(self.inquiry.name, response.text)
        self.assertNotIn(self.other_inquiry.name, response.text)

    def test_portal_inquiry_detail_shows_own_inquiry(self):
        """A customer can open their own inquiry detail."""
        response = self.url_open('/my/inquiries/%s' % self.inquiry.id)

        self.assertEqual(response.status_code, 200)
        self.assertIn(self.inquiry.name, response.text)

    def test_portal_inquiry_detail_hides_other_inquiry(self):
        """A customer is redirected away from another customer's inquiry."""
        response = self.url_open(
            '/my/inquiries/%s' % self.other_inquiry.id,
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn('/my', response.headers['Location'])

    def test_portal_pay_without_sale_order_redirects_to_detail(self):
        """Paying without a sale order returns to the booking detail."""
        response = self.url_open(
            '/my/bookings/%s/pay' % self.booking.id,
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn(
            '/my/bookings/%s' % self.booking.id,
            response.headers['Location'],
        )

    def test_anonymous_portal_access_redirects_to_login(self):
        """Anonymous visitors are sent to the login page."""
        self.authenticate(None, None)

        response = self.url_open('/my/bookings', allow_redirects=False)

        self.assertIn(response.status_code, (301, 302, 303))
        self.assertIn('/web/login', response.headers['Location'])
