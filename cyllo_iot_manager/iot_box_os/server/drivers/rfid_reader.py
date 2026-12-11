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
RFID Reader Driver
==================
Three sub-drivers loaded automatically depending on hardware present:

  rfid_hid    — USB HID keyboard-mode readers (most common, cheapest).
                Cheap EM4100/125kHz readers, most readers sold as "USB RFID".
                Appear as a keyboard, output tag ID as keystrokes + Enter.
                Detected via evdev: name contains rfid/nfc/proximity keywords,
                or very small key set (≤35 keys, no F-keys = not a real keyboard).

  rfid_pcsc   — ACR122U, ACR1252U, HID Omnikey, Identiv, any PC-SC reader.
                ISO 14443A/B (Mifare, NTAG, DESFire) and ISO 15693.
                Requires: sudo apt-get install pcscd libpcsclite-dev
                          sudo systemctl enable --now pcscd
                          pip install pyscard --break-system-packages
                Reads UID as uppercase hex string, optionally reads NDEF text.

  rfid_serial — Readers on RS232 or USB-to-serial adapters (CH340, CP2102,
                FTDI). Output tag ID as ASCII line on /dev/ttyUSB* or ttyACM*.
                Auto-detects baud rate.

All three emit:
  { type: "rfid_scanned", device, device_name, value: "<tag_id>", tag_type }

