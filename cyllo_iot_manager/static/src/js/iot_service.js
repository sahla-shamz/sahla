/** @odoo-module **/
/**
 * Community IoT — Global IoT Service
 *
 * Loads on EVERY Cyllo backend page via web.assets_backend.
 *
 * WHY TWO INJECTION METHODS ARE NEEDED:
 * ──────────────────────────────────────
 * Cyllo 17 backend has TWO separate barcode systems:
 *
 * System A — barcode_service.bus  (Inventory / Barcode app / WMS)
 *   Inventory transfers, receipts, pick/pack/ship all use useBarcodeScanner()
 *   which listens to env.services.barcode_service.bus for "barcode" events.
 *   Scanning here adds a move line, validates quantities, processes serial numbers.
 *   → We trigger: barcode_service.bus.trigger("barcode", { barcode })
 *
 * System B — keyboard input on focused field  (Sales / Purchase / any form)
 *   Sale order lines, purchase order lines, manufacturing components use
 *   Many2one product_id fields. When that field has focus, typing a barcode
 *   and pressing Enter searches for the product by barcode/internal ref.
 *   There is NO barcode_service integration on these views — it's pure input.
 *   → We inject keyboard events into document.activeElement
 *
 * Both must fire on every scan. System A ignores the keyboard events (those
 * views don't have a focused input waiting for text). System B ignores the
 * bus trigger (those views don't listen to barcode_service.bus). Together
 * they cover every module.
 *
 * TIMING NOTE: All keydown events fire synchronously in one JS tick (0ms
 * between characters). Cyllo's barcode_service collects chars < 100ms apart,
 * so 0ms spacing is well within the window. isTrusted=false on synthetic
 * events but Cyllo 17 Community does NOT check isTrusted.
 */

import { registry } from "@web/core/registry";
import { reactive } from "@odoo/owl";

const LOG  = (...a) => console.log ("%c[IoT]", "color:#00d4ff;font-weight:bold", ...a);
const WARN = (...a) => console.warn("%c[IoT]", "color:#ffb700;font-weight:bold", ...a);

// Running barcode_service instance — captured at startup
let _barcodeService = null;


// ─────────────────────────────────────────────────────────────────────────────
// Barcode injection — fires BOTH methods on every scan
// ─────────────────────────────────────────────────────────────────────────────

function injectBarcode(barcode) {
    if (!barcode) return;
    barcode = String(barcode).trim();
    LOG("Injecting barcode →", barcode);

    // ── Attendance kiosk special handling ─────────────────────────────────────
    // The attendance kiosk only accepts scans after the user taps "Scan your badge".
    // When an RFID scan arrives, we auto-click the scan button so the kiosk
    // enters scan-ready state, then inject the barcode.
    const isAttendanceKiosk = !!(
        document.querySelector(".o_hr_attendance_kiosk_identify") ||
        document.querySelector(".o_hr_attendance_kiosk") ||
        document.querySelector("[class*='kiosk']") ||
        window.location.href.includes("attendance") ||
        window.location.href.includes("kiosk")
    );
    if (isAttendanceKiosk) {
        // Click "Scan your badge" / "Tap to scan" button if visible
        const scanBtn = (
            document.querySelector(".o_hr_attendance_sign_in_up .o_hr_attendance_button_box") ||
            document.querySelector(".o_hr_attendance_kiosk_identify .o_hr_attendance_button_box") ||
            document.querySelector("button[barcode]") ||
            Array.from(document.querySelectorAll("button")).find(
                b => b.textContent.toLowerCase().includes("scan") ||
                     b.textContent.toLowerCase().includes("badge")
            )
        );
        if (scanBtn) {
            LOG("Attendance kiosk: clicking scan button");
            scanBtn.click();
            // Small delay to let the kiosk enter scan-ready state
            setTimeout(() => _doInject(barcode), 150);
            return;
        }
        // No scan button visible — kiosk may already be in scan-ready state
        // Fall through to normal injection
    }

    _doInject(barcode);
}

