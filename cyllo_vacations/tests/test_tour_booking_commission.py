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
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import common, tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class TestTourBookingCommission(common.TransactionCase):
    """Tests for commission amounts, states and agent statistics."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({'tour_create_calendar_event': False})
        cls.agent_partner = cls.env['res.partner'].create({
            'name': 'Sky Travel Agent',
            'email': 'agent@example.com',
        })
        cls.agent = cls.env['tour.agent'].create({
            'name': 'Sky Travel',
            'partner_id': cls.agent_partner.id,
        })
        cls.customer = cls.env['res.partner'].create({
            'name': 'Tour Customer',
        })
        cls.package = cls.env['tour.package'].create({
            'name': 'Desert Safari',
            'destination': 'Dubai',
            'duration_days': 3,
            'base_price': 1000.0,
            'adult_price': 1000.0,
        })
        cls.booking = cls.env['tour.booking'].create({
            'partner_id': cls.customer.id,
            'package_id': cls.package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 2,
            'agent_id': cls.agent.id,
        })

    def _create_commission(self, **values):
        vals = {
            'booking_id': self.booking.id,
            'agent_id': self.agent.id,
            'commission_type': 'percentage',
            'commission_rate': 10.0,
            'booking_amount': self.booking.price_total,
            'commission_amount': 100.0,
        }
        vals.update(values)
        return self.env['tour.booking.commission'].create(vals)

    def test_percentage_commission_amount(self):
        """A percentage commission is based on the booking total."""
        commission = self._create_commission(
            commission_type='percentage',
            commission_rate=12.5,
        )

        self.assertAlmostEqual(
            commission._compute_commission_amount(800.0), 100.0, places=2)

    def test_fixed_commission_amount(self):
        """A fixed commission ignores the booking total."""
        commission = self._create_commission(
            commission_type='fixed',
            commission_rate=150.0,
        )

        self.assertAlmostEqual(
            commission._compute_commission_amount(800.0), 150.0, places=2)

    def test_commission_state_transitions(self):
        """A commission can be confirmed, paid and cancelled."""
        commission = self._create_commission()
        self.assertEqual(commission.state, 'draft')

        commission.action_confirm()
        self.assertEqual(commission.state, 'confirmed')

        commission.action_mark_paid()
        self.assertEqual(commission.state, 'paid')

        commission.action_cancel()
        self.assertEqual(commission.state, 'cancelled')

    def test_booking_commission_total_excludes_cancelled(self):
        """Cancelled commissions are removed from the booking total."""
        self._create_commission(commission_amount=100.0)
        cancelled = self._create_commission(commission_amount=50.0)
        cancelled.action_cancel()

        self.booking.invalidate_recordset(['commission_amount'])

        self.assertAlmostEqual(
            self.booking.commission_amount, 100.0, places=2)

    def test_agent_commission_statistics(self):
        """Agents see all commissions but only confirmed ones are earned."""
        confirmed = self._create_commission(commission_amount=120.0)
        confirmed.action_confirm()
        self._create_commission(
            commission_amount=80.0,
            commission_type='fixed',
            commission_rate=80.0,
        )

        self.agent.invalidate_recordset(
            ['commission_count', 'total_commission'])

        self.assertEqual(self.agent.commission_count, 2)
        self.assertAlmostEqual(
            self.agent.total_commission, 120.0, places=2)

    def test_vendor_bill_requires_a_confirmed_commission(self):
        """Draft commissions cannot be invoiced."""
        commission = self._create_commission()

        with self.assertRaises(UserError):
            commission.action_create_vendor_bill()


class TestAgentCommissionRule(common.TransactionCase):
    """Tests for selecting the applicable agent commission rule."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({'tour_create_calendar_event': False})
        cls.agent = cls.env['tour.agent'].create({
            'name': 'Ocean Agent',
            'partner_id': cls.env['res.partner'].create({
                'name': 'Ocean Agent Contact',
            }).id,
        })
        cls.package = cls.env['tour.package'].create({
            'name': 'Island Hop',
            'destination': 'Greece',
            'duration_days': 5,
            'base_price': 2000.0,
            'adult_price': 2000.0,
        })
        cls.booking = cls.env['tour.booking'].create({
            'partner_id': cls.env['res.partner'].create({
                'name': 'Island Customer',
            }).id,
            'package_id': cls.package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 1,
            'agent_id': cls.agent.id,
        })

    def _create_rule(self, **values):
        vals = {
            'name': 'Standard commission',
            'agent_id': self.agent.id,
            'commission_type': 'percentage',
            'percentage': 10.0,
        }
        vals.update(values)
        return self.env['tour.agent.commission.rule'].create(vals)

    def _find_rule(self):
        return self.env['tour.agent.commission.rule']._find_rule_for_booking(
            self.agent, self.booking)

    def test_finds_a_matching_rule(self):
        """A rule applies when the booking total is inside its range."""
        rule = self._create_rule(
            min_booking_amount=1000.0,
            max_booking_amount=3000.0,
        )

        self.assertEqual(self._find_rule(), rule)

    def test_ignores_a_rule_outside_the_booking_amount(self):
        """A rule is skipped when the booking is below its minimum."""
        self._create_rule(min_booking_amount=3000.0)

        self.assertFalse(self._find_rule())

    def test_ignores_inactive_rules(self):
        """Archived rules are not selected."""
        self._create_rule(active=False)

        self.assertFalse(self._find_rule())

    def test_ignores_rules_for_another_agent(self):
        """A rule only applies to the agent it belongs to."""
        other_agent = self.env['tour.agent'].create({
            'name': 'Mountain Agent',
            'partner_id': self.env['res.partner'].create({
                'name': 'Mountain Agent Contact',
            }).id,
        })
        self._create_rule(agent_id=other_agent.id)

        self.assertFalse(self._find_rule())

    def test_rule_can_be_scoped_to_a_package(self):
        """A package specific rule is returned for that package."""
        rule = self._create_rule(package_id=self.package.id)

        self.assertEqual(self._find_rule(), rule)


