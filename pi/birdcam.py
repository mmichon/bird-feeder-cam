#!/usr/bin/env python3
"""birdcam: motion-triggered stills and clips for the Nook bird feeder.

Runs on a Raspberry Pi Zero 2 W with a Camera Module 3 Wide (IR-cut). One camera
pipeline feeds three consumers:

  * a 320x180 "lores" stream, differenced against a running-average background
    at a few Hz to detect a bird (numpy only, ~1% of one core);
  * the hardware H.264 encoder writing into a RAM ring buffer, so a clip
    includes the seconds *before* the trigger;
  * occasional 1080p JPEG stills (simplejpeg straight from YUV420).

Results go to local storage (pruned by age and size), a tiny read-only HTTP
server, and Home Assistant over MQTT with discovery.
"""

from __future__ import annotations

import datetime as dt
import functools
import io
import json
import queue
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import paho.mqtt.client as mqtt
from libcamera import controls
from picamera2 import Picamera2
from picamera2.encoders import H264Encoder
from picamera2.outputs import CircularOutput2, PyavOutput
# PyavOutput imports PyAV lazily on first use, which takes 2-3 s on a Zero 2 W.
# Unimported, that cost landed inside the first visit of every run, delaying its
# still and arrival push by ~3 s. Paying it at startup instead.
import av  # noqa: F401,E402

VERSION = "2.1.1"
CONFIG_PATH = Path(os.environ.get("BIRDCAM_CONFIG", "/etc/birdfeeder/birdcam.toml"))
STATE_PATH = Path(os.environ.get("BIRDCAM_STATE", "/var/lib/birdfeeder/state.json"))
OUTBOX_PATH = STATE_PATH.with_name("outbox.json")
OUTBOX_AI_WAIT = 6 * 3600   # hold an offline visit this long for a Gemini answer, then report it unchecked

DEFAULTS = {
    "camera": {"sensor_size": [2304, 1296], "main_size": [1920, 1080], "lores_size": [320, 180],
               "fps": 10, "focus": 14.0, "jpeg_quality": 85,
               "exposure_mode": "short"},
    "motion": {"fps": 5, "pixel_threshold": 25, "min_area": 0.035, "trigger_frames": 2,
               "roi": [0.0, 0.0, 1.0, 1.0], "min_lux": 5.0, "background_alpha": 0.05,
               "event_alpha": 0.01,
               "warmup": 3.0, "near_miss": 0.6, "near_miss_interval": 60},
    "event": {"preroll": 3, "postroll": 5, "max_length": 60, "cooldown": 5, "busy_cooldown": 300,
              "busy_cooldown_max": 1800, "still_delay": 1.0,
              "arrival_frames": 3, "arrival_window": 5.0,
              "clips": True, "bitrate": 2_000_000},
    "storage": {"media_dir": "/var/lib/birdfeeder/media", "keep_days": 14, "max_gb": 10.0,
                "min_free_gb": 2.0},
    "thermal": {"pause_c": 78.0, "resume_c": 70.0},
    "mqtt": {"host": "localhost", "port": 1883, "user": "", "password": "",
             "base_topic": "birdfeeder", "discovery_prefix": "homeassistant", "state_interval": 60},
    "http": {"enabled": True, "port": 8080, "public_url": "http://birdfeeder.local:8080"},
    # Copy each visit to the NUC (guest SMB share on the 4 TB disk), served there
    # on a wired link, so clips open instantly instead of over the deck's weak Wi-Fi.
    "upload": {"enabled": True, "share": "//homeserver.local/media", "remote_dir": "birdfeeder",
               "public_url": "http://homeserver.local:8090", "timeout": 180, "retries": 3},
}

log = logging.getLogger("birdcam")


# --------------------------------------------------------------------------- config

def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if CONFIG_PATH.exists():
        with CONFIG_PATH.open("rb") as f:
            for section, values in tomllib.load(f).items():
                cfg.setdefault(section, {}).update(values)
    # Credentials come from the environment (systemd EnvironmentFile=mqtt.env).
    for key in ("host", "user", "password", "port"):
        env = os.environ.get(f"MQTT_{key.upper()}")
        if env:
            cfg["mqtt"][key] = int(env) if key == "port" else env
    return cfg


class State:
    """Small persistent state: capture switch and visit counters."""

    def __init__(self, path: Path):
        self.path = path
        self.capture_enabled = True
        self.visits_date = ""
        self.visits_today = 0
        self.visits_total = 0
        self.last_visit: str | None = None
        self.last_clip: str | None = None
        self.last_still: str | None = None
        self.tuning: dict = {}        # HA-set overrides of birdcam.toml, see TUNABLES
        self.stats_date = ""
        self.near_misses_today = 0    # motion that came close to min_area but didn't trigger
        self.suppressed_today = 0     # would have triggered, but cooldown/busy/capture-off held it
        self.ai_dropped_today = 0     # visits Gemini said had no bird (not reported)
        try:
            self.__dict__.update(json.loads(path.read_text()))
        except (OSError, ValueError):
            pass
        self.path = path

    def save(self):
        data = {k: v for k, v in self.__dict__.items() if k != "path"}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.path)

    def roll_day(self):
        today = dt.date.today().isoformat()
        if self.visits_date != today:
            self.visits_date, self.visits_today = today, 0
        if self.stats_date != today:
            self.stats_date = today
            self.near_misses_today = self.suppressed_today = self.ai_dropped_today = 0


# Knobs Home Assistant can change live (MQTT number/switch entities). Each one
# overrides the birdcam.toml value and persists in state.json until changed again.
# key: (section, config key, HA min, HA max, step, HA scale, name, unit)
TUNABLES = {
    "min_area": ("motion", "min_area", 0.5, 20.0, 0.1, 100.0, "Trigger area", "%"),
    "pixel_threshold": ("motion", "pixel_threshold", 5, 80, 1, 1, "Pixel threshold", None),
    "trigger_frames": ("motion", "trigger_frames", 1, 10, 1, 1, "Trigger frames", None),
    "near_miss": ("motion", "near_miss", 0.2, 0.95, 0.05, 1, "Near-miss ratio", None),
}


# --------------------------------------------------------------------------- system

def sd_notify(msg: str):
    """Minimal sd_notify(3) so systemd's watchdog can restart a wedged camera."""
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.connect(addr)
        s.sendall(msg.encode())


def cpu_temp() -> float | None:
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
    except OSError:
        return None


def throttled() -> int | None:
    """vcgencmd get_throttled bitmask. Bit 0/16 = under-voltage now/since boot,
    bit 1/17 = ARM freq capped, bit 2/18 = throttled, bit 3/19 = soft temp limit."""
    try:
        out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True,
                             timeout=5).stdout
        return int(out.strip().split("=")[1], 16)
    except Exception:  # noqa: BLE001 - diagnostics must never kill the service
        return None


def wifi_rssi() -> int | None:
    try:
        for line in Path("/proc/net/wireless").read_text().splitlines()[2:]:
            parts = line.split()
            if parts and parts[0].startswith("wlan"):
                return int(float(parts[3]))
    except (OSError, IndexError, ValueError):
        pass
    return None


# --------------------------------------------------------------------------- storage

def prune(media: Path, keep_days: float, max_gb: float, min_free_gb: float):
    files = sorted((p for p in media.rglob("*") if p.is_file() and not p.name.endswith(".part")),
                   key=lambda p: p.stat().st_mtime)
    cutoff = time.time() - keep_days * 86400
    total = sum(p.stat().st_size for p in files)
    removed = 0
    for p in list(files):
        free = shutil.disk_usage(media).free
        if (p.stat().st_mtime < cutoff or total > max_gb * 1e9 or free < min_free_gb * 1e9):
            total -= p.stat().st_size
            p.unlink(missing_ok=True)
            files.remove(p)
            removed += 1
        else:
            break  # sorted oldest first: nothing newer qualifies
    for d in sorted(media.iterdir(), reverse=True):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    if removed:
        log.info("retention: removed %d files, %.2f GB kept", removed, total / 1e9)
    return total


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_http(media: Path, port: int):
    handler = functools.partial(QuietHandler, directory=str(media))
    srv = ThreadingHTTPServer(("0.0.0.0", port), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="http", daemon=True).start()
    log.info("serving %s on :%d", media, port)
    return srv


