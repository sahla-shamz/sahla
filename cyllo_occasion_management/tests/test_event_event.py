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


class TestEventEvent(OccasionManagementCommon):
    """Tests for the event.event model extensions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.event = cls.env['event.event'].create({
            'name': 'Corporate Conference',
            'date_begin': cls.start_dt,
            'date_end': cls.end_dt,
            'organizer_id': cls.partner.id,
            'need_venue': False,
        })

    def test_create_event(self):
        """Verify event is created with correct fields."""
        self.assertEqual(self.event.name, 'Corporate Conference')
        self.assertFalse(self.event.need_venue)

    def test_event_with_venue_creates_booking(self):
        """Creating an event with need_venue=True and venue_id should auto-create a venue booking."""
        event = self.env['event.event'].create({
            'name': 'Wedding Reception',
            'date_begin': self.start_dt_2,
            'date_end': self.end_dt_2,
            'organizer_id': self.partner.id,
            'need_venue': True,
            'venue_id': self.venue_2.id,
        })
        self.assertTrue(event.venue_booking_id)
        self.assertEqual(event.venue_booking_id.venue_id, self.venue_2)
        self.assertEqual(event.venue_booking_id.partner_id, self.partner)

    def test_event_without_venue_no_booking(self):
        """An event with need_venue=False should not create a venue booking."""
        self.assertFalse(self.event.venue_booking_id)

    def test_event_write_creates_booking(self):
        """Writing need_venue=True and venue_id should auto-create booking."""
        self.event.write({
            'need_venue': True,
            'venue_id': self.venue_2.id,
        })
        self.assertTrue(self.event.venue_booking_id)

    def test_catering_count_zero(self):
        """catering_count should be 0 when no catering orders exist."""
        self.assertEqual(self.event.catering_count, 0)

    def test_action_create_catering_booking(self):
        """Should return form action for catering.booking with defaults."""
        result = self.event.action_create_catering_booking()
        self.assertEqual(result['res_model'], 'catering.booking')
        self.assertEqual(result['context']['default_partner_id'], self.partner.id)

    def test_event_with_catering_orders(self):
        """Adding catering orders should update catering_count."""
        catering = self.env['catering.booking'].create({
            'partner_id': self.partner.id,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'platter_type_id': self.platter_type.id,
            'guest_count': 30,
            'state': 'confirm',
            'event_id': self.event.id,
        })
        self.assertGreaterEqual(self.event.catering_count, 1)

    def test_action_view_venue_booking(self):
        """action_view_venue_booking should return a window action for venue.booking."""
        self.event.write({
            'need_venue': True,
            'venue_id': self.venue_2.id,
        })
        result = self.event.action_view_venue_booking()
        self.assertEqual(result['res_model'], 'venue.booking')
        self.assertEqual(result['res_id'], self.event.venue_booking_id.id)

    def test_action_view_catering_booking(self):
        """action_view_catering_booking should return a window action."""
        result = self.event.action_view_catering_booking()
        self.assertEqual(result['res_model'], 'catering.booking')

    def test_event_venue_booking_copies_amenity_lines(self):
        """Auto-created venue booking should include venue's amenity lines."""
        event = self.env['event.event'].create({
            'name': 'Gala Dinner',
            'date_begin': self.start_dt_2,
            'date_end': self.end_dt_2,
            'organizer_id': self.partner.id,
            'need_venue': True,
            'venue_id': self.venue.id,
        })
        included_lines = event.venue_booking_id.venue_booking_line_ids.filtered(
            lambda l: l.is_included
        )
        self.assertEqual(len(included_lines), 2)
