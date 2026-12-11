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
Intercepts ir.actions.report printing.

When a user clicks Print on any report (Delivery Slip, Invoice, Sales Order,
Pick List, Label, etc.), we check if that report has a linked IoT printer.
If it does, we render the PDF server-side and send it to the Pi.
The user sees a success notification instead of a PDF download.

Works for ALL modules — Inventory, Sales, Purchase, Accounting, Manufacturing.
No per-module config needed. Just:
  IoT → Devices → [Printer] → Linked Reports → Add a Line → pick report
"""
import base64
import logging
import requests
from odoo import models, _
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)


class IrActionsReportHook(models.Model):
    _inherit = "ir.actions.report"

    def report_action(self, docids, data=None, config=True):
        """
        Called whenever any report is printed from the Cyllo UI.
        Check for a linked IoT printer and short-circuit if found.
        """
        link = self.env["iot.report.link"].search([
            ("report_id", "=", self.id),
            ("device_id.state", "=", "connected"),
        ], limit=1)

        if not link:
            return super().report_action(docids, data=data, config=config)

        # Normalise docids to list
        if isinstance(docids, int):
            res_ids = [docids]
        elif isinstance(docids, (list, tuple)):
            res_ids = list(docids)
        else:
            res_ids = [docids]

        # Render PDF server-side
        # Cyllo 17 signature: _render_qweb_pdf(report_ref, res_ids, data=None)
        # Pass self.id (int) as report_ref — works in all Cyllo 16/17/18
        try:
            pdf_content, _ = self.sudo()._render_qweb_pdf(
                self.id, res_ids, data=data)
        except Exception as e:
            logger.error(f"IoT report render failed for {self.name}: {e}")
            raise UserError(_("Could not render report PDF: %s") % e)

        pdf_b64 = base64.b64encode(pdf_content).decode("utf-8")
        device  = link.device_id
        box     = device.box_id
        url     = f"http://{box.ip_address}:{box.port}/hw_drivers/action"

        try:
            r = requests.post(url, json={
                "device_identifier": device.identifier,
                "action": "print",       # universal action supported by both ESC/POS and CUPS
                "data": {
                    "type":    "pdf",
                    "content": pdf_b64,  # 'content' key — works for both drivers
                    "copies":  link.copies,
                    "name":    self.name,
                },
            }, headers={"X-IoT-Token": box.token or ""}, timeout=60)
            r.raise_for_status()
            result = r.json()
        except requests.ConnectionError:
            raise UserError(_("Cannot reach IoT Box at %s") % box.ip_address)
        except requests.Timeout:
            raise UserError(_("IoT Box timed out — is the printer busy?"))
        except Exception as e:
            raise UserError(_("IoT print failed: %s") % e)

        if result.get("status") != "ok":
            raise UserError(_("Printer error: %s") % result.get("message", "unknown"))

        copies    = link.copies
        doc_count = len(res_ids)
        return {
            "type":   "ir.actions.client",
            "tag":    "display_notification",
            "params": {
                "title":   _("Sent to Printer"),
                "message": _("%(report)s → %(printer)s  (%(docs)s doc · %(n)s copy)") % {
                    "report":  self.name,
                    "printer": device.name,
                    "docs":    doc_count,
                    "n":       copies,
                },
                "type":   "success",
                "sticky": False,
            },
        }
