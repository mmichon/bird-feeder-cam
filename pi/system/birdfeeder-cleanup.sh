#!/bin/bash
# Daily housekeeping so nothing on the Pi grows without bound.
# (Media is pruned by birdcam itself; the journal is capped by journald.conf.d.)
set -u
# diag.txt lives on the 505 MB FAT boot partition and is appended to every boot
# and by netwatch; keep the newest 3000 lines (~300 KB).
f=/boot/firmware/diag.txt
if [ -f "$f" ] && [ "$(wc -l <"$f")" -gt 3000 ]; then
  tail -n 3000 "$f" >"$f.tmp" && mv "$f.tmp" "$f" && sync
fi
apt-get clean
journalctl --vacuum-time=30d --vacuum-size=100M >/dev/null 2>&1
find /var/log -type f \( -name "*.gz" -o -name "*.[0-9]" \) -mtime +30 -delete
find /tmp /var/tmp -type f -mtime +7 -delete 2>/dev/null
exit 0
