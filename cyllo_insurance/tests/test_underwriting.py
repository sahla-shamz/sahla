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

class TestUnderwritingRule(common.TransactionCase):
    def setUp(self):
        super(TestUnderwritingRule, self).setUp()
        self.UnderwritingRule = self.env['cyllo.insurance.underwriting.rule']
        self.InsurancePlan = self.env['insurance.plan']
        self.InsurancePolicy = self.env['insurance.policy']
        self.Partner = self.env['res.partner']
        self.PolicyType = self.env['insurance.policy.type']
        self.partner = self.Partner.create({
            'name': 'Test Underwriting Partner',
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

    def test_max_age_rule(self):
        """Test the max age underwriting rule."""
        rule = self.UnderwritingRule.create({
            'name': 'Max Age 65',
            'rule_type': 'max_age',
            'max_age': 65,
        })
        policy_pass = self.InsurancePolicy.create({
            'plan_id': self.plan.id,
            'partner_id': self.partner.id,
            'age': 50,
            'coverage_limit': 50000.0,
            'deductible': 500.0,
            'issue_date': '2025-01-01',
            'start_date': '2025-01-01',
            'end_date': '2025-12-31',
            'state': 'confirmed',
        })
        policy_pass.action_assess_risk()
        self.assertEqual(policy_pass.state, 'approved')
        policy_fail = self.InsurancePolicy.create({
            'plan_id': self.plan.id,
            'partner_id': self.partner.id,
            'age': 70,
            'coverage_limit': 50000.0,
            'deductible': 500.0,
            'issue_date': '2026-01-01',
            'start_date': '2026-01-01',
            'end_date': '2026-12-31',
            'state': 'confirmed',
        })
        policy_fail.action_assess_risk()
        self.assertEqual(policy_fail.state, 'under_review')
        self.assertTrue(policy_fail.risk_triggered)
        self.assertIn("exceeds the maximum allowed age of 65", policy_fail.risk_assessment_notes)

    def test_max_coverage_rule(self):
        """Test the max coverage underwriting rule."""
        rule = self.UnderwritingRule.create({
            'name': 'Max Coverage 100k',
            'rule_type': 'max_coverage',
            'max_coverage_amount': 100000.0,
        })
        policy_fail = self.InsurancePolicy.create({
            'plan_id': self.plan.id,
            'partner_id': self.partner.id,
            'age': 40,
            'deductible': 500.0,
            'issue_date': '2025-01-01',
            'start_date': '2025-01-01',
            'end_date': '2025-12-31',
            'coverage_limit': 150000.0,
            'state': 'confirmed',
        })
        policy_fail.action_assess_risk()
        self.assertEqual(policy_fail.state, 'under_review')
        self.assertTrue(policy_fail.risk_triggered)
        self.assertIn("exceeds the maximum allowed limit", policy_fail.risk_assessment_notes)
