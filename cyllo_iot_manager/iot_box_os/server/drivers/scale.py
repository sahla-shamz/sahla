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
Scale Driver — serial weighing scales.
Supports most serial scales that output weight as ASCII lines.
Common protocols: 9600/N/8/1 (default), some use 2400 or 4800.

To test without Cyllo: GET /debug/scale
"""
import logging, threading, time, re
from base_driver import BaseDriver

try:
    import serial, serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False

logger = logging.getLogger("driver.scale")

# USB vendor IDs known to be scales
SCALE_VIDS = {
    0x0eb8,  # Mettler-Toledo
    0x1a2c,  # OHAUS
    0x067b,  # Prolific (common USB-serial chip)
    0x0922,  # Dymo
    0x0403,  # FTDI (very common USB-serial chip used by many brands)
    0x04d8,  # Microchip / various
}


class ScaleDriver(BaseDriver):
    DRIVER_NAME = "scale"
    DEVICE_TYPE = "scale"
    SUPPORTED_ACTIONS = ["read_weight", "tare", "status"]

    def __init__(self, info):
        super().__init__(info)
        self._port    = info.get("port")
        self._baud    = info.get("baudrate", 9600)
        self._serial  = None
        self._weight  = 0.0
        self._unit    = "kg"
        self._stable  = False
        self._lock    = threading.Lock()

    @classmethod
    def discover(cls):
        if not HAS_SERIAL:
            return []
        devices = []
        try:
            for port in serial.tools.list_ports.comports():
                is_scale = (
                    (port.vid in SCALE_VIDS) or
                    any(kw in (port.description or "").lower()
                        for kw in ["scale", "balance", "weight", "mettler", "ohaus", "dymo"])
                )
                if is_scale:
                    devices.append({
                        "identifier":      f"scale_{port.device.replace('/','_')}",
                        "name":            port.description or f"Scale ({port.device})",
                        "connection_type": "serial",
                        "port":            port.device,
                        "baudrate":        9600,
                    })
                    logger.info(f"Scale found: {port.description} @ {port.device}")
        except Exception as e:
            logger.debug(f"Scale discover: {e}")
        return devices

    def connect(self):
        if not HAS_SERIAL or not self._port:
            self._connected = False
            return
        try:
            self._serial    = serial.Serial(
                self._port, self._baud,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1,
            )
            self._connected = True
            threading.Thread(target=self._read_loop, daemon=True,
                             name=f"scale-{self._port}").start()
            logger.info(f"Scale connected: {self._port} @ {self._baud}bd")
        except Exception as e:
            logger.warning(f"Scale connect {self._port}: {e}")
            self._connected = False

    def disconnect(self):
        self._connected = False
        if self._serial:
            try: self._serial.close()
            except Exception: pass
            self._serial = None

    def _read_loop(self):
        """Continuously read weight lines from scale serial port."""
        while self._connected:
            try:
                if self._serial and self._serial.in_waiting:
                    line = self._serial.readline().decode("ascii", errors="ignore").strip()
                    if line:
                        self._parse_weight(line)
            except serial.SerialException as e:
                # Port disappeared / unplugged — stop loop and mark disconnected
                logger.warning(f"Scale serial error: {e}")
                self._connected = False
                break
            except Exception as e:
                if self._connected:
                    logger.warning(f"Scale read error: {e}")
            time.sleep(0.05)

    def _parse_weight(self, line):
        """
        Parse weight string. Handles real-world formats:
          Mettler-Toledo:  '  1.234 kg ST' / '  1.234 kg US'
          OHAUS prefix:    'G     1234.0'  / 'S +  1.234 KG'
          Sign prefix:     '-0.002 kg ST'  / '+ 1.234 KG'
          EU decimal:      '1,234 kg ST'
          Overload/blank:  silently ignored
        Strategy: scan tokens left-to-right, use first one that is numeric.
        """
        line = line.strip()
        if not line:
            return
        upper = line.upper()
        if upper in ("OL", "----", "EEEE", "HH", "LL"):
            return

        tokens = line.split()
        val  = None
        unit = "kg"

        for i, tok in enumerate(tokens):
            # Try 1: direct (preserves sign: -0.002)
            # Try 2: strip leading alpha prefix (OHAUS 'G 1234', 'S +1.234')
            candidates = [
                tok.replace(",", "."),
                re.sub(r"^[A-Za-z]+", "", tok).replace(",", "."),
            ]
            for clean in candidates:
                clean = clean.strip()
                if not clean or clean in ("+", "-", ".", "+-"):
                    continue
                try:
                    val = float(clean)
                    # Found a number — look ahead for unit
                    for j in range(i + 1, min(i + 3, len(tokens))):
                        candidate = re.sub(r"(st|us|ol)$", "", tokens[j].lower()).strip()
                        if candidate in ("kg", "g", "lb", "lbs", "oz", "t"):
                            unit = "lb" if candidate == "lbs" else candidate
                            break
                    break  # inner for
                except ValueError:
                    continue
            if val is not None:
                break  # outer for

        if val is None:
            return

        stable = "st" in upper
        with self._lock:
            self._weight     = val
            self._unit       = unit
            self._stable     = stable
            self._last_value = f"{val:.3f} {unit}"
    def action_read_weight(self, data):
        # Request immediate reading if scale supports it
        try:
            if self._serial:
                self._serial.write(b"W\r\n")  # standard immediate read command
                time.sleep(0.3)
        except Exception:
            pass
        with self._lock:
            return {
                "status":  "ok",
                "value":   self._weight,
                "unit":    self._unit,
                "stable":  self._stable,
                "display": f"{self._weight:.3f} {self._unit}",
            }

    def action_tare(self, data):
        if not self._serial:
            return {"status": "error", "message": "Not connected"}
        try:
            self._serial.write(b"T\r\n")
            time.sleep(0.5)
            with self._lock:
                self._weight = 0.0
            return {"status": "ok", "message": "Tare sent"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def action_status(self, data):
        with self._lock:
            return {
                "status":    "ok",
                "connected": self._connected,
                "port":      self._port,
                "baudrate":  self._baud,
                "weight":    self._weight,
                "unit":      self._unit,
                "stable":    self._stable,
            }


DRIVER_CLASS = ScaleDriver
