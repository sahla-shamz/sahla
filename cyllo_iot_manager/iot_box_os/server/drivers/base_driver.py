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
"""Base class for all IoT device drivers."""
import logging
logger = logging.getLogger("base_driver")


class BaseDriver:
    DRIVER_NAME = "base"
    DEVICE_TYPE = "unknown"
    SUPPORTED_ACTIONS = []

    def __init__(self, device_info):
        self.identifier      = device_info.get("identifier", "")
        self.name            = device_info.get("name", "Unknown Device")
        self.connection_type = device_info.get("connection_type", "usb")
        self._connected      = False
        self._event_callback = None
        self._last_value     = None

    @classmethod
    def discover(cls):
        return []

    def connect(self):
        self._connected = True

    def disconnect(self):
        self._connected = False

    def set_event_callback(self, cb):
        self._event_callback = cb

    def to_dict(self):
        return {
            "identifier":        self.identifier,
            "name":              self.name,
            "type":              self.DEVICE_TYPE,
            "driver":            self.DRIVER_NAME,
            "connection_type":   self.connection_type,
            "connected":         self._connected,
            "last_value":        str(self._last_value) if self._last_value is not None else None,
            "supported_actions": self.SUPPORTED_ACTIONS,
        }

    def action_status(self, data):
        return {"status": "ok", "connected": self._connected}
