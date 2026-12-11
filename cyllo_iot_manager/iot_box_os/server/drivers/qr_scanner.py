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
QR Code Scanner Driver
=======================
Two sub-drivers:

  qr_usb    — USB 2D imager (keyboard-mode). Handles QR Code, Data Matrix,
               PDF417, Aztec, and all 1D barcodes. Outputs content as
               keystrokes + Enter. Detected via evdev device name containing
               2D/QR/imager keywords, or known 2D scanner model names.
               Emits "barcode_scanned" — Cyllo handles it identically to 1D.

  qr_camera — Pi Camera or USB webcam decoded with OpenCV + pyzbar/zxing.
               Install: sudo apt-get install libzbar0
                        pip install opencv-python-headless pyzbar --break-system-packages
               Captures at 10 fps, decodes all codes in each frame,
               deduplicates same code within 2 seconds.
               Emits "barcode_scanned" — works in all Cyllo modules.

Note on USB 2D scanners vs barcode_scanner.py:
  Both drivers use evdev. barcode_scanner.py uses generic "scanner" keywords.
  qr_usb uses specific 2D/QR keywords and claims the device first because
  "qr_scanner" sorts before "barcode_scanner" alphabetically in pkgutil,
  so device_manager loads qr_usb first and it grabs the device.
  If your 2D scanner is not being detected as QR, check its evdev name with
  `evtest` and add a keyword to QR_KEYWORDS below.
