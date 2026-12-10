# birdcam: Pi software for the Nook bird feeder

`birdcam` is a single Python service on the feeder's Raspberry Pi Zero 2 W. It watches the perch, saves a still and a short clip of each visit, and shows up in Home Assistant through MQTT discovery. No HA YAML is required.

```
camera ─┬─ lores 320x180 ──> motion detector (numpy, 5 Hz) ──> visit start/end
        ├─ main 1080p ─────> H.264 HW encoder ─> 3 s RAM ring buffer ─> MP4 per visit
        └─ main 1080p ─────> JPEG still, 1 s into each visit
                                   │
            /var/lib/birdfeeder/media/YYYY-MM-DD/HHMMSS.{jpg,mp4}  (pruned by age/size)
            http://birdfeeder.local:8080/        (gallery of bird visits; day folders below)
            MQTT birdfeeder/# ───> Home Assistant (discovery)
```

## Files

| File | Installed to | |
|---|---|---|
| `birdcam.py` | `/opt/birdcam/birdcam.py` | the service |
| `birdcam.toml` | `/etc/birdfeeder/birdcam.toml` | tunables (thresholds, focus, retention); defaults are in `birdcam.py` too |
| `birdcam.service` | `/etc/systemd/system/` | runs as the `birdcam` system user (group `video`), with a systemd watchdog |
| `birdid.py` | `/opt/birdcam/` | bird identification (Gemini), shared by the service and the digest |
| `gallery.py` | `/opt/birdcam/` | writes the gallery page (`<media>/index.html`) and thumbnails |
| `deploy.sh` | — | run from the Mac; idempotent |
| `ha/visit_notification.yaml` | — | the two push-notification automations (arrival push, then the video update) |

Not in git: `/etc/birdfeeder/mqtt.env` (broker host, user, password; mode 600). State (the capture switch and visit counters) lives in `/var/lib/birdfeeder/state.json`.

## Deploy

```bash
cd pi && ./deploy.sh
```

`deploy.sh` copies the files over and installs `python3-picamera2`, `python3-paho-mqtt` and `python3-numpy` if they are missing. It also creates the `birdcam` user and restarts the service, then prints its status. It does not overwrite an existing `/etc/birdfeeder/birdcam.toml` unless you run it with `FORCE_CONFIG=1`, and it never touches `mqtt.env`. If mDNS fails, use `PI=pi@<ip> ./deploy.sh`.

### MQTT credentials (one-time)

Use any MQTT broker Home Assistant already talks to (e.g. Mosquitto with `allow_anonymous false`). Give the feeder its own user, then store the credentials on the Pi:

```bash
PW=$(openssl rand -base64 18 | tr -d '/+=')
# on the broker host:
mosquitto_passwd -b /etc/mosquitto/passwd birdfeeder "$PW" && systemctl reload mosquitto
# then on your workstation:
ssh pi@birdfeeder.local "printf 'MQTT_HOST=<broker-ip>\nMQTT_USER=birdfeeder\nMQTT_PASSWORD=%s\n' '$PW' | sudo tee /etc/birdfeeder/mqtt.env >/dev/null && sudo chmod 600 /etc/birdfeeder/mqtt.env && sudo systemctl restart birdcam"
```

Use an IP for `MQTT_HOST` if the broker has no DNS/mDNS name the Pi can resolve.

## Operate

```bash
ssh pi@birdfeeder.local journalctl -u birdcam -f          # live log
ssh pi@birdfeeder.local sudo systemctl restart birdcam
open http://homeserver.local:8090/                                # gallery (NUC copy; the Pi's is on :8080)
```

The service restarts itself if it crashes, and the 60 s systemd watchdog restarts it if the camera wedges. It starts after `birdfeeder-diag.service` so the boot diagnostic in `/boot/firmware/diag.txt` still gets the camera to itself. Leave that recovery path in place.

## Home Assistant entities

Every entity belongs to one device, **Bird Feeder**:

