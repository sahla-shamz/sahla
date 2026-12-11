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
#!/usr/bin/env python3
"""
Community IoT Box Server v18.0
"""
import os, sys, json, logging, threading, time, socket, subprocess
import requests
from pathlib import Path

from flask import Flask, request, jsonify, Response, send_from_directory
from flask_cors import CORS
from flask_sock import Sock

BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR / "drivers"))

from device_manager import DeviceManager
from cyllo_connector import CylloConnector

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("/tmp/iot_server.log"),
    ],
)
logger = logging.getLogger("iot_server")

# ── Flask app ─────────────────────────────────────────────────────────────────
STATIC_DIR = BASE_DIR / "static"
app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="")
CORS(app, origins="*")
sock = Sock(app)

device_manager = DeviceManager()
cyllo_connector = CylloConnector()
ws_clients     = set()
ws_lock        = threading.Lock()
config         = {}
CONFIG_FILE    = BASE_DIR / "config.json"

# ── Config ────────────────────────────────────────────────────────────────────
def load_config():
    """Execute load_config functionality."""
    global config
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            config = json.load(f)
    else:
        config = {"cyllo_url": "", "cyllo_db": "", "token": "",
                  "name": socket.gethostname(), "identifier": _get_id()}
        _save_config()

def _save_config():
    """Execute _save_config functionality."""
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2)

def _get_id():
    """Execute _get_id functionality."""
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("Serial"):
                return line.split(":")[1].strip()
    except Exception:
        pass
    return socket.gethostname()

# ── Central event handler ─────────────────────────────────────────────────────
def on_device_event(event):
    """All driver events → WebSocket broadcast + Cyllo push."""
    _broadcast(event)
    event_type = event.get("type", "")

    if event_type in ("barcode_scanned", "rfid_scanned"):
        def _push(evt=event, action=t):
            """Execute _push functionality."""
            try:
                cyllo_connector.send_device_data(
                    evt.get("device", ""), action,
                    {"value": evt.get("value", "")})
            except Exception as e:
                logger.debug(f"{action} push to Cyllo failed: {e}")
        threading.Thread(target=_push, daemon=True).start()

    elif event_type == "weight_reading":
        def _push_weight(evt=event):
            """Execute _push_weight functionality."""
            try:
                cyllo_connector.send_device_data(
                    evt.get("device", ""), "weight_reading",
                    {"value": evt.get("value", 0), "unit": evt.get("unit", "kg"),
                     "display": evt.get("display", "")})
            except Exception as e:
                logger.debug(f"Weight push to Cyllo failed: {e}")
        threading.Thread(target=_push_weight, daemon=True).start()

    elif event_type in ("device_connected", "device_disconnected"):
        if cyllo_connector.is_connected():
            cyllo_connector.notify_device_change(event)

def _broadcast(data):
    """Execute _broadcast functionality."""
    msg  = json.dumps(data)
    dead = set()
    with ws_lock:
        clients = set(ws_clients)
    for ws in clients:
        try:
            ws.send(msg)
        except Exception:
            dead.add(ws)
    if dead:
        with ws_lock:
            ws_clients.difference_update(dead)

# ── hw_proxy helpers ──────────────────────────────────────────────────────────
def _ok(data=None):
    """Execute _ok functionality."""
    return jsonify({"jsonrpc": "2.0", "id": 1,
                    "result": data if data is not None else True})

def _body():
    """Execute _body functionality."""
    try:
        body = request.get_json(force=True, silent=True) or {}
        return body.get("params", body)
    except Exception:
        return {}

def _get_escpos_printer():
    """Return ESC/POS printer identifier. Prefers network over USB when both present."""
    network_ident = None
    usb_ident     = None
    with device_manager._lock:
        for ident, dev in device_manager._devices.items():
            if dev.DEVICE_TYPE == "printer" and dev.DRIVER_NAME == "escpos_printer":
                if getattr(dev, "_mode", "usb") == "network":
                    network_ident = ident
                else:
                    usb_ident = ident
    return network_ident or usb_ident

def _get_cups_printer():
    """Execute _get_cups_printer functionality."""
    with device_manager._lock:
        for ident, dev in device_manager._devices.items():
            if dev.DEVICE_TYPE == "printer" and dev.DRIVER_NAME == "cups_printer":
                return ident
    return None

def _get_any_printer():
    """CUPS preferred for general printing, ESC/POS fallback."""
    return _get_cups_printer() or _get_escpos_printer()

# =============================================================================
#  /hw_proxy/ — Cyllo POS compatibility layer
# =============================================================================

@app.route("/hw_proxy/hello", methods=["GET", "POST"])
def hw_hello():
    """Execute hw_hello functionality."""
    return _ok({"status": "ok", "drivers": {}})

@app.route("/hw_proxy/handshaking", methods=["GET", "POST"])
@app.route("/hw_proxy/handshake",   methods=["GET", "POST"])
def hw_handshake():
    """Execute hw_handshake functionality."""
    return _ok({"version": "18.0", "type": "community_iot"})

@app.route("/hw_proxy/status_json", methods=["GET", "POST"])
def hw_status():
    """Execute hw_status functionality."""
    drivers = {dev.DEVICE_TYPE: {"status": "connected" if dev._connected else "disconnected",
                                  "name": dev.name}
               for dev in device_manager._devices.values()}
    return _ok({"status": "connected", "drivers": drivers})

