"""The feeder's gallery page: every visit Gemini saw a bird in, newest first, with
the species, a thumbnail, and the clip playing in place.

Written to <media>/index.html, so it is what http://birdfeeder.local:8080/ (and the
NUC copy at http://homeserver.local:8090/) shows; day folders stay browsable underneath.
Links are relative, so the same file works on both hosts. Thumbnails are
<day>/t-HHMMSS.jpg (480 px), made on first build. birdcam rebuilds it a few seconds
after each visit is reported; run by hand with:  python3 gallery.py [MEDIA_DIR]
"""

from __future__ import annotations

import collections
import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path

VISIT = re.compile(r"^(\d{6})\.jpg$")
THUMB_W = 480
CLIP_BYTES_PER_S = 2_000_000 / 8   # [event] bitrate, to estimate an unknown length


def _thumb(still: Path) -> Path | None:
    t = still.with_name(f"t-{still.name}")
    if t.exists() and t.stat().st_size:
        return t
    try:
        from PIL import Image
        with Image.open(still) as im:
            im.draft("RGB", (THUMB_W * 2, THUMB_W * 2))
            im = im.convert("RGB")
            im.thumbnail((THUMB_W, THUMB_W))
            tmp = t.with_name(t.name + ".part")
            im.save(tmp, "JPEG", quality=78, optimize=True)
            tmp.replace(t)
        return t
    except Exception:  # noqa: BLE001 - empty/truncated still
        return None


def collect(media: Path, days: int = 30) -> tuple[list[dict], list[Path]]:
    """(visits with birds, thumbnails made this time)."""
    out, made = [], []
    day_dirs = sorted((d for d in media.iterdir()
                       if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name)),
                      reverse=True)[:days]
    for d in day_dirs:
        try:
            cache = json.loads((d / "birds.json").read_text())
        except (OSError, ValueError):
            continue
        for name, a in cache.items():
            m = VISIT.match(name)
            if not m or not a.get("bird"):
                continue
            still, clip = d / name, d / f"{m[1]}.mp4"
            has_still = still.exists() and still.stat().st_size > 0
            has_clip = clip.exists() and clip.stat().st_size > 0
            if not has_still and not has_clip:
                continue
            t = None
            if has_still:
                existed = still.with_name(f"t-{name}").exists()
                t = _thumb(still)
                if t and not existed:
                    made.append(t)
            secs = a.get("duration_s") or (clip.stat().st_size / CLIP_BYTES_PER_S if has_clip else None)
            out.append({"day": d.name, "hms": m[1],
                        "time": dt.datetime.strptime(f"{d.name} {m[1]}", "%Y-%m-%d %H%M%S"),
                        "still": f"{d.name}/{name}" if has_still else None,
                        "thumb": f"{d.name}/{t.name}" if t else None,
                        "clip": f"{d.name}/{clip.name}" if has_clip else None,
                        "secs": secs, "ai": a})
    out.sort(key=lambda v: v["time"], reverse=True)
    return out, made


def _label(a: dict) -> str:
    try:
        import birdid
        return birdid.label(a)
    except ImportError:
        return a.get("species") or "Bird"


def _names(a: dict) -> list[str]:
    if a.get("birds"):
        return [b["species"] for b in a["birds"]]
    return [s.strip().title() for s in (a.get("species") or "").split(",") if s.strip()] or ["Unidentified"]


def _clock(t: dt.datetime) -> str:
    return t.strftime("%-I:%M %p").lower()


def _dur(s) -> str:
    if not s:
        return ""
    s = round(s)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60:02d} s"


# Birb, the gallery's mascot: header logo, favicon (SVG) and home-screen icon (180 px PNG).
LOGO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><path d="M27 13c-1-5 2-9 6-9-2 3-1 5 1 7 1-3 4-4 6-3-3 1-4 4-4 6z" fill="#e8962a"/><path d="M11 36 2 31l2 11z" fill="#e8962a"/><circle cx="30" cy="35" r="22" fill="#f6b93b"/><ellipse cx="34" cy="44" rx="14" ry="11" fill="#ffe7a8"/><path d="M14 36c4-6 14-6 16 1-3 6-12 7-16-1z" fill="#e8962a"/><path d="M50 30.5l7 3-7 3z" fill="#f2711c" stroke="#f2711c" stroke-linejoin="round" stroke-width="2"/><circle cx="40" cy="29" r="3.8" fill="#1b1b1f"/><circle cx="41.3" cy="27.7" r="1.3" fill="#fff"/><ellipse cx="45" cy="37" rx="3.6" ry="2.3" fill="#ff7b72" opacity=".75"/><path d="M26 56v5M34 56v5M23.5 61h5M31.5 61h5" stroke="#f2711c" stroke-width="2.4" stroke-linecap="round"/></svg>'
TOUCH_ICON = "data:image/png;base64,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"


