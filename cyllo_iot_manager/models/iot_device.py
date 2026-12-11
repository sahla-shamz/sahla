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
import logging, requests

from odoo import models, fields, _
from odoo.exceptions import UserError
logger = logging.getLogger(__name__)


class IotDevice(models.Model):
    _name        = "iot.device"
    _description = "IoT Device"
    _order       = "device_type, name"

    name = fields.Char("Name", required=True)
    identifier = fields.Char("Identifier", readonly=True)
    box_id = fields.Many2one("iot.box", "IoT Box", ondelete="cascade", required=True)
    device_type = fields.Selection([
        ("printer", "Printer"),
        ("scale", "Scale"),
        ("scanner", "Barcode Scanner"),
        ("rfid", "RFID Reader"),
        ("display", "Customer Display / Kiosk"),
        ("unknown", "Unknown"),
    ], default="unknown", string="Type")
    driver = fields.Char("Driver", readonly=True)
    connection_type = fields.Char("Connection", readonly=True)
    supported_actions = fields.Char("Supported Actions", readonly=True)
    state = fields.Selection([
        ("connected", "Connected"),
        ("disconnected", "Disconnected"),
        ("error", "Error"),
    ], default="disconnected", string="Status")
    last_value = fields.Char("Last Value", readonly=True)
    last_action = fields.Datetime("Last Action", readonly=True)

    # Convenience relations
    box_ip = fields.Char(related="box_id.ip_address", string="Box IP")
    box_port = fields.Integer(related="box_id.port", string="Port")

    # ── Printer: linked reports (like Enterprise "Linked Reports" tab) ─────────
    report_link_ids = fields.One2many(
        "iot.report.link", "device_id",
        string="Linked Reports",
    )

    # ── Display/Kiosk config ───────────────────────────────────────────────────
    kiosk_pos_id = fields.Many2one(
        "pos.config",
        string="POS for Self-Order Kiosk",
        help="When set, this display will show the Self-Order kiosk for the selected POS.",
    )
    workcenter_id = fields.Many2one(
        "mrp.workcenter",
        string="Work Center (Shop Floor)",
        help="When set, this display runs the Shop Floor tablet for the selected work center.",
        ondelete="set null",
    )
    kitchen_pos_id = fields.Many2one(
        "pos.config",
        string="POS for Kitchen Display",
        help="When set, this display will show the kitchen display screen for the selected POS.",
    )

    # ── Internal call helper ──────────────────────────────────────────────────

    def _call(self, action, data=None, timeout=10):
        """Send a request to the IoT device and return the response data."""
        self.ensure_one()
        box = self.box_id
        url = f"http://{box.ip_address}:{box.port}/hw_drivers/action"
        try:
            r = requests.post(url, json={
                "device_identifier": self.identifier,
                "action":            action,
                "data":              data or {},
            }, headers={"X-IoT-Token": box.token or ""}, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            raise UserError(_("Device request failed: %s") % e)

    # ── Generic execute ───────────────────────────────────────────────────────

    def action_execute(self, action, data=None):
        """Execute an action on the IoT device and update the last action timestamp."""
        self.ensure_one()
        result = self._call(action, data)
        self.write({"last_action": fields.Datetime.now()})
        return result

    # ── Quick-action buttons ──────────────────────────────────────────────────

    def action_test_print(self):
        """Send a test print command to the device and display the result notification."""
        result = self.action_execute("test_print")
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "title":   _("Test Print"),
                "message": result.get("message", _("Print sent to %s") % self.name),
                "type":    "success" if result.get("status") == "ok" else "warning",
            },
        }

    def action_read_weight(self):
        """Read the current weight from the connected scale device and display the value."""
        weight_response = self.action_execute("read_weight")
        if weight_response.get("status") == "ok":
            val = weight_response.get("display", str(weight_response.get("value", "")))
            self.write({"last_value": val})
            return {
                "type": "ir.actions.client", "tag": "display_notification",
                "params": {"title": _("Weight"), "message": val, "type": "success"},
            }
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("Scale Error"), "message": str(weight_response), "type": "warning"},
        }

    def action_tare(self):
        """Reset the connected scale to zero."""
        return self.action_execute("tare")

    def action_open_cash_drawer(self):
        """Open the connected cash drawer device."""
        return self.action_execute("cash_drawer", {"pin": 0})

    def action_read_uid(self):
        """Read RFID tag UID from PC-SC reader (tag must be on reader)."""
        rfid_response = self.action_execute("read_uid")
        uid = rfid_response.get("uid") or rfid_response.get("value")
        if rfid_response.get("status") == "ok" and uid:
            self.write({"last_value": uid, "last_action": fields.Datetime.now()})
            return {
                "type": "ir.actions.client", "tag": "display_notification",
                "params": {"title": _("RFID Tag"), "message": uid, "type": "success"},
            }
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("No Tag"), "message": str(rfid_response), "type": "warning"},
        }

    def action_capture(self):
        """Capture frame from QR camera and return decoded codes."""
        if self.device_type not in ("scanner",):
            return {
                "type": "ir.actions.client", "tag": "display_notification",
                "params": {"title": _("Not a Scanner"), "message": _("Capture is only available on QR camera devices."), "type": "warning"},
            }
        r = self.action_execute("capture")
        codes = r.get("codes", [])
        msg = (", ".join(codes) if codes else _("No codes found in frame")) if r.get("status") == "ok" else str(r)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "title":   _("QR Capture"),
                "message": msg,
                "type":    "success" if codes else "warning",
            },
        }

    # ── Invoice printing (backward compat) ────────────────────────────────────

    def action_print_invoice(self, invoice_id, copies=1):
        """Render invoice as PDF and send to printer on the Pi.

        Uses the universal 'print' action with type='pdf' and 'content' key.
        This works for both ESC/POS (action_print reads 'content') and
        CUPS (action_print reads 'content' or 'receipt') drivers.
        """
        self.ensure_one()
        invoice = self.env["account.move"].browse(int(invoice_id))
        if not invoice.exists():
            raise UserError(_("Invoice not found: %s") % invoice_id)
        try:
            report = self.env.ref("account.account_invoices")
            pdf_content, _ = report.sudo()._render_qweb_pdf(
                report.id, [invoice.id])
        except Exception as e:
            raise UserError(_("Could not render invoice PDF: %s") % e)

        import base64
        pdf_b64 = base64.b64encode(pdf_content).decode("utf-8")
        return self._call("print", {
            "type":    "pdf",
            "content": pdf_b64,   # 'content' key — works for both ESC/POS and CUPS
            "copies":  copies,
            "name":    invoice.name,
        }, timeout=60)

    # ── Incoming data handler (called when Pi pushes data to Cyllo) ────────────

    def _handle_incoming_data(self, action, data):
        if action in ("barcode_scanned", "rfid_scanned"):
            self.write({
                "last_value":  data.get("value", ""),
                "last_action": fields.Datetime.now(),
            })
            label = "Barcode" if action == "barcode_scanned" else "RFID"
            logger.info(f"{label} on {self.identifier}: {data.get('value')}")
        elif action == "weight_reading":
            self.write({
                "last_value":  data.get("display", str(data.get("value", ""))),
                "last_action": fields.Datetime.now(),
            })

    # ── Kiosk config sync ─────────────────────────────────────────────────────

    def action_sync_kiosk_config(self):
        """Push kiosk URL to the Pi so kiosk.html loads the correct self-order page.

        Cyllo 17 Community/Enterprise self-order URL:
            /pos-self/<pos_config_id>?access_token=<token>
        access_token lives on pos.config and requires sudo() to read.
        We build the full URL here and send it to the Pi — the Pi stores it
        and passes it to kiosk.html via WebSocket.
        """
        self.ensure_one()
        if self.device_type != "display":
            return
        box      = self.box_id
        base_url = box._cyllo_url().rstrip("/")
        kiosk_url = None

        if self.kiosk_pos_id:
            pos_id = self.kiosk_pos_id.id
            # Always use sudo() — access_token is a security-sensitive field
            pos_sudo = self.env["pos.config"].sudo().browse(pos_id)
            token    = pos_sudo.access_token or ""
            if token:
                kiosk_url = f"{base_url}/pos-self/{pos_id}?access_token={token}"
                logger.info(f"Kiosk URL synced: {kiosk_url}")
            else:
                # access_token is only generated when the POS is first opened/configured.
                # Store without token as fallback — user must open POS once first.
                kiosk_url = f"{base_url}/pos-self/{pos_id}"
                logger.warning(
                    f"pos.config {pos_id} has no access_token yet. "
                    f"Open the POS session once to generate it, then re-save the device."
                )

        try:
            resp = requests.post(
                f"http://{box.ip_address}:{box.port}/config/kiosk",
                json={"kiosk_url": kiosk_url},
                headers={"X-IoT-Token": box.token or ""},
                timeout=5,
            )
            logger.info(f"Pi /config/kiosk response: {resp.status_code}")
        except Exception as e:
            logger.warning(f"Could not sync kiosk config to Pi: {e}")

    def action_sync_kiosk_button(self):
        """Manual sync button — visible in the device form when kiosk_pos_id is set."""
        self.ensure_one()
        self.action_sync_kiosk_config()
        pos_sudo = self.env["pos.config"].sudo().browse(self.kiosk_pos_id.id) if self.kiosk_pos_id else None
        token    = pos_sudo.access_token if pos_sudo else ""
        if not token:
            msg = (
                "Synced, but no access_token found on this POS yet. "
                "Open the POS session once (click Open Register), then come back and sync again."
            )
            msg_type = "warning"
        else:
            base_url  = self.box_id._cyllo_url().rstrip("/")
            kiosk_url = f"{base_url}/pos-self/{self.kiosk_pos_id.id}?access_token={token}"
            msg      = f"Kiosk URL synced to Pi: {kiosk_url}"
            msg_type = "success"
        return {
            "type": "ir.actions.client",
            "tag":  "display_notification",
            "params": {"title": "Kiosk Sync", "message": msg, "type": msg_type, "sticky": False},
        }

    def action_open_display(self):
        """Open /display URL on the Pi in a new browser tab."""
        self.ensure_one()
        box = self.box_id
        return {
            "type":   "ir.actions.act_url",
            "url":    f"http://{box.ip_address}:{box.port}/display",
            "target": "new",
        }

    def action_open_kiosk(self):
        """Open /kiosk URL on the Pi in a new browser tab."""
        self.ensure_one()
        box = self.box_id
        return {
            "type":   "ir.actions.act_url",
            "url":    f"http://{box.ip_address}:{box.port}/kiosk",
            "target": "new",
        }

    def action_open_shopfloor(self):
        """Open /shopfloor URL on the Pi in a new browser tab."""
        self.ensure_one()
        box = self.box_id
        return {
            "type":   "ir.actions.act_url",
            "url":    f"http://{box.ip_address}:{box.port}/shopfloor",
            "target": "new",
        }

    def action_sync_shopfloor_config(self):
        """Push work center config to Pi for the Shop Floor tablet."""
        self.ensure_one()
        if not self.workcenter_id:
            return
        box = self.box_id
        try:
            requests.post(
                f"http://{box.ip_address}:{box.port}/config/shopfloor",
                json={
                    "workcenter_id":   self.workcenter_id.id,
                    "workcenter_name": self.workcenter_id.name,
                },
                headers={"X-IoT-Token": box.token or ""},
                timeout=5,
            )
            logger.info(f"Shop Floor config synced: {self.workcenter_id.name}")
        except Exception as e:
            logger.warning(f"Could not sync shop floor config: {e}")

    def action_sync_shopfloor_button(self):
        """Manual sync button for shop floor config."""
        self.ensure_one()
        self.action_sync_shopfloor_config()
        return {
            "type": "ir.actions.client",
            "tag":  "display_notification",
            "params": {
                "title":   "Shop Floor Synced",
                "message": f"Work center '{self.workcenter_id.name}' synced to Pi.",
                "type":    "success",
                "sticky":  False,
            },
        }

    def action_sync_kitchen_config(self):
        """Push kitchen config to the Pi."""
        self.ensure_one()
        if self.device_type != "display":
            return
        box = self.box_id
        try:
            requests.post(
                f"http://{box.ip_address}:{box.port}/config/kitchen",
                json={
                    "kitchen_pos_id":   self.kitchen_pos_id.id,
                    "kitchen_pos_name": self.kitchen_pos_id.name,
                },
                headers={"X-IoT-Token": box.token or ""},
                timeout=5,
            )
            logger.info(f"Kitchen config synced: {self.kitchen_pos_id.name}")
        except Exception as e:
            logger.warning(f"Could not sync kitchen config: {e}")

    def action_sync_kitchen_button(self):
        """Manual sync button for kitchen config."""
        self.ensure_one()
        self.action_sync_kitchen_config()
        return {
            "type": "ir.actions.client",
            "tag":  "display_notification",
            "params": {
                "title":   "Kitchen Synced",
                "message": f"POS '{self.kitchen_pos_id.name}' synced to Pi.",
                "type":    "success",
                "sticky":  False,
            },
        }

    def action_open_kitchen(self):
        """Open /kitchen_display URL on the Pi in a new browser tab."""
        self.ensure_one()
        box = self.box_id
        return {
            "type":   "ir.actions.act_url",
            "url":    f"http://{box.ip_address}:{box.port}/kitchen_display",
            "target": "new",
        }

    def write(self, vals):
        res = super().write(vals)
        # Auto-sync kiosk config when POS is changed
        if "kiosk_pos_id" in vals:
            for rec in self.filtered(lambda d: d.device_type == "display"):
                rec.action_sync_kiosk_config()
        # Auto-sync shop floor config when work center is changed
        if "workcenter_id" in vals:
            for rec in self.filtered(lambda d: d.device_type == "display"):
                rec.action_sync_shopfloor_config()
        # Auto-sync kitchen config when POS is changed
        if "kitchen_pos_id" in vals:
            for rec in self.filtered(lambda d: d.device_type == "display"):
                rec.action_sync_kitchen_config()
        return res
