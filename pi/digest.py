#!/usr/bin/env python3
"""Birb's daily email: every visit of the day, with stills and clip links.

Same look as the rotary phone's and Boxie's digests (cream page, cards, inline styles,
since email clients ignore <style> blocks). Run by birdfeeder-digest.timer each
evening; sends nothing on a day with no visits.

  digest.py                    # today's visits, emailed
  digest.py --day 2026-12-01   # another day
  digest.py --preview out.html # render only (images as files next to it), no email

Only visits with a bird count: Gemini looks at each visit's still and a mid-clip frame
(answers cached in <day>/birds.json). Settings live in /etc/birdfeeder/email.env:
BIRDFEEDER_EMAIL_TO, BIRDFEEDER_SMTP_PASSWORD (a Gmail app password),
BIRDFEEDER_GEMINI_API_KEY, and optionally BIRDFEEDER_SMTP_USER (defaults to EMAIL_TO).
"""

import argparse
import base64
import collections
import datetime as dt
import html
import io
import json
import os
import re
import smtplib
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from PIL import Image

CONFIG = Path(os.environ.get("BIRDCAM_CONFIG", "/etc/birdfeeder/birdcam.toml"))
MAX_PHOTOS = 24          # stills embedded in the email; the rest are listed as links
THUMB_W = 560            # px, shown at 280 (2x for retina)
CLIP_BYTES_PER_S = 2_000_000 / 8   # [event] bitrate, to estimate clip length

# Colors: the rotary phone digest's cream page and cards, with a leafy accent.
PAGE = "#f3ebdd"
CARD = "#fffaf1"
INK = "#2b2320"
MUTED = "#8a7b6c"
RULE = "#e6dac7"
ACCENT = "#4f7a2f"
# Birb, the mascot (gallery.LOGO), as a 112 px PNG on PAGE: mail clients drop SVG.
LOGO_PNG = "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"
BAR = "#b0762a"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import birdid  # noqa: E402  (installed alongside in /opt/birdcam)
VISIT = re.compile(r"^(\d{6})\.jpg$")


def load_cfg():
    cfg = {"media_dir": "/var/lib/birdfeeder/media", "public_url": "http://birdfeeder.local:8080"}
    if CONFIG.exists():
        t = tomllib.loads(CONFIG.read_text())
        cfg["media_dir"] = t.get("storage", {}).get("media_dir", cfg["media_dir"])
        up, http = t.get("upload", {}), t.get("http", {})
        cfg["public_url"] = up["public_url"] if up.get("enabled") and up.get("public_url") \
            else http.get("public_url", cfg["public_url"])
    return cfg


def visits(day_dir: Path, day: dt.date):
    out = []
    for f in sorted(day_dir.glob("*.jpg")):
        m = VISIT.match(f.name)
        if not m:
            continue   # snap-*.jpg are periodic snapshots, not visits
        t = dt.datetime.combine(day, dt.datetime.strptime(m[1], "%H%M%S").time())
        clip = f.with_suffix(".mp4")
        secs = clip.stat().st_size / CLIP_BYTES_PER_S if clip.exists() else None
        out.append({"time": t, "still": f, "clip": clip if clip.exists() else None, "secs": secs})
    return out


def _jpeg(im, width):
    im = im.copy()
    im.thumbnail((width, width))
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=72, optimize=True)
    return buf.getvalue()


def ask_gemini(v):
    """The same end-of-visit identification birdcam runs (still + clip frames).
    Visits birdcam reported are already in birds.json; this covers the rest."""
    frames = [f for f in [birdid.still_frame(v["still"])] if f] + birdid.clip_frames(v["clip"])
    if not frames:
        return {"bird": False, "species": "", "count": 0}   # empty files (power cut)
    a = birdid.identify(v["still"], v["clip"], os.environ["BIRDFEEDER_GEMINI_API_KEY"])
    if a is None:
        print(f"couldn't check {v['still'].name}", file=sys.stderr)
    return a


def classify(vs, day_dir: Path):
    """Mark each visit bird / not bird / unknown (None). Answers are cached in
    <day>/birds.json, so a rerun only asks about new visits."""
    cache_file = day_dir / "birds.json"
    try:
        cache = json.loads(cache_file.read_text())
    except (OSError, ValueError):
        cache = {}
    todo = [v for v in vs if v["still"].name not in cache]
    if todo and os.environ.get("BIRDFEEDER_GEMINI_API_KEY"):
        with ThreadPoolExecutor(3) as pool:
            for v, a in zip(todo, pool.map(ask_gemini, todo)):
                if a is not None:
                    cache[v["still"].name] = a
        try:
            cache_file.write_text(json.dumps(cache, indent=1))
        except OSError as e:
            print(f"couldn't save {cache_file}: {e}", file=sys.stderr)
    for v in vs:
        v["ai"] = cache.get(v["still"].name)
    return vs


