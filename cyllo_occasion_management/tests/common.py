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
from datetime import datetime, timedelta

from odoo.tests.common import TransactionCase


class OccasionManagementCommon(TransactionCase):
    """Common test setup for the Occasion Management module.

    Provides reusable fixture data (venue types, venues, amenities, partners,
    bookings, catering records, etc.) so individual test classes can inherit
    this and avoid duplicating setup logic.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.currency = cls.company.currency_id
        cls.partner = cls.env['res.partner'].create({
            'name': 'Test Customer',
            'email': 'test.customer@example.com',
        })
        cls.partner_2 = cls.env['res.partner'].create({
            'name': 'Second Customer',
            'email': 'second.customer@example.com',
        })
        cls.venue_type = cls.env['venue.type'].create({
            'name': 'Conference Hall',
        })
        cls.venue_type_2 = cls.env['venue.type'].create({
            'name': 'Banquet Hall',
        })
        cls.amenity_projector = cls.env['amenities'].create({
            'name': 'Projector',
            'amount': 500.0,
        })
        cls.amenity_sound = cls.env['amenities'].create({
            'name': 'Sound System',
            'amount': 800.0,
        })
        cls.amenity_decoration = cls.env['amenities'].create({
            'name': 'Decoration',
            'amount': 1500.0,
        })
        cls.venue = cls.env['venue'].create({
            'name': 'Grand Hall',
            'venue_type_id': cls.venue_type.id,
            'venue_location': 'Downtown',
            'capacity': 200,
            'seating': 180,
            'venue_charge_day': 5000.0,
            'venue_charge_hour': 800.0,
            'additional_charge_day': 500.0,
            'additional_charge_hour': 100.0,
            'open_time': 8.0,
            'closed_time': 22.0,
            'venue_line_ids': [
                (0, 0, {
                    'amenities_id': cls.amenity_projector.id,
                    'quantity': 1,
                }),
                (0, 0, {
                    'amenities_id': cls.amenity_sound.id,
                    'quantity': 2,
                }),
            ],
        })
        cls.venue_2 = cls.env['venue'].create({
            'name': 'Small Meeting Room',
            'venue_type_id': cls.venue_type_2.id,
            'venue_location': 'East Wing',
            'capacity': 30,
            'seating': 25,
            'venue_charge_day': 1000.0,
            'venue_charge_hour': 200.0,
            'additional_charge_day': 0.0,
            'additional_charge_hour': 0.0,
            'open_time': 9.0,
            'closed_time': 18.0,
        })
        cls.now = datetime.now()
        cls.start_dt = cls.now + timedelta(days=10)
        cls.end_dt = cls.now + timedelta(days=12)
        cls.start_dt_2 = cls.now + timedelta(days=20)
        cls.end_dt_2 = cls.now + timedelta(days=22)
        cls.food_category = cls.env['catering.food.category'].create({
            'name': 'Starters',
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Chef John',
        })
        cls.employee_2 = cls.env['hr.employee'].create({
            'name': 'Chef Maria',
        })
        cls.catering_category = cls.env['catering.category'].create({
            'name': 'Kitchen Staff',
            'employee_ids': [(6, 0, [cls.employee.id, cls.employee_2.id])],
        })
        cls.platter_type = cls.env['platter.type'].create({
            'name': 'Gold Platter',
            'amount_per_person': 350.0,
        })
