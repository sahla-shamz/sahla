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
from odoo import models, fields


class InsurancePolicyType(models.Model):
    _name = 'insurance.policy.type'
    _description = 'Insurance Policy Type'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'sequence, name'

    name = fields.Char(required=True, help="Name of the policy type.")
    code = fields.Char(required=True, help="Short code for the policy type.")
    description = fields.Text(help="Description of this policy type.")
    sequence = fields.Integer(default=10, help="Order of display.")
    active = fields.Boolean(default=True, help="Uncheck to archive this policy type.")
    company_id = fields.Many2one('res.company', string='Company',
                                 default=lambda self: self.env.company)