@app.route("/hw_proxy/customer_facing_display", methods=["GET", "POST"])
def hw_customer_display():
    """Execute hw_customer_display functionality."""
    html = _body().get("html", "")
    _broadcast({"type": "display_html", "data": {"html": html}})
    return _ok()

@app.route("/hw_proxy/print_xml_receipt", methods=["GET", "POST"])
def hw_print_receipt():
    """Legacy POS XML receipt → ESC/POS printer."""
    receipt = _body().get("receipt", "")
    ident = _get_escpos_printer()
    if ident:
        device_manager.execute_action(ident, "print_receipt", {"receipt": receipt})
    else:
        logger.warning("hw_print_receipt: no ESC/POS printer connected")
    return _ok()

@app.route("/hw_proxy/default_printer_action", methods=["GET", "POST"])
def hw_default_printer_action():
    """Cyllo 17 POS: GET = capability probe, POST = print base64 PNG receipt."""
    if request.method == "GET":
        ident = _get_escpos_printer()
        return jsonify({"status": "connected" if ident else "disconnected"})

    body    = _body()
    img_b64 = (body.get("receipt") or body.get("img") or
               body.get("data", {}).get("receipt") or
               body.get("data", {}).get("img") or "")

    if not img_b64:
        logger.warning("default_printer_action: no image data in payload")
        return _ok()

    ident = _get_escpos_printer()
    if ident:
        device_manager.execute_action(ident, "print_image", {
            "img_b64": img_b64,
            "width":   body.get("width", 560),
        })
    else:
        logger.warning("default_printer_action: no ESC/POS printer connected")
    return _ok()

@app.route("/hw_proxy/print_pdf_via_proxy", methods=["GET", "POST"])
def hw_print_pdf():
    """PDF → CUPS preferred, ESC/POS fallback."""
    ident = _get_any_printer()
    if ident:
        device_manager.execute_action(ident, "print", {
            "content": _body().get("pdf", ""),
            "type": "pdf"
        })
    return _ok()

@app.route("/hw_proxy/open_cashbox", methods=["GET", "POST"])
def hw_cashbox():
    """Execute hw_cashbox functionality."""
    ident = _get_escpos_printer()
    if ident:
        device_manager.execute_action(ident, "cash_drawer", {})
    else:
        logger.warning("open_cashbox: no ESC/POS printer connected")
    return _ok()

@app.route("/hw_proxy/get_scale_reading", methods=["GET", "POST"])
@app.route("/hw_proxy/take_measure",      methods=["GET", "POST"])
def hw_scale():
    """Execute hw_scale functionality."""
    scales = device_manager.get_devices_by_type("scale")
    if not scales:
        return _ok({"weight": 0, "unit": "kg", "info": "No scale connected"})
    reading_result = device_manager.execute_action(list(scales)[0], "read_weight", {})
    return _ok({"weight": reading_result.get("value", 0), "unit": reading_result.get("unit", "kg"),
                "info": reading_result.get("display", "")})

@app.route("/hw_proxy/scanner_read_last_received_data", methods=["GET", "POST"])
def hw_scanner_poll():
    """Legacy POS polling — checks scanner and rfid devices."""
    with device_manager._lock:
        devs = list(device_manager._devices.values())
    for dev in devs:
        if dev.DEVICE_TYPE in ("scanner", "rfid"):
            val = getattr(dev, "_last_scan", None)
            if val:
                dev._last_scan = None
                return _ok(val)
    return _ok(False)

@app.route("/hw_proxy/log", methods=["GET", "POST"])
def hw_log():
    """Execute hw_log functionality."""
    return _ok()

# =============================================================================
#  Native routes
# =============================================================================

@app.route("/", methods=["GET"])
def index():
    if "text/html" in request.headers.get("Accept", ""):
        try:
            return send_from_directory(str(STATIC_DIR), "index.html")
        except Exception:
            pass
    return jsonify({
        "name":           config.get("name"),
        "version":        "18.0",
        "type":           "community_iot_box",
        "devices":        len(device_manager._devices),
        "cyllo_connected": cyllo_connector.is_connected(),
    })

@app.route("/ui")
def ui():
    return send_from_directory(str(STATIC_DIR), "index.html")

@app.route("/display")
def customer_display():
    resp = send_from_directory(str(STATIC_DIR), "display.html")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"]        = "no-cache"
    resp.headers["Expires"]       = "0"
    return resp

@app.route("/kiosk")
def kiosk_page():
    resp = send_from_directory(str(STATIC_DIR), "kiosk.html")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"]        = "no-cache"
    resp.headers["Expires"]       = "0"
    return resp

@app.route("/config/kiosk", methods=["POST"])
def config_kiosk():
    """Execute config_kiosk functionality."""
    request_data = request.get_json(silent=True) or {}
    if "kiosk_url" in request_data:
        # New format: Cyllo sends the complete ready-to-use URL
        config["kiosk_url"] = request_data["kiosk_url"]   # may be None if no POS selected
        _save_config()
        logger.info(f"Kiosk URL updated: {request_data['kiosk_url']}")
    elif "cyllo_url" in request_data:
        # Legacy format: keep backward compat
        config["cyllo_url"]     = request_data["cyllo_url"]
        config["kiosk_pos_id"] = request_data.get("kiosk_pos_id")
        _save_config()
    return jsonify({"status": "ok"})

