/** @odoo-module **/
/**
 * Community IoT — POS Integration (Cyllo 17 Community)
 *
 * Loaded only in POS via point_of_sale._assets_pos.
 * Works alongside iot_service.js (which handles backend barcode).
 *
 * This file handles:
 *   1. Real-time customer display updates (order items, payment, thank you)
 *   2. Cash drawer trigger on cash payment
 *   3. POS-specific barcode injection (via owl bus — most reliable in POS)
 *
 * Barcode for POS is handled by BOTH:
 *   - iot_service.js (document keydown — catches most cases)
 *   - This file's WebSocket onMessage (owl bus trigger — POS-native)
 * Having both means it works regardless of POS focus state.
 *
 * Order lines in Cyllo 17:
 *   - this.selectedOrder.lines  →  Map<id, OrderLine>  (Cyllo 17 reactive)
 *   - this.selectedOrder.orderlines  →  does NOT exist in Cyllo 17
 *   We use [...order.lines.values()] to get the array.
 */
import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/store/pos_store";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";

const LOG  = (...a) => console.log ("%c[IoT-POS]", "color:#00d4ff;font-weight:bold", ...a);
const WARN = (...a) => console.warn("%c[IoT-POS]", "color:#ffb700;font-weight:bold", ...a);


// ─────────────────────────────────────────────────────────────────────────────
// Barcode injection (POS-specific path)
// Uses owl bus — the cleanest way to inject into POS in Cyllo 17
// ─────────────────────────────────────────────────────────────────────────────

function injectBarcode(barcode) {
    if (!barcode) return;
    barcode = String(barcode).trim();
    LOG("Barcode →", barcode);

    // Method 1: Cyllo 17 owl bus (preferred — POS listens here natively)
    try {
        owl.Component.env.bus.trigger("barcode", { barcode });
        return;
    } catch {}

    // Method 2: keyboard simulation fallback
    const el = document.querySelector(".point-of-sale") || document.body;
    const opts = { bubbles: true, cancelable: true };
    for (const ch of barcode) {
        const kc = ch.toUpperCase().charCodeAt(0);
        el.dispatchEvent(new KeyboardEvent("keydown",  { ...opts, key: ch, keyCode: kc, which: kc }));
        el.dispatchEvent(new KeyboardEvent("keypress", { ...opts, key: ch, charCode: ch.charCodeAt(0) }));
    }
    el.dispatchEvent(new KeyboardEvent("keydown",  { ...opts, key: "Enter", keyCode: 13, which: 13 }));
    el.dispatchEvent(new KeyboardEvent("keypress", { ...opts, key: "Enter", keyCode: 13, charCode: 13 }));
    el.dispatchEvent(new KeyboardEvent("keyup",    { ...opts, key: "Enter", keyCode: 13, which: 13 }));
}


// ─────────────────────────────────────────────────────────────────────────────
// WebSocket
// ─────────────────────────────────────────────────────────────────────────────

