#!/usr/bin/env bash
# Phase 4A step 2: switch the exchange to encrypted-only mode.
#   TLS certificate from Tailscale (trusted Let's Encrypt cert), TLS + SRTP required
#   for your phone, plain SIP only on 127.0.0.1, brute-force blocking with fail2ban.
# Run by 4A_2_secure_exchange.bat (as root inside WSL). Safe to run again (renews things).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
P4="$(dirname "$HERE")"
P3="$(dirname "$P4")/phase3_phone_exchange"
ETC=/etc/asterisk
KEYS=$ETC/keys
if [ "$(id -u)" != "0" ]; then echo "Run as root."; exit 1; fi
[ -f "$ETC/screener_accounts.env" ] || { echo "Run Phase 3 setup first."; exit 1; }

# ---- Tailscale address, name and certificate (TEST_* variables are for testing only)
if [ -n "${TEST_TS_IP:-}" ]; then
  TS_IP="$TEST_TS_IP"; NAME="${TEST_NAME:-test.local}"
else
  pgrep -x tailscaled >/dev/null || { [ -d /run/systemd/system ] && systemctl start tailscaled || \
     (nohup tailscaled --state=/var/lib/tailscale/tailscaled.state >/var/log/tailscaled.log 2>&1 &); sleep 3; }
  TS_IP="$(tailscale ip -4 2>/dev/null | head -1 || true)"
  NAME="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  [ -n "$TS_IP" ] && [ -n "$NAME" ] || { echo "Tailscale is not connected. Run 4A_1_setup_tailscale.bat first."; exit 1; }
fi

echo "== 1/5 TLS certificate for $NAME"
mkdir -p "$KEYS"
if [ -z "${TEST_TS_IP:-}" ]; then
  if ! tailscale cert --cert-file "$KEYS/exchange.crt" --key-file "$KEYS/exchange.key" "$NAME"; then
    echo
    echo "Could not get a certificate. In the Tailscale admin console (login.tailscale.com),"
    echo "open DNS and turn on MagicDNS and 'HTTPS Certificates', then run this again."
    exit 1
  fi
fi
chown -R asterisk:asterisk "$KEYS"
chmod 750 "$KEYS"; chmod 640 "$KEYS/exchange.key"

echo "== 2/5 Encrypted-only Asterisk config"
# shellcheck disable=SC1090
source "$ETC/screener_accounts.env"
sed -e "s/__OWNER_PASS__/$OWNER_PASS/" -e "s/__CALLER_PASS__/$CALLER_PASS/" -e "s/__TS_IP__/$TS_IP/g" \
    "$P4/asterisk/pjsip-secure.conf.tmpl" > "$ETC/pjsip.conf"
chown asterisk:asterisk "$ETC/pjsip.conf"; chmod 640 "$ETC/pjsip.conf"
echo "$NAME $TS_IP" > "$ETC/screener_secure_mode"   # Phase 3 setup will not undo this

echo "== 3/5 Brute-force blocking (fail2ban)"
export DEBIAN_FRONTEND=noninteractive
command -v fail2ban-client >/dev/null || apt-get install -y -qq fail2ban iptables >/dev/null
cp "$P4/fail2ban/asterisk.local" /etc/fail2ban/jail.d/asterisk.local

echo "== 4/5 Restarting the exchange"
asterisk -rx "core stop now" >/dev/null 2>&1 || true
sleep 2
asterisk -U asterisk -G asterisk
sleep 4
fail2ban-client ping >/dev/null 2>&1 && fail2ban-client reload >/dev/null 2>&1 || fail2ban-client start >/dev/null 2>&1 || true
asterisk -rx "pjsip show transports" | grep -E "transport-(udp|tls)" || true

echo "== 5/5 Updating accounts.txt"
OLD="$P3/accounts.txt"
cat > "$OLD" <<TXT
YOUR PRIVATE PHONE EXCHANGE - ACCOUNT DETAILS  (SECURE MODE, Phase 4A)
(Keep this file private. Don't share it or upload it to GitHub.)

The exchange is reachable ONLY through Tailscale. Keep the Tailscale app
connected on your phone (it works on any Wi-Fi or mobile data).

1) LINPHONE on your Android phone  (this is YOU)
   Username         : owner
   Password         : $OWNER_PASS
   Domain           : $NAME
   Transport        : TLS
   Media encryption : SRTP  (and turn ON "media encryption mandatory")

2) MICROSIP on the laptop  (plays the PERSON CALLING you; stays inside the laptop)
   Username : caller
   Password : $CALLER_PASS
   Domain   : 127.0.0.1
   Transport: UDP

How to test
   MicroSIP: dial 1000 (or any number to pretend it is calling)
   Linphone: dial 100 for the echo test
TXT
chmod 600 "$OLD" 2>/dev/null || true
echo
echo "Secure mode ON."
echo "  Phone address : $NAME  (Tailscale $TS_IP, port 5061, TLS + SRTP)"
echo "  Updated details in phase3_phone_exchange\\accounts.txt"
