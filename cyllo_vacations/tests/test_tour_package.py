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

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import common


class TestTourPackage(common.TransactionCase):
    """Tests for the tour package catalogue."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.category = cls.env['tour.package.category'].create({
            'name': 'Beach Holidays',
        })
        cls.tag = cls.env['tour.package.tag'].create({'name': 'Family'})

    def _create_package(self, **values):
        vals = {
            'name': 'Maldives Escape',
            'destination': 'Maldives',
            'duration_days': 5,
            'base_price': 1500.0,
            'category_id': self.category.id,
        }
        vals.update(values)
        return self.env['tour.package'].create(vals)

    # -------------------------------------------------------------------------
    # Creation and computes
    # -------------------------------------------------------------------------
    def test_package_code_is_generated(self):
        """A package receives a code from the sequence on creation."""
        package = self._create_package()
        self.assertTrue(package.code)

    def test_duration_nights_is_one_less_than_days(self):
        """A five day tour spans four nights."""
        package = self._create_package(duration_days=5)
        self.assertEqual(package.duration_nights, 4)

    def test_single_day_tour_has_no_nights(self):
        """A one day tour spans no night."""
        package = self._create_package(duration_days=1)
        self.assertEqual(package.duration_nights, 0)

    def test_package_defaults(self):
        """A new package is a draft, unpublished, priced per person."""
        package = self._create_package()
        self.assertEqual(package.state, 'draft')
        self.assertEqual(package.price_type, 'per_person')
        self.assertEqual(package.currency_id, self.env.company.currency_id)
        self.assertEqual(package.user_id, self.env.user)
        self.assertEqual(package.view_count, 0)

    def test_category_counts_its_packages(self):
        """The category reports how many packages it holds."""
        self._create_package()
        self.category.invalidate_recordset(['package_count'])
        self.assertEqual(self.category.package_count, 1)

    def test_tags_can_be_attached(self):
        """Packages can be tagged for the website filters."""
        package = self._create_package(tag_ids=[(6, 0, self.tag.ids)])
        self.assertIn(self.tag, package.tag_ids)

    # -------------------------------------------------------------------------
    # Constraints
    # -------------------------------------------------------------------------
    def test_max_persons_must_exceed_min_persons(self):
        """A package cannot allow fewer maximum than minimum travellers."""
        with self.assertRaises(ValidationError):
            self._create_package(min_persons=10, max_persons=4)

    def test_negative_min_persons_is_rejected(self):
        """A negative minimum number of travellers is refused."""
        with self.assertRaises(ValidationError):
            self._create_package(min_persons=-1)

    def test_availability_window_must_be_ordered(self):
        """The availability window cannot end before it starts."""
        today = fields.Date.today()
        with self.assertRaises(ValidationError):
            self._create_package(
                available_from=today,
                available_to=today - timedelta(days=1),
            )

    def test_valid_availability_window_is_accepted(self):
        """A well ordered availability window is stored."""
        today = fields.Date.today()
        package = self._create_package(
            available_from=today,
            available_to=today + timedelta(days=30),
        )
        self.assertEqual(package.available_to, today + timedelta(days=30))

    # -------------------------------------------------------------------------
    # Workflow
    # -------------------------------------------------------------------------
    def test_publish_marks_the_package_published(self):
        """Publishing exposes the package on the website."""
        package = self._create_package()
        package.action_publish()
        self.assertEqual(package.state, 'published')
        self.assertTrue(package.is_published)

    def test_archive_unpublishes_the_package(self):
        """Archiving removes the package from the website."""
        package = self._create_package()
        package.action_publish()
        package.action_archive()
        self.assertEqual(package.state, 'archived')
        self.assertFalse(package.is_published)

    def test_draft_resets_the_package(self):
        """A package can be sent back to draft."""
        package = self._create_package()
        package.action_publish()
        package.action_draft()
        self.assertEqual(package.state, 'draft')

    def test_view_counter_increments(self):
        """Each website visit bumps the view counter."""
        package = self._create_package()
        package.increment_view_count()
        package.increment_view_count()
        self.assertEqual(package.view_count, 2)

    # -------------------------------------------------------------------------
    # Itinerary
    # -------------------------------------------------------------------------
    def test_itinerary_days_are_counted(self):
        """The package reports how many itinerary days it defines."""
        package = self._create_package()
        for day in range(1, 4):
            self.env['tour.itinerary'].create({
                'name': f'Day {day}',
                'day_number': day,
                'package_id': package.id,
            })
        self.assertEqual(package.itinerary_count, 3)

    def test_smart_buttons_target_the_package(self):
        """The inquiry and booking smart buttons are scoped to the package."""
        package = self._create_package()
        inquiries = package.action_view_inquiries()
        self.assertEqual(inquiries['res_model'], 'tour.inquiry')
        bookings = package.action_view_bookings()
        self.assertEqual(bookings['res_model'], 'tour.booking')


class TestTourBooking(common.TransactionCase):
    """Tests for the tour booking record."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Traveller One',
            'email': 'traveller@example.com',
        })
        cls.package = cls.env['tour.package'].create({
            'name': 'Alpine Trek',
            'destination': 'Switzerland',
            'duration_days': 7,
            'base_price': 900.0,
            'adult_price': 900.0,
            'child_price': 450.0,
            'infant_price': 0.0,
        })

    def _create_booking(self, **values):
        vals = {
            'partner_id': self.partner.id,
            'package_id': self.package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 2,
        }
        vals.update(values)
        return self.env['tour.booking'].create(vals)

    def test_booking_reference_is_generated(self):
        """A booking receives a reference from the sequence."""
        booking = self._create_booking()
        self.assertNotEqual(booking.name, 'New')
        self.assertTrue(booking.name)

    def test_prices_are_copied_from_the_package(self):
        """The booking inherits the package prices when none are given."""
        booking = self._create_booking()
        self.assertEqual(booking.adult_price, 900.0)
        self.assertEqual(booking.child_price, 450.0)

    def test_travel_end_date_follows_the_package_duration(self):
        """A seven day package ends six days after the start."""
        start = fields.Date.today()
        booking = self._create_booking(travel_start_date=start)
        self.assertEqual(booking.travel_end_date, start + timedelta(days=6))

    def test_total_persons_sums_the_travellers(self):
        """Adults, children and infants are counted together."""
        booking = self._create_booking(num_adults=2, num_children=1,
                                       num_infants=1)
        self.assertEqual(booking.total_persons, 4)

    def test_total_is_priced_per_person(self):
        """A per person package charges every traveller category."""
        booking = self._create_booking(num_adults=2, num_children=1)
        self.assertAlmostEqual(booking.price_total, 2250.0, places=2)

    def test_percentage_discount_is_applied(self):
        """A percentage discount reduces the subtotal."""
        booking = self._create_booking(num_adults=2, discount_percentage=10.0)
        self.assertAlmostEqual(booking.price_total, 1620.0, places=2)

    def test_fixed_discount_is_applied(self):
        """A fixed discount reduces the subtotal."""
        booking = self._create_booking(num_adults=2, discount_amount=200.0)
        self.assertAlmostEqual(booking.price_total, 1600.0, places=2)

    def test_extra_charges_are_added(self):
        """Extra charges are added on top of the package price."""
        booking = self._create_booking(num_adults=1, extra_charges=150.0)
        self.assertAlmostEqual(booking.price_total, 1050.0, places=2)

    def test_booking_defaults(self):
        """A new booking starts as an unpaid draft."""
        booking = self._create_booking()
        self.assertEqual(booking.state, 'draft')
        self.assertEqual(booking.payment_status, 'unpaid')
        self.assertEqual(booking.currency_id, self.env.company.currency_id)

    def test_booking_is_listed_on_the_package(self):
        """The package counts its non cancelled bookings."""
        booking = self._create_booking()
        self.package.invalidate_recordset(['booking_count'])
        self.assertIn(booking, self.package.booking_ids)
        self.assertEqual(self.package.booking_count, 1)
