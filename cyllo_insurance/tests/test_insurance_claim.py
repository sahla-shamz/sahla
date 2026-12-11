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

class TestInsuranceClaim(common.TransactionCase):
    def setUp(self):
        super(TestInsuranceClaim, self).setUp()
        self.InsurancePlan = self.env['insurance.plan']
        self.InsurancePolicy = self.env['insurance.policy']
        self.InsuranceClaim = self.env['insurance.claim']
        self.Partner = self.env['res.partner']
        self.PolicyType = self.env['insurance.policy.type']
        self.IncidentType = self.env['insurance.incident.type']
        self.partner = self.Partner.create({
            'name': 'Test Claimant',
        })
        self.policy_type = self.PolicyType.create({
            'name': 'Test Health Policy',
            'code': 'THP',
        })
        self.plan = self.InsurancePlan.create({
            'name': 'Test Health Plan',
            'code': 'THPLAN',
            'policy_type_id': self.policy_type.id,
            'default_premium': 1500.0,
            'default_coverage_limit': 100000.0,
            'default_deductible': 1000.0,
            'duration': 1,
            'duration_type': 'years',
            'claim_window_days': 30,
        })
        self.policy = self.InsurancePolicy.create({
            'plan_id': self.plan.id,
            'partner_id': self.partner.id,
            'age': 40,
            'coverage_limit': 100000,
            'deductible': 1000.0,
            'issue_date': '2025-01-01',
            'start_date': '2025-01-01',
            'end_date': '2025-12-31',
            'state': 'approved',
        })
        self.incident_type = self.IncidentType.create({
            'name': 'Test Accident',
            'code': 'ACC',
        })

    def test_claim_creation_and_payout(self):
        """Test basic claim calculations for payout."""
        claim = self.InsuranceClaim.create({
            'policy_id': self.policy.id,
            'incident_date': '2025-05-01',
            'filing_date': '2025-05-15',
            'claimed_amount': 5000.0,
            'incident_type_id': self.incident_type.id,
        })
        self.assertEqual(claim.state, 'draft')
        claim.action_submit()
        self.assertEqual(claim.state, 'submitted')
        claim.action_approve()
        self.assertEqual(claim.state, 'approved')
        self.assertEqual(claim.approved_amount, 5000.0)
        self.assertEqual(claim.deductible_applied, 1000.0)
        self.assertEqual(claim.payout_amount, 4000.0)

    def test_claim_exceeds_coverage(self):
        """Test that claim cannot exceed remaining coverage."""
        claim = self.InsuranceClaim.create({
            'policy_id': self.policy.id,
            'incident_date': '2025-05-01',
            'filing_date': '2025-05-15',
            'claimed_amount': 150000.0,
            'incident_type_id': self.incident_type.id,
        })
        with self.assertRaises(ValidationError):
            claim.action_approve()

    def test_claim_outside_window(self):
        """Test claim filing date window validation."""
        with self.assertRaises(ValidationError):
            self.InsuranceClaim.create({
                'policy_id': self.policy.id,
                'incident_date': '2025-01-01',
                'filing_date': '2025-03-01',
                'claimed_amount': 2000.0,
                'incident_type_id': self.incident_type.id,
            })

    def test_claim_outside_policy_validity(self):
        """Test incident date must be within policy validity."""
        with self.assertRaises(ValidationError):
            self.InsuranceClaim.create({
                'policy_id': self.policy.id,
                'incident_date': '2024-12-01',
                'filing_date': '2024-12-10',
                'claimed_amount': 2000.0,
                'incident_type_id': self.incident_type.id,
            })