function _doInject(barcode) {
    let busOk = false;

    // ── Method A: barcode_service.bus ─────────────────────────────────────────
    // For: Inventory transfers/receipts, Barcode app, WMS operations
    if (_barcodeService?.bus) {
        try {
            _barcodeService.bus.trigger("barcode", { barcode, isScanned: true });
            busOk = true;
        } catch (e) {
            WARN("barcode_service.bus failed:", e.message);
        }
    }

    // ── Method B: keyboard injection ─────────────────────────────────────────
    // For: Sale/Purchase order lines, Manufacturing, attendance kiosk,
    //      any field waiting for keyboard input.
    const opts    = { bubbles: true, cancelable: true };
    const focused = document.activeElement;
    const targets = [document];
    if (focused
        && focused !== document.body
        && focused !== document.documentElement
        && focused.tagName !== "IFRAME") {
        targets.push(focused);
    }

    for (const target of targets) {
        for (const ch of barcode) {
            const kc = ch.toUpperCase().charCodeAt(0);
            target.dispatchEvent(new KeyboardEvent("keydown",  { ...opts, key: ch, keyCode: kc, which: kc }));
            target.dispatchEvent(new KeyboardEvent("keypress", { ...opts, key: ch, charCode: ch.charCodeAt(0), keyCode: ch.charCodeAt(0) }));
            if (target !== document && target.value !== undefined) {
                target.value += ch;
                target.dispatchEvent(new Event("input", { bubbles: true }));
            }
        }
        // Enter — commits value / triggers lookup
        target.dispatchEvent(new KeyboardEvent("keydown",  { ...opts, key: "Enter", keyCode: 13, which: 13 }));
        target.dispatchEvent(new KeyboardEvent("keypress", { ...opts, key: "Enter", keyCode: 13, charCode: 13 }));
        target.dispatchEvent(new KeyboardEvent("keyup",    { ...opts, key: "Enter", keyCode: 13, which: 13 }));
    }

    LOG(busOk ? "✓ bus + keyboard" : "keyboard only (no barcode_service bus)");
}


// ─────────────────────────────────────────────────────────────────────────────
// WebSocket
// ─────────────────────────────────────────────────────────────────────────────

class IotWebSocket {
    constructor(ip, port, onMessage) {
        this.ip = ip; this.port = port; this.onMessage = onMessage;
        this._ws = null; this._delay = 3000; this._open = false;
        this._connect();
    }
    _connect() {
        const url = `ws://${this.ip}:${this.port}/websocket`;
        try { this._ws = new WebSocket(url); } catch {
            setTimeout(() => this._connect(), this._delay); return;
        }
        this._ws.onopen  = () => { this._open = true; this._delay = 3000; LOG(`WS open → ${url}`); };
        this._ws.onmessage = ({ data }) => {
            try { const m = JSON.parse(data); this.onMessage?.(m); } catch {}
        };
        this._ws.onclose = () => {
            this._open = false;
            setTimeout(() => this._connect(), this._delay);
            this._delay = Math.min(this._delay * 1.5, 30000);
        };
        this._ws.onerror = () => { this._open = false; };
    }
    send(msg) {
        if (this._ws?.readyState === WebSocket.OPEN) {
            try { this._ws.send(JSON.stringify(msg)); return true; } catch {}
        }
        return false;
    }
    get isOpen() { return this._open; }
}


// ─────────────────────────────────────────────────────────────────────────────
// IoT Service
// ─────────────────────────────────────────────────────────────────────────────