| Entity | What |
|---|---|
| `camera.bird_feeder_last_visit` | latest still (retained on the broker, so it survives HA restarts) |
| `binary_sensor.bird_feeder_motion` | "Bird present": on for the duration of a visit |
| `event.bird_feeder_visit` | two event types per visit. **`arrival`** fires about 1–3 s after landing with `start`, `still_url`, `browse_url`, `peak_area_pct` and `lux`. **`visit`** fires after the visit ends and the NUC copy lands, with `start`, `duration_s`, `peak_area_pct`, `capped`, `arrival_sent`, `still_url`, `clip_url`, `stored` and `lux`. Both carry the bird ID when there is one: `label` (display name, e.g. `Dark-eyed Junco ×2 & House Finch?`), `species`, `count`, `birds` (list of `{species, count, confidence}`) and `note`. `browse_url` is the gallery. |
| `sensor.bird_feeder_visits_today`, `…_last_visit_time`, `…_last_clip`, `…_lux` | |
| `switch.bird_feeder_capture` | pause/resume capture (persisted on the Pi) |
| `button.bird_feeder_snapshot` | take a still now |
| diagnostics | CPU temp, Wi-Fi dBm, disk free, media stored, **Under-voltage since boot**, Throttled now, Clips paused (heat), Scene busy (triggers paused) |

The clips stay on the Pi. HA gets the URL, not the bytes, because pushing a 2 MB MP4 through MQTT would be wasteful, and the camera entity already carries the still. The push notification is installed in HA as `automation.bird_feeder_visit_notification` (in `automations.yaml`, sent to `notify.YOUR_DEVICES`); `ha/visit_notification.yaml` is the generic copy.
- **When it fires:** on **arrival**, so it reaches the phone while the bird is still there. Measured on 2026-12-01 with a hand wave: the push left HA 1.4 s after the motion started. The Pi sends `arrival` once the 1 s still is saved, but only if the visit has kept moving for `arrival_frames = 3` frames within `arrival_window = 5` s. A single gust doesn't qualify.
- **What it shows:** the still, through HA's camera proxy. Tapping it opens the NUC media index, because the clip is still recording.
- **Fallback:** if no arrival went out (older firmware, or a bird that landed too quietly), it pushes at the end of the visit instead. That only happens for visits of 3 s or more that didn't hit the 60 s cap, and it links to the clip. A visit that already had an arrival push never pushes again (`arrival_sent`).
- **Limits:** at most one push every 2 minutes. The replay of the last event that HA sees when the Pi reconnects is ignored.

**Offline alert:** `automation.bird_feeder_offline_alert` (generic copy in `ha/offline_alert.yaml`) pushes when the feeder's entities have been unavailable for 15 minutes, and again when it comes back, with how long it was gone. Availability is the MQTT last will, so it covers Wi-Fi loss, power cuts and crashes alike. The 15 minutes ride out netwatch self-heal reboots and deploys. It was added after a 5-day outage (2026-12-03 09:47 → 12-08 13:16 PST) that went unnoticed and missed a visit. Visits recorded before the 1.9.0 outbox existed were reported later with `--backfill`.

**Gemini credits alert:** when Gemini answers HTTP 402 (prepaid credits used up), `birdid` stops retrying and sets `binary_sensor.bird_feeder_gemini_credits` (problem) until a call succeeds again. `automation.bird_feeder_gemini_credits` pushes to all devices after 2 minutes on, with a link to AI Studio billing, and again when credits are back. Before credits ran out on 2026-12-08, the feeder spent about $5.72 in ~1.5 days, because every motion event got a full ID. `screen()` now runs a cheap Flash-Lite pass first.

**Visits recorded while offline** (1.9.0): birdcam keeps recording when HA can't be reached. Each visit that can't be published goes to `/var/lib/birdfeeder/outbox.json` on disk, so it survives the reboots that usually come with an outage. Arrival pushes are skipped while offline, since they'd be stale by the time they arrived. On reconnect, birdcam checks each held visit with Gemini (it couldn't at the time), drops those with no bird, uploads the rest and publishes them as `visit` events with `late: true`. It finishes with one `backlog` event (`count`, `dropped`, `first`, `last`, `species`, `browse_url`). The visit push ignores late visits. The offline alert sends a single "visits while offline" summary instead. If Gemini is still unreachable, held visits wait up to 6 h and are then reported unchecked. A visit whose still and clip are both empty or unreadable is dropped. If only the still is bad, the clip frames are identified instead. To queue visits already on disk from an outage before 1.9.0, stop the service and run `sudo -u birdcam python3 /opt/birdcam/birdcam.py --backfill 2026-12-07 2026-12-08@000000-131600` (DAY or DAY@HHMMSS-HHMMSS). Visits already in that day's `birds.json` are skipped.

### Tuning false positives vs. false negatives

