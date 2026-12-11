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
from odoo.addons.cyllo_occasion_management.tests.common import OccasionManagementCommon

class TestEventEventInherit(OccasionManagementCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env['fleet.vehicle.model.brand'].create({
            'name': 'Test Brand',
        })
        cls.model = cls.env['fleet.vehicle.model'].create({
            'name': 'Test Model',
            'brand_id': cls.brand.id,
        })
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'model_id': cls.model.id,
            'license_plate': 'TEST-123',
            'max_capacity': 50,
            'daily_charge': 100.0,
        })
        cls.event = cls.env['event.event'].create({
            'name': 'Test Event',
            'date_begin': cls.start_dt,
            'date_end': cls.end_dt,
            'organizer_id': cls.partner.id,
            'need_transport': True,
        })

    def test_transport_count(self):
        """Test compute of transport count for event."""
        transport = self.env['transport.booking'].create({
            'vehicle_id': self.vehicle.id,
            'booked_capacity': 20,
            'start_date': self.start_dt,
            'end_date': self.end_dt,
            'event_id': self.event.id,
        })
        self.assertEqual(self.event.transport_count, 1)

    def test_action_create_transport_booking(self):
        """Test action to create transport booking from event."""
        action = self.event.action_create_transport_booking()
        self.assertEqual(action['res_model'], 'transport.booking')
        self.assertEqual(action['context']['default_event_id'], self.event.id)

    def test_action_view_transport_booking(self):
        """Test action to view transport bookings from event."""
        action = self.event.action_view_transport_booking()
        self.assertEqual(action['res_model'], 'transport.booking')