# --------------------------------------------------------------------------- upload

class Uploader(threading.Thread):
    """Background copy of each visit's still and clip to an SMB share.

    smbclient per file (no persistent mount to go stale over flaky Wi-Fi), written
    as .part then renamed so the NUC never serves a half-uploaded clip. Each job
    calls done(job, ok) when finished; the visit event waits for it so the URLs in
    the push point at the NUC copy.
    """

    def __init__(self, cfg: dict, media: Path, done):
        super().__init__(name="upload", daemon=True)
        self.cfg, self.media, self.done = cfg, media, done
        self.jobs: "queue.Queue[dict | None]" = queue.Queue()
        self.current: dict | None = None
        self.publish_lock = threading.Lock()

    def finish(self, job: dict, ok: bool):
        """Hand a job to done() exactly once, whichever thread gets there first."""
        with self.publish_lock:
            if job.get("published"):
                return
            job["published"] = True
        self.done(job, ok)

    def url_for(self, path: Path) -> str:
        return f"{self.cfg['public_url'].rstrip('/')}/{path.relative_to(self.media)}"

    def put(self, path: Path) -> bool:
        rel = path.relative_to(self.media)
        root = self.cfg["remote_dir"]
        remote = f"{root}/{rel}"
        mkdirs = f'mkdir "{root}"; ' + (f'mkdir "{root}/{rel.parent}"; ' if rel.parent != Path(".") else "")
        # rename won't overwrite: drop the old copy first (the gallery index is rewritten).
        cmds = (mkdirs + f'put "{path}" "{remote}.part"; del "{remote}"; '
                f'rename "{remote}.part" "{remote}"')
        for attempt in range(1, self.cfg["retries"] + 1):
            t0 = time.monotonic()
            try:
                r = subprocess.run(["smbclient", "-N", self.cfg["share"], "-c", cmds],
                                   capture_output=True, text=True, timeout=self.cfg["timeout"])
                # mkdir of an existing folder reports an error; only put/rename matter.
                bad = [l for l in (r.stdout + r.stderr).splitlines()
                       if "NT_STATUS" in l and not any(ok in l for ok in (
                           "OBJECT_NAME_COLLISION", "NO_SUCH_FILE", "OBJECT_NAME_NOT_FOUND"))]
                # Must check the exit code too: a killed smbclient prints nothing.
                if r.returncode == 0 and not bad:
                    log.info("uploaded %s (%d kB, %.0fs)", rel, path.stat().st_size // 1024,
                             time.monotonic() - t0)
                    return True
                log.warning("upload %s attempt %d: rc=%s %s", rel, attempt, r.returncode,
                            bad[-1].strip() if bad else "")
            except subprocess.TimeoutExpired:
                log.warning("upload %s attempt %d timed out", rel, attempt)
            except OSError as e:
                log.error("upload unavailable: %s", e)
                return False
            time.sleep(10 * attempt)
        return False

    def run(self):
        while (job := self.jobs.get()) is not None:
            self.current = job
            ok = all(self.put(f) for f in job["files"])
            try:
                self.finish(job, ok)
            except Exception:  # noqa: BLE001
                log.exception("upload callback")
            self.current = None

    def stop(self, wait: float = 20.0):
        """On shutdown: give the upload in flight a moment, then publish it and
        anything still queued with local URLs, so no visit event is ever lost."""
        pending = []
        while True:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                break
            if job is not None:
                pending.append(job)
        self.jobs.put(None)
        self.join(wait)
        if self.current is not None:
            pending.insert(0, self.current)
        for job in pending:
            self.finish(job, False)


# --------------------------------------------------------------------------- motion

class MotionDetector:
    """Running-average background subtraction on a downsampled luma plane.

    Cheap on purpose: ~14k pixels, a handful of numpy ops, a few times a second.
    The signed difference has its median removed first, so a cloud or the sun
    going in shifts every pixel equally and cancels out instead of triggering.

    The background keeps learning during a visit, only slower (event_alpha,
    ~20 s time constant at 5 Hz). Freezing it was the bug: the feeder hangs, so
    it sways and slowly turns in wind, the view drifts off a frozen snapshot, and
    on the deck 82% of frames read as motion within a minute - every visit ran to
    max_length. A motionless bird now fades after ~15-20 s, which splits a long
    perfectly-still stay into two visits; birds at a feeder rarely hold that still.

    Sway compensation: the background itself moves in the frame as the feeder
    swings on its string (the deck shifts and twists while the feeder's own
    railing stays put). Each frame, phase correlation finds the dominant
    shift, and a pixel only counts as changed if it differs from the background
    under every candidate alignment: unshifted (camera-fixed parts), shifted
    (the scene), and +-1 px around both (rotation, sub-pixel residue). A bird
    is new content, so it matches none of them.
    """

    def __init__(self, cfg: dict, lores_size):
        self.thr = cfg["pixel_threshold"]
        self.alpha = cfg["background_alpha"]
        self.event_alpha = cfg["event_alpha"]
        self.max_shift = int(cfg.get("max_shift", 16))
        self.slack = int(cfg.get("slack", 1))
        self.erode = int(cfg.get("erode", 0))
        self.last_shift = (0, 0)
        w, h = lores_size
        x0, y0, x1, y1 = cfg["roi"]
        self.ys = slice(int(y0 * h), int(y1 * h), 2)
        self.xs = slice(int(x0 * w), int(x1 * w), 2)
        self.bg: np.ndarray | None = None

    def reset(self):
        self.bg = None

    def score(self, luma: np.ndarray, in_event: bool) -> float:
        y = luma[self.ys, self.xs].astype(np.float32)
        if self.bg is None or self.bg.shape != y.shape:
            self.bg = y
            return 0.0
        dy, dx = self._shift(y, self.bg)
        self.last_shift = (dy, dx)
        # Smallest |difference| over every candidate alignment of the background.
        p = self.max_shift + self.slack
        H, W = y.shape
        bgp = np.pad(self.bg, p, mode="edge")
        def best_at(oy, ox):
            out = None
            for sy in range(-self.slack, self.slack + 1):
                for sx in range(-self.slack, self.slack + 1):
                    r, c = p - oy - sy, p - ox - sx
                    d = y - bgp[r:r + H, c:c + W]
                    d -= np.median(d)
                    np.abs(d, out=d)
                    out = d if out is None else np.minimum(out, d, out=out)
            return out

        fixed = best_at(0, 0)
        if (dy, dx) == (0, 0):
            best, target = fixed, y
        else:
            moved = best_at(dy, dx)
            best = np.minimum(fixed, moved)
            # The background stays in rest coordinates. Pixels that matched the
            # shifted scene learn from the frame shifted back; camera-fixed ones
            # (the railing) learn from the frame as is.
            yp = np.pad(y, p, mode="edge")
            y_back = yp[p + dy:p + dy + H, p + dx:p + dx + W]
            target = np.where(fixed <= moved, y, y_back)
        mask = best > self.thr
        # Sway residue is thin edges; a bird is a solid blob. Erosion (a pixel
        # survives only if its 4 neighbours changed too) removes the edges.
        for _ in range(self.erode):
            m = mask.copy()
            m[1:, :] &= mask[:-1, :]
            m[:-1, :] &= mask[1:, :]
            m[:, 1:] &= mask[:, :-1]
            m[:, :-1] &= mask[:, 1:]
            mask = m
        frac = float(mask.mean())
        self.bg += (self.event_alpha if in_event else self.alpha) * (target - self.bg)
        return frac

    def _shift(self, y: np.ndarray, bg: np.ndarray) -> tuple[int, int]:
        """Integer (dy, dx) that best moves bg onto y, by phase correlation."""
        a = np.fft.rfft2(y - y.mean())
        b = np.fft.rfft2(bg - bg.mean())
        r = a * np.conj(b)
        r /= np.abs(r) + 1e-6
        corr = np.fft.irfft2(r, s=y.shape)
        iy, ix = np.unravel_index(int(np.argmax(corr)), corr.shape)
        H, W = y.shape
        dy = iy - H if iy > H // 2 else iy
        dx = ix - W if ix > W // 2 else ix
        if abs(dy) > self.max_shift or abs(dx) > self.max_shift:
            return 0, 0
        return int(dy), int(dx)