Under the device's **Configuration** section, HA can change these live. Each value overrides `birdcam.toml` and persists in `state.json`:

| Entity | Effect | Fewer misses (FN) | Fewer false visits (FP) |
|---|---|---|---|
| `number.bird_feeder_min_area` (%) | share of the frame that must change | lower | raise |
| `number.bird_feeder_pixel_threshold` | luma change (0–255) that counts a pixel as changed | lower | raise |
| `number.bird_feeder_trigger_frames` | consecutive frames over the area to start a visit (5 fps) | 1 | 3+ |
| `switch.bird_feeder_ai_filter` | Gemini drops visits with no bird in the still | off | on |
| `number.bird_feeder_near_miss` | how close (× trigger area) counts as a near miss | – | – |

These diagnostics show where you stand:
- **Motion peak** (%): the highest score each minute. Graph it against the trigger area. An empty, windy scene should stay below the line, and birds should stay above it.
- **Near misses today:** motion reached `near_miss` × the trigger area without triggering. Each one leaves `near-HHMMSS.jpg` in that day's folder on `:8080`, at most one a minute. A bird in those means the threshold is too high.
- **Suppressed triggers today:** motion would have triggered, but the post-visit cooldown, a busy back-off or capture-off held it. If birds show up here, shorten `cooldown`/`busy_cooldown`.
- **Visits dropped by AI today:** Gemini said there was no bird. The files are kept (`HHMMSS.jpg`, not reported), so you can check them for misjudged birds.

**Under-voltage since boot** is there because power enters the Zero's data micro-USB port rather than PWR (the 90° adapter doesn't fit the pod as printed). If it ever turns on, treat brownout as the first suspect for odd behaviour. The raw `vcgencmd get_throttled` mask is in its `throttled` attribute.

## Bird identification, gallery and pushes (2.0.0)

- **Two Gemini passes** (`birdid.py`). About 1 s into a visit, the still alone goes to `gemini-3.5-flash-lite` (~1.5 s), so the arrival push can name the bird while it's still there. When the visit ends, the still plus frames at 15/35/55/75 % of the clip, all at 1536 px, go to `gemini-3.8-flash` with `thinkingLevel: high` (5–40 s). That answer replaces the quick one, decides bird/no bird, and names every species with a count and confidence. On 2026-12-08's visits the quick pass called two Oregon juncos a Mourning Dove and a House Finch; the full pass got all four right. Override the models with `BIRDFEEDER_GEMINI_MODEL` / `BIRDFEEDER_ID_MODEL` / `BIRDFEEDER_ID_FALLBACK_MODEL` / `BIRDFEEDER_ID_THINKING` in `email.env`. Answers go to `<day>/birds.json` with `duration_s` and the model's `reasoning`.
- **Full-ID prompt** (2.1.0, `ID_PROMPT`). It tells the model that pink foliage means a NoIR frame with false colour, so it must identify from structure and pattern (hood contrast, white outer tail feathers, bill, tail, size against the 110 mm perch), not hue. It has to list visible field marks, rule out look-alikes from a list of SF feeder species, and fall back to a group name ("jay", "sparrow") when the marks don't settle it. Under the 2.0.0 prompt, NoIR colour sent it wrong: a California Scrub-Jay came back as a Spotted Towhee (high), and runs disagreed on the same visit. On the 15 bird visits from 12-07/08, the new setup matched a manual review on all but one blurry from-behind junco (called California Towhee, medium), and two runs agreed. `gemini-pro-latest` (3.1 Pro) did worse: it called the scrub-jay a Steller's Jay and a junco a Mourning Dove, both at high confidence. Most of the juncos are real: Oregon juncos are the commonest winter feeder bird here, and the clip frames show the hood and white outer tail feathers.
- **Re-checking old visits:** `sudo -u birdcam bash -c 'set -a; . /etc/birdfeeder/email.env; python3 /opt/birdcam/birdcam.py --reidentify 2026-12-07 2026-12-08'` re-runs the full ID on each day's bird visits, rewrites `birds.json` (keeping `prev_species`) and prints old → new. Visits Gemini can't answer keep their old label. Nothing is re-published to HA. Each full ID sends 5 frames at 1536 px plus thinking, several times the tokens of the 2.0.0 pass, so it uses prepaid Gemini credit faster.
- **Gallery** (`gallery.py`): every visit with a bird from the last 30 days, newest first, with species filter chips; tap a card to play the clip in place (swipe/arrow keys for the next). It is written as the media root's `index.html` a few seconds after each visit and copied to the NUC with its `t-HHMMSS.jpg` thumbnails, so `http://homeserver.local:8090/` is the gallery and day folders are still browsable below it. LAN only.
- **Pushes** (`ha/visit_notification.yaml`): the arrival push has the still and the quick ID. When the visit ends, a second automation silently replaces it (same `tag`, `interruption-level: passive`) with the final ID and the clip attached: long-press the notification to play it. Photo / Video / Gallery buttons on both. The clip and the buttons need the home network (the NUC); off-LAN the arrival still still shows via HA's camera proxy.
- **Power cuts:** stills are fsynced before the rename, and clips before the visit is reported. Before this, a hard reset a few seconds after a visit left 0-byte files, as with the four "visits while offline" on 2026-12-08. A held visit whose files are empty or unreadable is now dropped, not reported.

