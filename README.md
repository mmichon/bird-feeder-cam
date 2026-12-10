# Bird Feeder Cam

<p align="center"><img src="photos/feeder_installed.jpg" alt="The feeder installed outdoors at dusk" width="420"></p>

A 3D-printed house-style seed feeder with a Raspberry Pi camera pod that looks out over the perch. It records every bird visit as a still and a short video clip, asks Gemini which species it is, sends a push to your phone through Home Assistant, and emails a daily digest.

The size and shape are inspired by the Birdbuddy Nook (150 W × 158 D × 177 H mm, about 0.9 L of seed). The CAD and the software are written from scratch and are fully parametric.

| Captures | |
|---|---|
| ![Dark-eyed Junco on the perch](photos/capture_junco.jpg) | ![Chestnut-backed Chickadee](photos/capture_chickadee.jpg) |

Untouched 1080p stills from the feeder's camera.

The visit gallery the Pi serves, with species filters and clips that play in place:

![Visit gallery](photos/gallery.jpg)

| Assembly | Exploded |
|---|---|
| ![Assembly render](render/assembly.png) | ![Exploded render](render/exploded.png) |

## Features

- **Seed hopper with a sloped floor** that feeds a front tray through a 12 mm gap. The tray has 1 mm drain holes: water gets out, seed doesn't.
- **Rain-proof roof** that overhangs the whole tray. It comes off for refilling: press the two round buttons on the sides and lift.
- **Clear front window**, gable-shaped, that slides out for cleaning. The camera dock is built into it.
- **Camera pod** that bayonets into the window. Push it in and turn it 30° to lock. It only fits one way up, so the image is always upright.
- **Framing worked out in CAD.** The camera tilts down 22.3° at a bird on the perch about 6 cm away. OpenSCAD echoes the tilt, the distance and the area in view, and warns if the bird would be closer than the lens can focus.
- **Hang it or pole-mount it.** There is an eyelet on the ridge over the centre of mass, and an optional 1" pole socket.
- **Software:** motion-triggered stills and H.264 clips with 3 s of pre-roll, Home Assistant MQTT discovery (camera, sensors, switches, events), arrival pushes with the species name, a visit gallery web page, a daily email digest, and self-healing Wi-Fi and outage diagnostics.

## Repository layout