@app.route("/shopfloor")
def shopfloor_page():
    """Execute shopfloor_page functionality."""
    resp = send_from_directory(str(STATIC_DIR), "shopfloor.html")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"]        = "no-cache"
    resp.headers["Expires"]       = "0"
    return resp

@app.route("/config/shopfloor", methods=["POST"])
def config_shopfloor():
    """Execute config_shopfloor functionality."""
    request_data = request.get_json(silent=True) or {}
    if "workcenter_id" in request_data:
        config["shopfloor_wc_id"]   = request_data["workcenter_id"]
        config["shopfloor_wc_name"] = request_data.get("workcenter_name", "Work Center")
        _save_config()
        logger.info(f"Shop Floor config: WC {request_data['workcenter_id']} — {request_data.get('workcenter_name')}")
    return jsonify({"status": "ok"})

@app.route("/kitchen_display")
def kitchen_display_page():
    resp = send_from_directory(str(STATIC_DIR), "kitchen_display.html")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"]        = "no-cache"
    resp.headers["Expires"]       = "0"
    return resp

@app.route("/config/kitchen", methods=["POST"])
def config_kitchen():
    request_data = request.get_json(silent=True) or {}
    if "kitchen_pos_id" in request_data:
        config["kitchen_pos_id"]   = request_data["kitchen_pos_id"]
        config["kitchen_pos_name"] = request_data.get("kitchen_pos_name", "POS Kitchen")
        _save_config()
        logger.info(f"Kitchen display config updated: POS {request_data['kitchen_pos_id']} — {request_data.get('kitchen_pos_name')}")
    return jsonify({"status": "ok"})

@app.route("/display/push", methods=["POST"])
def display_push():
    request_data        = request.get_json(silent=True) or {}
    msg_type = request_data.get("type", "display_update")
    data     = request_data.get("data", {})
    _broadcast({"type": msg_type, "data": data})
    return jsonify({"status": "ok", "type": msg_type})

@app.route("/hw_drivers/action", methods=["POST"])
def hw_action():
    request_data = request.get_json(silent=True) or {}
    return jsonify(device_manager.execute_action(
        request_data.get("device_identifier"), request_data.get("action"), request_data.get("data", {})))

@app.route("/hw_drivers/list_devices", methods=["GET"])
def list_devices():
    return jsonify(device_manager.get_all_devices())

def _setup_payload():
    """Accept JSON, form data, query params, or JSON-RPC params."""
    request_data = request.get_json(silent=True) or {}
    if isinstance(request_data, dict) and "params" in request_data and isinstance(request_data["params"], dict):
        request_data = request_data["params"]
    if not request_data:
        request_data = request.form.to_dict() or request.args.to_dict()
    return request_data


def _handle_setup_request():
    request_data = _setup_payload()
    url = (request_data.get("url") or "").strip()
    db = (request_data.get("db") or "").strip()
    token = (request_data.get("token") or "").strip()

    if not url or not token:
        return jsonify({"status": "error", "message": "url and token required"}), 400

    config["cyllo_url"] = url
    config["cyllo_db"] = db
    config["token"] = token
    _save_config()
    threading.Thread(
        target=lambda: cyllo_connector.connect(
            config["cyllo_url"], config["cyllo_db"], config["token"]),
        daemon=True,
    ).start()
    threading.Thread(target=_ensure_proxy_session, daemon=True).start()
    return jsonify({"status": "ok"})


@app.route("/cyllo/setup", methods=["GET", "POST", "OPTIONS"])
@app.route("/iot/setup", methods=["GET", "POST", "OPTIONS"])
@app.route("/setup", methods=["GET", "POST", "OPTIONS"])
def cyllo_setup():
    return _handle_setup_request()

@app.route("/cyllo/connect", methods=["POST"])
def cyllo_connect_manual():
    request_data = request.get_json(silent=True) or {}
    url   = request_data.get("url", "").strip()
    db    = request_data.get("db", "").strip()
    token = request_data.get("token", "").strip()
    if not url or not token:
        return jsonify({"status": "error", "message": "url and token required"})
    config["cyllo_url"] = url
    config["cyllo_db"]  = db
    config["token"]    = token
    _save_config()
    def _connect():
        result = cyllo_connector.connect(url, db, token)
        logger.info(f"Manual connect result: {result}")
    threading.Thread(target=_connect, daemon=True).start()
    return jsonify({"status": "ok", "message": "Connecting..."})

@app.route("/cyllo/status", methods=["GET"])
def cyllo_status():
    return jsonify({
        "connected": cyllo_connector.is_connected(),
        "url":       config.get("cyllo_url", ""),
        "db":        config.get("cyllo_db", ""),
    })

@app.route("/cyllo/disconnect", methods=["GET", "POST", "OPTIONS"])
@app.route("/iot/disconnect", methods=["GET", "POST", "OPTIONS"])
@app.route("/disconnect", methods=["GET", "POST", "OPTIONS"])
def cyllo_disconnect_route():
    cyllo_connector.disconnect()
    config.update({"cyllo_url": "", "cyllo_db": "", "token": ""})
    _save_config()
    return jsonify({"status": "ok"})