## Design choices

### Motion detection: frame differencing, not a model

On a Zero 2 W the cheapest reliable signal wins. The service downsamples the 320x180 luma plane to 160x90 and subtracts a running-average background. It removes the median of the signed difference, so a cloud or the sun moving changes every pixel equally and cancels out. A visit is declared when more than 6% of the ROI changes for 2 consecutive frames at 5 Hz. That costs about 15–17% of one core in total, including the always-on encoder feed. The CPU sat at 48 °C indoors and 57 °C on the deck in direct sun (18,000 lx), with no throttling.

This works because of the geometry. A bird 6 cm from the lens fills a large part of the frame, so the area threshold can be high enough to ignore leaves and shadows in the background. Heavier options were rejected:
- **OpenCV MOG2**: more CPU and about 40 MB of RAM for little gain at this distance.
- **TFLite or Coral bird classifiers**: too slow on the Zero and hot in a sealed pod.
- **Frigate or Scrypted on the NUC with 24/7 RTSP**: the Pi would encode continuously over Wi-Fi forever, which is the hottest option.

Species ID, if wanted later, belongs on the HA side (an `ai_task` on the still) and runs only once per visit.

**Tuned on the real deck (2026-12-01, windy, full sun):**
- **`min_area = 0.06`.** At this distance a small bird covers roughly 12–22% of the frame (from the perch plane to the bird-body plane). Wind, cloud and dappled leaf shadow on the deck peaked at 3–4%, and one gust reached 6.2%. The first value, 2%, sat right in the noise. A low-contrast bird (luma close to the background) is the weak case: in replay it scored 7–10%.
- **The background keeps learning during a visit, just slower (`event_alpha = 0.01`, about a 20 s time constant at 5 Hz).** The first version froze it so a perched bird wouldn't be absorbed. That was the real bug: the feeder hangs, so in wind it sways and slowly turns, and the view drifts off any frozen snapshot. Measured on recorded deck frames, 82% of frames read as motion within a minute of freezing, so every visit ran to the 60 s cap. With `event_alpha` the drift is absorbed within about 40 s. Replaying 90 s of real windy frames through the code: wind alone gave 0 visits, and a synthetic fidgeting bird gave an 18 s visit that ended normally. The cost is that a *perfectly motionless* bird fades after 15–20 s and its stay splits into two visits. Birds at a feeder rarely hold that still.
- **3 s warm-up after start, with focus set in the camera configuration.** Focus used to be set after start, so the lens moved and the auto controls settled while the first frames came in. Every service restart therefore began with a bogus visit at about 23% change.

Live result after the fixes: 0 false visits in 10 minutes on the same windy deck that had produced a capped visit every few minutes. Real birds are still unverified; check the first visits' stills and clips. The settings to tune are `min_area` (lower if birds are missed) and `event_alpha` (lower if long perches split too often).

**Busy-scene backoff.** A visit that runs to the 60 s cap means the scene never went quiet: a person in view, foliage in wind, flickering light. On its first morning the feeder sat indoors under lights that came on at 08:00, and it logged 40 back-to-back capped "visits" in an hour. Now each capped visit sets `capped: true` on the event and pauses triggers for `busy_cooldown` (300 s), doubling for each consecutive capped visit up to `busy_cooldown_max` (1800 s). A normal visit, or a quiet spell longer than the maximum, resets the ladder. A scene that's busy all day now costs about 2 capped visits an hour instead of about 55, and "Scene busy (triggers paused)" shows when the backoff is active. While paused, the background keeps learning, so it can settle into the new scene. With the detector fixes above this is a safety net, not the main defence.