def _svg_uri(svg: str) -> str:
    from urllib.parse import quote
    return "data:image/svg+xml," + quote(svg)


CSS = """
:root{--page:#f6f5f1;--card:#ffffff;--ink:#18181b;--muted:#71717a;--rule:rgba(24,24,27,.08);--accent:#3f7d2c;--accent-ink:#fff;--glass:rgba(246,245,241,.72);--shadow:0 1px 2px rgba(0,0,0,.04),0 8px 24px -12px rgba(0,0,0,.18)}
@media (prefers-color-scheme:dark){:root{--page:#0c0c0e;--card:#17171a;--ink:#f4f4f5;--muted:#a1a1aa;--rule:rgba(255,255,255,.08);--accent:#9bd46a;--accent-ink:#0c0c0e;--glass:rgba(12,12,14,.7);--shadow:0 1px 2px rgba(0,0,0,.3),0 12px 32px -16px rgba(0,0,0,.8)}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.45 ui-sans-serif,system-ui,-apple-system,'Segoe UI',Inter,Roboto,sans-serif;-webkit-font-smoothing:antialiased}
.top{position:sticky;top:0;z-index:5;background:var(--glass);backdrop-filter:saturate(180%) blur(18px);-webkit-backdrop-filter:saturate(180%) blur(18px);border-bottom:1px solid var(--rule);padding-top:env(safe-area-inset-top)}
header{max-width:1240px;margin:0 auto;padding:14px 20px 8px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
h1{font-size:24px;letter-spacing:-.02em;font-weight:750;margin:0;display:flex;align-items:center;gap:8px}
h1 svg{width:34px;height:34px;flex:none;filter:drop-shadow(0 2px 3px rgba(0,0,0,.12))}
.sub{color:var(--muted);font-size:13px;font-variant-numeric:tabular-nums}
.chips{max-width:1240px;margin:0 auto;display:flex;gap:6px;overflow-x:auto;padding:4px 20px 12px;scrollbar-width:none;-webkit-mask:linear-gradient(90deg,#000 calc(100% - 30px),transparent)}
.chips::-webkit-scrollbar{display:none}
.chip{flex:none;border:1px solid var(--rule);background:var(--card);color:var(--ink);border-radius:999px;padding:6px 12px;font:500 13px/1 inherit;cursor:pointer;transition:background .15s,color .15s,transform .1s;box-shadow:0 1px 1px rgba(0,0,0,.03)}
.chip:active{transform:scale(.96)}
.chip b{color:var(--muted);font-weight:500;margin-left:6px;font-variant-numeric:tabular-nums}
.chip.on{background:var(--ink);border-color:var(--ink);color:var(--page)}.chip.on b{color:var(--page);opacity:.6}
main{max-width:1240px;margin:0 auto;padding:4px 20px 40px}
h2{display:flex;align-items:center;gap:10px;font-size:19px;letter-spacing:-.015em;font-weight:650;margin:30px 2px 12px}
h2 small{font-size:12px;font-weight:600;color:var(--muted);background:var(--rule);border-radius:999px;padding:3px 9px;font-variant-numeric:tabular-nums}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px;grid-auto-flow:dense}
.card{position:relative;border-radius:18px;overflow:hidden;cursor:pointer;background:var(--card);box-shadow:var(--shadow);aspect-ratio:4/3;isolation:isolate;transition:transform .25s cubic-bezier(.2,.8,.2,1),box-shadow .25s}
.card img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block;transition:transform .6s cubic-bezier(.2,.8,.2,1)}
.card::after{content:"";position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,0) 45%,rgba(0,0,0,.72));pointer-events:none}
@media (hover:hover){.card:hover{transform:translateY(-3px);box-shadow:0 2px 4px rgba(0,0,0,.06),0 20px 40px -16px rgba(0,0,0,.35)}.card:hover img{transform:scale(1.05)}}
.card .play{position:absolute;z-index:1;right:10px;top:10px;background:rgba(0,0,0,.42);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);color:#fff;border-radius:999px;font:600 11.5px/1 inherit;padding:6px 9px 6px 8px;display:flex;align-items:center;gap:5px;font-variant-numeric:tabular-nums}
.card .play i{width:0;height:0;border-left:7px solid #fff;border-top:4.5px solid transparent;border-bottom:4.5px solid transparent}
.card .txt{position:absolute;z-index:1;left:0;right:0;bottom:0;padding:12px 14px;color:#fff}
.card .name{font-weight:650;font-size:16px;letter-spacing:-.01em;text-shadow:0 1px 8px rgba(0,0,0,.35)}
.card .meta{color:rgba(255,255,255,.78);font-size:12.5px;margin-top:1px;font-variant-numeric:tabular-nums}
.card .note{font-size:12.5px;margin-top:4px;color:rgba(255,255,255,.85);display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden}
.card.noimg{background:linear-gradient(135deg,var(--rule),transparent)}
@media (min-width:720px){main section:first-of-type .card:first-child{grid-column:span 2;grid-row:span 2;aspect-ratio:auto}
main section:first-of-type .card:first-child .name{font-size:22px}
main section:first-of-type .card:first-child .note{-webkit-line-clamp:2;font-size:13.5px;max-width:60ch}}
@media (max-width:719px){main,header,.chips{padding-left:12px;padding-right:12px}.grid{grid-template-columns:repeat(2,1fr);gap:10px}
.card{border-radius:14px}.card .txt{padding:9px 10px}.card .name{font-size:14px}.card .meta{font-size:11.5px}.card .note{display:none}
.card .play{top:7px;right:7px;padding:4px 7px;font-size:10.5px}
main section:first-of-type .card:first-child{grid-column:span 2}main section:first-of-type .card:first-child .name{font-size:18px}}
.empty{text-align:center;color:var(--muted);padding:90px 0;font-size:16px}
#lb{position:fixed;inset:0;background:rgba(8,8,10,.82);backdrop-filter:blur(24px) saturate(140%);-webkit-backdrop-filter:blur(24px) saturate(140%);display:flex;flex-direction:column;align-items:center;justify-content:center;z-index:9;padding:16px;opacity:0;visibility:hidden;transition:opacity .2s,visibility .2s}
#lb.on{opacity:1;visibility:visible}
#lb .stage{transform:scale(.97);transition:transform .25s cubic-bezier(.2,.8,.2,1)}
#lb.on .stage{transform:none}
#lb video,#lb img{display:block;max-width:min(100%,1400px);max-height:74vh;border-radius:16px;background:#000;box-shadow:0 30px 80px -20px rgba(0,0,0,.8)}
#lb .cap{color:#fff;text-align:center;margin-top:16px;max-width:640px}
#lb .cap .name{font-size:20px;font-weight:650;letter-spacing:-.015em}
#lb .cap .meta{color:rgba(255,255,255,.6);font-size:13px;margin-top:2px;font-variant-numeric:tabular-nums}
#lb .cap .note{color:rgba(255,255,255,.82);font-size:14px;margin-top:6px}
#lb .links{margin-top:14px;display:flex;gap:8px;justify-content:center}
#lb a{color:#fff;text-decoration:none;font-weight:550;font-size:13px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.14);border-radius:999px;padding:7px 14px;transition:background .15s}
#lb a:hover{background:rgba(255,255,255,.2)}
#lb .x,#lb .nav{position:absolute;display:grid;place-items:center;width:44px;height:44px;border-radius:50%;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.14);color:#fff;cursor:pointer;user-select:none;transition:background .15s;font-size:0}
#lb .x:hover,#lb .nav:hover{background:rgba(255,255,255,.22)}
#lb .x{top:calc(14px + env(safe-area-inset-top));right:14px}
#lb .x::before,#lb .x::after{content:"";position:absolute;width:16px;height:2px;background:#fff;border-radius:2px;transform:rotate(45deg)}#lb .x::after{transform:rotate(-45deg)}
#lb .nav{top:50%;margin-top:-22px}
#lb .nav::before{content:"";width:10px;height:10px;border:solid #fff;border-width:0 2px 2px 0;transform:rotate(135deg);margin-left:4px}
#lb .next::before{transform:rotate(-45deg);margin:0 4px 0 0}
#lb .prev{left:14px}#lb .next{right:14px}
@media (max-width:600px){#lb .nav{display:none}}
#lb:fullscreen{background:#000;padding:0;backdrop-filter:none;-webkit-backdrop-filter:none}
#lb:fullscreen video,#lb:fullscreen img{max-width:100vw;max-height:calc(100vh - 64px);border-radius:0;box-shadow:none}
#lb:fullscreen .cap{margin-top:8px}#lb:fullscreen .cap .note,#lb:fullscreen .links{display:none}
footer{text-align:center;color:var(--muted);font-size:12px;line-height:1.6;padding:16px 20px calc(36px + env(safe-area-inset-bottom))}
footer a{color:var(--ink)}
"""