def _clock(t):
    return t.strftime("%-I:%M %p").lower()


def _hour(h):
    return dt.time(h).strftime("%-I %p").lower()


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _duration(s):
    s = round(s)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60} s" if s % 60 else f"{s // 60} min"


def thumb(path: Path) -> bytes:
    return _jpeg(Image.open(path), THUMB_W)


def pick_photos(vs):
    """Which visits get an inline photo: all of them if they fit, else spread evenly."""
    step = max(1, len(vs) / MAX_PHOTOS)
    return {int(k * step) for k in range(min(MAX_PHOTOS, len(vs)))}


def build(vs, day, base_url, unchecked=0):
    """(subject, html, text, {cid: jpeg bytes})."""
    url = lambda p: f"{base_url.rstrip('/')}/{day.isoformat()}/{p.name}"
    e = html.escape
    by_hour = collections.Counter(v["time"].hour for v in vs)
    busiest = by_hour.most_common(1)[0][0]
    watched = sum(v["secs"] or 0 for v in vs)
    day_label = day.strftime("%a, %b %-d")
    subject = f"🐤 {_plural(len(vs), 'visit')} to Birb · {day_label}"
    span = _clock(vs[0]["time"]) if len(vs) == 1 else f"{_clock(vs[0]['time'])} to {_clock(vs[-1]['time'])}"
    species = collections.Counter(b["species"] for v in vs for b in birdid.parse(v["ai"])["birds"])
    stats = [(str(len(vs)), _plural(len(vs), "visit").split(" ", 1)[1]),
             (_duration(watched), "on camera"),
             (species.most_common(1)[0][0] if species else _hour(busiest),
              "most seen" if species else "busiest hour")]
    photos = pick_photos(vs)
    images = {"birb-logo": base64.b64decode(LOGO_PNG)}

    out = [f"""\
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{e(subject)}</title></head>
<body style="margin:0;padding:0;background:{PAGE};">
<div style="display:none;max-height:0;overflow:hidden;">{e(f"First at {_clock(vs[0]['time'])}, busiest around {_hour(busiest)}")}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAGE};">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;">
<tr><td style="padding:8px 4px 20px;text-align:center;font-family:{SANS};color:{INK};">
  <img src="cid:birb-logo" width="56" height="56" alt="" style="display:block;margin:0 auto 4px;border:0;">
  <div style="font-size:13px;letter-spacing:3px;text-transform:uppercase;color:{ACCENT};">Birb</div>
  <div style="font-size:28px;font-weight:700;line-height:1.2;margin-top:6px;">Who stopped by today</div>
  <div style="font-size:14px;color:{MUTED};margin-top:8px;">{e(day_label)} · {e(span)}</div>
</td></tr>
<tr><td style="background:{CARD};border-radius:14px;border:1px solid {RULE};padding:18px 8px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>"""]
    for value, label in stats:
        out.append(f"""\
    <td width="33%" align="center" valign="top" style="padding:0 6px;">
      <div style="font-family:{SANS};font-size:22px;font-weight:600;color:{INK};">{e(value)}</div>
      <div style="font-family:{SANS};font-size:12px;color:{MUTED};text-transform:uppercase;letter-spacing:1px;margin-top:4px;">{e(label)}</div>
    </td>""")
    out.append("  </tr></table>")

    if len(by_hour) > 1:
        top = max(by_hour.values())
        out.append(f'  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                   f'style="margin-top:16px;border-top:1px solid {RULE};">')
        for h in range(min(by_hour), max(by_hour) + 1):
            n = by_hour.get(h, 0)
            bar = (f'<table role="presentation" width="{max(4, round(100 * n / top))}%" cellpadding="0" cellspacing="0"><tr>'
                   f'<td style="background:{BAR};height:10px;border-radius:5px;font-size:0;line-height:0;">&nbsp;</td></tr></table>'
                   if n else "&nbsp;")
            out.append(f"""\
    <tr><td width="22%" style="padding:6px 8px 0 12px;font-family:{SANS};font-size:13px;color:{INK};">{_hour(h)}</td>
      <td style="padding:6px 12px 0 0;">{bar}</td>
      <td width="24" style="padding:6px 12px 0 0;font-family:{SANS};font-size:13px;color:{MUTED};text-align:right;">{n or ""}</td></tr>""")
        out.append("  </table>")
    out.append("</td></tr>")

    # Visits, two to a row.
    cells = []
    for i, v in enumerate(vs):
        meta = _clock(v["time"]) + (f" · {_duration(v['secs'])}" if v["secs"] else "")
        ai = v["ai"]
        name = birdid.label(birdid.parse(ai), "A bird")
        link = url(v["clip"]) if v["clip"] else url(v["still"])
        label = "▶ Watch clip" if v["clip"] else "Open photo"
        if i in photos:
            cid = make_msgid(domain="birdfeeder")[1:-1]
            try:
                images[cid] = thumb(v["still"])
            except Exception:  # noqa: BLE001
                i = None
        if i in photos:
            pic = (f'<a href="{e(link)}"><img src="cid:{cid}" width="264" alt="Visit at {_clock(v["time"])}" '
                   f'style="display:block;width:100%;max-width:264px;height:auto;border-radius:8px;border:0;"></a>')
        else:
            pic = ""
        cells.append(f"""\
      <td width="50%" valign="top" style="padding:6px;">
        <div style="background:{CARD};border-radius:14px;border:1px solid {RULE};border-top:5px solid {ACCENT};padding:10px;">
          {pic}
          <div style="font-family:{SANS};font-size:15px;font-weight:600;color:{INK};margin-top:{8 if pic else 0}px;">{e(name)}</div>
          <div style="font-family:{SANS};font-size:13px;color:{MUTED};margin-top:2px;">{e(meta)}</div>
          <div style="font-family:{SANS};font-size:14px;font-weight:600;margin-top:4px;"><a href="{e(link)}" style="color:{ACCENT};text-decoration:none;">{label}</a></div>
        </div>
      </td>""")
    out.append('<tr><td style="height:12px;"></td></tr>\n<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">')
    for k in range(0, len(cells), 2):
        pair = cells[k:k + 2] + ['      <td width="50%"></td>'] * (2 - len(cells[k:k + 2]))
        out.append("    <tr>\n" + "\n".join(pair) + "\n    </tr>")
    out.append("</table></td></tr>")

    out.append(f"""\
<tr><td style="padding:22px 4px 8px;text-align:center;font-family:{SANS};font-size:12px;color:{MUTED};">
  Sent by Birb. <a href="{e(base_url.rstrip('/') + '/' + day.isoformat() + '/')}" style="color:{MUTED};">All of today's files</a>
  (on the home network). Birds are spotted and named by Gemini, so the odd one may be missed or misnamed;
  clip lengths are estimates.{f" {_plural(unchecked, 'visit')} couldn't be checked and {'is' if unchecked == 1 else 'are'} left out." if unchecked else ""}
</td></tr>
</table></td></tr></table></body></html>""")

    text = [subject, f"{day_label} · {span}", ""]
    for v in vs:
        text.append(f"{_clock(v['time'])}  {birdid.label(birdid.parse(v['ai']), 'bird')}  {url(v['clip'] or v['still'])}")
    return subject, "\n".join(out), "\n".join(text), images


def send(subject, html_body, text_body, images):
    to = os.environ["BIRDFEEDER_EMAIL_TO"]
    user = os.environ.get("BIRDFEEDER_SMTP_USER") or to
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("Birb", user))
    msg["To"] = to
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    part = msg.get_payload()[1]
    for cid, data in images.items():
        ext = "png" if data[:4] == b"\x89PNG" else "jpeg"
        part.add_related(data, "image", ext, cid=f"<{cid}>",
                         filename=f"{cid.split('@')[0]}.{ext.replace('jpeg', 'jpg')}")
    with smtplib.SMTP_SSL(os.environ.get("BIRDFEEDER_SMTP_HOST", "smtp.gmail.com"), 465, timeout=60) as s:
        s.login(user, os.environ["BIRDFEEDER_SMTP_PASSWORD"])
        s.send_message(msg)
    return to


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--day", type=dt.date.fromisoformat, default=dt.date.today())
    ap.add_argument("--preview", type=Path, help="write HTML here instead of emailing")
    a = ap.parse_args()
    cfg = load_cfg()
    day_dir = Path(cfg["media_dir"]) / a.day.isoformat()
    every = classify(visits(day_dir, a.day), day_dir)
    vs = [v for v in every if v["ai"] and v["ai"]["bird"]]
    unchecked = sum(v["ai"] is None for v in every)
    print(f"{len(every)} motion events: {len(vs)} with birds, {unchecked} unchecked")
    if not vs:
        print(f"No birds on {a.day}; nothing to send.")
        return
    subject, html_body, text_body, images = build(vs, a.day, cfg["public_url"], unchecked)
    if a.preview:
        for cid, data in images.items():
            (a.preview.parent / f"{cid}.jpg").write_bytes(data)
            html_body = html_body.replace(f"cid:{cid}", f"{cid}.jpg")
        a.preview.write_text(html_body)
        print(f"Wrote {a.preview} ({len(vs)} visits, {len(images) - 1} photos)")
        return
    to = send(subject, html_body, text_body, images)
    print(f"Emailed {_plural(len(vs), 'visit')} ({len(images) - 1} photos) to {to}")


if __name__ == "__main__":
    sys.exit(main())
