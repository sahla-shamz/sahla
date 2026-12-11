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
IoT Box connection wizard.

Scan flow (from list view Scan button):
  - Opens wizard, immediately scans subnet
  - Shows found boxes — user clicks Add next to any one
  - Only creates iot.box record at that point, then connects
  - No ghost records ever created

Manual flow (New button → form → Connect):
  - User fills IP manually, saves form, clicks Connect
"""
import socket, threading, ipaddress, requests, logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)


class IotBoxScanWizard(models.TransientModel):
    _name        = "iot.box.scan.wizard"
    _description = "Scan for IoT Boxes"

    discovered_ids = fields.One2many("iot.box.scan.result", "wizard_id",
                                     string="Found Boxes", readonly=True)
    scan_status    = fields.Char("Status", readonly=True,
                                 default="Scanning your network...")

    @api.model
    def action_open(self):
        """Called from the Scan button on the IoT Boxes list.
        Creates wizard, runs scan immediately, opens popup."""
        wizard = self.create({})
        found  = self._run_scan()
        already_known = {
            b.ip_address
            for b in self.env["iot.box"].search([])
        }
        wizard.write({
            "scan_status": (
                f"Found {len(found)} device(s) — "
                f"{sum(r['ip'] in already_known for r in found)} already added."
                if found else "No IoT boxes found on this network."
            ),
            "discovered_ids": [(0, 0, {
                "wizard_id":  wizard.id,
                "name":       b.get("name", "IoT Box"),
                "ip_address": b["ip"],
                "port":       b.get("port", 8069),
                "version":    b.get("version", ""),
                "already_added": b["ip"] in already_known,
                "is_unprovisioned": b.get("is_unprovisioned", False),
            }) for b in found],
        })
        return {
            "type":      "ir.actions.act_window",
            "name":      _("Scan for IoT Boxes"),
            "res_model": "iot.box.scan.wizard",
            "res_id":    wizard.id,
            "view_mode": "form",
            "views":     [[False, "form"]],
            "target":    "new",
            "context":   {"dialog_size": "large"},
        }

    def action_scan_again(self):
        """Rescan — user clicked Scan Again."""
        self.ensure_one()
        self.write({
            "scan_status":   "Scanning...",
            "discovered_ids": [(5, 0, 0)],
        })
        found = self._run_scan()
        already_known = {b.ip_address for b in self.env["iot.box"].search([])}
        self.write({
            "scan_status": (
                f"Found {len(found)} device(s)."
                if found else "No IoT boxes found."
            ),
            "discovered_ids": [(0, 0, {
                "wizard_id":    self.id,
                "name":         b.get("name", "IoT Box"),
                "ip_address":   b["ip"],
                "port":         b.get("port", 8069),
                "version":      b.get("version", ""),
                "already_added": b["ip"] in already_known,
                "is_unprovisioned": b.get("is_unprovisioned", False),
            }) for b in found],
        })
        return {
            "type":      "ir.actions.act_window",
            "res_model": "iot.box.scan.wizard",
            "res_id":    self.id,
            "view_mode": "form",
            "views":     [[False, "form"]],
            "target":    "new",
            "context":   {"dialog_size": "large"},
        }

    @api.model
    def _run_scan(self):
        """Scan the local network for IoT Boxes and unprovisioned Raspberry Pi devices available through SSH."""
        found, lock = [], threading.Lock()
        local_ip = self._get_local_ip()
        if not local_ip:
            return []
        try:
            network = ipaddress.IPv4Network(f"{local_ip}/24", strict=False)
        except Exception:
            return []

        def check_host(ip):
            # 1. Check if running IoT server
            for port in (8069, 80):
                try:
                    resp = requests.get(
                        f"http://{ip}:{port}/",
                        timeout=0.5,
                        headers={"Accept": "application/json"},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if data.get("type") == "community_iot_box":
                            with lock:
                                found.append({
                                    "name":    data.get("name", "IoT Box"),
                                    "ip":      str(ip),
                                    "port":    port,
                                    "version": data.get("version", ""),
                                    "is_unprovisioned": False,
                                })
                            return
                except Exception:
                    pass

            # 2. Check if SSH (port 22) is open (implies clean/unprovisioned Raspberry Pi)
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(0.3)
                res = s.connect_ex((ip, 22))
                s.close()
                if res == 0:
                    with lock:
                        found.append({
                            "name":    "Raspberry Pi (SSH)",
                            "ip":      str(ip),
                            "port":    22,
                            "version": "Needs Provisioning",
                            "is_unprovisioned": True,
                        })
            except Exception:
                pass

        hosts = list(network.hosts())
        for i in range(0, len(hosts), 50):
            batch   = hosts[i:i + 50]
            threads = [threading.Thread(target=check_host, args=(str(ip),), daemon=True)
                       for ip in batch]
            for t in threads: t.start()
            for t in threads: t.join(timeout=1.5)

        return found

    def _get_local_ip(self):
        """Retrieve the local machine IP address used for network communication."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return None