JS = """
const V=JSON.parse(document.getElementById('data').textContent);
const lb=document.getElementById('lb'),stage=lb.querySelector('.stage'),cap=lb.querySelector('.cap');
let cur=-1,filter=null;
function visible(){return V.map((v,i)=>i).filter(i=>!filter||V[i].names.includes(filter))}
function goFull(el){
 if(lb.requestFullscreen){if(!document.fullscreenElement)lb.requestFullscreen().catch(()=>{})}
 else if(el.webkitEnterFullscreen){el.addEventListener('webkitendfullscreen',close_,{once:true});
  const f=()=>{try{el.webkitEnterFullscreen()}catch(e){}};el.readyState>0?f():(f(),el.addEventListener('loadedmetadata',f,{once:true}))}}
document.addEventListener('fullscreenchange',()=>{if(!document.fullscreenElement&&lb.classList.contains('on'))close_()});
function show(i,fs){cur=i;const v=V[i];stage.innerHTML='';
 if(v.clip){const el=document.createElement('video');el.src=v.clip;el.controls=true;el.autoplay=true;el.muted=true;el.playsInline=true;el.loop=true;if(v.still)el.poster=v.still;stage.appendChild(el);if(fs)goFull(el)}
 else{const el=document.createElement('img');el.src=v.still;stage.appendChild(el)}
 cap.innerHTML='<div class="name"></div><div class="meta"></div><div class="note"></div><div class="links"></div>';
 cap.querySelector('.name').textContent=v.label;cap.querySelector('.meta').textContent=v.meta;cap.querySelector('.note').textContent=v.note||'';
 const L=cap.querySelector('.links');
 for(const [t,u] of [['Photo',v.still],['Video',v.clip],['Folder',v.day+'/']]) if(u){const a=document.createElement('a');a.href=u;a.textContent=t;a.target='_blank';L.appendChild(a)}
 lb.classList.add('on');history.replaceState(null,'','#'+v.id)}
function close_(){if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});lb.classList.remove('on');stage.innerHTML='';history.replaceState(null,'',location.pathname)}
function step(d){const vis=visible(),k=vis.indexOf(cur);if(k<0)return;const n=vis[(k+d+vis.length)%vis.length];show(n)}
document.querySelectorAll('.card').forEach(c=>c.onclick=()=>show(+c.dataset.i,true));
lb.querySelector('.x').onclick=close_;lb.querySelector('.prev').onclick=e=>{e.stopPropagation();step(-1)};lb.querySelector('.next').onclick=e=>{e.stopPropagation();step(1)};
lb.onclick=e=>{if(e.target===lb)close_()};
document.onkeydown=e=>{if(!lb.classList.contains('on'))return;if(e.key==='Escape')close_();if(e.key==='ArrowLeft')step(-1);if(e.key==='ArrowRight')step(1)};
let tx=null;lb.addEventListener('touchstart',e=>tx=e.touches[0].clientX,{passive:true});
lb.addEventListener('touchend',e=>{if(tx===null)return;const dx=e.changedTouches[0].clientX-tx;tx=null;if(Math.abs(dx)>60)step(dx<0?1:-1)});
document.querySelectorAll('.chip').forEach(ch=>ch.onclick=()=>{const s=ch.dataset.s||null;filter=(filter===s)?null:s;
 document.querySelectorAll('.chip').forEach(c=>c.classList.toggle('on',(c.dataset.s||null)===filter));
 document.querySelectorAll('.card').forEach(c=>{c.style.display=(!filter||V[+c.dataset.i].names.includes(filter))?'':'none'});
 document.querySelectorAll('section').forEach(s=>{s.style.display=[...s.querySelectorAll('.card')].some(c=>c.style.display!=='none')?'':'none'})});
const h=location.hash.slice(1);if(h){const i=V.findIndex(v=>v.id===h);if(i>=0)show(i)}
"""


