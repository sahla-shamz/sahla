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
from odoo.tests.common import TransactionCase
from odoo.exceptions import ValidationError
from datetime import datetime, timedelta

class TestTransportBooking(TransactionCase):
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
        cls.driver = cls.env['res.partner'].create({
            'name': 'Test Driver',
        })
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'model_id': cls.model.id,
            'license_plate': 'TEST-123',
            'max_capacity': 50,
            'daily_charge': 100.0,
            'driver_id': cls.driver.id,
        })
        cls.now = datetime.now()
        cls.start_date = cls.now + timedelta(days=1)
        cls.end_date = cls.now + timedelta(days=3)

    def test_booking_creation(self):
        """Test basic creation and computes of transport booking."""
        booking = self.env['transport.booking'].create({
            'vehicle_id': self.vehicle.id,
            'booked_capacity': 20,
            'start_date': self.start_date,
            'end_date': self.end_date,
        })
        self.assertEqual(booking.daily_rate, 100.0)
        self.assertEqual(booking.driver_id.id, self.driver.id)
        self.assertEqual(booking.state, 'draft')
        self.assertTrue(booking.name)
        self.assertEqual(booking.total_amount, 300.0)

    def test_booking_capacity_validation(self):
        """Test validation for exceeding vehicle capacity."""
        with self.assertRaises(ValidationError):
            self.env['transport.booking'].create({
                'vehicle_id': self.vehicle.id,
                'booked_capacity': 60,
                'start_date': self.start_date,
                'end_date': self.end_date,
            })

    def test_booking_date_validation(self):
        """Test validation for end date before start date."""
        with self.assertRaises(ValidationError):
            self.env['transport.booking'].create({
                'vehicle_id': self.vehicle.id,
                'booked_capacity': 20,
                'start_date': self.end_date,
                'end_date': self.start_date,
            })

    def test_overlapping_booking(self):
        """Test validation for overlapping bookings on same vehicle."""
        booking1 = self.env['transport.booking'].create({
            'vehicle_id': self.vehicle.id,
            'booked_capacity': 20,
            'start_date': self.start_date,
            'end_date': self.end_date,
        })
        with self.assertRaises(ValidationError):
            self.env['transport.booking'].create({
                'vehicle_id': self.vehicle.id,
                'booked_capacity': 20,
                'start_date': self.start_date + timedelta(days=1),
                'end_date': self.end_date + timedelta(days=1),
            })

    def test_action_confirm(self):
        """Test confirming a transport booking."""
        booking = self.env['transport.booking'].create({
            'vehicle_id': self.vehicle.id,
            'booked_capacity': 20,
            'start_date': self.start_date,
            'end_date': self.end_date,
        })
        booking.action_confirm()
        self.assertEqual(booking.state, 'confirm')