iot_service.js handles rfid_scanned and injects into Cyllo the same way as
barcode_scanned, so RFID tags work in all modules without extra config.
"""
import logging, threading, time, queue, re
from base_driver import BaseDriver

logger = logging.getLogger("driver.rfid")

# ── evdev ─────────────────────────────────────────────────────────────────────
try:
    import evdev
    from evdev import InputDevice, ecodes
    HAS_EVDEV = True
except ImportError:
    HAS_EVDEV = False

# ── pyscard (PC-SC) ───────────────────────────────────────────────────────────
try:
    from smartcard.System import readers as pcsc_readers
    HAS_PCSC = True
except ImportError:
    HAS_PCSC = False

# ── pyserial ──────────────────────────────────────────────────────────────────
try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False

# Shared scancode map
SCANCODE_MAP = {
     2:('1','!'),  3:('2','@'),  4:('3','#'),  5:('4','$'),  6:('5','%'),
     7:('6','^'),  8:('7','&'),  9:('8','*'), 10:('9','('), 11:('0',')'),
    12:('-','_'), 13:('=','+'),
    16:('q','Q'), 17:('w','W'), 18:('e','E'), 19:('r','R'), 20:('t','T'),
    21:('y','Y'), 22:('u','U'), 23:('i','I'), 24:('o','O'), 25:('p','P'),
    30:('a','A'), 31:('s','S'), 32:('d','D'), 33:('f','F'), 34:('g','G'),
    35:('h','H'), 36:('j','J'), 37:('k','K'), 38:('l','L'),
    39:(';',':'), 40:("'",'"'), 41:('`','~'), 43:('\\','|'),
    44:('z','Z'), 45:('x','X'), 46:('c','C'), 47:('v','V'), 48:('b','B'),
    49:('n','N'), 50:('m','M'), 51:(',','<'), 52:('.', '>'), 53:('/','?'),
    57:(' ',' '),
    # Numpad digits
    71:('7','7'), 72:('8','8'), 73:('9','9'),
    75:('4','4'), 76:('5','5'), 77:('6','6'),
    79:('1','1'), 80:('2','2'), 81:('3','3'), 82:('0','0'),
}
if HAS_EVDEV:
    END_KEYS   = {ecodes.KEY_ENTER, ecodes.KEY_KPENTER}
    SHIFT_KEYS = {ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT}
else:
    END_KEYS = SHIFT_KEYS = set()

RFID_KEYWORDS = [
    "rfid","nfc","mifare","hid card","card reader","125khz",
    "13.56","em4100","proximity","contactless","rf card","access control",
    "sycreader","syc id","id&ic","id &ic","usb reader","rfid reader",
]
RFID_EXCLUDE  = ["barcode","scanner","keyboard","mouse","trackpad","gaming","logitech","apple"]

# USB VID/PID of common USB-serial adapters used in serial RFID readers
SERIAL_ADAPTERS = {
    (0x1A86,0x7523),(0x1A86,0x5523),  # CH340 / CH341
    (0x10C4,0xEA60),                  # CP210x
    (0x0403,0x6001),(0x0403,0x6015),  # FTDI
    (0x067B,0x2303),                  # Prolific PL2303
}
SERIAL_BAUDS = [9600, 19200, 38400, 115200]


# =============================================================================
#  rfid_hid  — USB HID keyboard-mode reader
# =============================================================================
class RfidHidDriver(BaseDriver):
    DRIVER_NAME = "rfid_hid"
    DEVICE_TYPE = "rfid"
    SUPPORTED_ACTIONS = ["last_scan", "status"]

    def __init__(self, info):
        super().__init__(info)
        self._path       = info.get("evdev_path")
        self._dev        = None
        self._queue      = queue.Queue(maxsize=100)
        self._last_scan  = None
        self._buf        = []
        self._shift      = False
        self._stop       = threading.Event()
        self._thread     = None

    @classmethod
    def discover(cls):
        if not HAS_EVDEV: return []
        found = []
        try:
            for path in evdev.list_devices():
                try:
                    device = InputDevice(path)
                    if cls._is_rfid(device):
                        found.append({
                            "identifier":      f"rfid_hid_{path.replace('/','_')}",
                            "name":            device.name,
                            "connection_type": "usb_hid",
                            "evdev_path":      path,
                        })
                        logger.info(f"RFID HID: {device.name} @ {path}")
                    device.close()
                except Exception: pass
        except Exception as e:
            logger.debug(f"RFID HID discover: {e}")
        return found

    @classmethod
    def _is_rfid(cls, dev):
        try:
            name = dev.name.lower()
            if any(x in name for x in RFID_EXCLUDE): return False
            caps = dev.capabilities()
            if ecodes.EV_KEY not in caps: return False
            keys = set(caps[ecodes.EV_KEY])
            if ecodes.KEY_ENTER not in keys: return False
            # Explicit RFID keyword → accept
            if any(x in name for x in RFID_KEYWORDS): return True
            # Heuristic: very small key set with no F-keys = keyboard-emulating reader
            fn = {ecodes.KEY_F1, ecodes.KEY_F2, ecodes.KEY_LEFTMETA,
                  ecodes.KEY_CAPSLOCK, ecodes.KEY_TAB}
            return len(keys) <= 50 and not any(k in keys for k in fn)
        except Exception:
            return False

    def connect(self):
        if not HAS_EVDEV: self._connected = False; return
        try:
            self._dev = InputDevice(self._path)
            self._stop.clear()
            self._shift = False; self._buf = []
            try: self._dev.grab()
            except Exception as e: logger.warning(f"RFID HID grab: {e}")
            self._connected = True
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            logger.info(f"RFID HID ready: {self._dev.name}")
        except PermissionError:
            logger.error(f"RFID HID permission denied {self._path} — add user to 'input' group")
            self._connected = False
        except Exception as e:
            logger.warning(f"RFID HID connect: {e}"); self._connected = False

    def disconnect(self):
        self._stop.set(); self._connected = False
        if self._dev:
            try: self._dev.ungrab()
            except Exception: pass
            try: self._dev.close()
            except Exception: pass
            self._dev = None

    def _loop(self):
        while self._connected and not self._stop.is_set():
            try:
                for ev in self._dev.read_loop():
                    if self._stop.is_set(): break
                    if ev.type != ecodes.EV_KEY: continue
                    if ev.code in SHIFT_KEYS:
                        self._shift = (ev.value == 1); continue
                    if ev.value != 1: continue
                    if ev.code in END_KEYS:
                        if self._buf:
                            self._emit("".join(self._buf))
                            self._buf = []; self._shift = False
                        continue
                    pair = SCANCODE_MAP.get(ev.code)
                    if pair: self._buf.append(pair[1] if self._shift else pair[0])
            except OSError:
                logger.warning("RFID HID unplugged"); self._connected = False; break
            except Exception as e:
                if not self._stop.is_set(): time.sleep(0.5)

    def _emit(self, tag_id):
        tag_id = tag_id.strip()
        if not tag_id: return
        self._last_scan = self._last_value = tag_id
        try: self._queue.put_nowait(tag_id)
        except queue.Full: self._queue.get_nowait(); self._queue.put_nowait(tag_id)
        logger.info(f"RFID HID tag: {tag_id!r}")
        if self._event_callback:
            self._event_callback({
                "type":"rfid_scanned","device":self.identifier,
                "device_name":self.name,"value":tag_id,"tag_type":"hid",
            })

    def action_last_scan(self, data): return {"status":"ok","value":self._last_scan}
    def action_status(self, data):
        return {"status":"ok","connected":self._connected,
                "evdev":self._path,"last_scan":self._last_scan}


# =============================================================================
#  rfid_pcsc  — ACR122U and any PC-SC / NFC reader
# =============================================================================
class RfidPcscDriver(BaseDriver):
    DRIVER_NAME = "rfid_pcsc"
    DEVICE_TYPE = "rfid"
    SUPPORTED_ACTIONS = ["last_scan", "read_uid", "read_ndef", "status"]

    # APDU: GET DATA - returns UID of ISO 14443A card
    GET_UID = [0xFF, 0xCA, 0x00, 0x00, 0x00]

    def __init__(self, info):
        super().__init__(info)
        self._reader_name = info.get("reader_name","")
        self._reader      = None
        self._last_scan   = None
        self._last_uid    = None
        self._stop        = threading.Event()
        self._thread      = None

    @classmethod
    def discover(cls):
        if not HAS_PCSC: return []
        found = []
        try:
            for read in pcsc_readers():
                safe = re.sub(r"[^a-zA-Z0-9]","_",str(read))
                found.append({
                    "identifier":      f"rfid_pcsc_{safe}",
                    "name":            str(read),
                    "connection_type": "pcsc",
                    "reader_name":     str(read),
                })
                logger.info(f"PC-SC reader: {r}")
        except Exception as e:
            logger.debug(f"PC-SC discover: {e}")
        return found

    def connect(self):
        if not HAS_PCSC: self._connected = False; return
        try:
            for r in pcsc_readers():
                if str(r) == self._reader_name:
                    self._reader = r; self._connected = True
                    self._stop.clear()
                    self._thread = threading.Thread(target=self._poll, daemon=True)
                    self._thread.start()
                    logger.info(f"PC-SC connected: {self._reader_name}")
                    return
            logger.warning(f"PC-SC reader not found: {self._reader_name}")
            self._connected = False
        except Exception as e:
            logger.warning(f"PC-SC connect: {e}"); self._connected = False

    def disconnect(self):
        self._stop.set(); self._connected = False

    def _poll(self):
        last_uid = None
        while self._connected and not self._stop.is_set():
            conn = None
            try:
                conn = self._reader.createConnection()
                conn.connect()
                uid = self._get_uid(conn)
                if uid and uid != last_uid:
                    last_uid = uid
                    self._emit(uid)
                elif not uid:
                    last_uid = None  # card removed → reset so next card triggers
            except Exception:
                last_uid = None
            finally:
                if conn is not None:
                    try: conn.disconnect()
                    except Exception: pass
            time.sleep(0.25)

    def _get_uid(self, conn):
        try:
            data, sw1, sw2 = conn.transmit(self.GET_UID)
            if sw1 == 0x90:
                return "".join(f"{b:02X}" for b in data)
        except Exception: pass
        return None

    def _read_ndef(self, conn):
        """Read NDEF text record from NTAG/Mifare Ultralight."""
        try:
            # Select NDEF application
            _, sw1, _ = conn.transmit([0x00,0xA4,0x04,0x00,0x07,
                                        0xD2,0x76,0x00,0x00,0x85,0x01,0x01,0x00])
            if sw1 != 0x90: return None
            # Read file length
            data, sw1, _ = conn.transmit([0x00,0xB0,0x00,0x00,0x02])
            if sw1 != 0x90 or len(data) < 2: return None
            length = (data[0] << 8) | data[1]
            if length == 0: return None
            # Read content
            data, sw1, _ = conn.transmit([0x00,0xB0,0x00,0x02,min(length,0xF0)])
            if sw1 != 0x90: return None
            # Parse NDEF text record: [0x03, len, 0xD1, 0x01, plen, 0x54, lang_len, ...]
            if len(data) > 7 and data[0]==0x03 and data[2]==0xD1 and data[5]==0x54:
                lang_len = data[6] & 0x3F
                return bytes(data[7+lang_len:]).decode("utf-8","replace")
        except Exception: pass
        return None

    def _emit(self, uid):
        self._last_scan = self._last_uid = self._last_value = uid
        logger.info(f"RFID PC-SC tag: {uid!r}")
        if self._event_callback:
            self._event_callback({
                "type":"rfid_scanned","device":self.identifier,
                "device_name":self.name,"value":uid,"tag_type":"pcsc",
            })

    def action_read_uid(self, data):
        if not self._reader: return {"status":"error","message":"PC-SC not available"}
        try:
            conn = self._reader.createConnection(); conn.connect()
            uid  = self._get_uid(conn); conn.disconnect()
            return {"status":"ok","uid":uid,"value":uid} if uid \
                   else {"status":"error","message":"No card / could not read UID"}
        except Exception as e: return {"status":"error","message":str(e)}

    def action_read_ndef(self, data):
        if not self._reader: return {"status":"error","message":"PC-SC not available"}
        try:
            conn = self._reader.createConnection(); conn.connect()
            uid  = self._get_uid(conn)
            ndef = self._read_ndef(conn)
            conn.disconnect()
            return {"status":"ok","uid":uid,"ndef":ndef}
        except Exception as e: return {"status":"error","message":str(e)}

    def action_last_scan(self, data): return {"status":"ok","value":self._last_scan}
    def action_status(self, data):
        return {"status":"ok","connected":self._connected,
                "reader":self._reader_name,"last_uid":self._last_uid,"has_pcsc":HAS_PCSC}


# =============================================================================
#  rfid_serial  — RS232 / USB-to-serial reader
# =============================================================================
class RfidSerialDriver(BaseDriver):
    DRIVER_NAME = "rfid_serial"
    DEVICE_TYPE = "rfid"
    SUPPORTED_ACTIONS = ["last_scan", "status"]

    def __init__(self, info):
        super().__init__(info)
        self._port      = info.get("port","")
        self._baud      = info.get("baud", 9600)
        self._serial    = None
        self._last_scan = None
        self._stop      = threading.Event()
        self._thread    = None

    @classmethod
    def discover(cls):
        if not HAS_SERIAL: return []
        found = []
        try:
            for p in serial.tools.list_ports.comports():
                if p.vid is None: continue
                if (p.vid, p.pid) in SERIAL_ADAPTERS:
                    baud = cls._probe_baud(p.device)
                    found.append({
                        "identifier":      f"rfid_serial_{p.device.replace('/','_')}",
                        "name":            f"RFID Serial ({p.device})",
                        "connection_type": "serial",
                        "port":            p.device,
                        "baud":            baud,
                    })
                    logger.info(f"RFID serial: {p.device} @ {baud}")
        except Exception as e:
            logger.debug(f"RFID serial discover: {e}")
        return found

    @classmethod
    def _probe_baud(cls, port):
        for b in SERIAL_BAUDS:
            try:
                s = serial.Serial(port, b, timeout=0.3)
                data = s.read(4); s.close()
                if data: return b
            except Exception: pass
        return 9600

    def connect(self):
        if not HAS_SERIAL: self._connected = False; return
        try:
            self._serial = serial.Serial(self._port, self._baud, timeout=1)
            self._connected = True; self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            logger.info(f"RFID serial ready: {self._port} @ {self._baud}")
        except Exception as e:
            logger.warning(f"RFID serial connect: {e}"); self._connected = False

    def disconnect(self):
        self._stop.set(); self._connected = False
        try:
            if self._serial and self._serial.is_open: self._serial.close()
        except Exception: pass

    def _loop(self):
        buf = b""
        while self._connected and not self._stop.is_set():
            try:
                byte = self._serial.read(1)
                if not byte: continue
                if byte in (b"\r", b"\n"):
                    if buf:
                        tag = buf.decode("ascii","ignore").strip()
                        if tag: self._emit(tag)
                    buf = b""
                else:
                    buf = (buf + byte)[-64:]
            except serial.SerialException:
                logger.warning(f"RFID serial disconnected: {self._port}")
                self._connected = False; break
            except Exception:
                if not self._stop.is_set(): time.sleep(0.5)

    def _emit(self, tag_id):
        self._last_scan = self._last_value = tag_id
        logger.info(f"RFID serial tag: {tag_id!r}")
        if self._event_callback:
            self._event_callback({
                "type":"rfid_scanned","device":self.identifier,
                "device_name":self.name,"value":tag_id,"tag_type":"serial",
            })

    def action_last_scan(self, data): return {"status":"ok","value":self._last_scan}
    def action_status(self, data):
        return {"status":"ok","connected":self._connected,
                "port":self._port,"baud":self._baud,"last_scan":self._last_scan}


# =============================================================================
DRIVER_CLASSES = [RfidHidDriver, RfidPcscDriver, RfidSerialDriver]