# Pi-side Cyllo session for the RPC proxy — created once, reused for all calls
_proxy_session = requests.Session()
_proxy_session_valid = False

def _cyllo_authenticate(login="admin", password="admin", db=None):
    """
    Authenticate with Cyllo. Uses a fresh session for auth to avoid
    blocking on stale connections. Copies cookies into _proxy_session on success.
    Returns (True, uid) on success, (False, error_message) on failure.
    """
    global _proxy_session
    cyllo_base = config.get("cyllo_url", "").rstrip("/")
    cyllo_db   = db or config.get("cyllo_db", "")
    if not cyllo_base:
        return False, "Pi not connected to Cyllo (no URL configured)"
    if not cyllo_db:
        return False, "Database name required. Enter it in the login form."
    try:
        # Use a fresh session for each auth attempt — avoids stale connection issues
        auth_session = requests.Session()
        request_data = auth_session.post(
            f"{cyllo_base}/web/session/authenticate",
            json={"jsonrpc": "2.0", "method": "call", "id": 1,
                  "params": {"db": cyllo_db, "login": login, "password": password}},
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            timeout=8,
        )
        ct = request_data.headers.get("Content-Type", "")
        if "text/html" in ct or request_data.text.strip().startswith("<!"):
            return False, f"Cyllo returned an HTML page — check the URL ({cyllo_base})"
        data   = request_data.json()
        result = data.get("result", {})
        if result and result.get("uid") and result["uid"] is not False:
            # Copy the authenticated session cookies into the shared proxy session
            _proxy_session = auth_session
            logger.info(f"Proxy session OK: uid={result['uid']} ({login}@{cyllo_db})")
            return True, result["uid"]
        if data.get("error"):
            msg = (data["error"].get("data") or {}).get("message")                    or data["error"].get("message", "Authentication error")
            return False, msg
        # uid is False → wrong credentials
        return False, "Incorrect username or password"
    except requests.Timeout:
        return False, f"Cyllo did not respond in time — check URL: {cyllo_base}"
    except requests.ConnectionError:
        return False, f"Cannot reach Cyllo at {cyllo_base} — check network"
    except Exception as e:
        return False, f"Auth error: {e}"


# Store working credentials so they survive Pi restarts
_proxy_login    = ""
_proxy_password = ""

def _ensure_proxy_session():
    """
    Try to authenticate using previously-saved credentials.
    Returns True if session is valid, False if login form is needed.
    """
    global _proxy_session_valid, _proxy_login, _proxy_password
    # Use saved credentials from config if available
    login    = config.get("proxy_login", "")    or _proxy_login
    password = config.get("proxy_password", "") or _proxy_password
    if not login or not password:
        # No saved credentials — shopfloor will show login form
        _proxy_session_valid = False
        return False
    ok, info = _cyllo_authenticate(login, password)
    if ok:
        _proxy_session_valid = True
        return True
    logger.warning(f"Proxy re-auth failed: {info}")
    _proxy_session_valid = False
    return False


