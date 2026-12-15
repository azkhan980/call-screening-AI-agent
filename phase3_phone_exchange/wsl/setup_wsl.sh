#!/usr/bin/env bash
# One-time setup inside WSL Ubuntu. Run by 3_setup_exchange.bat (as root).
# Installs Asterisk + Python packages, creates random passwords, writes the
# Asterisk config, and saves your phone account details to accounts.txt.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
P3="$(dirname "$HERE")"
VENV=/opt/callscreener-venv
ETC=/etc/asterisk

if [ "$(id -u)" != "0" ]; then echo "Run as root (3_setup_exchange.bat does this)."; exit 1; fi

echo "== 1/5 Installing Asterisk and Python (a few minutes the first time)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq asterisk python3-venv python3-pip >/dev/null

echo "== 2/5 Python packages (same versions as on Windows)"
[ -d "$VENV" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r "$HERE/requirements-linux.txt"

echo "== 3/5 Passwords and Asterisk config"
mkdir -p "$ETC/original-backup"
for f in pjsip.conf extensions.conf rtp.conf modules.conf; do
  [ -f "$ETC/original-backup/$f" ] || cp "$ETC/$f" "$ETC/original-backup/$f" 2>/dev/null || true
done
SECRETS="$ETC/screener_accounts.env"
if [ ! -f "$SECRETS" ]; then
  echo "OWNER_PASS=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 20)" >  "$SECRETS"
  echo "CALLER_PASS=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 20)" >> "$SECRETS"
  chmod 600 "$SECRETS"
fi
# shellcheck disable=SC1090
source "$SECRETS"
if [ -f "$ETC/screener_secure_mode" ]; then
  echo "   (secure mode from Phase 4 is on: keeping the encrypted pjsip.conf)"
else
  sed -e "s/__OWNER_PASS__/$OWNER_PASS/" -e "s/__CALLER_PASS__/$CALLER_PASS/" \
      "$P3/asterisk/pjsip.conf.tmpl" > "$ETC/pjsip.conf"
fi
cp "$P3/asterisk/extensions.conf" "$ETC/extensions.conf"
cp "$P3/asterisk/rtp.conf" "$ETC/rtp.conf"
# switch off unused phone drivers (old SIP driver, IAX2, Skinny...) so only PJSIP listens
[ -f "$ETC/original-backup/modules.conf" ] || cp "$ETC/modules.conf" "$ETC/original-backup/modules.conf"
# the noload lines must go inside the [modules] section, right after its header
awk -v f="$P3/asterisk/modules-hardening.conf" \
  '{print} /^\[modules\]/{while((getline l < f)>0) print l}' \
  "$ETC/original-backup/modules.conf" > "$ETC/modules.conf"
# Asterisk Manager (remote control port 5038) is not used: turn it off
[ -f "$ETC/original-backup/manager.conf" ] || cp "$ETC/manager.conf" "$ETC/original-backup/manager.conf"
printf '[general]\nenabled = no\n' > "$ETC/manager.conf"
chown asterisk:asterisk "$ETC/manager.conf"
chown asterisk:asterisk "$ETC/pjsip.conf" "$ETC/extensions.conf" "$ETC/rtp.conf" "$ETC/modules.conf"
chmod 640 "$ETC/pjsip.conf"

echo "== 4/5 Folders for sounds and recordings"
mkdir -p /usr/share/asterisk/sounds/screener /var/spool/asterisk/screener
chown asterisk:asterisk /var/spool/asterisk/screener
chmod 770 /var/spool/asterisk/screener

echo "== 5/5 Your account details"
if [ -f "$ETC/screener_secure_mode" ]; then
  echo "   (secure mode is on: accounts.txt is managed by Phase 4)"
  echo; echo "Setup done."; exit 0
fi
IP="$( (ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}') || true)"
[ -n "$IP" ] || IP="$( (hostname -I 2>/dev/null | awk '{print $1}') || true)"
cat > "$P3/accounts.txt" <<TXT
YOUR PRIVATE PHONE EXCHANGE - ACCOUNT DETAILS
(Keep this file private. Don't share it or upload it to GitHub.)

Laptop address on your Wi-Fi: ${IP:-unknown}
  If your laptop gets a new address later, run 3_setup_exchange.bat again
  to refresh this file, then update the Domain in both apps.

1) LINPHONE on your Android phone  (this is YOU, approved calls ring here)
   Username : owner
   Password : $OWNER_PASS
   Domain   : ${IP:-<laptop IP>}
   Transport: UDP

2) MICROSIP on the laptop  (this plays the PERSON CALLING you)
   Username : caller
   Password : $CALLER_PASS
   Domain   : 127.0.0.1
   Transport: UDP

How to test
   In MicroSIP dial 1000          -> a call from an unknown local number
   In MicroSIP dial 03001234567   -> pretend that number is calling
   In Linphone dial 100           -> echo test (you hear yourself)
TXT
chmod 600 "$P3/accounts.txt" 2>/dev/null || true

echo
echo "Setup done. Account details saved in phase3_phone_exchange\\accounts.txt"
