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
Barcode Scanner Driver
USB HID scanners via evdev.
Critical fix: tracks shift key UP (value=0) AND DOWN (value=1)
so _shift_held resets correctly between characters.
"""
import logging, threading, time, queue
from base_driver import BaseDriver

try:
    import evdev
    from evdev import InputDevice, ecodes
    HAS_EVDEV = True
except ImportError:
    HAS_EVDEV = False

logger = logging.getLogger("driver.scanner")

# scancode → (unshifted, shifted)
SCANCODE_MAP = {
    2:('1','!'), 3:('2','@'), 4:('3','#'), 5:('4','$'), 6:('5','%'),
    7:('6','^'), 8:('7','&'), 9:('8','*'), 10:('9','('), 11:('0',')'),
    12:('-','_'), 13:('=','+'),
    16:('q','Q'), 17:('w','W'), 18:('e','E'), 19:('r','R'), 20:('t','T'),
    21:('y','Y'), 22:('u','U'), 23:('i','I'), 24:('o','O'), 25:('p','P'),
    26:('[','{'), 27:(']','}'),
    30:('a','A'), 31:('s','S'), 32:('d','D'), 33:('f','F'), 34:('g','G'),
    35:('h','H'), 36:('j','J'), 37:('k','K'), 38:('l','L'), 39:(';',':'),
    40:("'",'"'), 41:('`','~'), 43:('\\','|'),
    44:('z','Z'), 45:('x','X'), 46:('c','C'), 47:('v','V'), 48:('b','B'),
    49:('n','N'), 50:('m','M'), 51:(',','<'), 52:('.', '>'), 53:('/','?'),
    57:(' ',' '),
    # numpad
    71:('7','7'), 72:('8','8'), 73:('9','9'), 74:('-','-'),
    75:('4','4'), 76:('5','5'), 77:('6','6'), 78:('+','+'),
    79:('1','1'), 80:('2','2'), 81:('3','3'), 82:('0','0'), 83:('.', '.'),
}

if HAS_EVDEV:
    END_KEYS   = {ecodes.KEY_ENTER, ecodes.KEY_KPENTER}
    SHIFT_KEYS = {ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT}
else:
    END_KEYS = SHIFT_KEYS = set()


class BarcodeScannerDriver(BaseDriver):
    DRIVER_NAME = "barcode_scanner"
    DEVICE_TYPE = "scanner"
    SUPPORTED_ACTIONS = ["read", "last_scan", "status"]

    def __init__(self, device_info):
        super().__init__(device_info)
        self._evdev_path  = device_info.get("evdev_path")
        self._input_dev   = None
        self._scan_queue  = queue.Queue(maxsize=200)
        self._last_scan   = None
        self._read_thread = None
        self._current     = []
        self._shift_held  = False
        self._stop        = threading.Event()

    @classmethod
    def discover(cls):
        if not HAS_EVDEV: return []
        result = []
        try:
            for path in evdev.list_devices():
                try:
                    dev = InputDevice(path)
                    if cls._is_scanner(dev):
                        result.append({
                            "identifier":      f"scanner_{path.replace('/','_')}",
                            "name":            dev.name,
                            "connection_type": "usb_hid",
                            "evdev_path":      path,
                        })
                        logger.info(f"Scanner found: {dev.name} @ {path}")
                    dev.close()
                except Exception as e:
                    logger.debug(f"evdev {path}: {e}")
        except Exception as e:
            logger.error(f"Discovery: {e}")
        return result

    @classmethod
    def _is_scanner(cls, dev):
        try:
            caps = dev.capabilities()
            if ecodes.EV_KEY not in caps: return False
            keys = set(caps[ecodes.EV_KEY])
            if not {ecodes.KEY_ENTER, ecodes.KEY_A, ecodes.KEY_0}.issubset(keys):
                return False
            name = dev.name.lower()
            scanner_kw = ["barcode","scanner","honeywell","zebra","symbol",
                          "datalogic","handheld","hand held","newland","opticon",
                          "cognex","metrologic","hid pps","usb keyboard laser"]
            if any(k in name for k in scanner_kw): return True
            exclude_kw = ["keyboard","mouse","trackpad","gaming","mechanical",
                          "power button","volume","apple","logitech"]
            if any(k in name for k in exclude_kw): return False
            has_fn = any(k in keys for k in [ecodes.KEY_F1, ecodes.KEY_LEFTMETA,
                                              ecodes.KEY_CAPSLOCK])
            return not has_fn or len(keys) < 80
        except Exception:
            return False

    def connect(self):
        if not HAS_EVDEV:
            self._connected = False
            return
        try:
            self._input_dev  = InputDevice(self._evdev_path)
            self._stop.clear()
            self._shift_held = False
            self._current    = []
            try:
                self._input_dev.grab()
                logger.info(f"Scanner grabbed: {self._evdev_path}")
            except Exception as e:
                logger.warning(f"Grab failed (reading anyway): {e}")
            self._connected  = True
            self._read_thread = threading.Thread(
                target=self._loop, daemon=True, name=f"scanner-{self._evdev_path}")
            self._read_thread.start()
            logger.info(f"Scanner ready: {self._input_dev.name}")
        except PermissionError:
            logger.error(f"Permission denied {self._evdev_path}\n"
                         f"Fix: sudo usermod -aG input iotbox && sudo systemctl restart iot-server")
            self._connected = False
        except Exception as e:
            logger.warning(f"Scanner connect: {e}")
            self._connected = False

    def disconnect(self):
        self._stop.set()
        self._connected = False
        if self._input_dev:
            try: self._input_dev.ungrab()
            except Exception: pass
            try: self._input_dev.close()
            except Exception: pass
            self._input_dev = None

    def _loop(self):
        logger.info(f"Scanner loop started: {self._evdev_path}")
        while self._connected and not self._stop.is_set():
            try:
                for event in self._input_dev.read_loop():
                    if self._stop.is_set(): break
                    if event.type != ecodes.EV_KEY: continue

                    code  = event.code
                    value = event.value  # 1=down, 0=up, 2=repeat

                    # ── Shift: update on BOTH down AND up ──────────────────────
                    if code in SHIFT_KEYS:
                        self._shift_held = (value == 1)
                        continue

                    # ── Only act on key-down for characters ───────────────────
                    if value != 1: continue

                    # ── End of barcode (Enter) ────────────────────────────────
                    if code in END_KEYS:
                        if self._current:
                            barcode = "".join(self._current)
                            self._current    = []
                            self._shift_held = False  # safety reset
                            self._emit_barcode(barcode)
                        continue

                    # ── Map to character ──────────────────────────────────────
                    pair = SCANCODE_MAP.get(code)
                    if pair:
                        ch = pair[1] if self._shift_held else pair[0]
                        self._current.append(ch)
                        logger.debug(f"code={code} shift={self._shift_held} → '{ch}'")
                    else:
                        logger.debug(f"Unmapped code: {code}")

            except OSError as e:
                logger.warning(f"Scanner unplugged: {e}")
                self._connected = False
                break
            except Exception as e:
                if not self._stop.is_set():
                    logger.debug(f"Scanner loop error: {e}")
                    time.sleep(0.5)
        logger.info(f"Scanner loop ended: {self._evdev_path}")

    def _emit_barcode(self, barcode):
        self._last_scan  = barcode
        self._last_value = barcode
        try:
            self._scan_queue.put_nowait(barcode)
        except queue.Full:
            self._scan_queue.get_nowait()
            self._scan_queue.put_nowait(barcode)
        logger.info(f"Barcode: {barcode!r}")
        if self._event_callback:
            self._event_callback({
                "type":        "barcode_scanned",
                "device":      self.identifier,
                "device_name": self.name,
                "value":       barcode,
            })

    def action_read(self, data):
        try:
            v = self._scan_queue.get(timeout=data.get("timeout", 10))
            return {"status": "ok", "value": v}
        except queue.Empty:
            return {"status": "timeout", "value": None}

    def action_last_scan(self, data):
        return {"status": "ok", "value": self._last_scan}

    def action_status(self, data):
        return {"status": "ok", "connected": self._connected,
                "evdev": self._evdev_path, "last_scan": self._last_scan,
                "shift": self._shift_held, "buffer": "".join(self._current)}


DRIVER_CLASS = BarcodeScannerDriver
