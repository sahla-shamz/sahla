#!/bin/bash
# ============================================================
#  Community IoT Box Setup
#  Run on Raspberry Pi OS Lite (Bookworm, 64-bit):
#    cd ~/iot_box_os && sudo bash setup_iot_box.sh
# ============================================================
set -e

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}[OK]${NC}   $1"; }
info() { echo -e "${YELLOW}[..]${NC}   $1"; }
fail() { echo -e "${RED}[FAIL]${NC} $1"; exit 1; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IOT_USER="iotbox"
IOT_DIR="/home/$IOT_USER/iot_server"
VENV="/home/$IOT_USER/venv"
PORT=8069

echo "================================================"
echo "  Community IoT Box Setup"
echo "================================================"
echo ""

# ── 1. System packages (NO python3-evdev from apt — broken on 64-bit) ─────────
info "Installing system packages..."
apt-get update -qq
apt-get install -y \
    python3 python3-pip python3-venv python3-dev \
    libusb-1.0-0 libusb-dev \
    libudev-dev \
    avahi-daemon nginx curl \
    network-manager usbutils \
    pcscd libpcsclite-dev \
    build-essential 2>/dev/null
systemctl enable --now pcscd
ok "System packages installed"

# ── 2. User ────────────────────────────────────────────────────────────────────
if ! id "$IOT_USER" &>/dev/null; then
    useradd -m -s /bin/bash "$IOT_USER"
    ok "Created user $IOT_USER"
else
    ok "User $IOT_USER exists"
fi
for grp in input plugdev lp dialout usb; do
    groupadd -f "$grp"
    usermod -aG "$grp" "$IOT_USER" 2>/dev/null || true
done
ok "Groups: input plugdev lp dialout usb"

# ── 3. udev rules ──────────────────────────────────────────────────────────────
cat > /etc/udev/rules.d/99-iot.rules << 'EOF'
SUBSYSTEM=="input",  MODE="0664", GROUP="input"
SUBSYSTEM=="usb",    MODE="0664", GROUP="plugdev"
SUBSYSTEM=="hidraw", MODE="0664", GROUP="plugdev"
SUBSYSTEM=="tty",    MODE="0664", GROUP="dialout"
EOF
udevadm control --reload-rules && udevadm trigger
ok "udev rules set"

# ── 4. Copy server files ───────────────────────────────────────────────────────
info "Copying server files to $IOT_DIR..."
mkdir -p "$IOT_DIR/drivers" "$IOT_DIR/static"
# Copy server contents (not the shell scripts)
cp -r "$SCRIPT_DIR/server/." "$IOT_DIR/"
chown -R "$IOT_USER:$IOT_USER" "/home/$IOT_USER"
ok "Server files installed at $IOT_DIR"

# ── 5. Python venv + pip packages ─────────────────────────────────────────────
info "Creating Python virtual environment..."
python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --upgrade pip --quiet
ok "venv created at $VENV"

info "Installing Python packages (this may take 2-3 minutes)..."
# evdev MUST be installed via pip on 64-bit Pi — apt package is broken
"$VENV/bin/pip" install evdev --quiet
"$VENV/bin/pip" install flask flask-cors flask-sock requests --quiet
"$VENV/bin/pip" install pyserial --quiet 2>/dev/null || true
"$VENV/bin/pip" install python-escpos --quiet 2>/dev/null || true
"$VENV/bin/pip" install Pillow --quiet 2>/dev/null || true
"$VENV/bin/pip" install pyusb --quiet 2>/dev/null || true
"$VENV/bin/pip" install pyscard --quiet 2>/dev/null || true
ok "Python packages installed"

# ── 6. systemd service ────────────────────────────────────────────────────────
info "Creating systemd service..."
cat > /etc/systemd/system/iot-server.service << EOF
[Unit]
Description=Community IoT Box Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$IOT_USER
WorkingDirectory=$IOT_DIR
ExecStart=$VENV/bin/python3 -u $IOT_DIR/main.py
Restart=always
RestartSec=5
Environment=IOT_PORT=$PORT
Environment=PYTHONUNBUFFERED=1
StandardOutput=journal
StandardError=journal
SyslogIdentifier=iot-server
SupplementaryGroups=input plugdev lp dialout

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable iot-server
ok "systemd service enabled"

# ── 7. nginx reverse proxy ────────────────────────────────────────────────────
info "Configuring nginx (port 80 → $PORT)..."
cat > /etc/nginx/sites-available/iot-box << EOF
server {
    listen 80 default_server;
    server_name _;
    client_max_body_size 64M;
    location / {
        proxy_pass         http://127.0.0.1:$PORT;
        proxy_http_version 1.1;
        proxy_set_header   Upgrade \$http_upgrade;
        proxy_set_header   Connection "upgrade";
        proxy_set_header   Host \$host;
        proxy_read_timeout 300s;
    }
}
EOF
ln -sf /etc/nginx/sites-available/iot-box /etc/nginx/sites-enabled/default
nginx -t && systemctl restart nginx
ok "nginx configured"

# ── 8. Start server ───────────────────────────────────────────────────────────
info "Starting IoT server..."
systemctl start iot-server
sleep 4

if ! systemctl is-active --quiet iot-server; then
    echo ""
    echo "ERROR — iot-server failed to start. Logs:"
    journalctl -u iot-server -n 40 --no-pager
    exit 1
fi
ok "iot-server running"

# ── 9. Self-test ──────────────────────────────────────────────────────────────
echo ""
info "Testing endpoints..."
sleep 2

PASS=0; FAIL=0
check() {
    local label=$1 method=$2 url=$3 expect=$4
    local r
    if [ "$method" = "GET" ]; then
        r=$(curl -sf --max-time 5 "$url" 2>/dev/null || echo "")
    else
        r=$(curl -sf --max-time 5 -X POST "$url" \
            -H "Content-Type: application/json" -d '{}' 2>/dev/null || echo "")
    fi
    if echo "$r" | grep -q "$expect" 2>/dev/null; then
        ok "$label"
        ((PASS++)) || true
    else
        echo -e "${RED}[FAIL]${NC} $label  (got: ${r:0:80})"
        ((FAIL++)) || true
    fi
}

BASE="http://localhost:$PORT"
check "GET  /hw_proxy/hello"             GET  "$BASE/hw_proxy/hello"                        "status"
check "POST /hw_proxy/handshake"         POST "$BASE/hw_proxy/handshake"                    "version"
check "POST /hw_proxy/customer_facing_display" POST "$BASE/hw_proxy/customer_facing_display" "result"
check "POST /hw_proxy/scanner_read"      POST "$BASE/hw_proxy/scanner_read_last_received_data" "result"
check "GET  /hw_drivers/list_devices"    GET  "$BASE/hw_drivers/list_devices"               "{"

echo ""
IP=$(hostname -I | awk '{print $1}')
echo "================================================"
echo " Setup complete!  ($PASS passed, $FAIL failed)"
echo ""
echo "  Box IP:   $IP"
echo "  Web UI:   http://$IP/ui"
echo "  Direct:   http://$IP:$PORT"
echo ""
echo "  Next steps:"
echo "  1. Copy cyllo_module → Cyllo addons/community_iot"
echo "  2. Install module: -i community_iot"
echo "  3. Set web.base.url to http://YOUR_CYLLO_IP:8069"
echo "  4. IoT → IoT Boxes → New → IP=$IP Port=$PORT → Connect"
echo "  5. POS Settings → IoT Box → IP=$IP"
echo ""
echo "  Logs: sudo journalctl -u iot-server -f"
echo "================================================"
