#!/usr/bin/env bash
# Deploy birdcam to the feeder Pi. Idempotent; safe to rerun after edits.
#   ./deploy.sh                 # uses pi@birdfeeder.local
#   PI=pi@<pi-ip> ./deploy.sh
# Does NOT touch /etc/birdfeeder/mqtt.env (credentials) or an existing
# /etc/birdfeeder/birdcam.toml unless FORCE_CONFIG=1.
set -euo pipefail
PI=${PI:-pi@birdfeeder.local}
HERE=$(cd "$(dirname "$0")" && pwd)
SSH="timeout 120s ssh -o ConnectTimeout=10"

timeout 60s scp -q "$HERE/birdcam.py" "$HERE/digest.py" "$HERE/birdid.py" "$HERE/gallery.py" "$HERE/birdcam.service" "$HERE/birdcam.toml" "$HERE"/system/* "$PI:/tmp/"
$SSH "$PI" "FORCE_CONFIG=${FORCE_CONFIG:-0} bash -s" <<'REMOTE'
set -euo pipefail
if ! dpkg -s python3-picamera2 python3-paho-mqtt python3-numpy smbclient >/dev/null 2>&1; then
  sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    python3-picamera2 python3-paho-mqtt python3-numpy smbclient
fi
id birdcam >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin \
  --groups video birdcam
sudo install -d -m 755 /opt/birdcam /etc/birdfeeder
sudo install -m 755 /tmp/birdcam.py /opt/birdcam/birdcam.py
sudo install -m 755 /tmp/digest.py /opt/birdcam/digest.py
sudo install -m 644 /tmp/birdid.py /tmp/gallery.py /opt/birdcam/
sudo install -m 644 /tmp/birdfeeder-digest.service /tmp/birdfeeder-digest.timer /etc/systemd/system/
sudo install -m 644 /tmp/birdcam.service /etc/systemd/system/birdcam.service
if [ ! -f /etc/birdfeeder/birdcam.toml ] || [ "$FORCE_CONFIG" = 1 ]; then
  sudo install -m 644 /tmp/birdcam.toml /etc/birdfeeder/birdcam.toml
fi
if [ ! -f /etc/birdfeeder/mqtt.env ]; then
  echo "WARNING: /etc/birdfeeder/mqtt.env missing; see README (MQTT credentials)" >&2
fi
# Outage diagnostics: persistent journal, hardware watchdog, netwatch heartbeat.
sudo install -d /etc/systemd/journald.conf.d /var/log/journal
# 90- so it loads after Raspberry Pi OS's own Storage=volatile drop-in.
sudo rm -f /etc/systemd/journald.conf.d/10-birdfeeder-journal.conf /etc/systemd/system.conf.d/10-birdfeeder-watchdog.conf
sudo install -m 644 /tmp/90-birdfeeder-journal.conf /etc/systemd/journald.conf.d/
sudo install -m 755 /tmp/birdfeeder-netwatch.sh /tmp/birdfeeder-cleanup.sh /usr/local/sbin/
sudo install -m 644 /tmp/birdfeeder-cleanup.service /tmp/birdfeeder-cleanup.timer /etc/systemd/system/
sudo install -m 644 /tmp/birdfeeder-netwatch.service /tmp/birdfeeder-netwatch.timer /etc/systemd/system/
sudo systemctl restart systemd-journald
sudo journalctl --flush
rm -f /tmp/birdcam.py /tmp/digest.py /tmp/birdid.py /tmp/gallery.py /tmp/birdfeeder-digest.* /tmp/birdcam.service /tmp/birdcam.toml /tmp/90-birdfeeder-*.conf /tmp/birdfeeder-netwatch.* /tmp/birdfeeder-cleanup.*
sudo systemctl daemon-reload
sudo systemctl enable birdcam.service >/dev/null
sudo systemctl enable --now birdfeeder-netwatch.timer birdfeeder-cleanup.timer >/dev/null
if [ -f /etc/birdfeeder/email.env ]; then sudo systemctl enable --now birdfeeder-digest.timer >/dev/null
else echo "NOTE: /etc/birdfeeder/email.env missing; daily email disabled (see README)" >&2; fi
sudo systemctl restart birdcam.service
sleep 8
systemctl --no-pager --lines=15 status birdcam.service || true
REMOTE