@app.route("/cyllo/rpc", methods=["GET", "POST", "OPTIONS"])
def cyllo_rpc_proxy():
    """
    Server-side proxy for Cyllo JSON-RPC calls from shopfloor.html.
    Uses a Pi-side authenticated session — no browser login needed.
    The Pi authenticates as 'admin' once and reuses that session.

    Request body: { "path": "/web/dataset/call_kw/...", "payload": {...} }
    """
    global _proxy_session_valid

    if request.method == "OPTIONS":
        resp = jsonify({})
        resp.headers["Access-Control-Allow-Origin"]  = "*"
        resp.headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return resp, 200

    if request.method == "GET":
        resp = jsonify({"status": "ok", "proxy": "ready",
                        "session": _proxy_session_valid,
                        "cyllo_url": bool(config.get("cyllo_url"))})
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp

    cyllo_base = config.get("cyllo_url", "").rstrip("/")
    if not cyllo_base:
        resp = jsonify({"error": {"message": "Pi not connected to Cyllo. Connect from IoT → IoT Boxes first."}})
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp, 503

    request_data = request.get_json(silent=True) or {}
    path    = request_data.get("path", "")
    payload = request_data.get("payload", {})

    if not path.startswith("/web/") and not path.startswith("/iot/"):
        resp = jsonify({"error": {"message": f"Disallowed path: {path}"}})
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp, 403

    # Extract db from the request payload as fallback
    req_db = None
    try:
        req_db = (payload.get("params", {}) or {}).get("context", {}).get("db")
        if req_db and not config.get("cyllo_db"):
            config["cyllo_db"] = req_db
    except Exception:
        pass

    # ── Intercept Kitchen Display RPC calls and route to public token-auth endpoints ──
    params = payload.get("params", {}) or {}
    model = params.get("model", "")
    method = params.get("method", "")
    args = params.get("args", [])

    is_kitchen_rpc = False
    target_path = None
    post_data = {}

    token = config.get("token", "")

    if model == "pos.order" and method == "get_details":
        is_kitchen_rpc = True
        target_path = "/iot/kitchen/get_details"
        shop_id = args[1] if len(args) > 1 else None
        post_data = {"token": token, "shop_id": shop_id}

    elif model == "pos.order" and method == "set_kitchen_stage":
        is_kitchen_rpc = True
        target_path = "/iot/kitchen/set_stage"
        order_ids = args[0] if len(args) > 0 else []
        stage_id = args[1] if len(args) > 1 else None
        post_data = {"token": token, "order_ids": order_ids, "stage_id": stage_id}

    elif model == "pos.order.line" and method == "order_progress_change":
        is_kitchen_rpc = True
        target_path = "/iot/kitchen/order_progress_change"
        line_ids = args[0] if len(args) > 0 else []
        post_data = {"token": token, "line_ids": line_ids}

    elif model == "pos.order" and method == "remove_from_kitchen":
        is_kitchen_rpc = True
        target_path = "/iot/kitchen/remove_from_kitchen"
        order_ids = args[0] if len(args) > 0 else []
        post_data = {"token": token, "order_ids": order_ids}

    if is_kitchen_rpc:
        if not cyllo_base or not token:
            resp = jsonify({"error": {"message": "Pi is not connected to Cyllo yet. Connect in IoT Boxes."}})
            resp.headers["Access-Control-Allow-Origin"] = "*"
            return resp, 503
        try:
            response = requests.post(
                f"{cyllo_base}{target_path}",
                json={"jsonrpc": "2.0", "method": "call", "id": 1, "params": post_data},
                headers={"Content-Type": "application/json", "X-IoT-Token": token},
                timeout=15,
            )
            resp = Response(response.text, content_type="application/json")
            resp.headers["Access-Control-Allow-Origin"] = "*"
            return resp
        except Exception as e:
            resp = jsonify({"error": {"message": f"Connection to cyllo failed: {e}"}})
            resp.headers["Access-Control-Allow-Origin"] = "*"
            return resp, 500

    # Ensure we have a valid Pi-side session
    if not _proxy_session_valid:
        if not _ensure_proxy_session():
            # Return 401 so shopfloor shows the login form
            resp = jsonify({"error": {
                "message": "LOGIN_REQUIRED",
                "login_needed": True
            }})
            resp.headers["Access-Control-Allow-Origin"] = "*"
            return resp, 401

    target = f"{cyllo_base}{path}"
    try:
        request_data = _proxy_session.post(
            target,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=15,
        )

        # If session expired (HTML response), re-authenticate once and retry
        content_type = request_data.headers.get("Content-Type", "")
        if "text/html" in content_type or request_data.text.strip().startswith("<!"):
            logger.info("Proxy session expired — re-authenticating")
            _proxy_session_valid = False
            if _ensure_proxy_session():
                request_data = _proxy_session.post(target,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=15)
            else:
                resp = jsonify({"error": {"message": "Cyllo session expired and re-auth failed"}})
                resp.headers["Access-Control-Allow-Origin"] = "*"
                return resp, 503

        resp = jsonify(request_data.json())
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp, request_data.status_code
    except Exception as e:
        resp = jsonify({"error": {"message": str(e)}})
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp, 502


@app.route("/cyllo/rpc/auth", methods=["POST", "GET", "OPTIONS"])
def cyllo_rpc_set_creds():
    """
    Allow shopfloor to provide Cyllo credentials when admin/admin fails.
    Body: { "login": "admin", "password": "mypassword" }
    """
    global _proxy_session_valid
    if request.method == "OPTIONS":
        resp = jsonify({})
        resp.headers["Access-Control-Allow-Origin"]  = "*"
        resp.headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return resp, 200

    request_data = request.get_json(silent=True) or {}
    login    = request_data.get("login", "admin")
    password = request_data.get("password", "admin")
    db       = request_data.get("db", "")

    # If db provided, save it to config
    if db:
        config["cyllo_db"] = db
        _save_config()

    ok, info = _cyllo_authenticate(login, password, db=db or None)
    if ok:
        global _proxy_session_valid, _proxy_login, _proxy_password
        _proxy_session_valid = True
        _proxy_login    = login
        _proxy_password = password
        # Save to config so they persist across Pi restarts
        config["proxy_login"]    = login
        config["proxy_password"] = password
        _save_config()
        resp = jsonify({"status": "ok", "uid": info})
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp
    resp = jsonify({"status": "error", "message": str(info)})
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp, 401


@app.route("/network/info", methods=["GET"])
def network_info():
    ip_address = ""

    try:
        udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_socket.connect(("8.8.8.8", 80))
        ip_address = udp_socket.getsockname()[0]
        udp_socket.close()
    except Exception:
        pass

    return jsonify({
        "ip": ip_address,
        "hostname": socket.gethostname(),
    })

@app.route("/network/wifi", methods=["POST"])
def network_wifi():
    request_data    = request.get_json(silent=True) or {}
    ssid = request_data.get("ssid", "")
    pw   = request_data.get("password", "")
    if not ssid:
        return jsonify({"status": "error", "message": "SSID required"})
    cmd = ["nmcli", "device", "wifi", "connect", ssid]
    if pw: cmd += ["password", pw]
    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return jsonify({"status": "ok" if process.returncode == 0 else "error",
                        "message": process.stdout.strip() or process.stderr.strip()})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})