"""
import logging, threading, time, queue, os
from base_driver import BaseDriver

logger = logging.getLogger("driver.qr")

# ── evdev ─────────────────────────────────────────────────────────────────────
try:
    import evdev
    from evdev import InputDevice, ecodes
    HAS_EVDEV = True
except ImportError:
    HAS_EVDEV = False

# ── OpenCV + pyzbar/zxingcpp ──────────────────────────────────────────────────
try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

try:
    from pyzbar.pyzbar import decode as pyzbar_decode
    HAS_PYZBAR = True
except ImportError:
    HAS_PYZBAR = False

try:
    import zxingcpp
    HAS_ZXING = True
except ImportError:
    HAS_ZXING = False

SCANCODE_MAP = {
     2:('1','!'),  3:('2','@'),  4:('3','#'),  5:('4','$'),  6:('5','%'),
     7:('6','^'),  8:('7','&'),  9:('8','*'), 10:('9','('), 11:('0',')'),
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
}
if HAS_EVDEV:
    END_KEYS   = {ecodes.KEY_ENTER, ecodes.KEY_KPENTER}
    SHIFT_KEYS = {ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT}
else:
    END_KEYS = SHIFT_KEYS = set()

# 2D scanner keywords — add your scanner model here if not detected
QR_KEYWORDS = [
    "2d","qr","imager","area imager","2d barcode","2d scanner",
    # Zebra/Motorola 2D
    "ds2208","ds4608","ds9208","ds6878","ds8178","ds3608","ls3578",
    "symbol ds","motorola ds",
    # Honeywell 2D
    "xenon","youjie","hf600","hf800","ms3580","ms7820","3800g","4600g",
    # Datalogic 2D
    "quickscan","gryphon","magellan","powerscan",
    # Other
    "socket scan","opticon opm","newland fm","newland nls",
]
QR_EXCLUDE = ["keyboard","mouse","rfid","nfc","trackpad","gaming","logitech","apple"]


# =============================================================================
#  qr_usb  — USB 2D keyboard-mode scanner
# =============================================================================
class QrUsbDriver(BaseDriver):
    DRIVER_NAME = "qr_usb"
    DEVICE_TYPE = "scanner"   # same as barcode scanner — Cyllo handles identically
    SUPPORTED_ACTIONS = ["last_scan", "status"]

    def __init__(self, info):
        super().__init__(info)
        self._path      = info.get("evdev_path")
        self._dev       = None
        self._queue     = queue.Queue(maxsize=200)
        self._last_scan = None
        self._buf       = []
        self._shift     = False
        self._stop      = threading.Event()
        self._thread    = None

    @classmethod
    def discover(cls):
        if not HAS_EVDEV: return []
        found = []
        try:
            for path in evdev.list_devices():
                try:
                    device = InputDevice(path)
                    if cls._is_qr(device):
                        found.append({
                            "identifier":      f"qr_usb_{path.replace('/','_')}",
                            "name":            f"{device.name} (2D/QR)",
                            "connection_type": "usb_hid",
                            "evdev_path":      path,
                        })
                        logger.info(f"QR/2D USB scanner: {device.name} @ {path}")
                    device.close()
                except Exception: pass
        except Exception as e:
            logger.debug(f"QR USB discover: {e}")
        return found

    @classmethod
    def _is_qr(cls, dev):
        try:
            name = dev.name.lower()
            if any(x in name for x in QR_EXCLUDE): return False
            if not any(x in name for x in QR_KEYWORDS): return False
            caps = dev.capabilities()
            if ecodes.EV_KEY not in caps: return False
            keys = set(caps[ecodes.EV_KEY])
            return {ecodes.KEY_ENTER, ecodes.KEY_A, ecodes.KEY_0}.issubset(keys)
        except Exception:
            return False

    def connect(self):
        if not HAS_EVDEV: self._connected = False; return
        try:
            self._dev = InputDevice(self._path)
            self._stop.clear(); self._shift = False; self._buf = []
            try: self._dev.grab()
            except Exception as e: logger.warning(f"QR USB grab: {e}")
            self._connected = True
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            logger.info(f"QR/2D scanner ready: {self._dev.name}")
        except PermissionError:
            logger.error(f"QR USB permission denied {self._path} — add user to 'input' group")
            self._connected = False
        except Exception as e:
            logger.warning(f"QR USB connect: {e}"); self._connected = False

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
                logger.warning("QR USB scanner unplugged"); self._connected = False; break
            except Exception:
                if not self._stop.is_set(): time.sleep(0.5)

    def _emit(self, content):
        content = content.strip()
        if not content: return
        self._last_scan = self._last_value = content
        try: self._queue.put_nowait(content)
        except queue.Full: self._queue.get_nowait(); self._queue.put_nowait(content)
        logger.info(f"QR scan: {content!r}")
        if self._event_callback:
            self._event_callback({
                "type":"barcode_scanned","device":self.identifier,
                "device_name":self.name,"value":content,"scan_type":"qr_usb",
            })

    def action_last_scan(self, data): return {"status":"ok","value":self._last_scan}
    def action_status(self, data):
        return {"status":"ok","connected":self._connected,
                "evdev":self._path,"last_scan":self._last_scan}


# =============================================================================
#  qr_camera  — Pi Camera / USB webcam with OpenCV + pyzbar
# =============================================================================
class QrCameraDriver(BaseDriver):
    DRIVER_NAME = "qr_camera"
    DEVICE_TYPE = "scanner"
    SUPPORTED_ACTIONS = ["capture", "last_scan", "status"]

    DEDUP_SECS  = 2.0    # suppress same code within this many seconds
    CAPTURE_FPS = 10     # frames per second to decode

    def __init__(self, info):
        super().__init__(info)
        self._idx       = info.get("video_index", 0)
        self._cap       = None
        self._last_scan = None
        self._seen      = {}   # code → last emit timestamp
        self._stop      = threading.Event()
        self._thread    = None

    @classmethod
    def discover(cls):
        if not HAS_CV2:
            logger.debug("QR camera: install opencv-python-headless")
            return []
        if not HAS_PYZBAR and not HAS_ZXING:
            logger.debug("QR camera: install pyzbar (sudo apt install libzbar0 && pip install pyzbar)")
            return []
        found = []
        for i in range(8):
            path = f"/dev/video{i}"
            if not os.path.exists(path): continue
            # Filter out non-capture devices (TV tuners, metadata nodes, etc.)
            # by checking V4L2 capabilities via sysfs before opening with OpenCV
            try:
                # /sys/class/video4linux/videoN/name tells us the device type
                sysfs = f"/sys/class/video4linux/video{i}/name"
                devname = open(sysfs).read().strip().lower() if os.path.exists(sysfs) else ""
                # Skip known non-capture suffixes
                if any(x in devname for x in ["output", "m2m", "codec", "isp", "capture1"]):
                    continue
            except Exception:
                pass
            try:
                cap = cv2.VideoCapture(i, cv2.CAP_V4L2)
                if cap.isOpened():
                    # Check it can actually deliver frames (not just open)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    ret, frame = cap.read()
                    if ret and frame is not None and frame.size > 0:
                        found.append({
                            "identifier":      f"qr_camera_{i}",
                            "name":            f"Camera QR Scanner (video{i})",
                            "connection_type": "camera",
                            "video_index":     i,
                        })
                        logger.info(f"Camera QR decoder: {path}")
                cap.release()
            except Exception as e:
                logger.debug(f"Camera {i} check: {e}")
        return found

    def connect(self):
        if not HAS_CV2 or (not HAS_PYZBAR and not HAS_ZXING):
            self._connected = False; return
        try:
            self._cap = cv2.VideoCapture(self._idx)
            if not self._cap.isOpened():
                raise RuntimeError(f"Cannot open /dev/video{self._idx}")
            self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            self._connected = True; self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            logger.info(f"Camera QR ready: video{self._idx}")
        except Exception as e:
            logger.warning(f"Camera QR connect: {e}"); self._connected = False

    def disconnect(self):
        self._stop.set(); self._connected = False
        cap, self._cap = self._cap, None
        if cap:
            try: cap.release()
            except Exception: pass

    def _loop(self):
        interval = 1.0 / self.CAPTURE_FPS
        while self._connected and not self._stop.is_set():
            try:
                ret, frame = self._cap.read()
                if not ret: time.sleep(interval); continue
                now = time.time()
                for code in self._decode(frame):
                    if now - self._seen.get(code, 0) < self.DEDUP_SECS: continue
                    self._seen[code] = now
                    # Evict stale entries
                    self._seen = {k:v for k,v in self._seen.items()
                                  if now-v < self.DEDUP_SECS*2}
                    self._emit(code)
                time.sleep(interval)
            except Exception:
                if not self._stop.is_set(): time.sleep(1.0)

    def _decode(self, frame):
        codes = []
        try:
            if HAS_PYZBAR:
                for obj in pyzbar_decode(frame):
                    t = obj.data.decode("utf-8","replace").strip()
                    if t: codes.append(t)
            elif HAS_ZXING:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                for obj in zxingcpp.read_barcodes(gray):
                    if obj.text.strip(): codes.append(obj.text.strip())
        except Exception as e:
            logger.debug(f"QR decode: {e}")
        return codes

    def _emit(self, content):
        self._last_scan = self._last_value = content
        logger.info(f"Camera QR: {content!r}")
        if self._event_callback:
            self._event_callback({
                "type":"barcode_scanned","device":self.identifier,
                "device_name":self.name,"value":content,"scan_type":"qr_camera",
            })

    def action_capture(self, data):
        """Manually capture one frame and return all decoded codes."""
        if not self._cap or not self._cap.isOpened():
            return {"status":"error","message":"Camera not open"}
        try:
            ret, frame = self._cap.read()
            if not ret: return {"status":"error","message":"Capture failed"}
            codes = self._decode(frame)
            return {"status":"ok","codes":codes,"count":len(codes)}
        except Exception as e:
            return {"status":"error","message":str(e)}

    def action_last_scan(self, data): return {"status":"ok","value":self._last_scan}
    def action_status(self, data):
        return {"status":"ok","connected":self._connected,"video":self._idx,
                "has_opencv":HAS_CV2,"has_pyzbar":HAS_PYZBAR,"has_zxing":HAS_ZXING,
                "last_scan":self._last_scan}


# =============================================================================
DRIVER_CLASSES = [QrUsbDriver, QrCameraDriver]
DRIVER_CLASS   = QrUsbDriver
