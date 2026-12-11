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
IoT Custom Driver
=================
User uploads a .py file from the Cyllo form.
Cyllo stores the file content as Binary in the DB, then pushes it
to the connected IoT box via POST /drivers/upload on demand.

The Pi saves the file to custom_drivers/ and restarts iot-server.
"""
import base64
import logging
import requests
from odoo import models, fields, api
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)

class IotDriver(models.Model):
    _name = "iot.driver"
    _description = "IoT Custom Driver"
    _order = "name"

    name = fields.Char("Driver Name", required=True)
    filename = fields.Char("Filename", readonly=True,
                           help="Populated automatically from the uploaded file")
    description = fields.Text("Description",
                              help="What device this driver supports")

    # The uploaded .py file — stored as base64 Binary in DB
    file_data = fields.Binary("Driver File (.py)", required=True,
                              attachment=False)
    file_name = fields.Char("Upload Filename")  # temp field used by widget

    box_id = fields.Many2one("iot.box", "IoT Box", required=True,
                             ondelete="cascade")
    state = fields.Selection([
        ("draft", "Not Pushed"),
        ("pushed", "Active on Box"),
        ("error", "Push Failed"),
    ], default="draft", string="Status")
    last_push = fields.Datetime("Last Pushed", readonly=True)
    error_msg = fields.Char("Last Error", readonly=True)

    # ── Auto-populate filename from uploaded file ─────────────────────────────

    @api.onchange("file_name")
    def _onchange_file_name(self):
        """When user picks a file, copy its name to filename and auto-fill
        the driver name if still blank."""
        if self.file_name:
            fn = self.file_name.strip()
            if not fn.endswith(".py"):
                return {
                    "warning": {
                        "title": "Wrong file type",
                        "message": "Please upload a .py file.",
                    }
                }
            self.filename = fn
            if not self.name:
                # Turn "my_scale_driver.py" → "My Scale Driver"
                self.name = fn[:-3].replace("_", " ").replace("-", " ").title()

    # ── Constraints ───────────────────────────────────────────────────────────

    @api.constrains("filename")
    def _check_filename(self):
        """Validate that the filename is a valid .py file and does not contain path separators."""
        for rec in self:
            if not rec.filename:
                continue
            fn = rec.filename.strip()
            if not fn.endswith(".py"):
                raise UserError("Only .py files are allowed.")
            if "/" in fn or "\\" in fn or ".." in fn:
                raise UserError("Filename must be a simple name with no path separators.")

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_push(self):
        """Push the uploaded driver file to the IoT box."""
        self.ensure_one()

        if not self.file_data:
            raise UserError("No file uploaded yet. Please upload a .py file first.")
            
        # Fallback if the UI onchange event didn't fire
        if not self.filename and self.file_name:
            self.filename = self.file_name.strip()

        if not self.filename:
            raise UserError("Filename is missing. Re-upload the file.")

        box = self.box_id
        if box.state != "connected":
            raise UserError(f"IoT Box '{box.name}' is not connected.")

        # Decode base64 → text
        try:
            content = base64.b64decode(self.file_data).decode("utf-8")
        except Exception as e:
            raise UserError(f"Could not read uploaded file: {e}")

        # Save to local Cyllo module directory (iot_box_os/server/custom_drivers) immediately
        import os
        from pathlib import Path
        import odoo.modules
        
        module_path = odoo.modules.get_module_path('cyllo_iot_manager')
        if module_path:
            local_dir = Path(module_path) / "iot_box_os" / "server" / "custom_drivers"
            local_dir.mkdir(parents=True, exist_ok=True)
            local_dest = local_dir / self.filename
            try:
                local_dest.write_text(content, encoding="utf-8")
                os.chmod(local_dest, 0o666)
            except Exception as e:
                logger.warning(f"Could not save driver to local module path: {e}")

        url = f"http://{box.ip_address}:{box.port or 8069}/drivers/upload"
        try:
            resp = requests.post(url, json={
                "filename": self.filename,
                "content": content,
            }, timeout=10)
            if resp.status_code >= 400:
                try:
                    data = resp.json()
                    if isinstance(data, dict) and data.get("message"):
                        raise Exception(f"{data['message']}")
                except ValueError:
                    pass
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") != "ok":
                raise Exception(data.get("message", "Unknown error from Pi"))
        except Exception as e:
            self.write({"state": "error", "error_msg": str(e)[:250]})
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": "Push Failed",
                    "message": f"Failed to push driver to '{box.name}': {e}",
                    "type": "danger",
                    "sticky": True,
                },
            }

        self.write({
            "state": "pushed",
            "last_push": fields.Datetime.now(),
            "error_msg": False,
        })
        return {
            "type": "ir.actions.client",
            "tag": "reload",
        }

    def action_delete_from_box(self):
        """Delete this driver from the IoT box and remove the Cyllo record."""
        self.ensure_one()
        box = self.box_id
        if box.state == "connected" and self.filename:
            url = f"http://{box.ip_address}:{box.port or 8069}/drivers/delete/{self.filename}"
            try:
                resp = requests.post(url, timeout=10)
                resp.raise_for_status()
            except Exception as e:
                logger.warning(f"Could not delete driver from box (removing record anyway): {e}")

        # Also delete it from the local Cyllo module directory (iot_box_os/server/custom_drivers)
        import odoo.modules
        from pathlib import Path
        module_path = odoo.modules.get_module_path('cyllo_iot_manager')
        if module_path and self.filename:
            local_dest = Path(module_path) / "iot_box_os" / "server" / "custom_drivers" / self.filename
            if local_dest.exists():
                try:
                    local_dest.unlink()
                except Exception:
                    pass
        self.unlink()
        return {"type": "ir.actions.client", "tag": "reload"}

    def action_push_pending_for_box(self, box_id):
        """Push all draft/error drivers for a box — called after box reconnects."""
        drivers = self.search([
            ("box_id", "=", box_id),
            ("state", "!=", "pushed"),
        ])
        for driver in drivers:
            try:
                driver.action_push()
            except Exception as e:
                logger.warning(f"Auto-push failed for {driver.filename}: {e}")