@tagged('post_install', '-at_install')
class TestTourBookingCommissionVendorBill(AccountTestInvoicingCommon):
    """Tests for creating the agent's vendor bill."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({'tour_create_calendar_event': False})
        cls.agent = cls.env['tour.agent'].create({
            'name': 'Commission Agent',
            'partner_id': cls.partner_a.id,
        })
        cls.package = cls.env['tour.package'].create({
            'name': 'City Break',
            'destination': 'Lisbon',
            'duration_days': 2,
            'base_price': 750.0,
            'adult_price': 750.0,
        })
        cls.booking = cls.env['tour.booking'].create({
            'partner_id': cls.partner_b.id,
            'package_id': cls.package.id,
            'travel_start_date': fields.Date.today(),
            'num_adults': 1,
            'agent_id': cls.agent.id,
        })
        cls.env['product.product'].create({
            'name': 'Agent Commission',
            'type': 'service',
            'purchase_ok': True,
            'sale_ok': False,
            'property_account_expense_id':
                cls.company_data['default_account_expense'].id,
        })

    def test_creates_one_vendor_bill(self):
        """A confirmed commission creates a draft vendor bill once."""
        commission = self.env['tour.booking.commission'].create({
            'booking_id': self.booking.id,
            'agent_id': self.agent.id,
            'commission_type': 'percentage',
            'commission_rate': 10.0,
            'booking_amount': self.booking.price_total,
            'commission_amount': 75.0,
        })
        commission.action_confirm()

        action = commission.action_create_vendor_bill()

        bill = commission.vendor_bill_id
        self.assertTrue(bill)
        self.assertEqual(action['res_model'], 'account.move')
        self.assertEqual(action['res_id'], bill.id)
        self.assertEqual(bill.move_type, 'in_invoice')
        self.assertEqual(bill.partner_id, self.agent.partner_id)
        self.assertEqual(bill.state, 'draft')
        self.assertAlmostEqual(bill.invoice_line_ids.price_unit, 75.0,
                               places=2)

        with self.assertRaises(UserError):
            commission.action_create_vendor_bill()