# --------------------------------------------------------------------------- bird check

def gemini_bird(still: Path, key: str) -> dict | None:
    """Fast arrival check (birdid.check): the still alone, light model. None if
    Gemini couldn't answer (no network, quota): callers treat that as a bird, so
    an outage falls back to notify-on-motion rather than silence."""
    import birdid
    return birdid.check(still, key)


def gemini_credits_out() -> bool:
    """True while Gemini refuses calls with HTTP 402 (prepaid credits used up)."""
    import birdid
    return birdid.credits_out


RECENT_MINS = 45   # look-back for the species prior passed to the full ID


def recent_species(still: Path | None, mins: int = RECENT_MINS) -> list[str]:
    """Species named with medium/high confidence in this day's birds.json for
    visits in the `mins` minutes before `still`, most recent first. The same
    few birds keep coming back, so these are a prior for the next ID
    (2026-12-08 06:35: a junco seen from behind with a motion-blurred tail was
    called a California Towhee between three confident junco IDs)."""
    if not still:
        return []
    try:
        cache = json.loads((still.parent / "birds.json").read_text())
        t = dt.datetime.strptime(still.stem, "%H%M%S")
    except (OSError, ValueError):
        return []
    hits = []
    for name, a in cache.items():
        try:
            age = (t - dt.datetime.strptime(Path(name).stem, "%H%M%S")).total_seconds()
        except ValueError:
            continue
        if not a.get("bird") or not 0 < age <= mins * 60:
            continue
        for b in a.get("birds") or []:
            if b.get("confidence") in ("high", "medium"):
                hits.append((age, b["species"]))
    seen = []
    for _, sp in sorted(hits):
        if sp not in seen:
            seen.append(sp)
    return seen


def species_seen_today(still: Path) -> set[str]:
    """Species named with medium/high confidence in visits earlier today than
    `still` (this day's birds.json). Low-confidence names don't count, so one
    shaky ID doesn't silence the first push for the real thing."""
    try:
        cache = json.loads((still.parent / "birds.json").read_text())
    except (OSError, ValueError):
        return set()
    seen = set()
    for name, a in cache.items():
        if Path(name).stem >= still.stem or not a.get("bird"):
            continue
        seen |= {b["species"] for b in a.get("birds") or []
                 if b.get("confidence") in ("high", "medium")}
    return seen


def new_species(still: Path, a: dict | None) -> list[str] | None:
    """Species in answer `a` not yet seen today, or None when there's no usable
    name (no answer, or a bird Gemini couldn't name): callers push then, failing
    open rather than going quiet."""
    if not a or not a.get("bird") or not a.get("birds"):
        return None
    seen = species_seen_today(still)
    return [b["species"] for b in a["birds"] if b["species"] not in seen]


def identify_visit(still: Path | None, clip: Path | None, key: str,
                   screened: bool = False) -> dict | None:
    """The full end-of-visit identification (birdid.identify: cheap screen, then
    still + clip frames on the stronger model only if there's a bird), with the
    species from the last RECENT_MINS minutes of visits as a prior."""
    import birdid
    return birdid.identify(still, clip, key, screened,
                           recent=recent_species(still), recent_mins=RECENT_MINS)


def identify_frames_ok(still: Path | None, clip: Path | None) -> bool:
    """Whether there's anything Gemini could look at (a decodable still or clip)."""
    import birdid
    return bool(birdid.still_frame(still) or birdid.clip_frames(clip, fracs=(0.5,)))


def fsync_file(path: Path):
    """Force a file to the SD card. Without this a power cut a few seconds after a
    visit leaves 0-byte stills and clips (ext4 delayed allocation): 2026-12-08."""
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


_cache_lock = threading.Lock()


def cache_bird(still: Path, answer: dict, **extra):
    """Record the answer in <day>/birds.json so the digest doesn't ask again, and
    the gallery knows which visits had birds. extra (duration_s, ...) is merged in."""
    f = still.parent / "birds.json"
    with _cache_lock:
        try:
            cache = json.loads(f.read_text()) if f.exists() else {}
            cache[still.name] = {**cache.get(still.name, {}), **answer, **extra}
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(cache, indent=1))
            tmp.replace(f)
        except (OSError, ValueError) as e:
            log.warning("couldn't update %s: %s", f, e)