def render(vs: list[dict], now: dt.datetime | None = None) -> str:
    e = html.escape
    now = now or dt.datetime.now()
    counts = collections.Counter(n for v in vs for n in _names(v["ai"]))
    data, sections, by_day = [], [], collections.OrderedDict()
    for i, v in enumerate(vs):
        by_day.setdefault(v["day"], []).append(i)
        a = v["ai"]
        meta = _clock(v["time"]) + (f" · {_dur(v['secs'])}" if v["secs"] else "")
        data.append({"id": f"{v['day']}-{v['hms']}", "day": v["day"], "label": _label(a),
                     "names": _names(a), "meta": v["time"].strftime("%a %b %-d · ") + meta,
                     "note": a.get("note", ""), "still": v["still"], "clip": v["clip"]})
    for day, idx in by_day.items():
        d = dt.date.fromisoformat(day)
        title = "Today" if d == now.date() else "Yesterday" if d == now.date() - dt.timedelta(1) \
            else d.strftime("%A, %b %-d")
        cards = []
        for i in idx:
            v, x = vs[i], data[i]
            src = v["still"] if i == 0 else v["thumb"]   # the hero card is big: full still
            pic = (f'<img loading="lazy" src="{e(src)}" alt="{e(x["label"])}">' if src and v["thumb"]
                   else "")
            play = f'<span class="play"><i></i>{e(_dur(v["secs"]))}</span>' if v["clip"] else ""
            cls = "card" if pic else "card noimg"
            cards.append(f'<div class="{cls}" data-i="{i}">{pic}{play}'
                         f'<div class="txt"><div class="name">{e(x["label"])}</div>'
                         f'<div class="meta">{e(_clock(v["time"]))}</div>'
                         + (f'<div class="note">{e(x["note"])}</div>' if x["note"] else "")
                         + "</div></div>")
        sections.append(f'<section><h2>{e(title)}<small>{len(idx)}</small></h2><div class="grid">'
                        + "".join(cards) + "</div></section>")
    chips = f'<button class="chip on">All<b>{len(vs)}</b></button>' + "".join(f'<button class="chip" data-s="{e(n)}">{e(n)}<b>{c}</b></button>'
                    for n, c in counts.most_common())
    span = f"{len(vs)} visit{'s' if len(vs) != 1 else ''} · {len(counts)} species" if vs else ""
    body = "".join(sections) or '<div class="empty">No birds yet. They\'ll show up here.</div>'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#f6f5f1" media="(prefers-color-scheme: light)"><meta name="theme-color" content="#0c0c0e" media="(prefers-color-scheme: dark)">