@app.route("/network/wifi_scan", methods=["GET"])
def network_wifi_scan():
    try:
        process = subprocess.run(
            ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list"],
            capture_output=True, text=True, timeout=15)
        networks = []
        for line in process.stdout.strip().splitlines():
            parts = line.split(":")
            if len(parts) >= 2 and parts[0]:
                networks.append({
                    "ssid":     parts[0],
                    "signal":   parts[1] if len(parts) > 1 else "",
                    "security": parts[2] if len(parts) > 2 else "",
                })
        return jsonify(networks)
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/logs", methods=["GET"])
def get_logs():
    try:
        lines = int(request.args.get("lines", 100))
        with open("/tmp/iot_server.log") as f:
            return Response("".join(f.readlines()[-lines:]), mimetype="text/plain")
    except Exception:
        return Response("", mimetype="text/plain")

@app.route("/printer/config", methods=["GET"])
def printer_config_get():
    """Return current printer network config (or empty if USB mode)."""
    conf = BASE_DIR / "printer_network.conf"
    if not conf.exists():
        return jsonify({"mode": "usb", "host": "", "port": 9100, "name": ""})
    try:
        from configparser import ConfigParser
        cfg = ConfigParser()
        cfg.read(str(conf))
        return jsonify({
            "mode": "network",
            "host": cfg.get("printer", "host", fallback=""),
            "port": cfg.getint("printer", "port", fallback=9100),
            "name": cfg.get("printer", "name", fallback="Network Printer"),
        })
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/printer/config", methods=["POST"])
def printer_config_set():
    """Set printer network config. POST {} to clear (revert to USB)."""
    request_data    = request.get_json(silent=True) or {}
    conf = BASE_DIR / "printer_network.conf"
    host = request_data.get("host", "").strip()
    if not host:
        # No host = clear config = revert to USB
        conf.unlink(missing_ok=True)
        logger.info("Printer config cleared — reverting to USB mode")
        return jsonify({"status": "ok", "mode": "usb"})
    port = int(request_data.get("port", 9100))
    name = request_data.get("name", "Network Printer").strip()
    conf.write_text(f"[printer]\nhost = {host}\nport = {port}\nname = {name}\n")
    logger.info(f"Printer network config saved: {host}:{port}")
    return jsonify({"status": "ok", "mode": "network", "host": host, "port": port})

@app.route("/system/restart", methods=["POST"])
def system_restart():
    def _r():
        time.sleep(1)
        os._exit(0)
    threading.Thread(target=_r, daemon=True).start()
    return jsonify({"status": "ok"})


# ── Custom driver management ──────────────────────────────────────────────────

CUSTOM_DRIVERS_DIR = BASE_DIR / "custom_drivers"

@app.route("/drivers/list", methods=["GET"])
def drivers_list():
    """Return all loaded drivers (built-in + custom) with metadata."""
    CUSTOM_DRIVERS_DIR.mkdir(exist_ok=True)
    return jsonify({
        "status":  "ok",
        "drivers": device_manager.list_drivers(),
    })


@app.route("/drivers/upload", methods=["POST"])
def drivers_upload():
    """
    Receive a custom driver file from Cyllo and save to custom_drivers/.
    Expects JSON: { "filename": "my_driver.py", "content": "<python source>" }
    After saving, restarts iot-server so the driver is picked up immediately.
    """
    CUSTOM_DRIVERS_DIR.mkdir(exist_ok=True)
    data = request.get_json(silent=True) or {}
    filename = data.get("filename", "").strip()
    content  = data.get("content", "")

    if not filename:
        return jsonify({"status": "error", "message": "filename required"}), 400
    if not filename.endswith(".py"):
        return jsonify({"status": "error", "message": "filename must end in .py"}), 400
    if not content or not content.strip():
        return jsonify({"status": "error", "message": "content required — file appears empty"}), 400

    # Safety: only allow simple filenames, no path traversal
    safe_name = Path(filename).name
    if safe_name != filename or "/" in filename or ".." in filename:
        return jsonify({"status": "error", "message": "invalid filename"}), 400

    dest = CUSTOM_DRIVERS_DIR / safe_name
    try:
        dest.write_text(content, encoding="utf-8")
        os.chmod(dest, 0o666)  # Make readable/writable for all users
        logger.info(f"Custom driver saved: {safe_name} ({len(content)} bytes)")
        
        # Mirror the file to the Pi user's development folder for easy access
        pi_dev_dir = Path("/home/pi/iot_box_os/server/custom_drivers")
        if pi_dev_dir.exists():
            try:
                pi_dest = pi_dev_dir / safe_name
                pi_dest.write_text(content, encoding="utf-8")
                os.chmod(pi_dest, 0o666)
            except Exception as e:
                logger.warning(f"Could not mirror to Pi directory due to permissions: {e}")
            
    except Exception as e:
        return jsonify({"status": "error", "message": f"Could not save file: {e}"}), 500

    # Restart service after short delay so the HTTP response gets back to Cyllo first
    def _restart():
        time.sleep(1.5)
        os._exit(0)
    threading.Thread(target=_restart, daemon=True).start()

    return jsonify({
        "status":   "ok",
        "filename": safe_name,
        "message":  "Driver saved. Server restarting in ~2 seconds.",
    })


