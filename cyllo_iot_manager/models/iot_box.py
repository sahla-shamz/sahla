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
import os, re, secrets, logging, requests, socket, io, zipfile, threading, paramiko
from odoo import models, fields, api, _
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)


class IotBox(models.Model):
    _name        = "iot.box"
    _description = "IoT Box"
    _order       = "name"

    name = fields.Char("Name", required=True, default="IoT Box")
    ip_address = fields.Char("IP Address",
                              help="Just the IP, e.g. 192.168.1.50 — no http:// or port")
    port = fields.Integer("Port", default=8069)
    token = fields.Char("Token", readonly=True, copy=False)

    state = fields.Selection([
        ("disconnected", "Disconnected"),
        ("connecting", "Connecting"),
        ("connected", "Connected"),
        ("error", "Error"),
    ], default="disconnected", string="Status")
    last_seen = fields.Datetime("Last Seen", readonly=True)
    provision_state = fields.Selection([
        ("draft", "Not Provisioned"),
        ("installing", "Installing..."),
        ("success", "Ready"),
        ("failed", "Failed"),
    ], default="draft", string="Provision Status", readonly=True)
    provision_log = fields.Text("Provision Log", readonly=True)

    device_ids = fields.One2many("iot.device", "box_id", string="Devices")
    device_count = fields.Integer(compute="_compute_device_count", string="Device Count")
    driver_ids = fields.One2many("iot.driver", "box_id", string="Custom Drivers")
    note = fields.Text("Notes")

    @api.depends("device_ids")
    def _compute_device_count(self):
        """Compute the total number of devices connected to this IoT box."""
        for rec in self:
            rec.device_count = len(rec.device_ids)

    # ── Internal HTTP helpers ─────────────────────────────────────────────────

    def _base_url(self):
        """Construct the base URL for the IoT box."""
        ip = re.sub(r'^https?://', '', self.ip_address or '').rstrip('/')
        return f"http://{ip}:{self.port}"

    def _req(self, method, path, data=None, timeout=10):
        """Send an HTTP request to the IoT box."""
        self.ensure_one()
        url = f"{self._base_url()}{path}"
        try:
            request_data = requests.request(method, url, json=data,
                                 headers={"X-IoT-Token": self.token or ""},
                                 timeout=timeout)
            request_data.raise_for_status()
            return request_data.json()
        except requests.ConnectionError:
            raise UserError(_("Cannot reach IoT Box at %s") % url)
        except requests.Timeout:
            raise UserError(_("IoT Box timed out: %s") % url)
        except Exception as e:
            raise UserError(_("IoT Box error: %s") % e)

    def _req_any(self, method, paths, data=None, timeout=10):
        """Try sending a request to multiple fallback paths until one succeeds."""
        self.ensure_one()
        last_error = None
        for path in paths:
            try:
                return self._req(method, path, data=data, timeout=timeout)
            except UserError as e:
                last_error = e
                message = str(e)
                if "405" not in message and "404" not in message and "Method Not Allowed" not in message:
                    raise
        if last_error:
            raise last_error
        raise UserError(_("IoT Box error: no setup path available"))

    def _cyllo_url(self):
        """Determine the correct base URL of this Odoo instance to send to the IoT box."""
        url = self.env["ir.config_parameter"].sudo().get_param("web.base.url", "")
        try:
            socket_connection = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            socket_connection.connect(("8.8.8.8", 80))
            real_ip = socket_connection.getsockname()[0]
            socket_connection.close()
        except Exception:
            real_ip = "127.0.0.1"

        if url:
            match = re.match(r'^(https?://)([^:/]+)(:(\d+))?(.*)$', url)
            if match:
                proto = match.group(1)
                host = match.group(2)
                port_part = match.group(3) or ""
                path_part = match.group(5) or ""
                
                # If host is localhost, loopback, or a local unqualified hostname (e.g. 'cybrosys')
                if host in ('localhost', '127.0.0.1', '127.0.1.1') or '.' not in host:
                    url = f"{proto}{real_ip}{port_part}{path_part}"
                    logger.warning("Replacing local hostname '%s' with LAN IP in Cyllo URL: %s", host, url)
        return url

    def _reload_form(self):
        """Reload the current form without adding a breadcrumb entry.
        Uses ir.actions.client tag so Cyllo does an in-place refresh
        instead of opening a new navigation step."""
        return {"type": "ir.actions.client", "tag": "reload"}

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_connect(self):
        """Initiate connection to the IoT box and exchange tokens."""
        self.ensure_one()
        if not self.ip_address:
            raise UserError(_("Please enter the IoT Box IP address before connecting."))
        if not self.token:
            self.token = secrets.token_urlsafe(32)
        self.write({"state": "connecting"})
        try:
            result = self._req_any("POST", ["/cyllo/setup", "/iot/setup", "/setup", "/odoo/setup"], {
                "url":   self._cyllo_url(),
                "db":    self.env.cr.dbname,
                "token": self.token,
            })
            if isinstance(result, dict) and result.get("status") == "error":
                self.write({"state": "error"})
                raise UserError(_("IoT Box error: %s") % result.get("message", ""))
            # Sync devices
            try:
                devs = self._req("GET", "/hw_drivers/list_devices")
                self._sync_devices(devs)
            except Exception:
                pass
            self.write({"state": "connected", "last_seen": fields.Datetime.now()})
            # Push any custom drivers that were uploaded while box was offline
            try:
                self.env["iot.driver"].action_push_pending_for_box(self.id)
            except Exception as e:
                logger.warning(f"Auto-push drivers after connect failed: {e}")
            # Return form reload so status bar updates immediately — no manual refresh needed
            return self._reload_form()
        except UserError:
            self.write({"state": "error"})
            raise
        except Exception as e:
            self.write({"state": "error"})
            raise UserError(_("Connection failed: %s") % e)

    def action_disconnect(self):
        """Disconnect the IoT box and notify the remote device."""
        self.ensure_one()
        try:
            self._req_any("POST", ["/cyllo/disconnect", "/iot/disconnect", "/disconnect", "/odoo/disconnect"])
        except Exception:
            pass
        self.write({"state": "disconnected"})
        return self._reload_form()

    def action_refresh_devices(self):
        """Fetch the latest list of connected devices from the IoT box."""
        self.ensure_one()
        try:
            devs = self._req("GET", "/hw_drivers/list_devices")
            self._sync_devices(devs)
        except Exception as e:
            raise UserError(_("Could not refresh: %s") % e)
        return self._reload_form()

    def _sync_devices(self, data):
        """Synchronize the local device records with data received from the IoT box."""
        if not isinstance(data, dict):
            return
        existing = {d.identifier: d for d in self.device_ids}
        for ident, info in data.items():
            if not isinstance(info, dict):
                continue
            # Sanitise device_type — only accept values in our selection
            _valid_types = {"printer", "scale", "scanner", "rfid", "display", "unknown"}
            raw_type = info.get("type", "unknown")
            safe_type = raw_type if raw_type in _valid_types else "unknown"
            vals = {
                "state":             "connected" if info.get("connected") else "disconnected",
                "name":              info.get("name", ident),
                "device_type":       safe_type,
                "driver":            info.get("driver", ""),
                "connection_type":   info.get("connection_type", ""),
                "supported_actions": ", ".join(info.get("supported_actions", [])),
            }
            if ident in existing:
                device = existing[ident]
                changed_vals = {}
                for field, val in vals.items():
                    if (device[field] or "") != (val or ""):
                        changed_vals[field] = val
                if changed_vals:
                    device.write(changed_vals)
            else:
                self.env["iot.device"].create(dict(vals, box_id=self.id, identifier=ident))

    def action_view_devices(self):
        """Return an action to view devices associated with this IoT box."""
        return {
            "type":      "ir.actions.act_window",
            "name":      _("Devices"),
            "res_model": "iot.device",
            "view_mode": "list,form",
            "views":     [[False, "list"], [False, "form"]],
            "domain":    [("box_id", "=", self.id)],
            "context":   {"default_box_id": self.id},
        }

    def action_open_display_url(self):
        """Open the manufacturing display URL of the IoT box."""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url":  f"http://{self.ip_address}:{self.port}/display",
                "target": "new"}

    def action_open_kiosk_url(self):
        """Open the attendance kiosk URL of the IoT box."""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url":  f"http://{self.ip_address}:{self.port}/kiosk",
                "target": "new"}

    def action_open_shopfloor_url(self):
        """Open the shopfloor URL of the IoT box."""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url":  f"http://{self.ip_address}:{self.port}/shopfloor",
                "target": "new"}

    def action_open_kitchen_display_url(self):
        """Open the kitchen display URL of the IoT box."""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url":  f"http://{self.ip_address}:{self.port}/kitchen_display",
                "target": "new"}


    def action_open_box_ui(self):
        """Open the IoT box's own configuration UI."""
        self.ensure_one()
        return {
            "type":   "ir.actions.act_url",
            "url":    f"http://{self.ip_address}:{self.port}/ui",
            "target": "new",
        }

    def action_open_add_driver(self):
        """Open the Add Driver form dialog pre-filled with this box."""
        self.ensure_one()
        return {
            "type":      "ir.actions.act_window",
            "name":      _("Add Custom Driver"),
            "res_model": "iot.driver",
            "view_mode": "form",
            "views":     [[False, "form"]],
            "target":    "new",
            "context":   {
                "default_box_id": self.id,
                "default_state":  "draft",
            },
        }

    # ── Callbacks from Pi ─────────────────────────────────────────────────────

    @api.model
    def iot_box_handshake(self, token, version, box_type):
        """Handle handshake requests from an IoT box to establish connection."""
        box = self.search([("token", "=", token)], limit=1)
        if not box:
            return {"status": "error", "message": "Unknown token"}
        was_disconnected = box.state != "connected"
        box.write({"state": "connected", "last_seen": fields.Datetime.now()})
        # If box just came back online, push any pending custom drivers
        if was_disconnected:
            try:
                self.env["iot.driver"].action_push_pending_for_box(box.id)
            except Exception as e:
                logger.warning(f"Auto-push drivers on handshake failed: {e}")
        return {"status": "ok"}

    @api.model
    def iot_box_heartbeat(self, token, devices=None):
        """Handle heartbeat pings from the IoT box to update last seen status."""
        box = self.search([("token", "=", token)], limit=1)
        if not box:
            return {"status": "error"}
        vals = {"last_seen": fields.Datetime.now()}
        if box.state != "connected":
            vals["state"] = "connected"
        box.write(vals)
        if devices and isinstance(devices, list):
            box._sync_devices({device_data["identifier"]: device_data for device_data in devices if "identifier" in device_data})
        return {"status": "ok"}

    @api.model
    def iot_box_device_change(self, token, change=None):
        """Process notifications about device connection state changes."""
        box = self.search([("token", "=", token)], limit=1)
        if not box or not change:
            return {"status": "ok"}
        type      = change.get("type", "")
        device = change.get("device", {})
        ident  = device.get("identifier") or change.get("identifier", "")
        if type == "device_connected" and device:
            box._sync_devices({ident: device})
        elif type == "device_disconnected" and ident:
            box.device_ids.filtered(
                lambda device: device.identifier == ident
            ).write({"state": "disconnected"})
        return {"status": "ok"}

    @api.model
    def iot_box_device_data(self, token, device_identifier, action, data):
        """Process incoming data payload from a specific device."""
        box = self.search([("token", "=", token)], limit=1)
        if not box:
            return {"status": "error", "message": "Unknown token"}
        device = box.device_ids.filtered(lambda d: d.identifier == device_identifier)
        if device:
            device._handle_incoming_data(action, data)
        try:
            self.env["bus.bus"]._sendone(
                f"iot.box.{box.id}", action,
                {"type": action, "device_identifier": device_identifier,
                 "box_id": box.id, "data": data})
        except Exception as e:
            logger.warning(f"Bus push failed: {e}")
        return {"status": "ok"}

    # ── Auto-reconnect cron ───────────────────────────────────────────────────

    @api.model
    def _cron_reconnect_boxes(self):
        """
        Scheduled every 5 minutes via ir.cron.
        Pings known disconnected boxes and updates their state.
        Does NOT call action_connect() — that would push a new token to the Pi
        and could steal it from another database.
        The user must explicitly click Connect to re-establish the link.
        """
        boxes = self.search([("state", "not in", ["connected", "connecting"])])
        for box in boxes:
            if not box.ip_address:
                continue
            try:
                resp = requests.get(
                    f"{box._base_url()}/",
                    timeout=3,
                    headers={"Accept": "application/json"})
                data = resp.json()
                if data.get("type") == "community_iot_box":
                    # Box is reachable but not connected in Cyllo
                    # Update last_seen so user knows it's online, but don't auto-connect
                    if box.state == "disconnected":
                        logger.info(f"IoT Box reachable but not connected: {box.name} ({box.ip_address})")
            except Exception:
                # Box not reachable — mark disconnected if it wasn't already
                if box.state not in ("disconnected", "error"):
                    box.write({"state": "disconnected"})

    @api.model
    def _cron_auto_discover(self):
        """
        Disabled intentionally.

        Auto-discovery and auto-connect is dangerous in multi-database
        environments — it would silently steal the Pi from whichever
        database it was previously connected to.

        Users must connect IoT boxes explicitly via:
          IoT → IoT Boxes → New → enter IP → Connect
          OR use the "Scan for IoT Boxes" button on the list view.
        """
        logger.debug("_cron_auto_discover: auto-discovery is disabled — use manual connect")
        return

    # ── SSH Provisioning ──────────────────────────────────────────────────────

    def action_provision_pi(self, username, password, port=22):
        """Start the automated SSH provisioning process for a Raspberry Pi."""
        self.ensure_one()
        if not self.ip_address:
            raise UserError(_("Please enter the IoT Box IP address before provisioning."))
        self.write({
            "provision_state": "installing",
            "provision_log": _("Starting provisioning connection to %s...") % self.ip_address
        })
        self.env.cr.commit()

        thread = threading.Thread(
            target=self._run_ssh_provision,
            args=(username, password, port),
            daemon=True
        )
        thread.start()
        return self._reload_form()

    def _run_ssh_provision(self, username, password, port):
        """Execute the SSH provisioning script on the Raspberry Pi in a separate thread."""
        with self.pool.cursor() as new_cr:
            self = self.with_env(self.env(cr=new_cr))
            log_output = []

            def log(msg):
                logger.info(f"[IoT Provision {self.ip_address}]: {msg}")
                log_output.append(msg)
                self.write({"provision_log": "\n".join(log_output)})
                self.env.cr.commit()

            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            try:
                log(_("Connecting to %s:%s as user '%s'...") % (self.ip_address, port, username))
                ssh.connect(self.ip_address, port=port, username=username, password=password, timeout=15)
                log(_("SSH Connection established."))

                zip_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "iot_box_os.zip"))
                if os.path.exists(zip_path):
                    log(_("Reading prebuilt agent package (iot_box_os.zip)..."))
                    with open(zip_path, "rb") as f:
                        zip_data = f.read()
                    zip_buffer = io.BytesIO(zip_data)
                else:
                    log(_("Packaging agent source files..."))
                    zip_buffer = io.BytesIO()
                    server_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "iot_box_os"))

                    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                        for root, dirs, files in os.walk(server_path):
                            if "venv" in root or "__pycache__" in root or ".git" in root:
                                continue
                            for file in files:
                                if file.endswith(".pyc"):
                                    continue
                                file_path = os.path.join(root, file)
                                rel_path = os.path.relpath(file_path, server_path)
                                zip_file.write(file_path, rel_path)

                    zip_buffer.seek(0)

                log(_("Uploading agent package to Raspberry Pi..."))
                sftp = ssh.open_sftp()
                remote_zip_path = f"/home/{username}/iot_box_os.zip"
                sftp.putfo(zip_buffer, remote_zip_path)
                sftp.close()
                log(_("Package uploaded to %s.") % remote_zip_path)

                log(_("Extracting package and starting installer (this might take a few minutes)..."))

                stdin, stdout, stderr = ssh.exec_command(f"unzip -o {remote_zip_path} -d /home/{username}/iot_box_os_setup")
                stdout.channel.recv_exit_status()

                setup_cmd = (
                    f"cd /home/{username}/iot_box_os_setup && "
                    f"if [ -d iot_box_os ]; then cd iot_box_os; fi && "
                    f"echo '{password}' | sudo -S bash setup_iot_box.sh"
                )
                stdin, stdout, stderr = ssh.exec_command(setup_cmd)

                for line in stdout:
                    log(line.strip())
                for line in stderr:
                    log(f"ERR: {line.strip()}")

                exit_status = stdout.channel.recv_exit_status()
                log(_("Setup script finished with exit status %s.") % exit_status)

                stdin, stdout, stderr = ssh.exec_command("systemctl is-active iot-server")
                status = stdout.read().decode().strip()

                if status == "active":
                    log(_("SUCCESS: iot-server is active and running!"))
                    self.write({"provision_state": "success"})
                    try:
                        self.action_connect()
                        log(_("IoT Box successfully registered in Cyllo."))
                    except Exception as e:
                        log(_("Warning: Handshake failed after install: %s") % e)
                else:
                    log(_("FAILED: iot-server service is not active (status: %s)") % status)
                    self.write({"provision_state": "failed"})

            except Exception as e:
                log(_("CRITICAL ERROR: %s") % str(e))
                self.write({"provision_state": "failed"})
            finally:
                ssh.close()
                self.env.cr.commit()
