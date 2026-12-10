#!/bin/bash
# Runs every minute (birdfeeder-netwatch.timer). Logs a heartbeat to the
# journal and heals Wi-Fi. Reading an outage afterwards:
#   journalctl -b -1 -t netwatch
#   heartbeats just stop          -> power was lost
#   "gateway unreachable" climbing -> Wi-Fi/network dropped while the Pi ran
set -u
STATE=/run/netwatch.fails
GW=$(ip -4 route show default | awk '{print $3; exit}')
fails=$(cat "$STATE" 2>/dev/null || echo 0)
rssi=$(awk '/wlan0/{print int($4)}' /proc/net/wireless)
thr=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2)
temp=$(vcgencmd measure_temp 2>/dev/null | cut -d= -f2)
if [ -n "$GW" ] && ping -c 2 -W 3 "$GW" >/dev/null 2>&1; then
  [ "$fails" -gt 0 ] && logger -t netwatch "gateway back after $fails failed checks"
  echo 0 > "$STATE"
  logger -t netwatch "ok gw=$GW rssi=${rssi:-?}dBm temp=$temp throttled=$thr"
  exit 0
fi
fails=$((fails + 1)); echo "$fails" > "$STATE"
logger -t netwatch "gateway unreachable ($fails) gw=${GW:-none} rssi=${rssi:-?}dBm temp=$temp throttled=$thr state=$(nmcli -g GENERAL.STATE dev show wlan0)"
if [ "$fails" -eq 3 ] || [ "$fails" -eq 6 ]; then
  conn=$(nmcli -g NAME con show | head -1)
  logger -t netwatch "reconnecting Wi-Fi ($conn)"
  nmcli con up "$conn" >/dev/null 2>&1 || { nmcli radio wifi off; sleep 3; nmcli radio wifi on; }
elif [ "$fails" -ge 10 ]; then
  msg="netwatch: $(date) rebooting after $fails min without gateway (rssi=${rssi:-?} throttled=$thr)"
  logger -t netwatch "$msg"
  echo "$msg" >> /boot/firmware/diag.txt; sync
  systemctl reboot
fi
