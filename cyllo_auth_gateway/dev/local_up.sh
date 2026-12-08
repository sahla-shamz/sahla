#!/bin/bash
# Bring up the local test rig: mock Next.js site + Odoo.
#   ./local_up.sh <odoo_root> <conf> <db> [mode]
# mode: nextjs (default) | odoo2odoo
set -u
ROOT="${1:-/home/cybrosys/Desktop/odoo-17.0}"
CONF="${2:?path to an odoo conf}"
DB="${3:?database name}"
MODE="${4:-nextjs}"
SECRET='local-dev-secret-CHANGE-ME'
PORT=8071
DEV="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT" || exit 1

# Free our ports without matching this script's own command line.
for p in "$PORT" 9000; do
  pids=$(ss -ltnpH "sport = :$p" 2>/dev/null | grep -oP 'pid=\K[0-9]+' | sort -u)
  [ -n "$pids" ] && kill $pids 2>/dev/null
done
sleep 2

nohup myvenv/bin/python "$DEV/mock_nextjs_callback.py" \
      "$SECRET" "http://localhost:$PORT" 9000 > /tmp/cyllo_mock_nextjs.log 2>&1 &
nohup myvenv/bin/python odoo-bin -c "$CONF" -d "$DB" \
      --http-port="$PORT" --log-level=warn > /tmp/cyllo_odoo_dev.log 2>&1 &

for i in $(seq 1 60); do
  curl -s -o /dev/null -m 2 "http://localhost:$PORT/login" && break
  sleep 1
done

echo "mode='$MODE'; exec(open('$DEV/set_mode.py').read())" | \
  myvenv/bin/python odoo-bin shell -c "$CONF" -d "$DB" --log-level=error --no-http 2>/dev/null \
  | grep 'mode ='

cat <<EOF

  Odoo (login.cyllo.com)  http://localhost:$PORT
  Mock site (cyllo.com)   http://127.0.0.1:9000
  logs                    /tmp/cyllo_odoo_dev.log  /tmp/cyllo_mock_nextjs.log

  Try in a browser:
    http://localhost:$PORT/login?return_to=http%3A%2F%2F127.0.0.1%3A9000%2Fdashboard
EOF
