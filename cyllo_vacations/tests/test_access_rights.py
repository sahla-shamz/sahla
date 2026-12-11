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
from odoo.exceptions import AccessError
from odoo.tests import common


class TestTourAccessRights(common.TransactionCase):
    """Tests for ACLs and record rules on tour records."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({
            'tour_auto_create_lead': False,
            'tour_create_calendar_event': False,
            'tour_create_sale_order': False,
        })
        cls.user_group = cls.env.ref(
            'cyllo_vacations.group_cyllo_vacations_user')
        cls.manager_group = cls.env.ref(
            'cyllo_vacations.group_cyllo_vacations_manager')
        cls.portal_group = cls.env.ref('base.group_portal')
        cls.user = cls.env['res.users'].with_context(
            no_reset_password=True).create({
                'name': 'Tour User',
                'login': 'tour_user_test',
                'email': 'tour.user@example.com',
                'groups_id': [(6, 0, [cls.user_group.id])],
            })
        cls.manager = cls.env['res.users'].with_context(
            no_reset_password=True).create({
                'name': 'Tour Manager',
                'login': 'tour_manager_test',
                'email': 'tour.manager@example.com',
                'groups_id': [(6, 0, [cls.manager_group.id])],
            })
        cls.partner_portal = cls.env['res.partner'].create({
            'name': 'Portal Customer',
            'email': 'portal.customer@example.com',
        })
        cls.portal_user = cls.env['res.users'].with_context(
            no_reset_password=True).create({
                'name': 'Portal Customer',
                'login': 'tour_portal_test',
                'email': 'portal.customer@example.com',
                'partner_id': cls.partner_portal.id,
                'groups_id': [(6, 0, [cls.portal_group.id])],
            })
        cls.partner_other = cls.env['res.partner'].create({
            'name': 'Other Customer',
            'email': 'other.customer@example.com',
        })
        cls.user_package = cls.env['tour.package'].create({
            'name': 'Users Package',
            'destination': 'Nepal',
            'duration_days': 3,
            'base_price': 500.0,
            'user_id': cls.user.id,
        })
        cls.other_package = cls.env['tour.package'].create({
            'name': 'Other Draft Package',
            'destination': 'Bhutan',
            'duration_days': 3,
            'base_price': 600.0,
        })
        cls.published_package = cls.env['tour.package'].create({
            'name': 'Published Package',
            'destination': 'Tibet',
            'duration_days': 3,
            'base_price': 700.0,
            'state': 'published',
            'is_published': True,
        })
        cls.portal_booking = cls.env['tour.booking'].create({
            'partner_id': cls.partner_portal.id,
            'package_id': cls.published_package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 1,
        })
        cls.other_booking = cls.env['tour.booking'].create({
            'partner_id': cls.partner_other.id,
            'package_id': cls.published_package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 1,
        })
        cls.user_booking = cls.env['tour.booking'].create({
            'partner_id': cls.partner_other.id,
            'package_id': cls.published_package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 1,
            'user_id': cls.user.id,
        })
        cls.admin_booking = cls.env['tour.booking'].create({
            'partner_id': cls.partner_other.id,
            'package_id': cls.published_package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 1,
            'user_id': cls.env.user.id,
        })
        with patch.object(
                type(cls.env['tour.inquiry']),
                '_send_acknowledgment_email'):
            cls.portal_inquiry = cls.env['tour.inquiry'].create({
                'partner_id': cls.partner_portal.id,
                'package_id': cls.published_package.id,
                'customer_name': cls.partner_portal.name,
                'customer_email': cls.partner_portal.email,
                'message': 'Please send a quote.',
                'num_adults': 1,
            })
            cls.other_inquiry = cls.env['tour.inquiry'].create({
                'partner_id': cls.partner_other.id,
                'package_id': cls.published_package.id,
                'customer_name': cls.partner_other.name,
                'customer_email': cls.partner_other.email,
                'message': 'Please send a quote.',
                'num_adults': 1,
            })
            cls.user_inquiry = cls.env['tour.inquiry'].create({
                'partner_id': cls.partner_other.id,
                'package_id': cls.published_package.id,
                'customer_name': cls.partner_other.name,
                'customer_email': cls.partner_other.email,
                'message': 'Please send a quote.',
                'num_adults': 1,
                'user_id': cls.user.id,
            })

    def test_user_sees_own_and_published_packages(self):
        """A tour user sees owned and published packages."""
        packages = self.env['tour.package'].with_user(self.user).search([])

        self.assertIn(self.user_package, packages)
        self.assertIn(self.published_package, packages)
        self.assertNotIn(self.other_package, packages)

    def test_user_cannot_read_another_users_draft_package(self):
        """The package record rule blocks foreign draft records."""
        with self.assertRaises(AccessError):
            self.other_package.with_user(self.user).read(['name'])

    def test_manager_sees_all_packages(self):
        """Managers bypass the package ownership rule."""
        packages = self.env['tour.package'].with_user(self.manager).search([])

        self.assertIn(self.user_package, packages)
        self.assertIn(self.other_package, packages)
        self.assertIn(self.published_package, packages)

    def test_portal_sees_only_published_packages(self):
        """Portal customers only get published packages."""
        packages = self.env['tour.package'].with_user(
            self.portal_user).search([])

        self.assertIn(self.published_package, packages)
        self.assertNotIn(self.user_package, packages)
        self.assertNotIn(self.other_package, packages)

    def test_user_cannot_unlink_a_package(self):
        """Regular tour users cannot delete packages."""
        with self.assertRaises(AccessError):
            self.user_package.with_user(self.user).unlink()

    def test_manager_can_unlink_a_package(self):
        """Managers can delete packages."""
        package = self.env['tour.package'].with_user(self.manager).create({
            'name': 'Temporary Package',
            'destination': 'Temporary',
            'duration_days': 1,
            'base_price': 10.0,
        })

        package.unlink()

        self.assertFalse(package.exists())

    def test_portal_sees_only_own_bookings(self):
        """Portal booking access is limited to the customer's partner."""
        bookings = self.env['tour.booking'].with_user(
            self.portal_user).search([])

        self.assertIn(self.portal_booking, bookings)
        self.assertNotIn(self.other_booking, bookings)
        self.assertNotIn(self.user_booking, bookings)

    def test_portal_cannot_write_a_booking(self):
        """Portal customers have read-only access to bookings."""
        with self.assertRaises(AccessError):
            self.portal_booking.with_user(self.portal_user).write({
                'customer_notes': 'Changed by portal',
            })

    def test_user_sees_only_assigned_bookings(self):
        """Tour users only see bookings assigned to them."""
        bookings = self.env['tour.booking'].with_user(self.user).search([])

        self.assertIn(self.user_booking, bookings)
        self.assertNotIn(self.admin_booking, bookings)
        self.assertNotIn(self.other_booking, bookings)

    def test_user_can_create_a_booking(self):
        """Tour users can create bookings that are assigned to them."""
        booking = self.env['tour.booking'].with_user(self.user).create({
            'partner_id': self.partner_other.id,
            'package_id': self.published_package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 1,
        })

        self.assertEqual(booking.user_id, self.user)
        self.assertIn(
            booking,
            self.env['tour.booking'].with_user(self.user).search([]),
        )

    def test_manager_sees_all_bookings(self):
        """Managers see bookings belonging to every user."""
        bookings = self.env['tour.booking'].with_user(
            self.manager).search([])

        self.assertIn(self.portal_booking, bookings)
        self.assertIn(self.other_booking, bookings)
        self.assertIn(self.user_booking, bookings)
        self.assertIn(self.admin_booking, bookings)

    def test_portal_sees_only_own_inquiries(self):
        """Portal inquiry access is limited to the customer's partner."""
        inquiries = self.env['tour.inquiry'].with_user(
            self.portal_user).search([])

        self.assertIn(self.portal_inquiry, inquiries)
        self.assertNotIn(self.other_inquiry, inquiries)
        self.assertNotIn(self.user_inquiry, inquiries)

    def test_portal_has_create_access_to_inquiries(self):
        """Portal customers are granted inquiry create access."""
        self.assertTrue(
            self.env['tour.inquiry'].with_user(
                self.portal_user
            ).check_access_rights('create', raise_exception=True)
        )

    def test_user_sees_only_assigned_inquiries(self):
        """Tour users only see inquiries assigned to them."""
        inquiries = self.env['tour.inquiry'].with_user(self.user).search([])

        self.assertIn(self.user_inquiry, inquiries)
        self.assertNotIn(self.portal_inquiry, inquiries)
        self.assertNotIn(self.other_inquiry, inquiries)

    def test_manager_sees_all_inquiries(self):
        """Managers see inquiries belonging to every user."""
        inquiries = self.env['tour.inquiry'].with_user(
            self.manager).search([])

        self.assertIn(self.portal_inquiry, inquiries)
        self.assertIn(self.other_inquiry, inquiries)
        self.assertIn(self.user_inquiry, inquiries)

    def test_portal_has_no_access_to_expenses(self):
        """Portal customers cannot read internal tour expenses."""
        with self.assertRaises(AccessError):
            self.env['tour.expense'].with_user(self.portal_user).search([])