class Outbox:
    """Visits recorded while Home Assistant couldn't be reached (MQTT down), kept
    on disk so they survive the reboots that usually come with an outage. Drained
    on reconnect: each is Gemini-checked (it couldn't be at the time, offline),
    uploaded and published as a late visit, then one 'backlog' summary event."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()

    def _load(self) -> list:
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return []

    def _save(self, items: list):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=1))
        tmp.replace(self.path)

    def entries(self) -> list:
        with self.lock:
            return self._load()

    def add(self, entry: dict):
        with self.lock:
            items = [e for e in self._load() if e["id"] != entry["id"]]
            items.append(entry)
            items.sort(key=lambda e: e["payload"]["start"])
            self._save(items)
        log.info("visit %s held for later (Home Assistant unreachable; %d waiting)",
                 entry["id"], len(items))

    def update(self, entry: dict):
        with self.lock:
            self._save([entry if e["id"] == entry["id"] else e for e in self._load()])

    def remove(self, eid: str):
        with self.lock:
            items = self._load()
            keep = [e for e in items if e["id"] != eid]
            if len(keep) != len(items):
                self._save(keep)


def ai_fields(a: dict | None) -> dict:
    """The identification fields added to arrival/visit events."""
    if not a:
        return {}
    import birdid
    return {"species": a["species"], "count": a["count"], "birds": a.get("birds", []),
            "note": a.get("note", ""), "label": birdid.label(a)}


def visit_id(still: Path) -> str:
    return f"{still.parent.name}/{still.stem}"


# --------------------------------------------------------------------------- gallery

class Gallery(threading.Thread):
    """Rebuilds <media>/index.html (gallery.py) a few seconds after each reported
    visit, and copies it and any new thumbnails to the NUC."""

    def __init__(self, media: Path, uploader: "Uploader | None"):
        super().__init__(name="gallery", daemon=True)
        self.media, self.uploader = media, uploader
        self.wake = threading.Event()
        self.wake.set()   # build once at startup

    def poke(self):
        self.wake.set()

    def run(self):
        import gallery
        while True:
            self.wake.wait()
            time.sleep(3)   # coalesce a burst (backlog drain) into one build
            self.wake.clear()
            try:
                t = time.monotonic()
                index, made = gallery.build(self.media)
                log.info("gallery rebuilt in %.1fs (%d new thumbnails)", time.monotonic() - t, len(made))
                if self.uploader:
                    for f in made + [index]:
                        self.uploader.put(f)
            except Exception:  # noqa: BLE001
                log.exception("gallery")


# --------------------------------------------------------------------------- main service

class BirdCam:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.base = cfg["mqtt"]["base_topic"]
        self.media = Path(cfg["storage"]["media_dir"])
        self.media.mkdir(parents=True, exist_ok=True)
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.state = State(STATE_PATH)
        self.state.roll_day()
        self.stop = threading.Event()
        self.snapshot_requested = threading.Event()
        self.thermal_paused = False
        self.lux: float | None = None
        self.busy_until = 0.0     # monotonic; >now while backing off after capped visits
        self.busy_streak = 0      # consecutive capped visits
        self.media_bytes = 0
        self.lock = threading.Lock()
        self.outbox = Outbox(OUTBOX_PATH)
        self.inflight: set[str] = set()   # outbox ids handed to the uploader, not yet published
        self.drain_lock = threading.Lock()

        cam = cfg["camera"]
        self.picam = Picamera2()
        vcfg = self.picam.create_video_configuration(
            main={"size": tuple(cam["main_size"]), "format": "YUV420"},
            lores={"size": tuple(cam["lores_size"]), "format": "YUV420"},
            sensor={"output_size": tuple(cam["sensor_size"]), "bit_depth": 10},
            controls={"FrameRate": cam["fps"], **self.focus_controls(), **self.exposure_controls()},
        )
        self.picam.configure(vcfg)
        self.picam.options["quality"] = cam["jpeg_quality"]
        self.lores_size = vcfg["lores"]["size"]
        self.motion = MotionDetector(cfg["motion"], self.lores_size)
        self.peak_frac = 0.0      # highest motion score since the last state publish
        self.next_near = 0.0      # monotonic; rate limit on near-miss stills
        for key, val in self.state.tuning.items():
            self.apply_tuning(key, val, save=False)

        ev = cfg["event"]
        self.encoder = None
        self.circ = None
        if ev["clips"]:
            self.encoder = H264Encoder(bitrate=ev["bitrate"], repeat=True, iperiod=cam["fps"])
            self.circ = CircularOutput2(buffer_duration_ms=int(ev["preroll"] * 1000))

        self.mqtt = self._make_mqtt()
        up = cfg["upload"]
        self.uploader = Uploader(up, self.media, self._visit_uploaded) if up["enabled"] else None
        self.gallery = Gallery(self.media, self.uploader)
        # With a Gemini key, a visit only reaches HA once Gemini sees a bird in its still.
        self.gemini_key = os.environ.get("BIRDFEEDER_GEMINI_API_KEY", "")
        if self.gemini_key:
            log.info("bird check: on (Gemini confirms each visit before HA hears of it)")

    @property
    def ai_filter(self) -> bool:
        """Drop visits Gemini says have no bird. Off = every motion visit reaches HA."""
        return bool(self.gemini_key) and self.state.tuning.get("ai_filter", True)

    def apply_tuning(self, key: str, value, save: bool = True) -> bool:
        if key == "ai_filter":
            self.state.tuning["ai_filter"] = bool(value)
        elif key in TUNABLES:
            sect, ck, lo, hi, _step, scale, _n, _u = TUNABLES[key]
            v = min(max(float(value), lo), hi) / scale
            if isinstance(DEFAULTS[sect][ck], int):
                v = int(round(v))
            self.cfg[sect][ck] = v
            if ck == "pixel_threshold":
                self.motion.thr = v
            self.state.tuning[key] = round(v * scale, 4)
        else:
            return False
        log.info("tuning %s = %s", key, self.state.tuning[key])
        if save:
            self.state.save()
        return True

    def publish_tuning(self):
        for key, (sect, ck, *_r, scale, _n, _u) in TUNABLES.items():
            v = self.cfg[sect][ck] * scale
            self.mqtt.publish(f"{self.base}/tune/{key}/state",
                              str(round(v, 3) if isinstance(v, float) else v), retain=True)
        self.mqtt.publish(f"{self.base}/tune/ai_filter/state",
                          "ON" if self.state.tuning.get("ai_filter", True) else "OFF", retain=True)

    # ----------------------------------------------------------------- MQTT
    def _make_mqtt(self) -> mqtt.Client:
        m = self.cfg["mqtt"]
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"birdcam-{socket.gethostname()}")
        if m["user"]:
            c.username_pw_set(m["user"], m["password"])
        c.will_set(f"{self.base}/availability", "offline", qos=1, retain=True)
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        c.reconnect_delay_set(1, 60)
        return c

    def _on_connect(self, client, userdata, flags, reason, props):
        if reason.is_failure:
            log.error("MQTT connect failed: %s", reason)
            return
        log.info("MQTT connected to %s", self.cfg["mqtt"]["host"])
        client.subscribe([(f"{self.base}/capture/set", 1), (f"{self.base}/snapshot/trigger", 1),
                          (f"{self.base}/tune/+/set", 1),
                          (f"{self.cfg['mqtt']['discovery_prefix']}/status", 1)])
        self.publish_discovery()
        client.publish(f"{self.base}/availability", "online", qos=1, retain=True)
        self.publish_switch()
        self.publish_tuning()
        self.publish_state()
        client.publish(f"{self.base}/motion", "OFF", retain=True)
        self.start_drain()

    def _on_message(self, client, userdata, msg):
        payload = msg.payload.decode(errors="replace").strip()
        if msg.topic == f"{self.base}/capture/set":
            self.state.capture_enabled = payload.upper() == "ON"
            self.state.save()
            log.info("capture %s", "enabled" if self.state.capture_enabled else "disabled")
            self.publish_switch()
        elif msg.topic == f"{self.base}/snapshot/trigger":
            self.snapshot_requested.set()
        elif msg.topic.startswith(f"{self.base}/tune/") and msg.topic.endswith("/set"):
            key = msg.topic.split("/")[-2]
            try:
                val = payload.upper() == "ON" if key == "ai_filter" else float(payload)
                if self.apply_tuning(key, val):
                    self.publish_tuning()
                    self.publish_state()
            except ValueError:
                log.warning("bad tuning value %s=%r", key, payload)
        elif msg.topic.endswith("/status") and payload == "online":
            # Home Assistant restarted: re-announce so entities come back at once.
            self.publish_discovery()
            client.publish(f"{self.base}/availability", "online", qos=1, retain=True)
            self.publish_switch()
            self.publish_tuning()
            self.publish_state()

    def publish_switch(self):
        self.mqtt.publish(f"{self.base}/capture/state",
                          "ON" if self.state.capture_enabled else "OFF", qos=1, retain=True)

    def publish_discovery(self):
        pre, b = self.cfg["mqtt"]["discovery_prefix"], self.base
        device = {"identifiers": ["nook_birdfeeder"], "name": "Bird Feeder",
                  "manufacturer": "DIY (Nook feeder)",
                  "model": "Pi Zero 2 W + Camera Module 3 Wide", "sw_version": VERSION,
                  "configuration_url": self.cfg["http"]["public_url"]}
        common = {"availability_topic": f"{b}/availability", "device": device}
        st = f"{b}/state"

        def sensor(oid, name, tmpl, **kw):
            return ("sensor", oid, {"name": name, "state_topic": st, "value_template": tmpl, **kw})

        def diag_binary(oid, name, tmpl, **kw):
            return ("binary_sensor", oid, {"name": name, "state_topic": st, "value_template": tmpl,
                                           "entity_category": "diagnostic", **kw})

        entities = [
            ("camera", "last_visit", {"name": "Last visit", "topic": f"{b}/snapshot"}),
            ("binary_sensor", "motion", {"name": "Bird present", "state_topic": f"{b}/motion",
                                         "device_class": "motion"}),
            ("event", "visit", {"name": "Visit", "state_topic": f"{b}/event",
                                "event_types": ["arrival", "visit", "backlog"], "icon": "mdi:bird"}),
            sensor("visits_today", "Visits today", "{{ value_json.visits_today }}",
                   state_class="total_increasing", icon="mdi:bird"),
            sensor("last_visit_time", "Last visit time", "{{ value_json.last_visit }}",
                   device_class="timestamp"),
            sensor("last_clip", "Last clip", "{{ value_json.last_clip or 'none' }}",
                   icon="mdi:filmstrip"),
            sensor("lux", "Light level", "{{ value_json.lux }}", device_class="illuminance",
                   unit_of_measurement="lx", state_class="measurement"),
            sensor("cpu_temp", "CPU temperature", "{{ value_json.cpu_temp }}",
                   device_class="temperature", unit_of_measurement="°C",
                   state_class="measurement", entity_category="diagnostic"),
            sensor("wifi", "Wi-Fi signal", "{{ value_json.wifi_rssi }}",
                   device_class="signal_strength", unit_of_measurement="dBm",
                   state_class="measurement", entity_category="diagnostic"),
            sensor("disk_free", "Disk free", "{{ value_json.disk_free_gb }}",
                   device_class="data_size", unit_of_measurement="GB",
                   entity_category="diagnostic"),
            sensor("media_used", "Media stored", "{{ value_json.media_gb }}",
                   device_class="data_size", unit_of_measurement="GB",
                   entity_category="diagnostic"),
            diag_binary("undervoltage", "Under-voltage since boot",
                        "{{ 'ON' if value_json.undervolt_since_boot else 'OFF' }}",
                        device_class="problem",
                        json_attributes_topic=st,
                        json_attributes_template="{{ {'throttled': value_json.throttled} | tojson }}"),
            diag_binary("gemini_credits", "Gemini credits depleted",
                        "{{ 'ON' if value_json.gemini_credits_out else 'OFF' }}",
                        device_class="problem"),
            diag_binary("throttled", "Throttled now",
                        "{{ 'ON' if value_json.throttled_now else 'OFF' }}", device_class="problem"),
            diag_binary("busy", "Scene busy (triggers paused)",
                        "{{ 'ON' if value_json.busy else 'OFF' }}", icon="mdi:motion-pause",
                        json_attributes_topic=st,
                        json_attributes_template="{{ {'busy_streak': value_json.busy_streak} | tojson }}"),
            diag_binary("thermal_pause", "Clips paused (heat)",
                        "{{ 'ON' if value_json.thermal_paused else 'OFF' }}", device_class="heat"),
            ("switch", "capture", {"name": "Capture", "command_topic": f"{b}/capture/set",
                                   "state_topic": f"{b}/capture/state", "icon": "mdi:camera"}),
            ("button", "snapshot", {"name": "Take snapshot", "command_topic": f"{b}/snapshot/trigger",
                                    "payload_press": "PRESS", "icon": "mdi:camera-iris"}),
            # Tuning: motion score vs. threshold, and the misses each side of it.
            sensor("motion_peak", "Motion peak", "{{ value_json.motion_peak_pct }}",
                   unit_of_measurement="%", state_class="measurement", icon="mdi:chart-bell-curve",
                   entity_category="diagnostic", suggested_display_precision=1),
            sensor("near_misses", "Near misses today", "{{ value_json.near_misses_today }}",
                   state_class="total_increasing", icon="mdi:bird", entity_category="diagnostic"),
            sensor("suppressed", "Suppressed triggers today", "{{ value_json.suppressed_today }}",
                   state_class="total_increasing", icon="mdi:timer-sand",
                   entity_category="diagnostic"),
            sensor("ai_dropped", "Visits dropped by AI today", "{{ value_json.ai_dropped_today }}",
                   state_class="total_increasing", icon="mdi:robot-off",
                   entity_category="diagnostic"),
            ("switch", "ai_filter", {"name": "AI bird filter", "command_topic": f"{b}/tune/ai_filter/set",
                                     "state_topic": f"{b}/tune/ai_filter/state",
                                     "icon": "mdi:robot", "entity_category": "config"}),
        ]
        for key, (_s, _k, lo, hi, step, _scale, name, unit) in TUNABLES.items():
            conf = {"name": name, "command_topic": f"{b}/tune/{key}/set",
                    "state_topic": f"{b}/tune/{key}/state", "min": lo, "max": hi, "step": step,
                    "mode": "box", "entity_category": "config", "icon": "mdi:tune"}
            if unit:
                conf["unit_of_measurement"] = unit
            entities.append(("number", key, conf))
        for component, oid, conf in entities:
            conf = {**common, **conf, "unique_id": f"nook_birdfeeder_{oid}",
                    "default_entity_id": f"{component}.bird_feeder_{oid}"}
            self.mqtt.publish(f"{pre}/{component}/nook_birdfeeder/{oid}/config", json.dumps(conf),
                              qos=1, retain=True)

    def publish_state(self):
        t = throttled()
        du = shutil.disk_usage(self.media)
        self.state.roll_day()
        payload = {
            "visits_today": self.state.visits_today,
            "visits_total": self.state.visits_total,
            "last_visit": self.state.last_visit,
            "last_clip": self.state.last_clip,
            "last_still": self.state.last_still,
            "lux": round(self.lux, 1) if self.lux is not None else None,
            "cpu_temp": cpu_temp(),
            "wifi_rssi": wifi_rssi(),
            "disk_free_gb": round(du.free / 1e9, 2),
            "media_gb": round(self.media_bytes / 1e9, 3),
            "throttled": f"0x{t:x}" if t is not None else None,
            "undervolt_now": bool(t and t & 0x1),
            "undervolt_since_boot": bool(t and t & 0x10000),
            "gemini_credits_out": gemini_credits_out(),
            "throttled_now": bool(t and t & 0x6),
            "thermal_paused": self.thermal_paused,
            "busy": time.monotonic() < self.busy_until,
            "busy_streak": self.busy_streak,
            "capture_enabled": self.state.capture_enabled,
            "motion_peak_pct": round(self.peak_frac * 100, 2),
            "min_area_pct": round(self.cfg["motion"]["min_area"] * 100, 2),
            "near_misses_today": self.state.near_misses_today,
            "suppressed_today": self.state.suppressed_today,
            "ai_dropped_today": self.state.ai_dropped_today,
        }
        self.peak_frac = 0.0
        self.mqtt.publish(f"{self.base}/state", json.dumps(payload), qos=0, retain=True)
        return payload

    # ----------------------------------------------------------------- capture helpers
    def url_for(self, path: Path) -> str:
        return f"{self.cfg['http']['public_url'].rstrip('/')}/{path.relative_to(self.media)}"

    def save_still(self, request, path: Path, publish: bool = True) -> bool:
        """JPEG-encode the main stream (simplejpeg, straight from YUV420) and publish it."""
        try:
            buf = io.BytesIO()  # picamera2 0.3.x accepts a path or BytesIO, not a file object
            request.save("main", buf, format="jpeg")
            data = buf.getvalue()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".part")
            with open(tmp, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())   # a power cut must not leave a 0-byte still
            tmp.replace(path)
        except Exception:  # noqa: BLE001 - a lost still must not take the camera down
            log.exception("still %s failed", path.name)
            return False
        if publish:
            self.mqtt.publish(f"{self.base}/snapshot", data, qos=0, retain=True)
        log.info("still %s (%d kB)", path.name, len(data) // 1024)
        return True

    def exposure_controls(self) -> dict:
        """AE bias. "short" spends gain before shutter time, so a bird landing in
        dim winter or dusk light isn't motion-blurred; costs a little noise."""
        mode = str(self.cfg["camera"].get("exposure_mode", "normal")).capitalize()
        return {"AeExposureMode": getattr(controls.AeExposureModeEnum, mode)}

    def focus_controls(self) -> dict:
        """Focus controls, applied in the camera configuration (not after start) so
        the lens is driven to position as streaming begins."""
        focus = self.cfg["camera"]["focus"]
        if isinstance(focus, str) and focus.lower() == "auto":
            log.info("focus: continuous macro AF")
            return {"AfMode": controls.AfModeEnum.Continuous, "AfRange": controls.AfRangeEnum.Macro}
        log.info("focus: fixed %.1f D (%.0f mm)", float(focus), 1000 / max(float(focus), 0.01))
        return {"AfMode": controls.AfModeEnum.Manual, "LensPosition": float(focus)}

    def check_thermal(self):
        t = cpu_temp()
        th = self.cfg["thermal"]
        if t is None:
            return
        if not self.thermal_paused and t >= th["pause_c"]:
            self.thermal_paused = True
            log.warning("CPU %.1f C: pausing clips, stills only", t)
        elif self.thermal_paused and t <= th["resume_c"]:
            self.thermal_paused = False
            log.info("CPU %.1f C: clips resumed", t)

    # ----------------------------------------------------------------- run loop
    def run(self):
        m = self.cfg["mqtt"]
        self.mqtt.connect_async(m["host"], int(m["port"]), keepalive=60)
        self.mqtt.loop_start()
        if self.cfg["http"]["enabled"]:
            start_http(self.media, int(self.cfg["http"]["port"]))
        if self.uploader:
            self.uploader.start()
        self.gallery.start()
        st = self.cfg["storage"]
        self.media_bytes = prune(self.media, st["keep_days"], st["max_gb"], st["min_free_gb"])

        if self.encoder:
            self.picam.start_recording(self.encoder, self.circ)
        else:
            self.picam.start()
        sd_notify("READY=1")
        log.info("birdcam %s running", VERSION)

        mcfg, ev = self.cfg["motion"], self.cfg["event"]
        w, h = self.lores_size
        period = 1.0 / mcfg["fps"]
        # The lens travels to its focus position and AE/AWB settle in the first
        # seconds; a background learnt then is wrong and every restart used to
        # start a bogus visit.
        warmup_until = time.monotonic() + mcfg["warmup"]
        hits = 0
        event = None            # dict while a visit is in progress
        cooldown_until = 0.0
        next_state = 0.0
        next_prune = time.monotonic() + 3600

        try:
            while not self.stop.is_set():
                tick = time.monotonic()
                request = self.picam.capture_request()
                try:
                    md = request.get_metadata()
                    self.lux = md.get("Lux", self.lux)
                    luma = request.make_array("lores")[:h, :w]

                    dark = self.lux is not None and self.lux < mcfg["min_lux"]
                    if (dark or time.monotonic() < warmup_until) and event is None:
                        self.motion.reset()
                        frac = 0.0
                    else:
                        frac = self.motion.score(luma, in_event=event is not None)
                    moving = frac >= mcfg["min_area"]
                    hits = hits + 1 if moving else 0
                    self.peak_frac = max(self.peak_frac, frac)

                    now = time.monotonic()
                    can_start = now >= cooldown_until and self.state.capture_enabled
                    if event is None and hits >= mcfg["trigger_frames"] and can_start:
                        event = self.start_event(frac)
                    elif event is None and hits == mcfg["trigger_frames"] and not can_start:
                        self.count("suppressed_today")
                        log.info("trigger suppressed (%.1f%% changed, %s)", frac * 100,
                                 "capture off" if not self.state.capture_enabled else "cooldown")
                    elif (event is None and can_start and not moving
                          and frac >= mcfg["min_area"] * mcfg["near_miss"]
                          and now >= self.next_near):
                        # Came close but didn't trigger: keep a still so a missed
                        # bird can be found and the threshold judged against it.
                        self.next_near = now + mcfg["near_miss_interval"]
                        self.count("near_misses_today")
                        stamp = dt.datetime.now()
                        p = (self.media / stamp.strftime("%Y-%m-%d")
                             / stamp.strftime("near-%H%M%S.jpg"))
                        log.info("near miss (%.1f%% changed, trigger at %.1f%%)", frac * 100,
                                 mcfg["min_area"] * 100)
                        self.save_still(request, p, publish=False)
                    elif event is not None:
                        if moving:
                            event["last_motion"] = now
                            event["peak"] = max(event["peak"], frac)
                            event["moving_frames"] += 1
                        if not event["still_tried"] and now - event["t0"] >= ev["still_delay"]:
                            event["still_done"] = self.save_still(request, event["still"])
                            event["still_tried"] = True
                        if (not event["arrival_sent"] and event["still_done"]
                                and event["moving_frames"] >= ev["arrival_frames"]
                                and now - event["t0"] <= ev["arrival_window"]):
                            self.publish_arrival(event)

                    if self.snapshot_requested.is_set():
                        self.snapshot_requested.clear()
                        stamp = dt.datetime.now()
                        p = self.media / stamp.strftime("%Y-%m-%d") / stamp.strftime("snap-%H%M%S.jpg")
                        self.save_still(request, p)
                finally:
                    request.release()

                if event is not None:
                    now = time.monotonic()
                    quiet = now - event["last_motion"] >= ev["postroll"]
                    if quiet or now - event["t0"] >= ev["max_length"]:
                        capped = not quiet
                        self.end_event(event, capped=capped)
                        event = None
                        hits = 0
                        cooldown_until = time.monotonic() + self.next_cooldown(capped)
                        self.motion.reset()  # relearn: the scene may have changed

                if tick >= next_state:
                    self.check_thermal()
                    self.publish_state()
                    self.start_drain()   # retry held visits (e.g. Gemini was unreachable)
                    sd_notify("WATCHDOG=1")
                    next_state = tick + self.cfg["mqtt"]["state_interval"]
                else:
                    sd_notify("WATCHDOG=1")
                if tick >= next_prune and event is None:
                    self.media_bytes = prune(self.media, st["keep_days"], st["max_gb"],
                                             st["min_free_gb"])
                    next_prune = tick + 3600

                time.sleep(max(0.0, period - (time.monotonic() - tick)))
        finally:
            if event is not None:
                self.end_event(event, capped=True)
            self.shutdown()

    def count(self, key: str):
        with self.lock:
            self.state.roll_day()
            setattr(self.state, key, getattr(self.state, key) + 1)
            self.state.save()

    def next_cooldown(self, capped: bool) -> float:
        """Cooldown after a visit. A visit that hit max_length means the scene never
        went quiet (a person, swaying foliage, flickering light), not a bird, so back
        off: busy_cooldown, doubling per consecutive capped visit up to
        busy_cooldown_max. A normal visit resets the streak."""
        ev = self.cfg["event"]
        if not capped:
            self.busy_streak = 0
            return ev["cooldown"]
        if time.monotonic() > self.busy_until + ev["busy_cooldown_max"]:
            self.busy_streak = 0  # last busy spell long over: start the ladder again
        self.busy_streak += 1
        wait = min(ev["busy_cooldown"] * 2 ** (self.busy_streak - 1), ev["busy_cooldown_max"])
        self.busy_until = time.monotonic() + wait
        log.warning("visit hit max_length (%d in a row): scene busy, pausing triggers %ds",
                    self.busy_streak, wait)
        self.publish_state()
        return wait

    def start_event(self, frac: float) -> dict:
        stamp = dt.datetime.now().astimezone()
        day = self.media / stamp.strftime("%Y-%m-%d")
        day.mkdir(parents=True, exist_ok=True)
        name = stamp.strftime("%H%M%S")
        event = {"stamp": stamp, "t0": time.monotonic(), "last_motion": time.monotonic(),
                 "peak": frac, "still": day / f"{name}.jpg", "clip": None, "still_done": False, "still_tried": False,
                 "moving_frames": 0, "arrival_sent": False, "notified": False,
                 "ai": None, "ai_started": False, "ai_done": threading.Event()}
        if self.circ is not None and not self.thermal_paused:
            clip = day / f"{name}.mp4"
            event["clip"] = clip
            self.circ.open_output(PyavOutput(str(clip) + ".part", format="mp4"))
        self.mqtt.publish(f"{self.base}/motion", "ON", retain=True)
        log.info("visit start (%.1f%% changed)%s", frac * 100,
                 "" if event["clip"] else " [stills only]")
        return event

    def browse_url(self) -> str:
        """Where a tap on a push goes: the gallery (gallery.py writes it as the media
        root's index.html). The NUC copy when uploads are on, else the Pi."""
        up = self.cfg.get("upload", {})
        base = up["public_url"] if self.uploader and up.get("enabled") else self.cfg["http"]["public_url"]
        return base.rstrip("/") + "/"

    def publish_arrival(self, event: dict):
        """Early 'a bird landed' event, ~1-3 s in, so a push reaches the phone while
        the bird is still there. Sent once per visit, only after the still is saved
        (it is the image HA shows) and the visit has kept moving for arrival_frames
        frames within arrival_window seconds, so a single gust doesn't qualify. The
        full 'visit' event (duration, capped, clip on the NUC) still follows at the end."""
        event["arrival_sent"] = True
        if self.ai_filter:
            self._start_check(event, then_arrive=True)
            return
        self._send_arrival(event)

    def _start_check(self, event: dict, then_arrive: bool):
        event["ai_started"] = True

        def work():
            t = time.monotonic()
            try:
                a = gemini_bird(event["still"], self.gemini_key)
            except Exception:  # noqa: BLE001 - unreadable still: fail open, like no answer
                log.exception("bird check")
                a = None
            if event.get("identified"):
                return   # the full end-of-visit answer already landed; keep it
            event["ai"] = a
            event["ai_done"].set()
            if a is not None:
                cache_bird(event["still"], a)
            log.info("bird check: %s in %.1fs", "no answer" if a is None else
                     (f"bird ({a['species'] or 'unknown species'})" if a["bird"] else "no bird"),
                     time.monotonic() - t)
            if then_arrive and (a is None or a["bird"]):
                self._send_arrival(event)
        threading.Thread(target=work, name="birdcheck", daemon=True).start()

    def _send_arrival(self, event: dict):
        if not self.mqtt.is_connected():
            # paho would queue it and deliver a stale "landed just now" on reconnect.
            log.info("arrival not sent: Home Assistant unreachable")
            return
        payload = {
            "event_type": "arrival",
            "start": event["stamp"].isoformat(timespec="seconds"),
            "still_url": self.url_for(event["still"]),
            "browse_url": self.browse_url(),
            "peak_area_pct": round(event["peak"] * 100, 1),
            "lux": round(self.lux, 1) if self.lux is not None else None,
        }
        payload.update(ai_fields(event["ai"]))
        # One push per species per day: a bird that keeps coming back only pushes
        # on its first visit. HA reads "notify"; the event still goes out for the
        # last-visit camera and counters.
        new = new_species(event["still"], event["ai"])
        payload["new_species"] = new or []
        payload["notify"] = event["notified"] = new is None or bool(new)
        self.mqtt.publish(f"{self.base}/event", json.dumps(payload), qos=1)
        log.info("arrival published (%.1fs in, %d moving frames)%s",
                 time.monotonic() - event["t0"], event["moving_frames"],
                 "" if payload["notify"] else ", silent: species already seen today")

    def end_event(self, event: dict, capped: bool):
        duration = time.monotonic() - event["t0"]
        clip = event["clip"]
        if clip is not None:
            self.circ.close_output()
            part = Path(str(clip) + ".part")
            if part.exists() and part.stat().st_size > 0:
                part.replace(clip)
            else:
                # PyAV only creates the file once a keyframe has aged out of the
                # pre-roll buffer, so a visit shorter than that leaves nothing.
                part.unlink(missing_ok=True)
                log.warning("visit too short for a clip (no keyframe left the pre-roll buffer)")
                clip = None
        self.mqtt.publish(f"{self.base}/motion", "OFF", retain=True)
        log.info("visit end %.1fs%s clip=%s", duration, " (capped)" if capped else "",
                 clip.name if clip else "-")
        # Off the camera loop: syncing the clip and identifying the bird take seconds.
        threading.Thread(target=self._finish_visit, args=(event, duration, capped, clip),
                         name="visitcheck", daemon=True).start()

    def _finish_visit(self, event: dict, duration: float, capped: bool, clip):
        try:
            if clip is not None:
                fsync_file(clip)
            if self.gemini_key and (event["still_done"] or clip is not None):
                # The full identification (still + clip frames, stronger model) replaces
                # the quick arrival answer: it names every species, and sees a bird that
                # landed after the still was taken.
                t = time.monotonic()
                a = identify_visit(event["still"] if event["still_done"] else None, clip,
                                   self.gemini_key)
                if a is not None:
                    event["identified"] = True
                    event["ai"] = a
                    event["ai_done"].set()
                    cache_bird(event["still"], a, duration_s=round(duration, 1))
                log.info("identified: %s in %.1fs", "no answer" if a is None else
                         (a["species"] or "unknown bird") if a["bird"] else "no bird",
                         time.monotonic() - t)
                if a is None and self.ai_filter and not event["ai_done"].is_set():
                    if not event["ai_started"]:
                        self._start_check(event, then_arrive=False)
                    event["ai_done"].wait(45)
                a = event["ai"]
                if self.ai_filter and a is not None and not a["bird"]:
                    log.info("visit %s dropped: no bird (files kept, not reported)",
                             event["still"].stem)
                    self.count("ai_dropped_today")
                    return
            self._report_visit(event, duration, capped, clip)
        except Exception:  # noqa: BLE001
            log.exception("finishing visit %s", event["still"].stem)

    def _report_visit(self, event: dict, duration: float, capped: bool, clip):
        payload = {
            "event_type": "visit",
            "start": event["stamp"].isoformat(timespec="seconds"),
            "duration_s": round(duration, 1),
            "peak_area_pct": round(event["peak"] * 100, 1),
            "capped": capped,
            "arrival_sent": event["arrival_sent"],
            "arrival_notified": event.get("notified", False),   # HA updates that push, else may push now
            "still_url": self.url_for(event["still"]) if event["still_done"] else None,
            "clip_url": self.url_for(clip) if clip else None,
            "lux": round(self.lux, 1) if self.lux is not None else None,
        }
        payload.update(ai_fields(event["ai"]))
        # Before cache_bird below, which doesn't matter: only earlier visits count.
        new = new_species(event["still"], event["ai"])
        payload["new_species"] = new or []
        payload["notify"] = new is None or bool(new)
        if event["ai"] is not None:   # the gallery lists it even if the ID ran before
            cache_bird(event["still"], event["ai"], duration_s=round(duration, 1))
        files = [f for f in (event["still"] if event["still_done"] else None, clip) if f]
        job = {"payload": payload, "still": files[0] if event["still_done"] else None,
               "clip": clip, "files": files, "id": visit_id(event["still"]),
               "ai_checked": event["ai"] is not None or not self.ai_filter}
        if not self.mqtt.is_connected():
            self.outbox.add(self._entry(job))
            return
        if self.uploader and files:
            self.uploader.jobs.put(job)   # event published when the copy lands
        else:
            self._visit_uploaded(job, False)

    def _visit_uploaded(self, job: dict, ok: bool):
        """Publish the visit, pointing at the NUC copy when the upload worked.
        Counted here, on publish, so a visit held in the outbox counts once."""
        late = job.get("late", False)
        if not self.mqtt.is_connected():
            # Went offline during the upload: hold it (a late one is still in the outbox).
            if late:
                self.inflight.discard(job["id"])
            else:
                self.outbox.add(self._entry(job))
            return
        url = self.uploader.url_for if ok else self.url_for
        p = job["payload"]
        p["still_url"] = url(job["still"]) if job["still"] else None
        p["clip_url"] = url(job["clip"]) if job["clip"] else None
        p["stored"] = "nuc" if ok else "pi"
        s = self.state
        with self.lock:
            s.roll_day()
            if p["start"][:10] == s.visits_date:
                s.visits_today += 1
            s.visits_total += 1
            if not s.last_visit or p["start"] > s.last_visit:
                s.last_visit = p["start"]
                if p["still_url"]:
                    s.last_still = p["still_url"]
                if p["clip_url"]:
                    s.last_clip = p["clip_url"]
            s.save()
        self.mqtt.publish(f"{self.base}/event", json.dumps(p), qos=1)
        self.gallery.poke()
        if late:
            self.outbox.remove(job["id"])
            self.inflight.discard(job["id"])
        self.publish_state()

    # ----------------------------------------------------------------- offline backlog
    @staticmethod
    def _entry(job: dict) -> dict:
        return {"id": job["id"], "payload": job["payload"], "ai_checked": job["ai_checked"],
                "still": str(job["still"]) if job["still"] else None,
                "clip": str(job["clip"]) if job["clip"] else None, "queued": time.time()}

    def start_drain(self):
        if self.mqtt.is_connected() and not self.drain_lock.locked() and self.outbox.entries():
            threading.Thread(target=self.drain_outbox, name="backlog", daemon=True).start()

    def drain_outbox(self):
        """Report visits recorded while offline, oldest first. Each gets the Gemini
        check it missed; one that still can't be checked waits (up to
        OUTBOX_AI_WAIT) rather than reaching HA unfiltered."""
        if not self.drain_lock.acquire(blocking=False):
            return
        try:
            sent, dropped = [], 0
            for e in self.outbox.entries():
                if self.stop.is_set() or not self.mqtt.is_connected():
                    break
                if e["id"] in self.inflight:
                    continue
                still = Path(e["still"]) if e["still"] else None
                clip = Path(e["clip"]) if e["clip"] else None
                # A power cut can leave 0-byte files (or a .part clip): nothing to show.
                if clip and (not clip.exists() or clip.stat().st_size == 0):
                    clip = None
                if still and (not still.exists() or still.stat().st_size == 0):
                    still = None
                if not still and not clip:
                    log.info("held visit %s: no usable still or clip (pruned or empty), dropping",
                             e["id"])
                    self.outbox.remove(e["id"])
                    continue
                p = e["payload"]
                if self.gemini_key and not e["ai_checked"]:
                    a = identify_visit(still, clip, self.gemini_key)
                    if a is None and not identify_frames_ok(still, clip):
                        log.info("held visit %s: still and clip unreadable, dropping", e["id"])
                        self.outbox.remove(e["id"])
                        continue
                    if a is None and self.ai_filter and time.time() - e["queued"] < OUTBOX_AI_WAIT:
                        log.info("held visit %s: bird check unavailable, retrying later", e["id"])
                        break
                    if a is not None:
                        if still:
                            cache_bird(still, a, duration_s=p.get("duration_s"))
                        if self.ai_filter and not a["bird"]:
                            log.info("held visit %s dropped: no bird", e["id"])
                            self.outbox.remove(e["id"])
                            dropped += 1
                            continue
                        p.update(ai_fields(a))
                    e["ai_checked"] = True
                    self.outbox.update(e)
                p["late"] = True
                job = {"payload": p, "still": still, "clip": clip,
                       "files": [f for f in (still, clip) if f], "id": e["id"],
                       "ai_checked": True, "late": True}
                self.inflight.add(e["id"])
                if self.uploader and job["files"]:
                    self.uploader.jobs.put(job)
                else:
                    self._visit_uploaded(job, False)
                sent.append(p)
            if dropped:
                with self.lock:
                    self.state.roll_day()
                    self.state.ai_dropped_today += dropped
                    self.state.save()
            if sent:
                species = sorted({b["species"] for p in sent for b in p.get("birds", [])}
                                 | {p["species"] for p in sent if p.get("species") and not p.get("birds")})
                summary = {"event_type": "backlog", "count": len(sent), "dropped": dropped,
                           "first": sent[0]["start"], "last": sent[-1]["start"],
                           "species": species, "browse_url": self.browse_url()}
                self.mqtt.publish(f"{self.base}/event", json.dumps(summary), qos=1)
                log.info("backlog: reporting %d visit(s) recorded offline (%d dropped, no bird)",
                         len(sent), dropped)
        except Exception:  # noqa: BLE001
            log.exception("backlog drain")
        finally:
            self.drain_lock.release()

    def shutdown(self):
        log.info("stopping")
        if self.uploader:
            self.uploader.stop()
        try:
            if self.encoder:
                self.picam.stop_recording()
            else:
                self.picam.stop()
        except Exception:  # noqa: BLE001
            log.exception("camera stop")
        self.mqtt.publish(f"{self.base}/motion", "OFF", retain=True)
        self.mqtt.publish(f"{self.base}/availability", "offline", qos=1, retain=True).wait_for_publish(3)
        self.mqtt.loop_stop()
        self.mqtt.disconnect()


