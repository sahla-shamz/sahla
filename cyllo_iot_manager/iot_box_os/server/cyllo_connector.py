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
"""HTTP client from Pi to Cyllo — with retry and clear status."""
import logging, requests, time
logger = logging.getLogger("cyllo_connector")


class CylloConnector:
    def __init__(self):
        self._url = self._db = self._token = ""
        self._connected = False
        self._failed_heartbeats = 0
        self._session = requests.Session()

    def connect(self, url, db, token):
        self._url   = url.rstrip("/")
        self._db    = db
        self._token = token

        # Retry handshake up to 3 times with short delays
        for attempt in range(3):
            try:
                self._post("/iot/box/handshake",
                           {"token": token, "version": "18.0", "box_type": "community"}, timeout=15)
                self._connected = True
                self._failed_heartbeats = 0
                logger.info(f"Cyllo connected: {self._url}")
                return {"status": "ok"}
            except Exception as e:
                logger.warning(f"Handshake attempt {attempt+1}/3 failed: {e}")
                if attempt < 2:
                    time.sleep(2)

        self._connected = False
        logger.error(f"Cyllo handshake failed after 3 attempts — saving credentials for heartbeat retry")
        # Keep credentials so heartbeat can reconnect when Cyllo becomes reachable
        return {"status": "error", "message": "Handshake failed — will retry via heartbeat"}

    def disconnect(self):
        self._connected = False
        self._failed_heartbeats = 0
        self._url = self._db = self._token = ""

    def is_connected(self):
        return self._connected

    def send_heartbeat(self, devices):
        if not self._url:
            return False
        try:
            self._post("/iot/box/heartbeat", {"token": self._token, "devices": devices}, timeout=15)
            self._failed_heartbeats = 0
            if not self._connected:
                self._connected = True
                logger.info("Cyllo reconnected via heartbeat")
            return True
        except Exception as e:
            self._failed_heartbeats += 1
            if self._failed_heartbeats >= 3:
                if self._connected:
                    logger.warning(f"Cyllo heartbeat lost connection (3 consecutive failures): {e}")
                self._connected = False
            else:
                logger.debug(f"Cyllo heartbeat failed (attempt {self._failed_heartbeats}/3): {e}")
            return False

    def send_device_data(self, device_identifier, action, data):
        if not self._url:
            return {"status": "error"}
        try:
            return self._post("/iot/box/device_data", {
                "token":             self._token,
                "device_identifier": device_identifier,
                "action":            action,
                "data":              data,
            })
        except Exception as e:
            logger.error(f"send_device_data: {e}")
            return {"status": "error"}

    def notify_device_change(self, change):
        if not self._url:
            return False
        try:
            self._post("/iot/box/device_change", {"token": self._token, "change": change})
            return True
        except Exception as e:
            logger.debug(f"device_change: {e}")
            return False

    def _post(self, path, payload, timeout=15):
        resp = self._session.post(
            f"{self._url}{path}",
            json={"jsonrpc": "2.0", "method": "call", "id": 1, "params": payload},
            headers={"Content-Type": "application/json", "X-IoT-Token": self._token},
            timeout=timeout,
        )
        resp.raise_for_status()
        # Guard against non-JSON responses (e.g. Cyllo returning HTML error page)
        content_type = resp.headers.get("Content-Type", "")
        if "application/json" not in content_type and "text/json" not in content_type:
            # If it's not JSON at all, treat as success (some Cyllo routes return plain text)
            if resp.status_code == 200:
                return {"status": "ok"}
            raise Exception(f"Non-JSON response: {resp.status_code} {resp.text[:100]}")
        try:
            data = resp.json()
        except ValueError:
            raise Exception(f"Invalid JSON response from Cyllo: {resp.text[:100]}")
        # Cyllo JSON-RPC wraps result; also handle direct responses
        if "result" in data:
            result = data["result"]
        elif "error" in data:
            err = data["error"]
            raise Exception(err.get("message") or str(err))
        else:
            result = data
        # Cyllo returns error inside result for some routes
        if isinstance(result, dict) and result.get("status") == "error":
            raise Exception(result.get("message", "Cyllo returned error"))
        return result