@app.route("/drivers/delete/<filename>", methods=["POST", "DELETE"])
def drivers_delete(filename):
    """Delete a custom driver by filename. Restarts iot-server after."""
    CUSTOM_DRIVERS_DIR.mkdir(exist_ok=True)
    safe_name = Path(filename).name
    if not safe_name.endswith(".py") or safe_name != filename:
        return jsonify({"status": "error", "message": "invalid filename"}), 400

    dest = CUSTOM_DRIVERS_DIR / safe_name
    if not dest.exists():
        return jsonify({"status": "error", "message": f"{safe_name} not found"}), 404

    try:
        dest.unlink()
        logger.info(f"Custom driver deleted: {safe_name}")
        
        # Also clean up the mirrored file in the Pi user's folder
        pi_dest = Path("/home/pi/iot_box_os/server/custom_drivers") / safe_name
        if pi_dest.exists():
            try: pi_dest.unlink()
            except Exception: pass
            
    except Exception as e:
        return jsonify({"status": "error", "message": f"Could not delete: {e}"}), 500

    def _restart():
        time.sleep(1.5)
        os._exit(0)
    threading.Thread(target=_restart, daemon=True).start()

    return jsonify({
        "status":  "ok",
        "message": f"{safe_name} deleted. Server restarting in ~2 seconds.",
    })

# ── Debug / test endpoints ────────────────────────────────────────────────────

@app.route("/debug/kiosk", methods=["GET"])
def debug_kiosk():
    """Show current kiosk config — useful for diagnosing kiosk URL issues."""
    return jsonify({
        "kiosk_url":      config.get("kiosk_url"),
        "kiosk_pos_id":   config.get("kiosk_pos_id"),
        "cyllo_url":       config.get("cyllo_url"),
        "cyllo_db":        config.get("cyllo_db"),
        "shopfloor_wc_id":   config.get("shopfloor_wc_id"),
        "shopfloor_wc_name": config.get("shopfloor_wc_name"),
    })

@app.route("/debug/input_devices", methods=["GET"])
def debug_inputs():
    out = []
    try:
        import evdev
        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
                caps = dev.capabilities()
                out.append({
                    "path":    path,
                    "name":    dev.name,
                    "vendor":  hex(dev.info.vendor),
                    "product": hex(dev.info.product),
                    "keys":    len(caps.get(1, [])),
                })
                dev.close()
            except Exception as e:
                out.append({"path": path, "error": str(e)})
    except ImportError:
        return jsonify({"error": "evdev not installed"})
    return jsonify(out)

@app.route("/debug/scanner_status", methods=["GET"])
def debug_scanner():
    return jsonify([{
        "identifier":   device_identifier,
        "name":         scanner_device.name,
        "evdev_path":   getattr(scanner_device, "_evdev_path", None),
        "connected":    scanner_device._connected,
        "last_scan":    getattr(scanner_device, "_last_scan", None),
        "shift_held":   getattr(scanner_device, "_shift_held", False),
        "buffer":       "".join(getattr(scanner_device, "_current", [])),
        "thread_alive": bool(getattr(scanner_device, "_read_thread", None) and scanner_device._read_thread.is_alive()),
    } for device_identifier, scanner_device in device_manager._devices.items() if scanner_device.DEVICE_TYPE == "scanner"])

@app.route("/debug/devices", methods=["GET"])
def debug_all_devices():
    return jsonify(device_manager.get_all_devices())

@app.route("/debug/scale", methods=["GET"])
def debug_scale():
    scales = device_manager.get_devices_by_type("scale")
    if not scales:
        return jsonify({"error": "No scale connected"})
    return jsonify(device_manager.execute_action(list(scales)[0], "read_weight", {}))

@app.route("/debug/cups_printers", methods=["GET"])
def debug_cups():
    try:
        process = subprocess.run(["lpstat", "-p"], capture_output=True, text=True, timeout=10)
        return jsonify({"output": process.stdout, "error": process.stderr})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/debug/test_print", methods=["POST"])
def debug_test_print():
    ident = _get_any_printer()
    if not ident:
        return jsonify({"error": "No printer connected"})
    return jsonify(device_manager.execute_action(ident, "test_print", {}))

@app.route("/debug/test_barcode", methods=["POST"])
def debug_test_barcode():
    request_data  = request.get_json(silent=True) or {}
    barcode = request_data.get("barcode", "TEST-12345")
    _broadcast({"type": "barcode_scanned", "device": "debug", "value": barcode})
    logger.info(f"Debug barcode injected: {barcode}")
    return jsonify({"status": "ok", "barcode": barcode})

@app.route("/debug/test_rfid", methods=["POST"])
def debug_test_rfid():
    request_data  = request.get_json(silent=True) or {}
    tag_id = request_data.get("tag_id", request_data.get("value", "AABBCCDD"))
    event  = {"type": "rfid_scanned", "device": "debug",
               "device_name": "Debug RFID", "value": tag_id, "tag_type": "debug"}
    on_device_event(event)
    logger.info(f"Debug RFID injected: {tag_id}")
    return jsonify({"status": "ok", "tag_id": tag_id})

