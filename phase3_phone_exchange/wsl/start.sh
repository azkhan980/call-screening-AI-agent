#!/usr/bin/env bash
# Starts Asterisk and the screening agent. Run by start_exchange.bat (as root).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
P3="$(dirname "$HERE")"
VENV=/opt/callscreener-venv

# ---- Phase 4A secure mode: Tailscale first (the exchange listens on its address)
if [ -f /etc/asterisk/screener_secure_mode ] && command -v tailscale >/dev/null; then
  if ! pgrep -x tailscaled >/dev/null; then
    if [ -d /run/systemd/system ]; then systemctl start tailscaled
    else nohup tailscaled --state=/var/lib/tailscale/tailscaled.state >/var/log/tailscaled.log 2>&1 &
    fi
    sleep 4
  fi
  read -r TS_NAME TS_IP_SAVED < /etc/asterisk/screener_secure_mode
  TS_IP_NOW="$(tailscale ip -4 2>/dev/null | head -1)"
  echo "Tailscale: ${TS_IP_NOW:-NOT CONNECTED}  (${TS_NAME})"
  if [ -z "$TS_IP_NOW" ]; then
    echo "  Tailscale is not connected, so your phone can't reach the exchange. Run 4A_1_setup_tailscale.bat."
  elif [ "$TS_IP_NOW" != "$TS_IP_SAVED" ]; then
    echo "  Tailscale address changed: run 4A_2_secure_exchange.bat again."
  fi
  # renew the 90-day certificate when it has less than 30 days left (no-op otherwise)
  tailscale cert --min-validity 720h --cert-file /etc/asterisk/keys/exchange.crt \
     --key-file /etc/asterisk/keys/exchange.key "$TS_NAME" >/dev/null 2>&1 \
     && chown asterisk:asterisk /etc/asterisk/keys/exchange.* && chmod 640 /etc/asterisk/keys/exchange.key
  command -v fail2ban-client >/dev/null && { fail2ban-client ping >/dev/null 2>&1 || fail2ban-client start >/dev/null 2>&1; }
fi

if ! pgrep -x asterisk >/dev/null; then
  echo "Starting Asterisk..."
  asterisk -U asterisk -G asterisk
  sleep 3
else
  asterisk -rx "core reload" >/dev/null
fi
asterisk -rx "pjsip show endpoints" 2>/dev/null | grep -E "Endpoint:  (owner|caller)" || true
echo
echo "Phones signed in:"
asterisk -rx "pjsip show contacts" 2>/dev/null | grep -E "Contact:" || echo "  (none yet - open Linphone / MicroSIP)"
echo
cd "$P3/src"
exec "$VENV/bin/python" exchange_agent.py
