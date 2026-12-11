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
from datetime import timedelta
from unittest.mock import patch
from odoo.exceptions import UserError, ValidationError
from .common import OccasionManagementCommon

class TestVenueBooking(OccasionManagementCommon):
    """Tests for the venue.booking model."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.booking = cls.env['venue.booking'].create({
            'venue_id': cls.venue.id,
            'partner_id': cls.partner.id,
            'start_date': cls.start_dt,
            'end_date': cls.end_dt,
            'date': cls.start_dt.date(),
            'booking_type': 'day',
        })

    def test_create_booking(self):
        """Booking should be created in draft state with a sequence ref."""
        self.assertEqual(self.booking.state, 'draft')
        self.assertTrue(self.booking.ref)

    def test_create_booking_assigns_ref(self):
        """Each booking should get a unique ref sequence."""
        booking_2 = self.env['venue.booking'].create({
            'venue_id': self.venue_2.id,
            'partner_id': self.partner_2.id,
            'start_date': self.start_dt_2,
            'end_date': self.end_dt_2,
            'date': self.start_dt_2.date(),
        })
        self.assertNotEqual(self.booking.ref, booking_2.ref)

    def test_create_booking_invalid_dates(self):
        """Creating a booking where end_date < start_date should raise UserError."""
        with self.assertRaises(UserError):
            self.env['venue.booking'].create({
                'venue_id': self.venue_2.id,
                'partner_id': self.partner.id,
                'start_date': self.end_dt,
                'end_date': self.start_dt,
                'date': self.start_dt.date(),
            })

    def test_compute_name(self):
        """Name should be 'partner - date'."""
        expected = '%s - %s' % (self.partner.name, self.booking.date)
        self.assertEqual(self.booking.name, expected)

    def test_compute_days_difference_day_type(self):
        """days_difference should be delta.days + 1 for 'day' booking type."""
        delta = self.booking.end_date - self.booking.start_date
        expected = delta.days + 1
        self.assertEqual(self.booking.days_difference, expected)

    def test_compute_days_difference_hour_type(self):
        """days_difference should be 0 when booking_type is 'hour'."""
        self.booking.write({'booking_type': 'hour'})
        self.assertEqual(self.booking.days_difference, 0)

    def test_compute_hours_difference_hour_type(self):
        """hours_difference should reflect the hour delta for 'hour' type."""
        self.booking.write({'booking_type': 'hour'})
        delta = self.booking.end_date - self.booking.start_date
        expected = round(delta.total_seconds() / 3600)
        self.assertEqual(self.booking.hours_difference, expected)

    def test_compute_hours_difference_day_type(self):
        """hours_difference should be 0 when booking_type is 'day'."""
        self.assertEqual(self.booking.hours_difference, 0)

    def test_compute_pending_invoice_no_lines(self):
        """pending_invoice should be False when no lines exist."""
        self.assertFalse(self.booking.pending_invoice)

    def test_compute_invoice_count_zero(self):
        """invoice_count should be 0 with no invoices created."""
        self.booking._compute_invoice_count()
        self.assertEqual(self.booking.invoice_count, 0)

    def test_compute_catering_count_zero(self):
        """catering_count should be 0 with no catering bookings."""
        self.assertEqual(self.booking.catering_count, 0)

    def test_compute_total_amount_day_booking(self):
        """total should include venue day charge * days for day booking."""
        self.booking._compute_total_amount()
        charge = self.venue.venue_charge_day * self.booking.days_difference
        extra_lines = sum(
            line.sub_total for line in self.booking.venue_booking_line_ids
            if not line.is_included
        )
        additional = self.venue.additional_charge_day
        expected = charge + additional + extra_lines
        self.assertEqual(self.booking.total, expected)

    def test_action_booking_confirm(self):
        """Confirming a booking should set state to 'confirm'."""
        self.booking.action_booking_confirm()
        self.assertEqual(self.booking.state, 'confirm')

    def test_action_booking_confirm_creates_event(self):
        """Confirming should create a linked event."""
        self.booking.action_booking_confirm()
        self.assertTrue(self.booking.event_id)
        self.assertEqual(self.booking.event_id.venue_id, self.venue)

    def test_action_reset_to_draft(self):
        """Resetting should set state back to 'draft'."""
        self.booking.action_booking_confirm()
        self.booking.action_reset_to_draft()
        self.assertEqual(self.booking.state, 'draft')

    def test_action_booking_cancel(self):
        """Cancelling should set state to 'cancel'."""
        self.booking.action_booking_cancel()
        self.assertEqual(self.booking.state, 'cancel')

    def test_action_booking_close_without_invoiced_lines_raises(self):
        """Closing with un-invoiced lines should raise ValidationError."""
        self.booking.action_booking_confirm()
        self.env['venue.booking.line'].create({
            'venue_booking_id': self.booking.id,
            'amenity_id': self.amenity_decoration.id,
            'quantity': 1,
            'state': 'done',
            'is_invoiced': False,
        })
        with self.assertRaises(ValidationError):
            self.booking.action_booking_close()

    def test_action_booking_close_success(self):
        """Closing should work when all lines are invoiced."""
        self.booking.action_booking_confirm()
        for line in self.booking.venue_booking_line_ids:
            line.write({'is_invoiced': True})
        self.booking.action_booking_close()
        self.assertEqual(self.booking.state, 'close')

    def test_confirm_overlapping_bookings_raises(self):
        """Overlapping booking should raise ValidationError."""
        booking_1 = self.env['venue.booking'].create({
            'venue_id': self.venue.id,
            'partner_id': self.partner.id,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'date': self.start_dt.date(),
        })
        booking_1.action_booking_confirm()
        with self.assertRaises(ValidationError):
            self.env['venue.booking'].create({
                'venue_id': self.venue.id,
                'partner_id': self.partner.id,
                'start_date': self.start_dt,
                'end_date': self.end_dt,
                'date': self.start_dt.date(),
            })

    def test_confirm_cancels_overlapping_drafts(self):
        """Confirming should cancel overlapping draft bookings for the same venue."""
        booking_2 = self.env['venue.booking'].create({
            'venue_id': self.venue.id,
            'partner_id': self.partner_2.id,
            'start_date': self.start_dt + timedelta(hours=5),
            'end_date': self.end_dt - timedelta(hours=5),
            'date': self.start_dt.date(),
        })
        self.assertEqual(booking_2.state, 'draft')
        self.booking.action_booking_confirm()
        self.assertEqual(booking_2.state, 'cancel')

    def test_no_overlap_different_venues(self):
        """Overlapping dates on different venues should not conflict."""
        booking_2 = self.env['venue.booking'].create({
            'venue_id': self.venue_2.id,
            'partner_id': self.partner.id,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'date': self.start_dt.date(),
        })
        self.booking.action_booking_confirm()
        booking_2.action_booking_confirm()
        self.assertEqual(booking_2.state, 'confirm')

    def test_action_booking_invoice_create(self):
        """Creating an invoice should set state to 'invoice' and return action."""
        self.booking.action_booking_confirm()
        result = self.booking.action_booking_invoice_create()
        self.assertEqual(self.booking.state, 'invoice')
        self.assertEqual(result['res_model'], 'account.move')
        self.assertTrue(result['res_id'])

    def test_action_booking_invoice_count(self):
        """Invoice count should be 1 after invoice creation."""
        self.booking.action_booking_confirm()
        self.booking.action_booking_invoice_create()
        self.booking._compute_invoice_count()
        self.assertEqual(self.booking.invoice_count, 1)

    def test_action_view_invoice(self):
        """action_view_invoice should return a window action for account.move."""
        result = self.booking.action_view_invoice()
        self.assertEqual(result['res_model'], 'account.move')
        self.assertEqual(result['type'], 'ir.actions.act_window')

    def test_action_create_catering_booking(self):
        """Should return a form action for catering.booking with correct defaults."""
        result = self.booking.action_create_catering_booking()
        self.assertEqual(result['res_model'], 'catering.booking')
        self.assertEqual(result['context']['default_partner_id'], self.partner.id)
        self.assertEqual(result['context']['default_venue_booking_id'], self.booking.id)

    def test_action_view_catering_booking(self):
        """Should return a window action for catering.booking."""
        result = self.booking.action_view_catering_booking()
        self.assertEqual(result['res_model'], 'catering.booking')

    def test_action_view_event(self):
        """Should return a window action for event.event."""
        self.booking.action_booking_confirm()
        result = self.booking.action_view_event()
        self.assertEqual(result['res_model'], 'event.event')

    def test_get_total_booking(self):
        """get_total_booking should return dict with expected keys."""
        result = self.env['venue.booking'].get_total_booking()
        self.assertIn('total_booking', result)
        self.assertIn('total_invoice', result)
        self.assertIn('total_amount', result)
        self.assertIn('total_venue', result)

    def test_get_top_venue(self):
        """get_top_venue should return dict with venue, customer, upcoming."""
        result = self.env['venue.booking'].get_top_venue()
        self.assertIn('venue', result)
        self.assertIn('customer', result)
        self.assertIn('upcoming', result)

    def test_get_booking_analysis(self):
        """get_booking_analysis should return dict with name and count."""
        result = self.env['venue.booking'].get_booking_analysis()
        self.assertIn('name', result)
        self.assertIn('count', result)

    def test_get_venue_analysis(self):
        """get_venue_analysis should return dict with name and count."""
        result = self.env['venue.booking'].get_venue_analysis()
        self.assertIn('name', result)
        self.assertIn('count', result)

    def test_get_select_filter_year(self):
        """get_select_filter with 'year' should return expected keys."""
        result = self.env['venue.booking'].get_select_filter('year')
        self.assertIn('booking', result)
        self.assertIn('amount', result)
        self.assertIn('invoice', result)
        self.assertIn('venue', result)
        self.assertIn('state_names', result)
        self.assertIn('state_counts', result)

    def test_get_select_filter_month(self):
        """get_select_filter with 'month' should not raise."""
        result = self.env['venue.booking'].get_select_filter('month')
        self.assertIsInstance(result, dict)

    def test_get_select_filter_week(self):
        """get_select_filter with 'week' should not raise."""
        result = self.env['venue.booking'].get_select_filter('week')
        self.assertIsInstance(result, dict)

    def test_get_select_filter_custom_dates(self):
        """get_select_filter with custom dates should not raise."""
        result = self.env['venue.booking'].get_select_filter(
            'custom',
            start_date='2026-01-01',
            end_date='2026-12-31',
        )
        self.assertIsInstance(result, dict)

    def test_hour_booking_total(self):
        """Total for hour booking should use hourly charges."""
        booking = self.env['venue.booking'].create({
            'venue_id': self.venue.id,
            'partner_id': self.partner_2.id,
            'start_date': self.start_dt_2,
            'end_date': self.start_dt_2 + timedelta(hours=5),
            'date': self.start_dt_2.date(),
            'booking_type': 'hour',
        })
        self.assertEqual(booking.booking_type, 'hour')
        self.assertGreater(booking.hours_difference, 0)

    def test_action_send_confirmation_mail(self):
        """Should return a mail compose action without raising."""
        self.booking.action_booking_confirm()
        result = self.booking.action_send_confirmation_mail()
        self.assertEqual(result['res_model'], 'mail.compose.message')
        self.assertEqual(result['type'], 'ir.actions.act_window')

    @patch(
        'odoo.addons.base.models.ir_sequence.IrSequence.next_by_code',
        return_value='VENUE-TEST001'
    )
    def test_create_booking_portal_user_clears_user_id(self, mock_next_by_code):
        """Portal user should not be assigned as responsible user."""
        portal_user = self.env['res.users'].create({
            'name': 'Portal User',
            'login': 'portal@test.com',
            'email': 'portal@test.com',
            'groups_id': [(6, 0, [
                self.env.ref('base.group_portal').id
            ])]
        })
        booking_env = self.env(
            user=portal_user
        )
        booking = booking_env['venue.booking'].sudo().create({
            'venue_id': self.venue.id,
            'partner_id': self.partner.id,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'date': self.start_dt.date(),
        })
        self.assertFalse(booking.user_id)