<title>Birb</title><meta name="apple-mobile-web-app-title" content="Birb">
<link rel="icon" type="image/svg+xml" href="{_svg_uri(LOGO)}"><link rel="apple-touch-icon" href="{TOUCH_ICON}">
<style>{CSS}</style></head><body>
<div class="top"><header><h1>{LOGO}Birb</h1>
<div class="sub">{e(span)} · updated {e(_clock(now))}</div></header>
<div class="chips">{chips}</div></div>
<main>{body}</main>
<footer>Birds spotted and named by Gemini; the odd one may be misnamed (a “?” means unsure).
<br>Every file, including visits with no bird: browse the <a href="{e(vs[0]['day'] + '/' if vs else '')}">day folders</a>.</footer>
<div id="lb"><span class="x" aria-label="Close"></span><span class="nav prev" aria-label="Previous"></span><span class="nav next" aria-label="Next"></span>
<div class="stage"></div><div class="cap"></div></div>
<script type="application/json" id="data">{json.dumps(data).replace("</", "<\\/")}</script>
<script>{JS}</script></body></html>"""


def build(media: Path) -> tuple[Path, list[Path]]:
    """Write <media>/index.html. Returns (index, new thumbnails), for upload."""
    vs, made = collect(media)
    out = media / "index.html"
    tmp = out.with_name("index.html.part")
    tmp.write_text(render(vs))
    tmp.replace(out)
    return out, made


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    media = Path(sys.argv[1] if len(sys.argv) > 1 else "/var/lib/birdfeeder/media")
    idx, made = build(media)
    print(f"wrote {idx} ({len(made)} new thumbnails)")