@app.route("/debug/test_display", methods=["POST"])
def debug_test_display():
    request_data    = request.get_json(silent=True) or {}
    mode = request_data.get("mode", "pos")

    if mode == "mrp":
        payload = {
            "type": "display_manufacturing",
            "data": {
                "product":    "Test Product",
                "ref":        "MO/TEST-001",
                "qty":        "100.0",
                "qty_done":   "35.0",
                "progress":   35,
                "state":      "in_progress",
                "operation":  "Assembly",
                "wo_state":   "progress",
                "workcenter": "Line A",
                "workcenter_note": "Station 2",
                "operator":   "Test Operator",
                "started_at": None,
                "components": [
                    {"name": "Part A", "required": 100, "available": 120, "uom": "Units"},
                    {"name": "Part B", "required": 100, "available": 60,  "uom": "Units"},
                    {"name": "Part C", "required": 100, "available": 20,  "uom": "Units"},
                ],
            }
        }
    else:
        payload = {
            "type": "display_update",
            "data": {
                "customer": "Test Customer",
                "currency": "$",
                "total": 42.50,
                "lines": [
                    {"name": "Burger",       "qty": 2, "price": 12.50},
                    {"name": "French Fries", "qty": 1, "price": 5.00},
                    {"name": "Soft Drink",   "qty": 2, "price": 6.25},
                ],
            }
        }

    _broadcast(payload)
    return jsonify({"status": "ok", "sent": payload["type"]})

# =============================================================================
#  WebSocket — real-time events
# =============================================================================

@sock.route("/websocket")
def websocket_handler(ws):
    logger.info("WebSocket client connected")
    with ws_lock:
        ws_clients.add(ws)
    try:
        ws.send(json.dumps({
            "type":               "connection_success",
            "devices":            device_manager.get_all_devices(),
            "cyllo_connected":     cyllo_connector.is_connected(),
            "box_name":           config.get("name", socket.gethostname()),
            "cyllo_addr":          config.get("cyllo_url", ""),
            "cyllo_db":            config.get("cyllo_db", ""),
            "kiosk_url":          config.get("kiosk_url", None),
            "kiosk_pos_id":       config.get("kiosk_pos_id", None),
            "shopfloor_wc_id":    config.get("shopfloor_wc_id", None),
            "shopfloor_wc_name":  config.get("shopfloor_wc_name", "Work Center"),
            "kitchen_pos_id":     config.get("kitchen_pos_id", None),
            "kitchen_pos_name":   config.get("kitchen_pos_name", "POS Kitchen"),
        }))
        while True:
            data = ws.receive(timeout=30)
            if data is None:
                break
            try:
                msg = json.loads(data)
                _handle_ws_msg(ws, msg)
            except Exception:
                pass
    except Exception as e:
        logger.debug(f"WebSocket closed: {e}")
    finally:
        with ws_lock:
            ws_clients.discard(ws)

def _handle_ws_msg(ws, msg):
    message_type = msg.get("type")
    if message_type == "action":
        result = device_manager.execute_action(
            msg.get("device_identifier"), msg.get("action"), msg.get("data", {}))
        ws.send(json.dumps({"type": "action_result", "result": result}))
    elif message_type == "ping":
        ws.send(json.dumps({"type": "pong"}))
    elif message_type == "get_devices":
        ws.send(json.dumps({"type": "devices", "devices": device_manager.get_all_devices()}))
    elif message_type and message_type.startswith("display_"):
        _broadcast(msg)

# =============================================================================
#  Background threads
# =============================================================================

def _device_scan_loop():
    while True:
        try:
            for change in device_manager.scan_devices():
                on_device_event(change)
        except Exception as e:
            logger.error(f"Scan error: {e}")
        time.sleep(5)

def _heartbeat_loop():
    while True:
        try:
            if cyllo_connector.is_connected():
                cyllo_connector.send_heartbeat(device_manager.get_devices_summary())
            elif config.get("cyllo_url") and config.get("token"):
                logger.debug("Heartbeat: not connected, attempting reconnect...")
                threading.Thread(
                    target=lambda: cyllo_connector.connect(
                        config["cyllo_url"], config.get("cyllo_db", ""), config["token"]),
                    daemon=True).start()
        except Exception as e:
            logger.debug(f"Heartbeat error: {e}")
        time.sleep(30)

# =============================================================================
#  Entry point
# =============================================================================

if __name__ == "__main__":
    load_config()
    logger.info("=" * 50)
    logger.info("Community IoT Box Server v18.0")
    logger.info(f"Box: {config.get('name', socket.gethostname())}")
    logger.info("=" * 50)

    device_manager.set_event_callback(on_device_event)
    device_manager.start()

    if config.get("cyllo_url") and config.get("token"):
        logger.info(f"Reconnecting to Cyllo: {config['cyllo_url']}")
        threading.Thread(
            target=lambda: cyllo_connector.connect(
                config["cyllo_url"], config["cyllo_db"], config["token"]),
            daemon=True).start()
        # Also init the RPC proxy session for shopfloor
        threading.Thread(target=_ensure_proxy_session, daemon=True).start()

    threading.Thread(target=_device_scan_loop, daemon=True, name="scan").start()
    threading.Thread(target=_heartbeat_loop,   daemon=True, name="heartbeat").start()

    port = int(os.environ.get("IOT_PORT", 8069))
    logger.info(f"Listening on :{port}")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
