#!/bin/bash
# Deploy IoT server files to the correct location on the Pi
# Run this ON the Pi: cd ~/iot_box_os && bash deploy_to_pi.sh

set -e
IOT_DIR="/home/iotbox/iot_server"
SRC_DIR="$(cd "$(dirname "$0")/server" && pwd)"

echo "=== Deploying from $SRC_DIR to $IOT_DIR ==="

# Core server files
sudo cp "$SRC_DIR/main.py"           "$IOT_DIR/main.py"
sudo cp "$SRC_DIR/cyllo_connector.py" "$IOT_DIR/cyllo_connector.py"
sudo cp "$SRC_DIR/device_manager.py" "$IOT_DIR/device_manager.py"

# Drivers
sudo cp "$SRC_DIR/drivers/"*.py      "$IOT_DIR/drivers/"

# Static files — copy individually so we can verify
sudo cp "$SRC_DIR/static/shopfloor.html" "$IOT_DIR/static/shopfloor.html"
sudo cp "$SRC_DIR/static/kiosk.html"     "$IOT_DIR/static/kiosk.html"
sudo cp "$SRC_DIR/static/display.html"   "$IOT_DIR/static/display.html"
sudo cp "$SRC_DIR/static/index.html"     "$IOT_DIR/static/index.html"
sudo cp "$SRC_DIR/static/kitchen_display.html" "$IOT_DIR/static/kitchen_display.html"


# Verify the right version is deployed
echo ""
echo "=== Verifying deployed files ==="
echo -n "shopfloor.html contains 'doCylloLogin': "
grep -c "doCylloLogin" "$IOT_DIR/static/shopfloor.html" && echo "✓ NEW VERSION" || echo "✗ OLD VERSION"

echo -n "shopfloor.html does NOT contain 'Authenticating': "
grep -c "Authenticating" "$IOT_DIR/static/shopfloor.html" 2>/dev/null && echo "✗ OLD VERSION STILL THERE" || echo "✓ CONFIRMED NEW"

echo -n "kiosk.html uses redirect (no iframe): "
grep -c "window.location.href" "$IOT_DIR/static/kiosk.html" && echo "✓ NEW VERSION" || echo "✗ OLD VERSION"

echo ""
echo "=== Restarting iot-server ==="
sudo systemctl restart iot-server
sleep 2
sudo systemctl status iot-server --no-pager

echo ""
echo "Done. Open: http://$(hostname -I | awk '{print $1}'):8069/shopfloor"
echo "In browser: Ctrl+Shift+R to force-reload (clear cache)"