class IotWS {
    constructor(ip, port, onMessage) {
        this.ip = ip; this.port = port; this.onMessage = onMessage;
        this._ws = null; this._delay = 3000; this._open = false;
        this._connect();
    }
    _connect() {
        const url = `ws://${this.ip}:${this.port}/websocket`;
        LOG("Connecting →", url);
        try { this._ws = new WebSocket(url); } catch {
            setTimeout(() => this._connect(), this._delay); return;
        }
        this._ws.onopen  = () => { this._open = true; this._delay = 3000; LOG("WS open ✓"); };
        this._ws.onmessage = ({ data }) => {
            try { const m = JSON.parse(data); this.onMessage?.(m); } catch {};
        };
        this._ws.onclose = (e) => {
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
}


// ─────────────────────────────────────────────────────────────────────────────
// Order → display data
//
// Cyllo 17 POS reactive store:
//   order.lines          → Map<id, OrderLine>  (NOT an array)
//   line.product_id      → Product object
//   line.qty             → quantity
//   line.price_subtotal_incl → price with tax
//   order.amount_total   → order total
//   order.partner        → customer (may be null)
//
// We try all known property variants gracefully.
// ─────────────────────────────────────────────────────────────────────────────

function getLines(order) {
    // Cyllo 17: order.lines is a Map
    const raw = order.lines ?? order.orderlines;
    if (!raw) return [];
    if (raw instanceof Map)     return [...raw.values()];
    if (Array.isArray(raw))     return raw;
    if (typeof raw[Symbol.iterator] === "function") return [...raw];
    return [];
}

function lineName(line) {
    return line.product_id?.display_name
        || line.product?.display_name
        || line.full_product_name
        || line.get_full_product_name?.()
        || "Item";
}

function lineQty(line) {
    return line.qty ?? line.quantity ?? 1;
}

function linePrice(line) {
    // price_subtotal_incl = line total inc. tax (Cyllo 17 field name)
    return line.price_subtotal_incl
        ?? line.price_with_tax
        ?? line.get_price_with_tax?.()
        ?? line.price
        ?? 0;
}

function orderTotal(order) {
    return order.amount_total ?? order.get_total_with_tax?.() ?? 0;
}

function orderCustomer(order) {
    return order.partner?.name || order.get_client?.()?.name || "";
}

function orderToDisplay(order, currency) {
    if (!order) return null;
    const lines = getLines(order).map(l => ({
        name:  lineName(l),
        qty:   lineQty(l),
        price: linePrice(l),
    }));
    return {
        customer: orderCustomer(order),
        lines,
        total:    orderTotal(order),
        currency: currency || "",
    };
}


// ─────────────────────────────────────────────────────────────────────────────
// PosStore patch
// ─────────────────────────────────────────────────────────────────────────────

patch(PosStore.prototype, {

    async setup() {
        await super.setup(...arguments);
        this._iotWS    = null;
        this._iotAddr  = null;
        this._iotReady = false;
        setTimeout(() => this._iotInit(), 2000);
    },

    async _iotInit() {
        LOG("Initialising...");
        let ip = "", port = 8069;

        try {
            const boxes = await this.env.services.orm.searchRead(
                "iot.box", [["state", "=", "connected"]],
                ["ip_address", "port"], { limit: 1 });
            if (boxes.length) {
                ip   = boxes[0].ip_address;
                port = boxes[0].port || 8069;
                LOG("IoT box:", ip + ":" + port);
            } else {
                WARN("No connected IoT box — connect box in IoT → IoT Boxes");
                return;
            }
        } catch (e) {
            WARN("RPC failed:", e.message); return;
        }

        this._iotAddr  = { ip, port };
        this._iotReady = true;
        this._iotWS    = new IotWS(ip, port, (msg) => this._iotOnMessage(msg));
        this._iotSubscribeBus();
        this._iotWatchOrder();
        LOG(`Ready. Customer display: http://${ip}:${port}/display`);
    },

    _iotOnMessage(msg) {
        if (msg.type === "barcode_scanned" || msg.type === "rfid_scanned") {
            const b = msg.value || msg.data?.value || "";
            if (!b) return;
            // RFID: try customer lookup first, fall back to normal barcode inject
            if (msg.type === "rfid_scanned") {
                this._iotRfidHandleCustomer(b);
            } else {
                injectBarcode(b);
            }
        } else if (msg.type === "connection_success") {
            LOG("Pi handshake OK");
        }
    },

    async _iotRfidHandleCustomer(barcode) {
        // 1. Try to find a partner with this barcode
        try {
            const partners = await this.env.services.orm.searchRead(
                "res.partner",
                [["barcode", "=", barcode]],
                ["id", "name", "barcode"],
                { limit: 1 }
            );
            if (partners.length) {
                const partner = partners[0];
                LOG(`RFID customer match: ${partner.name} (id=${partner.id})`);
                // Get the full partner object from POS loaded partners
                let posPartner = this.models["res.partner"]?.get(partner.id)
                              || this.partners?.find?.(p => p.id === partner.id)
                              || null;
                // If not in POS cache, load it
                if (!posPartner) {
                    await this.env.services.orm.read(
                        "res.partner", [partner.id],
                        ["name", "barcode", "street", "city", "phone", "email",
                         "property_product_pricelist", "customer_rank"]
                    ).then(rows => {
                        posPartner = rows[0] || null;
                    }).catch(() => {});
                }
                const order = this.selectedOrder;
                if (order && posPartner) {
                    // Cyllo 17 POS — set partner on order
                    if (typeof order.set_partner === "function") {
                        order.set_partner(posPartner);
                    } else if (typeof order.setPartner === "function") {
                        order.setPartner(posPartner);
                    } else {
                        order.partner = posPartner;
                        order.partner_id = posPartner.id;
                    }
                    LOG(`✓ Customer set on order: ${partner.name}`);
                    // Show brief notification
                    try {
                        this.env.services.notification?.add(
                            `Customer: ${partner.name}`,
                            { type: "success", sticky: false }
                        );
                    } catch {}
                }
                return; // handled — don't fall through to barcode inject
            }
        } catch (e) {
            WARN("RFID customer lookup failed:", e.message);
        }
        // 2. No customer match — treat as normal barcode (product lookup etc.)
        LOG("RFID: no customer match, injecting as barcode");
        injectBarcode(barcode);
    },

    _iotSubscribeBus() {
        try {
            this.env.services.orm
                .searchRead("iot.box", [["state","=","connected"]], ["id"], { limit:1 })
                .then(rows => {
                    if (!rows.length) return;
                    const ch  = `iot.box.${rows[0].id}`;
                    const bus = this.env.services.bus_service;
                    if (!bus) return;
                    bus.subscribe(ch, (p) => {
                        const d = p.data || p;
                        if (d.type === "barcode_scanned" || d.type === "rfid_scanned") {
                            const v = d.data?.value || d.value || "";
                            if (v) injectBarcode(v);
                        }
                    });
                    if (bus.addChannel) bus.addChannel(ch);
                    LOG("Bus fallback:", ch);
                }).catch(() => {});
        } catch {}
    },

    // ── Poll order every 500ms → push to display ──────────────────────────────

    _iotWatchOrder() {
        let lastHash = "";
        this._iotWatchInterval = setInterval(() => {
            if (!this._iotReady || !this._iotWS) return;
            try {
                const order = this.selectedOrder;
                if (!order) return;
                const currency = this.currency?.symbol
                              || this.config?.currency_id?.[1] || "";
                const data = orderToDisplay(order, currency);
                if (!data) return;
                const hash = JSON.stringify(data);
                if (hash === lastHash) return;
                lastHash = hash;
                this._iotWS.send({ type: "display_update", data });
                LOG("display_update →", data.lines.length, "lines, total:", data.total);
            } catch {}
        }, 500);
    },

    // ── New order → clear display ─────────────────────────────────────────────

    async newOrder() {
        const r = await super.newOrder(...arguments);
        try { this._iotWS?.send({ type: "display_clear" }); } catch {}
        return r;
    },

    // ── Cleanup on session close ──────────────────────────────────────────────

    async closePos() {
        if (this._iotWatchInterval) {
            clearInterval(this._iotWatchInterval);
            this._iotWatchInterval = null;
        }
        return super.closePos?.(...arguments);
    },

});

// ─────────────────────────────────────────────────────────────────────────────
// PaymentScreen patch
// showPaymentScreen and validateOrder live here in Cyllo 17, NOT on PosStore.
// currentOrder is the correct property (not selectedOrder) in PaymentScreen.
// ─────────────────────────────────────────────────────────────────────────────

patch(PaymentScreen.prototype, {

    // ── When payment screen opens → show amount due on customer display ───────
    setup() {
        super.setup(...arguments);
        try {
            const store    = this.pos;
            const order    = store.selectedOrder || store.currentOrder;
            const currency = store.currency?.symbol || "";
            const amount   = orderTotal(order);
            if (store._iotWS && order) {
                store._iotWS.send({ type: "display_payment", data: { amount, currency } });
                LOG("display_payment →", currency, amount);
            }
        } catch(e) { WARN("display_payment setup error:", e.message); }
    },

    // ── Validate payment → thank you screen + cash drawer ────────────────────
    async validateOrder(isForceValidate) {
        // Capture order and iot refs BEFORE super call (order may change after)
        let iotWS   = null;
        let iotAddr = null;
        let hasCash = false;
        try {
            const store = this.pos;
            const order = store.selectedOrder || store.currentOrder;
            iotWS   = store._iotWS;
            iotAddr = store._iotAddr;
            if (order) {
                const plRaw = order.paymentlines;
                const plArr = plRaw instanceof Map ? [...plRaw.values()]
                            : Array.isArray(plRaw) ? plRaw : [];
                hasCash = plArr.some(l =>
                    l.payment_method?.is_cash_count ||
                    l.payment_method?.type === "cash"
                );
            }
        } catch(e) { WARN("validateOrder pre-capture error:", e.message); }

        const r = await super.validateOrder(...arguments);

        // Send display events AFTER successful validation
        try {
            if (iotWS) {
                iotWS.send({
                    type: "display_thankyou",
                    data: { message: "Thank you! Please come again." }
                });
                LOG("display_thankyou sent");
            }
            if (hasCash && iotAddr) {
                fetch(
                    `http://${iotAddr.ip}:${iotAddr.port}/hw_proxy/open_cashbox`,
                    { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }
                ).catch(() => {});
                LOG("Cash drawer triggered");
            }
        } catch(e) { WARN("validateOrder post error:", e.message); }

        return r;
    },
});
