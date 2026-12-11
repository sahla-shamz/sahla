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
Customer Display Driver.
This driver represents the software display served at /display.
It has no physical connection — it just tracks state and
lets actions be called on it from the Cyllo device list.
Actual updates go via WebSocket broadcast in main.py.
"""
import logging
from base_driver import BaseDriver

logger = logging.getLogger("driver.display")


class CustomerDisplayDriver(BaseDriver):
    DRIVER_NAME    = "customer_display"
    DEVICE_TYPE    = "display"
    SUPPORTED_ACTIONS = ["show_welcome", "clear", "status"]

    # Automatically present as connected — it's a software display
    @classmethod
    def discover(cls):
        return [{
            "identifier":      "display_web",
            "name":            "Web Customer Display (/display)",
            "connection_type": "websocket",
        }]

    def connect(self):
        self._connected = True
        logger.info("Customer display ready at /display")

    def action_show_welcome(self, data):
        # The broadcast happens in main.py — here we just confirm
        return {"status": "ok", "message": "Send display_welcome via WebSocket"}

    def action_clear(self, data):
        return {"status": "ok"}

    def action_status(self, data):
        return {"status": "ok", "connected": self._connected,
                "url": "/display", "note": "Open http://[pi-ip]/display in any browser"}


DRIVER_CLASS = CustomerDisplayDriver