class IotBoxScanResult(models.TransientModel):
    _name        = "iot.box.scan.result"
    _description = "Scan Result"

    wizard_id        = fields.Many2one("iot.box.scan.wizard", ondelete="cascade")
    name             = fields.Char("Name")
    ip_address       = fields.Char("IP Address")
    port             = fields.Integer("Port", default=8069)
    version          = fields.Char("Version")
    already_added    = fields.Boolean("Already Added", readonly=True)
    is_unprovisioned = fields.Boolean("Needs Provisioning", readonly=True)

    def action_add_and_connect(self):
        """Create iot.box if needed, then connect. Opens the box form on success."""
        self.ensure_one()
        box = self.env["iot.box"].search(
            [("ip_address", "=", self.ip_address)], limit=1
        )
        if not box:
            box = self.env["iot.box"].create({
                "name":       self.name or "IoT Box",
                "ip_address": self.ip_address,
                "port":       self.port or 8069,
            })
        # Connect and open the box form
        box.action_connect()
        return {
            "type":      "ir.actions.act_window",
            "name":      _("IoT Box"),
            "res_model": "iot.box",
            "res_id":    box.id,
            "view_mode": "form",
            "views":     [[False, "form"]],
            "target":    "current",
        }

    def action_provision_from_scan(self):
        """Create iot.box for this unprovisioned Pi, then open the provision wizard popup."""
        self.ensure_one()
        box = self.env["iot.box"].search(
            [("ip_address", "=", self.ip_address)], limit=1
        )
        if not box:
            box = self.env["iot.box"].create({
                "name":       self.name or "IoT Box",
                "ip_address": self.ip_address,
                "port":       8069,
            })
        wizard = self.env["iot.box.provision.wizard"].create({
            "box_id":   box.id,
            "username": "pi",
            "password": "",
            "port":     22,
        })
        return {
            "type":      "ir.actions.act_window",
            "name":      _("Provision Raspberry Pi"),
            "res_model": "iot.box.provision.wizard",
            "res_id":    wizard.id,
            "view_mode": "form",
            "views":     [[False, "form"]],
            "target":    "new",
        }


class IotBoxWifiWizard(models.TransientModel):
    _name        = "iot.box.wifi.wizard"
    _description = "Configure IoT Box Wi-Fi"

    box_id             = fields.Many2one("iot.box", string="IoT Box", required=True)
    ssid               = fields.Char("SSID", required=True)
    password           = fields.Char("Password")
    available_networks = fields.Text("Available Networks", readonly=True)

    def action_scan_wifi(self):
        """Scan available Wi-Fi networks from the IoT Box and display the detected networks in the wizard."""
        try:
            result = self.box_id._req("GET", "/network/wifi_scan")
            if isinstance(result, list):
                networks = "\n".join(
                    f"{n.get('ssid')} ({n.get('signal', '?')}%)"
                    for n in result if n.get("ssid")
                )
                self.write({"available_networks": networks or "No networks found"})
        except Exception as e:
            self.write({"available_networks": f"Scan failed: {e}"})
        return {
            "type":      "ir.actions.act_window",
            "res_model": "iot.box.wifi.wizard",
            "res_id":    self.id,
            "view_mode": "form",
            "views":     [[False, "form"]],
            "target":    "new",
        }

    def action_apply(self):
        """Apply the selected Wi-Fi configuration to the IoT Box and show the connection status."""
        try:
            result = self.box_id._req("POST", "/network/wifi", {
                "ssid":     self.ssid,
                "password": self.password or "",
            })
        except Exception as e:
            raise UserError(_("Could not reach IoT Box: %s") % e)
        if result.get("status") == "ok":
            return {
                "type": "ir.actions.client",
                "tag":  "display_notification",
                "params": {
                    "title":   _("Wi-Fi Configured"),
                    "message": _("The IoT Box will connect to %s") % self.ssid,
                    "type":    "success",
                },
            }
        raise UserError(_("Wi-Fi configuration failed: %s") % result.get("message", "Unknown error"))


class IotPrintWizard(models.TransientModel):
    _name        = "iot.print.wizard"
    _description = "IoT Print"

    device_id    = fields.Many2one("iot.device", string="Printer", required=True,
                                    domain=[("device_type", "=", "printer")])
    content      = fields.Text("Content")
    content_type = fields.Selection(
        [("text", "Plain Text"), ("receipt", "Receipt")],
        default="text", string="Type")

    def action_print(self):
        """Send the content to the related device for printing using the selected content type."""
        self.device_id.action_execute("print", {
            "content": self.content,
            "type":    self.content_type,
        })


class IotBoxProvisionWizard(models.TransientModel):
    _name = "iot.box.provision.wizard"
    _description = "Provision Raspberry Pi"

    box_id = fields.Many2one("iot.box", string="IoT Box", required=True)
    username = fields.Char("SSH Username", required=True, default="pi")
    password = fields.Char("SSH Password", required=True)
    port = fields.Integer("SSH Port", required=True, default=22)

    def action_provision(self):
        """Provision the related Raspberry Pi box using the configured username, password, and port details."""
        self.ensure_one()
        return self.box_id.action_provision_pi(
            username=self.username,
            password=self.password,
            port=self.port
        )
