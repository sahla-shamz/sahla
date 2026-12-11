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
from odoo import models, fields, api
from odoo.exceptions import ValidationError


class InsurancePlanCoverage(models.Model):
    _name = 'insurance.policy.coverage'
    _description = 'Insurance Policy Coverage'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    policy_id = fields.Many2one('insurance.policy', required=True, ondelete='cascade')
    coverage_id = fields.Many2one('insurance.coverage', required=True)
    coverage_amount = fields.Monetary(required=True)
    coverage_type = fields.Selection(selection=[('covered', 'Covered'), ('addons', 'Addons')],
                                     default='covered', required=True)
    currency_id = fields.Many2one(related='policy_id.currency_id', store=True)
    addon_added = fields.Boolean(default=False)
    company_id = fields.Many2one('res.company', string='Company',
                                 default=lambda self: self.env.company)

    @api.constrains('policy_id', 'coverage_id')
    def _check_duplicate_coverage(self):
        """Add addon coverage to the premium after validating eligibility."""
        for rec in self:
            if not rec.policy_id or not rec.coverage_id:
                continue
            duplicates = self.search([
                ('policy_id', '=', rec.policy_id.id),
                ('coverage_id', '=', rec.coverage_id.id),
                ('id', '!=', rec.id)
            ])
            if duplicates:
                raise ValidationError(
                    "This coverage is already added to this policy."
                )

    def action_add_addons(self):
        """Add addon coverage to the premium after validating eligibility."""
        for rec in self:
            if rec.coverage_type != 'addons':
                raise ValidationError("Only Addons can be added to premium.")
            if rec.addon_added:
                raise ValidationError("Addon already added to premium.")
            rec.addon_added = True