| Path | What |
|---|---|
| `nook_feeder.scad` | The single parametric OpenSCAD source for every part. |
| `build.sh` | Exports every printable part to `stl/` in its print orientation. |
| `stl/` | Ready-to-print STLs, plus 3MF slicer projects (see [Printing](#printing)). |
| `render/` | Preview renders: assembly, exploded, back, pod cross-section with the camera's field of view, and the camera on its standoffs. |
| `photos/` | Photos of the build and real captures. |
| `pi/` | The Raspberry Pi software (`birdcam`). See [`pi/README.md`](pi/README.md) for the full details. |

## Bill of materials

Prices are rough US retail estimates (December 2026), not quotes. Small parts usually come in packs, so the price shown is for the cheapest pack that covers the build.

### Printed parts

| Part | STL | Material | Notes |
|---|---|---|---|
| Body | `nook_body.stl` | PETG or ASA | Floor, walls, hopper, tray. Biggest print. |
| Roof | `nook_roof.stl` | PETG or ASA | Prints standing on its back edge. Snap buttons are part of it. |
| Window | `nook_window.stl` | **Clear PETG** | Print it from `stl/window_petg.3mf` (walls only, see below). |
| Camera pod | `nook_pod.stl` | PETG or ASA | 56 mm tube, 91 mm long. ASA if it gets a lot of sun. |
| Faceplate | `nook_faceplate.stl` | PETG or ASA | Holds the camera on tilted standoffs. Dark colours reduce glare. |
| Pi sled | `nook_sled.stl` | PETG | Slides into the pod. |
| Perch | `nook_perch.stl` | PETG or ASA | Clips onto the tray. |
| Pole mount (optional) | `nook_polemount.stl` | PETG or ASA | Only if you're not hanging it. |

Filament: one spool of opaque PETG or ASA covers the body, roof and small parts. The window takes about 190 g of clear PETG. **Est. ~$20** in filament, from $20–25 spools (about $15 opaque, $5 clear).

### Electronics

| Qty | Item | Est. price | Notes |
|---|---|---|---|
| 1 | Raspberry Pi Zero 2 W | $15 | No header needed. |
| 1 | Raspberry Pi Camera Module 3 **Wide** | $35 | Use the Wide (f = 2.75 mm, 102° FOV, focuses from 5 cm). The standard CM3 only focuses from 10 cm, too far for a bird 6 cm away. Avoid the NoIR version: without an IR-cut filter, foliage turns magenta in daylight. |
| 1 | Pi Zero camera cable, 22-pin → 15-pin, ~50 mm | $3 | The short one. It loops from the camera down and back to the Pi. |
| 1 | microSD card, 16–32 GB, high endurance | $10 | Raspberry Pi OS Lite (64-bit, Bookworm or later). |
| 1 | USB-C to USB-C cable, long enough to reach an outlet | $10 | Runs in through the 14 mm hole in the back wall. Use an outdoor-rated extension or a weatherproof outlet box. |
| 1 | 90° USB-C (female) to micro-USB (male) adapter | $7 | Plugs into the Pi inside the pod. See the power note under [Known issues](#known-issues). |
| 1 | 5 V / 2.5 A USB power supply | $10 | Any USB-C charger that holds 5 V at 2.5 A or more. |
| | **Electronics total** | **~$90** | |

### Hardware

| Qty | Item | Est. price | Where |
|---|---|---|---|
| 4 | M2 × 4–5 mm self-tapping screws | $8 (M2/M2.5 self-tapping assortment) | Camera module to the faceplate standoffs. |
| 3 | M2 × 6 mm countersunk self-tapping screws | (same assortment) | Faceplate to the pod. |
| 4 | M2.5 × 5–6 mm self-tapping screws | (same assortment) | Pi to the sled. |
| — | Cord or an S-hook | $3 | For hanging from the ridge eyelet. |
| 4 | M4 heat-set inserts (5.6 mm hole, 8 mm deep) | $8 (pack) | Under the body. Pole mount only. |
| 4 | M4 × 10 mm machine screws | $5 (pack of M4 screws) | Pole mount to the inserts. |
| 1 | M4 × 12 mm self-tapping screw | (same pack) | Pole-mount set screw. |
| 1 | 1" pole (26.2 mm OD) | $12 | Pole mount only. |

### Estimated total

| Build | Est. cost |
|---|---|
| Hanging (filament + electronics + screws + hook) | **~$120** |
| Pole-mounted (adds inserts, M4 screws and the pole) | **~$145** |

Not counted: Home Assistant, the MQTT broker and the Gemini API, which you pay for separately if you use them.

### Services (optional)

- **Home Assistant** with an MQTT broker (Mosquitto) for the entities and push notifications.
- **A Gemini API key** (Google AI Studio, prepaid credit) for species identification. A cheap Flash-Lite screen runs first so only real bird visits get the full ID. Without a key you still get motion-triggered stills and clips.
- **SMTP** credentials (e.g. a Gmail app password) for the daily digest email.
- **A home server with an SMB share** (optional) to copy clips to, so phones load them faster than over the Pi's outdoor Wi-Fi. The `pi/nuc/` units serve that copy over HTTP; "the NUC" in `pi/README.md` means this server.

## Printing

All parts are a single watertight body, already placed at z = 0 in their print orientation. Settings I used on an Elegoo Centauri Carbon:

- **PETG:** smooth PEI plate with glue stick, 70 °C bed, 240–250 °C nozzle.
- **Window:** open `stl/window_petg.3mf`. It sets the window to *walls only* (250 wall loops, 0 % sparse infill, 0 top/bottom shells), so every layer is nested perimeters and no infill crosshatch shows through. About 5 h and 187 g. If you slice it yourself, copy those settings: normal infill shows up as a grid right in front of the lens.
- **Body and roof:** `stl/nook_body.3mf` and `stl/nook_roof.3mf` are the slicer projects I used. The roof prints standing on its back edge.

To change the design, edit the parameters at the top of `nook_feeder.scad` and run `./build.sh` (needs OpenSCAD). Set `part = "assembly"` or `"exploded"` to preview, or `"podcheck"` / `"electronics"` for fit checks.

## Assembly

1. **Pole mount (optional):** press the four M4 heat-set inserts into the holes under the body with a soldering iron, then screw the pole mount on.
2. **Camera:** screw the Camera Module 3 Wide to the faceplate standoffs (4 × M2) with its ribbon connector at the bottom. Connect the short Zero camera cable to it.
3. **Pi:** flash Raspberry Pi OS Lite to the microSD card, setting the hostname to `birdfeeder`, enabling SSH with your key, and adding your Wi-Fi. Insert the card. Screw the Pi to the sled (4 × M2.5) with the camera connector facing forward and the SD card at the back.
4. **Cable it up:** connect the camera cable to the Pi, then slide the sled into the pod. Thread the USB-C cable in through the hole in the back wall, through the window's dock tube and the pod back, then plug it into the 90° adapter on the Pi.
5. **Close the pod:** fit the faceplate and screw it on (3 × M2 countersunk).
6. **Window and dock:** slide the window down into the grooves in the side walls. Push the pod into the dock and turn it 30° clockwise (seen from the front) until it locks. The key on the faceplate only lets it go in upright.
7. **Perch and roof:** clip on the perch. Fill the hopper with seed behind the window, then snap the roof on.
8. **Hang it** by the ridge eyelet, or slide it onto the pole and tighten the set screw. Point the camera away from direct afternoon sun if you can.

## Software setup

The full reference is [`pi/README.md`](pi/README.md). In short:

1. Edit `pi/birdcam.toml`. At minimum, set `[http] public_url` to an address your phone can reach (the Pi's IP is the most reliable). Then either point `[upload]` at your own SMB share or set `enabled = false` there.
2. Deploy from your workstation: `cd pi && ./deploy.sh` (or `PI=pi@<pi-ip> ./deploy.sh`). It installs the dependencies (`python3-picamera2`, `paho-mqtt`, `numpy`, `smbclient`), creates a `birdcam` system user, installs the systemd units and starts the service.
3. Put the MQTT credentials in `/etc/birdfeeder/mqtt.env` on the Pi (see "MQTT credentials" in `pi/README.md`). The feeder then appears in Home Assistant as a **Bird Feeder** device on its own; no YAML needed.
4. Optional: put the Gemini key and email settings in `/etc/birdfeeder/email.env` (`BIRDFEEDER_GEMINI_API_KEY`, `BIRDFEEDER_EMAIL_TO`, `BIRDFEEDER_SMTP_PASSWORD`, optional `BIRDFEEDER_SMTP_USER`) for species ID and the 20:30 daily digest.
5. Optional: import `pi/ha/visit_notification.yaml` and `pi/ha/offline_alert.yaml` as Home Assistant automations, replacing `notify.mobile_app_YOUR_PHONE` with your notify service.
6. **Your local birds:** the full-ID prompt in `pi/birdid.py` lists common West Coast feeder birds as look-alikes to rule out. Edit that list to match your area.

## Using it

- **Refilling:** press the two round buttons on the roof sides, lift the roof off, and pour seed in behind the window.
- **Cleaning the window:** with the roof off, twist the pod out (30° anticlockwise), then lift the window straight up out of its grooves.
- **Visits:** each visit triggers a push within about 1.5 s of landing, showing the still and a quick species guess. When the bird leaves, the push quietly updates with the final ID and the clip (long-press to play).
- **Gallery:** `http://birdfeeder.local:8080/` (or your server's copy) lists every bird visit from the last 30 days, with species filters and clips that play in place.
- **Home Assistant:** use the camera entity for the latest still, the motion and visit-count sensors, a capture on/off switch, a snapshot button, and live tuning of the motion thresholds under the device's Configuration section. The diagnostics cover CPU temperature, Wi-Fi signal, disk space, under-voltage and throttling.
- **Tuning:** if birds are missed, lower `min_area`. If wind or shadows trigger false visits, raise it. `pi/README.md` explains each knob and the diagnostic sensors that show where you stand.
- **Storage:** the Pi keeps 14 days of media (capped at 10 GB and 2 GB free). The server copy is pruned after 60 days.

## Known issues

- **Power path:** the 90° USB-C to micro-USB adapter doesn't quite fit the pod as printed, so on my unit the cable feeds the Zero's *data* micro-USB port instead of PWR. That works, but watch Home Assistant's "Under-voltage since boot" sensor. Widening the plug space (`usb_env` in the SCAD) is the proper fix.
- **Heat:** the Pi runs warm in the sealed pod. Clips pause automatically at 78 °C and resume at 70 °C. In direct summer sun, expect some throttling.
- **Wi-Fi:** the Zero 2 W is 2.4 GHz only and the pod sits outdoors. Put an access point within reach, or turn the antenna edge of the pod toward the house.
- **Night:** detection is off below 5 lux. The target birds don't feed at night, and IR illuminators would glare off the window.

## License

- **Hardware design** (`nook_feeder.scad`, `build.sh`, `stl/`, `render/`, `photos/`): [CC BY-SA 4.0](LICENSE-MODELS). You may share and remix it, including commercially, as long as you credit this project and release your changes under the same license.
- **Software** (everything in `pi/`): [MIT](LICENSE-CODE).

Copyright © 2026 Michael Michon.
