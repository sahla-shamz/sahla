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
from odoo.tests import common
from odoo.exceptions import ValidationError

class TestInsurancePolicy(common.TransactionCase):
    def setUp(self):
        super(TestInsurancePolicy, self).setUp()
        self.InsurancePlan = self.env['insurance.plan']
        self.InsurancePolicy = self.env['insurance.policy']
        self.Partner = self.env['res.partner']
        self.PolicyType = self.env['insurance.policy.type']
        self.partner = self.Partner.create({
            'name': 'Test Insured Partner',
            'email': 'test_insured@example.com',
        })
        self.policy_type = self.PolicyType.create({
            'name': 'Test Policy Type',
            'code': 'TPT',
        })
        self.plan = self.InsurancePlan.create({
            'name': 'Test Plan',
            'code': 'TPLAN',
            'policy_type_id': self.policy_type.id,
            'default_premium': 1000.0,
            'default_coverage_limit': 50000.0,
            'default_deductible': 500.0,
            'duration': 1,
            'duration_type': 'years',
        })

    def test_policy_creation(self):
        """Test basic policy creation and default values."""
        policy = self.InsurancePolicy.create({
            'plan_id': self.plan.id,
            'partner_id': self.partner.id,
            'age': 30,
            'coverage_limit': 50000.0,
            'deductible': 500.0,
            'issue_date': '2025-01-01',
            'start_date': '2025-01-01',
            'end_date': '2025-12-31',
        })
        self.assertTrue(policy)
        self.assertEqual(policy.state, 'draft')
        self.assertEqual(policy.coverage_limit, 50000.0)
        self.assertEqual(policy.deductible, 500.0)
        self.assertFalse(policy.is_active)

    def test_policy_dates_validation(self):
        """Test start and end date validations."""
        with self.assertRaises(ValidationError):
            self.InsurancePolicy.create({
                'plan_id': self.plan.id,
                'partner_id': self.partner.id,
                'age': 30,
                'coverage_limit': 50000.0,
                'deductible': 500.0,
                'issue_date': '2025-12-31',
                'start_date': '2025-12-31',
                'end_date': '2025-01-01',
            })

    def test_policy_state_transitions(self):
        """Test policy state transitions."""
        policy = self.InsurancePolicy.create({
            'plan_id': self.plan.id,
            'partner_id': self.partner.id,
            'age': 30,
            'coverage_limit': 50000.0,
            'deductible': 500.0,
            'issue_date': '2025-01-01',
            'start_date': '2025-01-01',
            'end_date': '2025-12-31',
        })
        policy.action_confirm()
        self.assertEqual(policy.state, 'confirmed')
        policy.action_assess_risk()
        self.assertEqual(policy.state, 'approved')
        self.assertTrue(policy.is_active)
