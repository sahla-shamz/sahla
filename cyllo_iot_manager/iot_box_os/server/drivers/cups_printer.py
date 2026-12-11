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
CUPS Printer Driver
Prints to any printer installed in CUPS — inkjet, laser, Canon, HP, etc.
Used for invoices and A4 documents. Does not require ESC/POS.

Auto-discovers all printers registered in CUPS.
No config needed — just add your printer in CUPS, restart iot-server.
"""
import logging
import subprocess
import tempfile
import os
import re
from datetime import datetime
from base_driver import BaseDriver

logger = logging.getLogger("driver.cups_printer")


class CupsPrinterDriver(BaseDriver):
    DRIVER_NAME = "cups_printer"
    DEVICE_TYPE = "printer"
    SUPPORTED_ACTIONS = ["print", "print_invoice", "test_print", "status"]

    def __init__(self, info):
        super().__init__(info)
        self._cups_name = info.get("cups_name", "")

    @classmethod
    def discover(cls):
        """Auto-discover all printers registered in CUPS."""
        devices = []
        try:
            r = subprocess.run(
                ["lpstat", "-p"],
                capture_output=True, text=True, timeout=10
            )
            if r.returncode != 0 and not r.stdout:
                return []
            for line in r.stdout.splitlines():
                # format: "printer NAME is idle." or "printer NAME disabled"
                if line.startswith("printer "):
                    parts = line.split()
                    if len(parts) >= 2:
                        cups_name = parts[1]
                        devices.append({
                            "identifier":      f"cups_{cups_name}",
                            "name":            f"{cups_name} (CUPS)",
                            "connection_type": "cups",
                            "cups_name":       cups_name,
                        })
                        logger.info(f"CUPS printer found: {cups_name}")
        except FileNotFoundError:
            logger.debug("CUPS not installed — skipping")
        except Exception as e:
            logger.warning(f"CUPS discover error: {e}")
        return devices

    def connect(self):
        try:
            process = subprocess.run(
                ["lpstat", "-p", self._cups_name],
                capture_output=True, text=True, timeout=5
            )
            self._connected = (process.returncode == 0)
            if self._connected:
                logger.info(f"CUPS printer ready: {self._cups_name}")
            else:
                logger.warning(f"CUPS printer not found: {self._cups_name}")
        except Exception as e:
            logger.warning(f"CUPS connect check failed: {e}")
            self._connected = False

    def disconnect(self):
        self._connected = False

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _send_file(self, filepath, copies=1, options=None):
        """Send a file to CUPS for printing."""
        cmd = ["lp", "-d", self._cups_name, "-n", str(copies)]
        if options:
            for option_name, option_value in options.items():
                cmd += ["-o", f"{option_name}={option_value}"]
        cmd.append(filepath)
        try:
            process = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if process.returncode == 0:
                job_id = process.stdout.strip()
                logger.info(f"CUPS job sent: {job_id}")
                return {"status": "ok", "job": job_id}
            else:
                logger.error(f"CUPS print failed: {process.stderr}")
                return {"status": "error", "message": process.stderr.strip()}
        except Exception as e:
            logger.error(f"CUPS send_file error: {e}")
            return {"status": "error", "message": str(e)}

    def _print_text(self, text, copies=1):
        """Write text to a temp file and print via CUPS."""
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".txt", delete=False, encoding="utf-8"
            ) as file:
                file.write(text)
                tmp = file.name
            return self._send_file(tmp, copies=copies)
        except Exception as e:
            return {"status": "error", "message": str(e)}
        finally:
            if tmp:
                try: os.unlink(tmp)
                except Exception: pass

    def _print_pdf(self, pdf_data, copies=1):
        """Write PDF bytes to a temp file and print via CUPS."""
        tmp = None
        try:
            # pdf_data may be base64 string or raw bytes
            if isinstance(pdf_data, str):
                import base64
                pdf_bytes = base64.b64decode(pdf_data)
            else:
                pdf_bytes = bytes(pdf_data)

            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as file:
                file.write(pdf_bytes)
                tmp = file.name
            return self._send_file(tmp, copies=copies)
        except Exception as e:
            return {"status": "error", "message": str(e)}
        finally:
            # Always clean up temp file regardless of success or failure
            if tmp:
                try: os.unlink(tmp)
                except Exception: pass

    def _html_to_text(self, html):
        """Strip HTML tags and clean up whitespace for plain text printing."""
        text = re.sub(r'<br\s*/?>', '\n', str(html), flags=re.IGNORECASE)
        text = re.sub(r'<p[^>]*>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</p>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'<hr[^>]*>', '\n' + '-' * 48 + '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'<[^>]+>', '', text)
        text = re.sub(r'&amp;',  '&',  text)
        text = re.sub(r'&lt;',   '<',  text)
        text = re.sub(r'&gt;',   '>',  text)
        text = re.sub(r'&nbsp;', ' ',  text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_print(self, data):
        """
        Generic print. Accepts:
          - data.type = "pdf"  → data.content is base64 PDF
          - data.type = "html" → data.content is HTML string
          - default            → data.content is plain text
        """
        content      = data.get("content", data.get("receipt", ""))
        content_type = data.get("type", "text")
        copies       = int(data.get("copies", 1))

        if content_type == "pdf":
            return self._print_pdf(content, copies=copies)
        elif content_type == "html":
            return self._print_text(self._html_to_text(content) + "\n\n\n", copies=copies)
        else:
            return self._print_text(str(content) + "\n\n\n", copies=copies)

    def action_print_invoice(self, data):
        """
        Print an invoice sent from Cyllo.
        Cyllo sends either:
          - PDF bytes (base64)  → data.pdf   + data.type = "pdf"
          - HTML string         → data.html  + data.type = "html"
        Copies can be set via data.copies (default 1).
        """
        copies = int(data.get("copies", 1))

        # PDF takes priority
        if data.get("pdf") or data.get("type") == "pdf":
            pdf = data.get("pdf") or data.get("content", "")
            if not pdf:
                return {"status": "error", "message": "No PDF data"}
            return self._print_pdf(pdf, copies=copies)

        # HTML fallback
        html = data.get("html") or data.get("content", "")
        if not html:
            return {"status": "error", "message": "No content to print"}

        text = self._html_to_text(str(html))
        return self._print_text(text + "\n\n\n", copies=copies)

    def action_test_print(self, data):
        text = (
            "=" * 48 + "\n"
            "   Community IoT Box — CUPS Test Print\n"
            "=" * 48 + "\n\n"
            f"  Printer : {self._cups_name}\n"
            f"  Driver  : cups_printer\n"
            f"  Time    : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            "  If you can read this, the CUPS\n"
            "  printer is connected and working.\n\n"
            "  You can now print invoices from Cyllo\n"
            "  via IoT → IoT Boxes → Devices.\n\n"
            "=" * 48 + "\n"
        )
        return self._print_text(text)

    def action_status(self, data):
        return {
            "status":    "ok",
            "connected": self._connected,
            "cups_name": self._cups_name,
        }


DRIVER_CLASS = CupsPrinterDriver
