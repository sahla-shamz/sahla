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
ESC/POS Printer Driver.
Supports two transport modes:

  USB   — direct pyusb connection (original mode).
          Auto-discovered by vendor ID / USB printer class.

  Network — raw TCP socket to printer's Ethernet port (port 9100).
            Configured via /home/iotbox/iot_server/printer_network.conf:
              [printer]
              host = 192.168.1.100
              port = 9100
              name = Xprinter XP-Q600
            When this file exists, network mode is used instead of USB.
            To switch back to USB, delete the file and restart iot-server.

Both modes use identical ESC/POS byte building — only the transport differs.
"""
import logging, re, socket, os
from configparser import ConfigParser
from datetime import datetime
from base_driver import BaseDriver

try:
    import usb.core, usb.util
    HAS_USB = True
except ImportError:
    HAS_USB = False

try:
    from PIL import Image as PilImage
    import io, base64
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# PDF→image converters (either works; fitz is faster, pdf2image needs poppler)
try:
    import fitz as _fitz  # PyMuPDF
    HAS_FITZ = True
except ImportError:
    HAS_FITZ = False

try:
    from pdf2image import convert_from_bytes as _pdf2img
    HAS_PDF2IMAGE = True
except ImportError:
    HAS_PDF2IMAGE = False

try:
    from escpos.printer import Usb as EscposUsb
    HAS_ESCPOS = True
except ImportError:
    HAS_ESCPOS = False

logger = logging.getLogger("driver.printer")

# ── Config file path ──────────────────────────────────────────────────────────
_CONF_FILE = os.path.join(os.path.dirname(__file__), "..", "printer_network.conf")

# ── ESC/POS raw byte constants ────────────────────────────────────────────────
ESC  = b'\x1b'
GS   = b'\x1d'
INIT           = ESC + b'@'
CUT_PARTIAL    = GS  + b'V\x01'
ALIGN_LEFT     = ESC + b'a\x00'
FEED_LINE      = b'\n'
OPEN_DRAWER    = ESC + b'\x70\x00\x19\xfa'  # pin 2

# ── Known USB vendor IDs ──────────────────────────────────────────────────────
KNOWN_VENDORS = {
    0x04b8,  # Epson
    0x0519,  # Star Micronics
    0x154f,  # SNBC / Citizen
    0x0483,  # STMicroelectronics (Xprinter XP-Q series)
    0x1659,  # Xprinter branded VID
    0x20d1,  # Rongta / Xprinter shared
    0x1fc9,  # NXP Semiconductors (Printer-80)
    0x0fe6,  # ICS Advent
    0x0416,  # Winbond
    0x1a86,  # QinHeng CH340/CH341
    0x28e9,  # GD32 / Geehy
    0x067b,  # Prolific PL2303
    0x0525,  # NetChip / PLX
    0x0dd4,  # Custom SpA
    0x1d90,  # Posiflex
    0x0a5f,  # Zebra
    0x1504,  # Bixolon
}

KNOWN_VID_PIDS = {
    (0x04b8, 0x0202), (0x04b8, 0x0e15), (0x04b8, 0x0e03),
    (0x04b8, 0x0e1f), (0x04b8, 0x0e20),
    (0x0519, 0x0001), (0x0519, 0x0003),
    (0x0483, 0x5743), (0x0483, 0x070b), (0x0483, 0x5740),
    (0x0483, 0x5720), (0x0483, 0x5760),
    (0x1659, 0x8965), (0x1659, 0x8960),
    (0x20d1, 0x7008), (0x20d1, 0x7009),
    (0x1fc9, 0x2016),
    (0x154f, 0x0517),
    (0x1504, 0x0006),
}

USB_CLASS_PRINTER  = 0x07
CLASS_EXCLUDE_VIDS = {0x1d6b, 0x8087, 0x0bda, 0xffff}


def _load_network_conf():
    """Return (host, port, name) from printer_network.conf, or None if not present."""
    path = os.path.abspath(_CONF_FILE)
    if not os.path.exists(path):
        return None
    try:
        cfg = ConfigParser()
        cfg.read(path)
        host = cfg.get("printer", "host", fallback="").strip()
        port = cfg.getint("printer", "port", fallback=9100)
        name = cfg.get("printer", "name", fallback="Network Printer").strip()
        if host:
            logger.info(f"Network printer config: {host}:{port} ({name})")
            return host, port, name
    except Exception as e:
        logger.warning(f"printer_network.conf parse error: {e}")
    return None


class EscPosPrinterDriver(BaseDriver):
    DRIVER_NAME = "escpos_printer"
    DEVICE_TYPE = "printer"
    SUPPORTED_ACTIONS = ["print", "print_receipt", "print_image",
                         "cash_drawer", "test_print", "status"]

    def __init__(self, info):
        super().__init__(info)
        # Transport mode — set at discover time
        self._mode     = info.get("mode", "usb")   # "usb" or "network"

        # USB fields
        self._vendor   = info.get("vendor_id")
        self._product  = info.get("product_id")
        self._out_ep   = info.get("out_ep")
        self._intf_num = info.get("intf_num", 0)
        self._dev      = None
        self._printer  = None

        # Network fields
        self._net_host = info.get("net_host", "")
        self._net_port = info.get("net_port", 9100)

    # ── Discovery ─────────────────────────────────────────────────────────────

    @classmethod
    def discover(cls):
        devices = []

        # Network printer — always added when config file exists
        net = _load_network_conf()
        if net:
            host, port, name = net
            devices.append({
                "identifier":      f"printer_net_{host.replace('.', '_')}_{port}",
                "name":            f"{name} (Network {host}:{port})",
                "connection_type": "network",
                "mode":            "network",
                "net_host":        host,
                "net_port":        port,
            })

        # USB printers — always scanned regardless of network config
        if not HAS_USB:
            logger.debug("pyusb not installed — skipping USB ESC/POS discovery")
            return devices
        seen = set()
        try:
            for dev in list(usb.core.find(find_all=True) or []):
                vid, pid = dev.idVendor, dev.idProduct
                if (vid, pid) in seen:
                    continue
                if not cls._is_printer(dev):
                    continue
                seen.add((vid, pid))
                ep_info  = cls._find_bulk_endpoints(dev)
                usb_name = cls._get_name(dev, vid, pid)
                devices.append({
                    "identifier":      f"printer_{hex(vid)}_{hex(pid)}",
                    "name":            usb_name,
                    "connection_type": "usb",
                    "mode":            "usb",
                    "vendor_id":       vid,
                    "product_id":      pid,
                    "out_ep":          ep_info["out_ep"],
                    "in_ep":           ep_info["in_ep"],
                    "intf_num":        ep_info["intf_num"],
                })
                logger.info(
                    f"ESC/POS USB printer: {usb_name} ({hex(vid)}:{hex(pid)}) "
                    f"out_ep={hex(ep_info['out_ep']) if ep_info['out_ep'] else 'none'}")
        except Exception as e:
            logger.debug(f"ESC/POS USB discover: {e}")
        return devices

    @classmethod
    def _is_printer(cls, dev):
        vid, pid = dev.idVendor, dev.idProduct
        if vid in KNOWN_VENDORS:       return True
        if (vid, pid) in KNOWN_VID_PIDS: return True
        if vid in CLASS_EXCLUDE_VIDS:  return False
        try:
            for cfg in dev:
                for intf in cfg:
                    if intf.bInterfaceClass == USB_CLASS_PRINTER:
                        return True
        except Exception:
            pass
        return False

    @classmethod
    def _find_bulk_endpoints(cls, dev):
        result = {"out_ep": None, "in_ep": None, "intf_num": 0}
        try:
            for cfg in dev:
                for intf in cfg:
                    out_ep = in_ep = None
                    for ep in intf:
                        direction = usb.util.endpoint_direction(ep.bEndpointAddress)
                        is_bulk   = (ep.bmAttributes & 0x03) == 2
                        if not is_bulk:
                            continue
                        if direction == usb.util.ENDPOINT_OUT and out_ep is None:
                            out_ep = ep.bEndpointAddress
                        elif direction == usb.util.ENDPOINT_IN and in_ep is None:
                            in_ep = ep.bEndpointAddress
                    if out_ep is not None:
                        result["out_ep"]   = out_ep
                        result["in_ep"]    = in_ep
                        result["intf_num"] = intf.bInterfaceNumber
                        return result
        except Exception as e:
            logger.debug(f"Endpoint scan: {e}")
        return result

    @classmethod
    def _get_name(cls, dev, vid, pid):
        try:
            if dev.iProduct:
                n = usb.util.get_string(dev, dev.iProduct)
                if n and n.strip():
                    return n.strip()
        except Exception:
            pass
        brand_map = {
            0x04b8:"Epson", 0x0519:"Star", 0x154f:"SNBC",
            0x0483:"Xprinter", 0x1659:"Xprinter", 0x20d1:"Rongta",
            0x1fc9:"NXP/Printer", 0x1504:"Bixolon", 0x0dd4:"Custom",
            0x1d90:"Posiflex", 0x0a5f:"Zebra",
        }
        return f"{brand_map.get(vid, 'Thermal Printer')} {hex(vid)}:{hex(pid)}"

    # ── Connect / Disconnect ──────────────────────────────────────────────────

    def connect(self):
        if self._mode == "network":
            self._connect_network()
        else:
            self._connect_usb()

    def _connect_network(self):
        """Verify the printer is reachable on TCP port 9100."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(5)
            s.connect((self._net_host, self._net_port))
            s.close()
            self._connected = True
            logger.info(f"Network printer reachable: {self._net_host}:{self._net_port}")
        except Exception as e:
            logger.warning(f"Network printer not reachable ({self._net_host}:{self._net_port}): {e}")
            self._connected = False

    def _connect_usb(self):
        if not HAS_USB:
            logger.warning("pyusb not installed")
            self._connected = False
            return
        try:
            dev = usb.core.find(idVendor=self._vendor, idProduct=self._product)
            if dev is None:
                raise RuntimeError("USB device not found")
            try:
                if dev.is_kernel_driver_active(self._intf_num):
                    dev.detach_kernel_driver(self._intf_num)
            except Exception:
                pass
            dev.set_configuration()
            self._dev       = dev
            self._connected = True
            logger.info(f"ESC/POS USB connected: {self.name} "
                        f"out_ep={hex(self._out_ep) if self._out_ep else 'unknown'}")
            if HAS_ESCPOS:
                try:
                    self._printer = EscposUsb(
                        self._vendor, self._product,
                        timeout=0, out_ep=self._out_ep)
                except Exception as e:
                    logger.debug(f"EscposUsb optional init skipped: {e}")
                    self._printer = None
        except Exception as e:
            logger.warning(f"ESC/POS USB connect failed: {e}")
            if "Access denied" in str(e) or "Permission" in str(e):
                logger.warning(
                    "Fix: sudo usermod -aG plugdev iotbox && "
                    "sudo udevadm trigger && sudo systemctl restart iot-server")
            self._connected = False

    def disconnect(self):
        self._connected = False
        self._dev = None
        try:
            if self._printer:
                self._printer.close()
        except Exception:
            pass
        self._printer = None

    # ── Transport write ───────────────────────────────────────────────────────

    def _raw_write(self, data: bytes) -> bool:
        """Write raw ESC/POS bytes — routes to network or USB."""
        if self._mode == "network":
            return self._net_write(data)
        return self._usb_write(data)

    def _net_write(self, data: bytes) -> bool:
        """Send bytes to printer over TCP port 9100."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(10)
            s.connect((self._net_host, self._net_port))
            s.sendall(data)
            s.close()
            return True
        except Exception as e:
            logger.error(f"Network printer write error: {e}")
            self._connected = False
            return False

    def _usb_write(self, data: bytes) -> bool:
        """Write raw bytes to USB BULK OUT endpoint."""
        if not self._dev or not self._out_ep:
            return False
        try:
            chunk = 64
            for i in range(0, len(data), chunk):
                self._dev.write(self._out_ep, data[i:i+chunk], timeout=5000)
            return True
        except usb.core.USBError as e:
            logger.error(f"USB write error: {e}")
            self._dev = None
            return False

    def _reconnect(self):
        """Re-acquire connection after failure."""
        if self._mode == "network":
            self._connect_network()
            return self._connected
        # USB reconnect
        try:
            dev = usb.core.find(idVendor=self._vendor, idProduct=self._product)
            if dev is None:
                return False
            try:
                if dev.is_kernel_driver_active(self._intf_num):
                    dev.detach_kernel_driver(self._intf_num)
            except Exception:
                pass
            dev.set_configuration()
            self._dev       = dev
            self._connected = True
            logger.info("ESC/POS USB reconnected")
            return True
        except Exception as e:
            logger.warning(f"USB reconnect failed: {e}")
            return False

    # ── ESC/POS job builders ──────────────────────────────────────────────────

    def _build_text_job(self, text: str) -> bytes:
        try:
            encoded = text.encode("utf-8")
        except Exception:
            encoded = text.encode("cp437", errors="replace")
        return INIT + ALIGN_LEFT + encoded + FEED_LINE * 3 + CUT_PARTIAL

    def _strip_markup(self, content: str) -> str:
        text = re.sub(r'<br\s*/?>', '\n', str(content), flags=re.IGNORECASE)
        text = re.sub(r'<hr[^>]*>',  '\n' + '-'*32 + '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'<p[^>]*>',   '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</p>',        '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'<[^>]+>',    '',   text)
        text = re.sub(r'&amp;',  '&', text)
        text = re.sub(r'&lt;',   '<', text)
        text = re.sub(r'&gt;',   '>', text)
        text = re.sub(r'&nbsp;', ' ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

    def _print_raw_job(self, job: bytes) -> dict:
        if not self._connected and not self._reconnect():
            return {"status": "error", "message": "Printer not connected"}
        ok = self._raw_write(job)
        if ok:
            return {"status": "ok"}
        if self._reconnect():
            ok = self._raw_write(job)
            return {"status": "ok"} if ok else {"status": "error", "message": "Write failed"}
        return {"status": "error", "message": "Write failed after reconnect"}

    def _print_text(self, text: str) -> dict:
        return self._print_raw_job(self._build_text_job(text))

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_print(self, data: dict) -> dict:
        content      = data.get("content", data.get("receipt", ""))
        content_type = data.get("type", "text")

        if content_type == "pdf":
            # PDF: rasterize each page and print as ESC/POS raster image
            return self._print_pdf_as_image(content)
        elif content_type == "html":
            return self._print_text(self._strip_markup(content))
        return self._print_text(str(content))

    def _print_pdf_as_image(self, pdf_b64: str) -> dict:
        """Convert a base64 PDF to images and print via ESC/POS raster."""
        if not HAS_PIL:
            return {"status": "error", "message": "Pillow not installed — run: pip install Pillow"}

        try:
            import base64 as _b64
            pdf_bytes = _b64.b64decode(pdf_b64)
        except Exception as e:
            return {"status": "error", "message": f"Bad PDF data: {e}"}

        images = []
        if HAS_FITZ:
            # PyMuPDF path — no external tools needed
            doc = _fitz.open(stream=pdf_bytes, filetype="pdf")
            for page in doc:
                mat  = _fitz.Matrix(2.0, 2.0)   # 2× zoom → ~144 dpi
                pix  = page.get_pixmap(matrix=mat)
                img  = PilImage.frombytes("RGB", [pix.width, pix.height], pix.samples)
                images.append(img)
        elif HAS_PDF2IMAGE:
            images = _pdf2img(pdf_bytes, dpi=150)
        else:
            return {
                "status":  "error",
                "message": "PDF printing requires PyMuPDF or pdf2image.\n"
                           "Install: pip install pymupdf  OR  pip install pdf2image",
            }

        printer_width_px = 576   # 80mm @ 203 dpi
        results = []
        for img in images:
            img = img.convert("RGB")
            if img.width > printer_width_px:
                ratio = printer_width_px / img.width
                img   = img.resize((printer_width_px, int(img.height * ratio)),
                                   PilImage.LANCZOS)
            img_bw = img.convert("1")
            w, h   = img_bw.width, img_bw.height
            header = (b"\x1dv0\x00" +
                      (w // 8).to_bytes(2, "little") +
                      h.to_bytes(2, "little"))
            pixels = img_bw.load()
            raster = bytearray()
            for row in range(h):
                for col in range(0, w, 8):
                    byte = 0
                    for bit in range(8):
                        if col + bit < w and not pixels[col + bit, row]:
                            byte |= (0x80 >> bit)
                    raster.append(byte)
            ok = self._print_raw_job(INIT + header + bytes(raster) + FEED_LINE * 3 + CUT_PARTIAL)
            if not ok:
                return {"status": "error", "message": "ESC/POS write failed during PDF page print"}

        return {"status": "ok", "pages": len(images)}

    def action_print_receipt(self, data: dict) -> dict:
        content = data.get("receipt", data.get("content", ""))
        return self._print_text(self._strip_markup(str(content)))

    def action_cash_drawer(self, data: dict) -> dict:
        if not self._connected and not self._reconnect():
            return {"status": "error", "message": "Printer not connected"}
        ok = self._raw_write(INIT + OPEN_DRAWER)
        return {"status": "ok"} if ok else {"status": "error", "message": "Write failed"}

    def action_test_print(self, data: dict) -> dict:
        if self._mode == "network":
            conn_info = f"  Mode    : Network TCP\n  Host    : {self._net_host}:{self._net_port}\n"
        else:
            conn_info = (
                f"  Mode    : USB\n"
                f"  VID:PID : {hex(self._vendor) if self._vendor else '?'}:"
                f"{hex(self._product) if self._product else '?'}\n"
                f"  OUT EP  : {hex(self._out_ep) if self._out_ep else 'unknown'}\n"
            )
        text = (
            "================================\n"
            "   Community IoT Box\n"
            "   ESC/POS Test Print\n"
            "================================\n\n"
            f"  Printer : {self.name}\n"
            f"{conn_info}"
            f"  Time    : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            "  Printer is working correctly.\n"
            "  Ready to print receipts.\n\n"
            "================================\n"
        )
        return self._print_text(text)

    def action_print_image(self, data: dict) -> dict:
        """Print base64 PNG receipt (Cyllo 18 POS format) as ESC/POS raster."""
        if not HAS_PIL:
            return {"status": "error", "message": "Pillow not installed — run: pip install Pillow"}

        img_b64 = data.get("img_b64", "")
        if not img_b64:
            return {"status": "error", "message": "No image data"}

        try:
            if "," in img_b64:
                img_b64 = img_b64.split(",", 1)[1]
            img_bytes = base64.b64decode(img_b64)
            img = PilImage.open(io.BytesIO(img_bytes)).convert("RGB")

            printer_width_px = 576  # 80mm @ 203dpi
            if img.width > printer_width_px:
                ratio = printer_width_px / img.width
                img   = img.resize((printer_width_px, int(img.height * ratio)), PilImage.LANCZOS)

            img_bw  = img.convert("1")
            w, h    = img_bw.width, img_bw.height
            w_bytes = (w + 7) // 8

            xL, xH = w_bytes & 0xFF, (w_bytes >> 8) & 0xFF
            yL, yH = h & 0xFF, (h >> 8) & 0xFF
            header = GS + b'v0' + bytes([0, xL, xH, yL, yH])

            pixels = img_bw.load()
            raster  = bytearray()
            for y in range(h):
                for bx in range(w_bytes):
                    byte = 0
                    for bit in range(8):
                        x = bx * 8 + bit
                        if x < w and pixels[x, y] == 0:
                            byte |= (0x80 >> bit)
                    raster.append(byte)

            return self._print_raw_job(INIT + header + bytes(raster) + FEED_LINE * 3 + CUT_PARTIAL)

        except Exception as e:
            logger.error(f"Image print error: {e}")
            return {"status": "error", "message": str(e)}

    def action_status(self, data: dict) -> dict:
        status = {
            "status":    "ok",
            "connected": self._connected,
            "mode":      self._mode,
        }
        if self._mode == "network":
            status.update({"host": self._net_host, "port": self._net_port})
        else:
            status.update({
                "has_usb":    HAS_USB,
                "has_escpos": HAS_ESCPOS,
                "vendor":     hex(self._vendor)  if self._vendor  else None,
                "product":    hex(self._product) if self._product else None,
                "out_ep":     hex(self._out_ep)  if self._out_ep  else None,
            })
        return status


DRIVER_CLASS = EscPosPrinterDriver