def backfill(cfg: dict, specs: list[str]):
    """Queue visits already on disk (e.g. from an outage before 1.9.0) into the
    outbox. Each spec is DAY or DAY@HHMMSS-HHMMSS. Run with the service stopped."""
    media, ob = Path(cfg["storage"]["media_dir"]), Outbox(OUTBOX_PATH)
    known = {e["id"] for e in ob.entries()}
    n = 0
    for spec in specs:
        day, _, rng = spec.partition("@")
        lo, _, hi = rng.partition("-")
        d = media / day
        checked = {}
        try:
            checked = json.loads((d / "birds.json").read_text())
        except (OSError, ValueError):
            pass
        for still in sorted(d.glob("[0-9]" * 6 + ".jpg")):
            if (lo and still.stem < lo) or (hi and still.stem > hi):
                continue
            if visit_id(still) in known or still.name in checked:
                continue
            stamp = dt.datetime.strptime(f"{day} {still.stem}", "%Y-%m-%d %H%M%S").astimezone()
            clip = still.with_suffix(".mp4")
            ob.add({"id": visit_id(still), "ai_checked": False, "queued": time.time(),
                    "still": str(still), "clip": str(clip) if clip.exists() else None,
                    "payload": {"event_type": "visit",
                                "start": stamp.isoformat(timespec="seconds"),
                                "duration_s": None, "capped": False, "arrival_sent": False,
                                "backfilled": True}})
            n += 1
    print(f"queued {n} visit(s); restart birdcam to report them")