### Clips: hardware H.264 plus a RAM ring buffer

The encoder (VideoCore, near-zero CPU) runs constantly into a 3 s `CircularOutput2` buffer. A visit therefore includes the landing, which a still-on-trigger would miss. Frames reach the MP4 only once they leave the buffer, so a clip covers *trigger − 3 s* to *last motion + 2 s*. Visits shorter than about 1 s may produce a still but no clip.

Set `clips = false` for stills only, which turns off the encoder and is the coolest option. Independently of that, clips pause automatically when the CPU reaches 78 °C and resume at 70 °C, and the "Clips paused (heat)" sensor shows it.

### Framing and focus

The sensor runs in its 2304x1296 full-field binned mode. The 1536x864 mode is a centre crop and would undo the validated framing (22.3° down-tilt, perch 76% down the frame, a perched bird's body centred). Focus is fixed at 14 dioptres (~71 mm), between the bird's body (60.5 mm) and the perch (83.1 mm). Fixed focus avoids autofocus hunting on an empty perch, which would also produce false motion. If stills come out soft, try `focus = 16.5` (60.5 mm) or `focus = "auto"` (continuous macro-range AF). On the deck the perch bar and near tray are acceptably sharp at 14 D, and the background is soft, as intended. Sharpness on an actual bird is not yet verified.

### Clips are copied to the NUC

The phone fetches clips from wherever they live, and the Pi's outdoor Wi-Fi is slow. So after each visit a background thread copies the still and clip to the NUC with `smbclient`, using the guest `[media]` share, into `/mnt/usbdisk/media/birdfeeder/YYYY-MM-DD/` on the server's disk. The NUC serves them read-only on a wired link at `http://homeserver.local:8090/`, about 8.8 MB/s against about 0.18 MB/s from the Pi.
- **What HA sees:** the visit event is published once the copy lands, so `clip_url` and `still_url` point at the NUC and the event carries `stored: "nuc"`. Only the end-of-visit event waits for the copy. The push goes out on the earlier `arrival` event, so the upload delay never holds it up. Clips linked from a visit event open instantly.
- **If the copy fails:** after 3 tries the event goes out with the Pi's URLs (`stored: "pi"`).
- **On shutdown:** an upload in progress gets 20 s to finish (the unit uses `KillMode=mixed` so systemd doesn't kill `smbclient` along with birdcam). After that, the visit is published with local URLs, so no visit is lost.
- **Partial files:** each upload is written as `.part` and renamed when complete, so the NUC never serves half a clip.
- **Two copies:** the Pi keeps its own copy for 14 days. The NUC copy is kept for 60 days (`birdfeeder-media-prune.timer`).
- **NUC units:** these live in `nuc/`: `birdfeeder-media.service` (`python3 -m http.server`, `DynamicUser`, read-only) and the prune service and timer. Install with `scp nuc/* root@homeserver.local:/etc/systemd/system/`, then `systemctl enable --now birdfeeder-media.service birdfeeder-media-prune.timer`.

Clip bitrate is 2 Mbit/s (was 4). A 10 s visit is about 0.4 MB, which uploads in about 2 s.

### Retention

Files are deleted after `keep_days = 14`, or oldest-first once media exceeds `max_gb = 10` or free space falls below `min_free_gb = 2`. A busy visit is roughly 2 MB of clip plus 0.2 MB of still, so 10 GB holds more than 4,000 visits.

## Camera module

Since 2026-12-08 the camera is a plain **Camera Module 3 Wide** (`imx708_wide`, IR-cut filter); libcamera loads `imx708_wide.json` from the sensor ID. It replaced a Wide NoIR, whose missing IR-cut rendered foliage magenta in sunlight. Colour is now natural with no code-side correction.

`exposure_mode = "short"` (birdcam 1.7.0) biases auto-exposure toward fast shutter and higher gain, so a bird landing in low winter sun or at dusk isn't motion-blurred. Set it to `normal` if stills get noisy in shade.

Night capture is still not pursued:

- The birds this feeder exists for are diurnal and don't feed at night. Night visitors are mice, rats and raccoons.
- Night capture needs IR illuminators, and they would sit behind the clear PETG window and bounce straight back into the lens 2–3 cm away. That glare problem would need CAD changes, which are out of scope.
- IR LEDs add heat in a sealed pod and current on a supply that is already marginal (the data-port power path).

The software follows this decision: below `min_lux = 5` motion detection is off, so the noise-dominated night image (gain 16, 66 ms exposures) doesn't generate junk clips or heat. HA's "Light level" sensor shows where that line falls. If you do want night critter-cam footage later, setting `min_lux = 0` is the only software change needed.

Not yet verified: detection of real birds and focus on a real bird. Check the first few days of visits and tune `min_area`, `event_alpha`, `pixel_threshold`, `roi` and `focus` in `birdcam.toml`.

**Wi-Fi outdoors.** On the deck the signal is about −70 dBm, against −40 indoors. That's 2.4 GHz only: the Zero 2 W has no 5 GHz radio. Measured throughput is about 1.4 Mbit/s.
- Wi-Fi power saving is **off** (`nmcli con modify preconfigured 802-11-wireless.powersave 2`, persistent). That cut the worst-case ping from 125–153 ms to 63 ms and jitter from 24–39 ms to 14 ms, but didn't change throughput, which is limited by signal.
- The real fixes are physical: point the pod's antenna edge toward the house, or put a Deco unit closer to the deck.

### Outage diagnostics

The Pi went silent twice on 2026-12-01 (09:00 and 11:11 PT) with no warning: no under-voltage flag, CPU around 60 °C. With a RAM-only journal it was impossible to tell a power cut from a Wi-Fi drop. `deploy.sh` now installs these, from `system/`:
- **Persistent journal** (`journald.conf.d/90-birdfeeder-journal.conf`, 100 MB cap; named `90-` to load after Raspberry Pi OS's own `Storage=volatile` drop-in). Logs now survive a power cut.
- **Hardware watchdog:** nothing to install. Raspberry Pi OS already enables it (`/usr/lib/systemd/system.conf.d/40-rpi-enable-watchdog.conf`, 1 min). It was already on during both outages and neither caused a reboot, which rules out a frozen kernel.
- **`birdfeeder-netwatch.timer`**, every minute. It pings the gateway and writes a heartbeat to the journal (signal, temperature, `throttled` mask). After 3 and 6 failed minutes it reconnects Wi-Fi. After 10 it appends the reason to `/boot/firmware/diag.txt` and reboots.
- **`birdfeeder-cleanup.timer`**, daily at 03:30. It trims `/boot/firmware/diag.txt` to its newest 3000 lines (it sits on the 505 MB FAT partition and grows every boot), runs `apt-get clean`, vacuums the journal to 30 days / 100 MB, and deletes rotated logs older than 30 days. Media has its own limits in `birdcam.toml` `[storage]`: 14 days, 10 GB, and at least 2 GB kept free. The journal is also capped at 100 MB, with 1 GB kept free.

After the next outage, read the previous boot:

```bash
ssh pi@birdfeeder.local journalctl -b -1 -t netwatch | tail -20
```

- **Heartbeats that just stop** mean the power went.
- **"gateway unreachable" counting up** means Wi-Fi dropped while the Pi kept running.
- **A kernel crash** shows in `journalctl -b -1 -k | tail`.

**2026-12-01 power loss.** The Pi went dark at 09:00 PT for half an hour. `diag.txt` shows no boot in that gap, so it was unpowered rather than crashed, and it gave no under-voltage warning before going. The journal is RAM-only, so there are no logs from before that boot.

## Daily email

`digest.py` (installed to `/opt/birdcam/`) emails the day's visits at 20:30 via `birdfeeder-digest.timer`,
in the same style as the rotary phone's digest: stats, visits per hour, then a card per visit with its still
(up to 24 inline, spread across the day) linking to the clip on the NUC (`[upload] public_url`, LAN only).
Only visits with a bird count. Most are already identified by birdcam (see above); any that aren't get the same full `birdid.identify` pass. Answers are cached in `<day>/birds.json`, so delete that file to re-check a day. No birds, no email. Settings are in `/etc/birdfeeder/email.env` (`BIRDFEEDER_EMAIL_TO`,
`BIRDFEEDER_SMTP_PASSWORD`, `BIRDFEEDER_GEMINI_API_KEY`, optional `BIRDFEEDER_SMTP_USER`), reusing the phone's Gmail app password.
Send one now: `sudo systemctl start birdfeeder-digest`. Render without sending:
`sudo -u birdcam python3 /opt/birdcam/digest.py --preview /tmp/x/index.html [--day YYYY-MM-DD]`.
