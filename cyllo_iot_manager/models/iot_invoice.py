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
"""
Extends account.move (invoice) with Print via IoT button.
"""
from odoo import models, _


class AccountMoveIot(models.Model):
    _inherit = "account.move"

    def action_iot_print_invoice(self):
        """Open the IoT invoice printing wizard for the selected invoice."""
        self.ensure_one()
        return {
            "type":      "ir.actions.act_window",
            "name":      _("Print via IoT"),
            "res_model": "iot.print.invoice.wizard",
            "view_mode": "form",
            "target":    "new",
            "context":   {"default_invoice_id": self.id},
        }
