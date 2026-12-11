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
import json
from unittest.mock import patch

from odoo import fields
from odoo.tests import tagged
from odoo.addons.base.tests.common import HttpCaseWithUserPortal


@tagged('post_install', '-at_install')
class TestWebsiteRoutes(HttpCaseWithUserPortal):
    """HTTP tests for the public website and controller routes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({
            'tour_auto_create_lead': False,
            'tour_create_calendar_event': False,
            'tour_create_sale_order': False,
        })
        cls.category = cls.env['tour.package.category'].create({
            'name': 'Culture Trips',
        })
        cls.package = cls.env['tour.package'].create({
            'name': 'Kyoto Autumn',
            'destination': 'Japan',
            'duration_days': 6,
            'base_price': 1000.0,
            'adult_price': 1000.0,
            'child_price': 500.0,
            'infant_price': 0.0,
            'category_id': cls.category.id,
            'state': 'published',
            'is_published': True,
        })
        cls.internal_user = cls.env['res.users'].with_context(
            no_reset_password=True).create({
                'name': 'Tour Tester',
                'login': 'tour_tester',
                'password': 'tour_tester',
                'groups_id': [(6, 0, [cls.env.ref(
                    'cyllo_vacations.group_cyllo_vacations_user').id])],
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

    def _csrf_token(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        marker = 'name="csrf_token" value="'
        token = response.text.partition(marker)[2].partition('"')[0]
        self.assertTrue(token, 'No CSRF token found on %s' % url)
        return token

    def _create_booking(self, partner=None):
        return self.env['tour.booking'].create({
            'partner_id': (partner or self.partner_portal).id,
            'package_id': self.package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 2,
        })

    def test_tour_listing_page(self):
        """The public package listing renders published tours."""
        self.authenticate(None, None)

        response = self.url_open('/tours')

        self.assertEqual(response.status_code, 200)
        self.assertIn('Kyoto Autumn', response.text)
        self.assertIn('Culture Trips', response.text)

    def test_tour_detail_page_increments_views(self):
        """Opening a package increments its view counter."""
        self.authenticate('tour_tester', 'tour_tester')
        initial_views = self.package.view_count

        response = self.url_open('/tour/package/%s' % self.package.id)

        self.assertEqual(response.status_code, 200)
        self.assertIn('Kyoto Autumn', response.text)
        self.package.invalidate_recordset(['view_count'])
        self.assertEqual(self.package.view_count, initial_views + 1)

    def test_tour_inquiry_page(self):
        """The public inquiry form is available."""
        self.authenticate(None, None)

        response = self.url_open('/tour/inquiry')

        self.assertEqual(response.status_code, 200)
        self.assertIn('/tour/inquiry/submit', response.text)
        self.assertIn('Kyoto Autumn', response.text)

    def test_tour_inquiry_submit_creates_inquiry(self):
        """Posting the inquiry form creates a website inquiry."""
        self.authenticate(None, None)
        token = self._csrf_token('/tour/inquiry')

        response = self.url_open('/tour/inquiry/submit', data={
            'csrf_token': token,
            'package_id': self.package.id,
            'customer_name': 'Web Visitor',
            'customer_email': 'web.visitor@example.com',
            'customer_phone': '+1 555 0200',
            'num_adults': 2,
            'num_children': 1,
            'num_infants': 0,
            'message': 'We would like a family tour.',
            'special_requirements': 'Vegetarian meals',
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn('Inquiry Submitted Successfully!', response.text)
        inquiry = self.env['tour.inquiry'].search([
            ('customer_email', '=', 'web.visitor@example.com'),
        ], limit=1)
        self.assertTrue(inquiry)
        self.assertEqual(inquiry.package_id, self.package)
        self.assertEqual(inquiry.source, 'website')
        self.assertAlmostEqual(inquiry.estimated_price, 2500.0, places=2)

    def test_search_autocomplete(self):
        """The JSON autocomplete route returns matching packages."""
        self.authenticate(None, None)

        response = self.url_open(
            '/tour/search/autocomplete',
            data=json.dumps({
                'jsonrpc': '2.0',
                'method': 'call',
                'params': {'term': 'Kyoto'},
            }),
            headers={'Content-Type': 'application/json'},
        )

        result = response.json()['result']
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['name'], 'Kyoto Autumn')
        self.assertEqual(result[0]['destination'], 'Japan')

    def test_calculate_price(self):
        """The JSON price route prices adults and children."""
        self.authenticate(None, None)

        response = self.url_open(
            '/tour/calculate-price',
            data=json.dumps({
                'jsonrpc': '2.0',
                'method': 'call',
                'params': {
                    'package_id': self.package.id,
                    'num_adults': 2,
                    'num_children': 1,
                    'num_infants': 0,
                },
            }),
            headers={'Content-Type': 'application/json'},
        )

        result = response.json()['result']
        self.assertTrue(result['success'])
        self.assertAlmostEqual(result['total'], 2500.0, places=2)
        self.assertAlmostEqual(
            result['customization_total'], 0.0, places=2)

    def test_customization_data(self):
        """The JSON customization route returns the package options."""
        self.authenticate(None, None)

        response = self.url_open(
            '/tour/customization-data/%s' % self.package.id,
            data=json.dumps({
                'jsonrpc': '2.0',
                'method': 'call',
                'params': {},
            }),
            headers={'Content-Type': 'application/json'},
        )

        result = response.json()['result']
        self.assertTrue(result['success'])
        self.assertEqual(result['options'], [])

    def test_category_page(self):
        """The category route renders the category package listing."""
        self.authenticate(None, None)

        response = self.url_open('/tour/category/%s' % self.category.id)

        self.assertEqual(response.status_code, 200)
        self.assertIn('Kyoto Autumn', response.text)

    def test_destination_page(self):
        """The destination route renders matching packages."""
        self.authenticate(None, None)

        response = self.url_open('/tour/destination/Japan')

        self.assertEqual(response.status_code, 200)
        self.assertIn('Kyoto Autumn', response.text)

    def test_booking_page_requires_login(self):
        """The booking form is not available to anonymous visitors."""
        self.authenticate(None, None)

        response = self.url_open(
            '/tour/booking/%s' % self.package.id,
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (301, 302, 303))
        self.assertIn('/web/login', response.headers['Location'])

    def test_booking_page_renders_for_portal_user(self):
        """An authenticated customer can open the booking form."""
        self.authenticate('portal', 'portal')

        response = self.url_open('/tour/booking/%s' % self.package.id)

        self.assertEqual(response.status_code, 200)
        self.assertIn('Kyoto Autumn', response.text)
        self.assertIn('/tour/booking/submit', response.text)

    def test_booking_submit_creates_booking(self):
        """Posting the booking form creates a booking for the customer."""
        self.authenticate('portal', 'portal')
        token = self._csrf_token(
            '/tour/booking/%s' % self.package.id)

        response = self.url_open('/tour/booking/submit', data={
            'csrf_token': token,
            'package_id': self.package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 2,
            'num_children': 0,
            'num_infants': 0,
            'customer_notes': 'Late arrival',
            'special_requirements': 'Aisle seat',
        }, allow_redirects=False)

        self.assertEqual(response.status_code, 303)
        self.assertIn('/my/bookings/', response.headers['Location'])
        booking = self.env['tour.booking'].search([
            ('partner_id', '=', self.partner_portal.id),
            ('package_id', '=', self.package.id),
        ], limit=1)
        self.assertTrue(booking)
        self.assertEqual(booking.state, 'draft')
        self.assertEqual(booking.source, 'website')
        self.assertEqual(booking.customer_notes, 'Late arrival')

    def test_booking_submit_without_date_renders_error(self):
        """The booking form rejects a submission without a travel date."""
        self.authenticate('portal', 'portal')
        token = self._csrf_token(
            '/tour/booking/%s' % self.package.id)

        response = self.url_open('/tour/booking/submit', data={
            'csrf_token': token,
            'package_id': self.package.id,
            'num_adults': 1,
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn('Booking Error', response.text)
        self.assertFalse(self.env['tour.booking'].search([
            ('partner_id', '=', self.partner_portal.id),
            ('package_id', '=', self.package.id),
        ]))

    def test_website_confirm_booking_route(self):
        """The website controller confirms a customer's draft booking."""
        self.authenticate('portal', 'portal')
        booking = self._create_booking()
        token = self._csrf_token('/my/bookings/%s' % booking.id)

        response = self.url_open(
            '/tour/booking/%s/confirm' % booking.id,
            data={'csrf_token': token},
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn('message=confirmed', response.headers['Location'])
        booking.invalidate_recordset(['state'])
        self.assertEqual(booking.state, 'confirmed')

    def test_website_cancel_booking_route(self):
        """The website controller cancels a customer's draft booking."""
        self.authenticate('portal', 'portal')
        booking = self._create_booking()
        token = self._csrf_token('/my/bookings/%s' % booking.id)

        response = self.url_open(
            '/tour/booking/%s/cancel' % booking.id,
            data={'csrf_token': token},
            allow_redirects=False,
        )

        self.assertIn(response.status_code, (302, 303))
        self.assertIn('message=cancelled', response.headers['Location'])
        booking.invalidate_recordset(['state'])
        self.assertEqual(booking.state, 'cancel')
