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
from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestLoan(AccountTestInvoicingCommon):
    """Tests for the loan lifecycle and its repayment schedule."""

    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.partner = cls.env['res.partner'].create({'name': 'Loan Counterpart'})
        cls.journal = cls.company_data['default_journal_bank']
        cls.loan_account = cls.company_data['default_account_assets']
        cls.interest_account = cls.company_data['default_account_revenue']
        cls.loan_type = cls.env['loan.type'].create({
            'name': 'Standard Lending',
            'code': 'STD-LEND',
            'loan_direction': 'both',
            'interest_type': 'reducing',
            'default_interest_rate': 12.0,
            'default_duration': 24,
            'repayment_frequency': 'monthly',
            'journal_id': cls.journal.id,
            'loan_given_account_id': cls.loan_account.id,
            'interest_income_account_id': cls.interest_account.id,
        })

    def _create_loan(self, **values):
        vals = {
            'loan_direction': 'giving',
            'loan_type_id': self.loan_type.id,
            'partner_id': self.partner.id,
            'principal_amount': 12000.0,
            'interest_type': 'flat',
            'interest_rate': 12.0,
            'repayment_frequency': 'monthly',
            'duration': 12,
            'date_start': fields.Date.today(),
            'journal_id': self.journal.id,
            'loan_account_id': self.loan_account.id,
            'interest_account_id': self.interest_account.id,
        }
        vals.update(values)
        return self.env['loan.loan'].create(vals)

    # -------------------------------------------------------------------------
    # loan.type
    # -------------------------------------------------------------------------
    def test_loan_type_code_is_unique_per_company(self):
        """Two loan types cannot share a code inside the same company."""
        with self.assertRaises(Exception):
            with self.cr.savepoint():
                self.env['loan.type'].create({
                    'name': 'Duplicate Code',
                    'code': 'STD-LEND',
                })

    def test_loan_type_counts_its_loans(self):
        """The loan type reports how many loans reference it."""
        self.assertEqual(self.loan_type.loan_count, 0)
        self._create_loan()
        self.loan_type.invalidate_recordset(['loan_count'])
        self.assertEqual(self.loan_type.loan_count, 1)

    def test_loan_type_action_view_loans(self):
        """The smart button targets the loans of this type only."""
        action = self.loan_type.action_view_loans()
        self.assertEqual(action['res_model'], 'loan.loan')
        self.assertIn(('loan_type_id', '=', self.loan_type.id), action['domain'])

    def test_overlapping_penalty_rules_are_rejected(self):
        """Penalty rules with overlapping day ranges raise a validation error."""
        first = self.env['loan.penalty'].create({
            'name': 'Late 1-30',
            'days_from': 1,
            'days_to': 30,
            'penalty_type': 'percentage',
            'amount_percentage': 2.0,
        })
        second = self.env['loan.penalty'].create({
            'name': 'Late 15-60',
            'days_from': 15,
            'days_to': 60,
            'penalty_type': 'percentage',
            'amount_percentage': 5.0,
        })
        with self.assertRaises(ValidationError):
            self.loan_type.penalty_ids = [(6, 0, (first | second).ids)]

    def test_non_overlapping_penalty_rules_are_accepted(self):
        """Consecutive, non overlapping penalty rules are allowed."""
        first = self.env['loan.penalty'].create({
            'name': 'Late 1-30',
            'days_from': 1,
            'days_to': 30,
            'penalty_type': 'percentage',
            'amount_percentage': 2.0,
        })
        second = self.env['loan.penalty'].create({
            'name': 'Late 31-60',
            'days_from': 31,
            'days_to': 60,
            'penalty_type': 'percentage',
            'amount_percentage': 5.0,
        })
        self.loan_type.penalty_ids = [(6, 0, (first | second).ids)]
        self.assertEqual(len(self.loan_type.penalty_ids), 2)

    # -------------------------------------------------------------------------
    # loan.loan — creation and computes
    # -------------------------------------------------------------------------
    def test_reference_comes_from_the_sequence(self):
        """A new loan receives a generated reference instead of the placeholder."""
        loan = self._create_loan()
        self.assertNotEqual(loan.name, '/')
        self.assertTrue(loan.name)

    def test_maturity_date_follows_the_duration(self):
        """The maturity date is the start date shifted by the duration."""
        start = fields.Date.today()
        loan = self._create_loan(date_start=start, duration=18)
        self.assertEqual(loan.date_end, start + relativedelta(months=18))

    def test_partner_label_depends_on_direction(self):
        """The counterpart is labelled borrower or lender."""
        giving = self._create_loan(loan_direction='giving')
        self.assertEqual(giving.partner_type_label, 'Borrower')
        taking = self._create_loan(loan_direction='taking')
        self.assertEqual(taking.partner_type_label, 'Lender')

    def test_negative_principal_is_rejected(self):
        """The database refuses a non positive principal."""
        with self.assertRaises(Exception):
            with self.cr.savepoint():
                self._create_loan(principal_amount=-100.0)

    def test_onchange_loan_type_applies_defaults(self):
        """Picking a loan type pre-fills the terms and the accounts."""
        loan = self.env['loan.loan'].new({
            'loan_direction': 'giving',
            'partner_id': self.partner.id,
            'loan_type_id': self.loan_type.id,
        })
        loan._onchange_loan_type_id()
        self.assertEqual(loan.interest_rate, 12.0)
        self.assertEqual(loan.duration, 24)
        self.assertEqual(loan.interest_type, 'reducing')
        self.assertEqual(loan.journal_id, self.journal)
        self.assertEqual(loan.loan_account_id, self.loan_account)
        self.assertEqual(loan.interest_account_id, self.interest_account)

    # -------------------------------------------------------------------------
    # loan.loan — workflow
    # -------------------------------------------------------------------------
    def test_approve_moves_to_approved(self):
        """A draft loan can be approved."""
        loan = self._create_loan()
        loan.action_approve()
        self.assertEqual(loan.state, 'approved')

    def test_approve_twice_is_rejected(self):
        """An already approved loan cannot be approved again."""
        loan = self._create_loan()
        loan.action_approve()
        with self.assertRaises(UserError):
            loan.action_approve()

    def test_disburse_requires_approval(self):
        """A draft loan cannot open the disbursement wizard."""
        loan = self._create_loan()
        with self.assertRaises(UserError):
            loan.action_disburse()

    def test_disburse_opens_the_wizard(self):
        """An approved loan opens the disbursement wizard."""
        loan = self._create_loan()
        loan.action_approve()
        action = loan.action_disburse()
        self.assertEqual(action['res_model'], 'loan.disburse.wizard')
        self.assertEqual(action['context']['default_loan_id'], loan.id)

    def test_cancel_and_reset_to_draft(self):
        """A cancelled loan can be sent back to draft."""
        loan = self._create_loan()
        loan.action_cancel()
        self.assertEqual(loan.state, 'cancelled')
        loan.action_reset_to_draft()
        self.assertEqual(loan.state, 'draft')

    def test_reset_to_draft_requires_cancelled(self):
        """Only cancelled loans can be reset."""
        loan = self._create_loan()
        with self.assertRaises(UserError):
            loan.action_reset_to_draft()

    def test_close_requires_running(self):
        """Only a running loan can be closed."""
        loan = self._create_loan()
        with self.assertRaises(UserError):
            loan.action_close()

    def test_only_draft_or_cancelled_loans_can_be_deleted(self):
        """Approved loans are protected against deletion."""
        loan = self._create_loan()
        loan.action_approve()
        with self.assertRaises(UserError):
            loan.unlink()
        loan.action_cancel()
        loan.unlink()
        self.assertFalse(loan.exists())

    def test_duplicating_resets_the_loan(self):
        """A copy starts again from draft with a fresh reference."""
        loan = self._create_loan()
        loan.action_approve()
        copy = loan.copy()
        self.assertEqual(copy.state, 'draft')
        self.assertNotEqual(copy.name, loan.name)
        self.assertFalse(copy.repayment_ids)

    # -------------------------------------------------------------------------
    # Repayment schedule
    # -------------------------------------------------------------------------
    def test_flat_schedule_amounts(self):
        """A flat rate schedule spreads the principal and interest evenly."""
        loan = self._create_loan(
            principal_amount=12000.0,
            interest_type='flat',
            interest_rate=12.0,
            duration=12,
            repayment_frequency='monthly',
        )
        loan.action_generate_schedule()
        self.assertEqual(len(loan.repayment_ids), 12)
        self.assertAlmostEqual(
            sum(loan.repayment_ids.mapped('principal_amount')), 12000.0, places=2)
        self.assertAlmostEqual(loan.total_interest, 1440.0, places=2)
        self.assertAlmostEqual(loan.total_repayment, 13440.0, places=2)

    def test_bullet_schedule_has_one_installment(self):
        """A bullet loan is repaid in a single instalment at maturity."""
        loan = self._create_loan(
            repayment_frequency='bullet',
            duration=12,
            interest_type='flat',
        )
        loan.action_generate_schedule()
        self.assertEqual(len(loan.repayment_ids), 1)
        self.assertEqual(loan.repayment_ids.due_date, loan.date_end)

    def test_quarterly_schedule_installment_count(self):
        """A quarterly schedule creates one instalment per quarter."""
        loan = self._create_loan(
            repayment_frequency='quarterly',
            duration=12,
            interest_type='flat',
        )
        loan.action_generate_schedule()
        self.assertEqual(len(loan.repayment_ids), 4)

    def test_frequency_months_mapping(self):
        """Each repayment frequency maps to the expected month step."""
        loan = self._create_loan(duration=24)
        for frequency, months in (('monthly', 1), ('quarterly', 3),
                                  ('semi_annual', 6), ('annual', 12)):
            loan.repayment_frequency = frequency
            self.assertEqual(loan._get_frequency_months(), months)
        loan.repayment_frequency = 'bullet'
        self.assertEqual(loan._get_frequency_months(), loan.duration)

    def test_schedule_regeneration_replaces_lines(self):
        """Regenerating the schedule discards the previous draft instalments."""
        loan = self._create_loan(duration=12, interest_type='flat')
        loan.action_generate_schedule()
        first_ids = loan.repayment_ids.ids
        loan.action_generate_schedule()
        self.assertEqual(len(loan.repayment_ids), 12)
        self.assertFalse(set(first_ids) & set(loan.repayment_ids.ids))

    def test_schedule_totals_are_reported_on_the_loan(self):
        """The loan summarises its instalments."""
        loan = self._create_loan(duration=12, interest_type='flat')
        loan.action_generate_schedule()
        self.assertEqual(loan.installment_count, 12)
        self.assertEqual(loan.paid_installment_count, 0)
        self.assertEqual(loan.overdue_installment_count, 0)
        self.assertAlmostEqual(loan.amount_paid, 0.0, places=2)
        self.assertAlmostEqual(
            loan.amount_remaining, loan.total_repayment, places=2)