export const iotService = {
    name:         "cyllo_iot_manager",
    dependencies: ["orm", "bus_service"],

    async start(env, { orm, bus_service }) {

        // Capture barcode_service instance after all services have started
        // Do this with a small delay to ensure barcode_service is fully initialised
        setTimeout(() => {
            _barcodeService = env.services?.barcode_service
                           || env.services?.barcode
                           || null;
            if (_barcodeService?.bus) {
                LOG("barcode_service.bus available — Inventory/WMS barcodes ready ✓");
            } else {
                WARN("barcode_service not found — keyboard fallback only");
            }
        }, 300);

        const state = reactive({
            connected:   false,
            boxIp:       "",
            boxPort:     8069,
            devices:     {},
            lastBarcode: null,
            lastWeight:  null,
        });

        let _ws = null;

        async function findBox() {
            try {
                const rows = await orm.searchRead(
                    "iot.box",
                    [["state", "=", "connected"]],
                    ["ip_address", "port"],
                    { limit: 1 }
                );
                if (rows.length) return { ip: rows[0].ip_address, port: rows[0].port || 8069 };
                WARN("No connected IoT box. Go to IoT → IoT Boxes.");
            } catch (e) {
                WARN("iot.box query failed:", e.message);
            }
            return null;
        }

        function handleMsg(msg) {
            switch (msg.type) {

                case "connection_success":
                    state.connected = true;
                    state.devices   = msg.devices || {};
                    // Re-probe barcode service in case it wasn't ready at 300ms
                    if (!_barcodeService) {
                        _barcodeService = env.services?.barcode_service
                                       || env.services?.barcode || null;
                    }
                    LOG(`Pi connected. ${Object.keys(state.devices).length} device(s). barcode_service: ${!!_barcodeService?.bus}`);
                    break;

                case "barcode_scanned":
                case "rfid_scanned": {
                    // Both barcode and RFID inject into Cyllo identically.
                    // RFID tag UID is matched against product barcodes / employee
                    // badge IDs / any record that uses barcode fields.
                    const barcode = msg.value || msg.data?.value || "";
                    if (!barcode) break;
                    state.lastBarcode = { value: barcode, ts: Date.now() };
                    LOG((msg.type === "rfid_scanned" ? "RFID" : "Barcode") + ":", barcode);
                    injectBarcode(barcode);
                    break;
                }

                case "weight_reading": {
                    const w = msg.data || msg;
                    state.lastWeight = w;
                    try { env.bus.trigger("iot_weight", w); } catch {}
                    break;
                }

                case "device_connected":
                    if (msg.device?.identifier) state.devices[msg.device.identifier] = msg.device;
                    break;

                case "device_disconnected":
                    delete state.devices[msg.identifier];
                    break;
            }
        }

        async function subscribeBus() {
            try {
                const rows = await orm.searchRead(
                    "iot.box", [["state", "=", "connected"]], ["id"], { limit: 1 });
                if (!rows.length) return;
                const ch = `iot.box.${rows[0].id}`;
                bus_service.subscribe(ch, (payload) => {
                    const d = payload.data || payload;
                    if (d.type === "barcode_scanned" || d.type === "rfid_scanned") {
                        const bc = d.data?.value || d.value || "";
                        if (bc) injectBarcode(bc);
                    } else if (d.type === "weight_reading") {
                        const w = d.data || d;
                        state.lastWeight = w;
                        try { env.bus.trigger("iot_weight", w); } catch {}
                    }
                });
                if (bus_service.addChannel) bus_service.addChannel(ch);
                LOG("Bus fallback subscribed:", ch);
            } catch (e) {
                WARN("Bus subscribe failed:", e.message);
            }
        }

        async function init() {
            const box = await findBox();
            if (!box) return;
            state.boxIp   = box.ip;
            state.boxPort = box.port;
            _ws = new IotWebSocket(box.ip, box.port, handleMsg);
            await subscribeBus();
            LOG(`Ready — ${box.ip}:${box.port}`);
        }

        setTimeout(init, 1500);

        return {
            state,
            send(msg)      { return _ws?.send(msg) ?? false; },
            get isOpen()   { return _ws?.isOpen ?? false; },
            get address()  { return state.boxIp ? `http://${state.boxIp}:${state.boxPort}` : null; },
            injectBarcode, // for console testing: odoo.__DEBUG__.services.community_iot.injectBarcode("TEST")
        };
    },
};

registry.category("services").add("cyllo_iot_manager", iotService);
