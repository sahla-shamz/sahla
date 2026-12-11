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
IoT Invoice Print Wizard
Lets the user pick which IoT printer to use and how many copies.
Triggered from the invoice form via the Print via IoT button.
"""
import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)


class IotPrintInvoiceWizard(models.TransientModel):
    _name        = "iot.print.invoice.wizard"
    _description = "Print Invoice via IoT"

    invoice_id = fields.Many2one(
        "account.move", string="Invoice", readonly=True)

    device_id = fields.Many2one(
        "iot.device", string="Printer",
        domain=[("device_type", "=", "printer"), ("state", "=", "connected")],
        required=True)

    copies = fields.Integer("Copies", default=1)

    @api.model
    def default_get(self, fields_list):
        """Set the default printer by selecting the first connected CUPS printer device."""
        res = super().default_get(fields_list)
        # Auto-select the first connected CUPS printer
        cups = self.env["iot.device"].search([
            ("device_type", "=", "printer"),
            ("state",       "=", "connected"),
            ("driver",      "=", "cups_printer"),
        ], limit=1)
        if cups:
            res["device_id"] = cups.id
        return res

    def action_print(self):
        """Print the selected invoice using the configured printer and specified number of copies."""
        self.ensure_one()
        if self.copies < 1:
            raise UserError(_("Copies must be at least 1."))
        result = self.device_id.action_print_invoice(
            self.invoice_id.id, copies=self.copies)
        if result.get("status") == "ok":
            return {
                "type":   "ir.actions.client",
                "tag":    "display_notification",
                "params": {
                    "title":   _("Sent to Printer"),
                    "message": _("Invoice %s sent to %s (%s %s)") % (
                        self.invoice_id.name,
                        self.device_id.name,
                        self.copies,
                        _("copy") if self.copies == 1 else _("copies")),
                    "type":    "success",
                },
            }
        else:
            raise UserError(_("Print failed: %s") % result.get("message", "unknown error"))