def reidentify(specs: list[str]):
    """Re-run the full identification on visits already marked as birds in each
    DAY's birds.json (e.g. after a prompt or model change). Updates birds.json in
    place and keeps the old answer as prev_species. Nothing is re-published."""
    cfg = load_config()
    key = os.environ.get("BIRDFEEDER_GEMINI_API_KEY", "")
    media = Path(cfg["storage"]["media_dir"])
    for day in specs:
        f = media / day / "birds.json"
        try:
            cache = json.loads(f.read_text())
        except (OSError, ValueError):
            print(f"{day}: no birds.json")
            continue
        for name, old in sorted(cache.items()):
            if not old.get("bird"):
                continue
            still = media / day / name
            clip = still.with_suffix(".mp4")
            a = identify_visit(still if still.exists() else None,
                               clip if clip.exists() else None, key, screened=True)
            if not a:
                print(f"{day}/{name}: no answer, kept {old.get('species')!r}")
                continue
            cache_bird(still, a, prev_species=old.get("species", ""))
            import birdid
            print(f"{day}/{name}: {old.get('species')!r} -> {birdid.label(a)!r}  {a.get('reasoning', '')}")


def main():
    logging.basicConfig(level=os.environ.get("BIRDCAM_LOG", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    if len(sys.argv) > 2 and sys.argv[1] == "--backfill":
        return backfill(load_config(), sys.argv[2:])
    if len(sys.argv) > 2 and sys.argv[1] == "--reidentify":
        return reidentify(sys.argv[2:])
    logging.getLogger("picamera2").setLevel(logging.WARNING)
    cam = BirdCam(load_config())
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: cam.stop.set())
    cam.run()


if __name__ == "__main__":
    main()
