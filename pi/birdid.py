"""Bird identification for the feeder camera, shared by birdcam.py and digest.py.

Two passes, both Gemini:
  * check(still)         - fast, one 768 px frame, the light model. Run ~1 s into a
                           visit so the arrival push can say whether (and roughly
                           what) bird landed while it's still there.
  * identify(still, clip) - the full answer once the visit ends: the still plus two
                           frames from the clip, the stronger model. Names every
                           species present, how many of each, and how sure it is.

Both return the same dict (or None if Gemini couldn't be reached):
  {"bird": bool, "species": "Dark-eyed Junco, House Finch", "count": 3,
   "birds": [{"species": "Dark-eyed Junco", "count": 2, "confidence": "high"}, ...],
   "note": "male junco feeding on the tray", "model": "..."}
"species"/"count" are the flat summary older readers (HA templates, birds.json)
already use; "birds" carries the detail.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import urllib.request
from pathlib import Path

log = logging.getLogger("birdcam")

CHECK_MODEL = os.environ.get("BIRDFEEDER_GEMINI_MODEL", "gemini-3.5-flash-lite")
ID_MODEL = os.environ.get("BIRDFEEDER_ID_MODEL", "gemini-3.8-flash")
ID_THINKING = os.environ.get("BIRDFEEDER_ID_THINKING", "high")   # Gemini 3 thinkingLevel
ID_FALLBACK_MODEL = os.environ.get("BIRDFEEDER_ID_FALLBACK_MODEL", "gemini-3.8-flash")
FRAME_W = 768            # one Gemini image tile (~260 input tokens): the quick check
ID_FRAME_W = 1536        # full ID: feather detail matters more than tokens
ID_FRACS = (0.15, 0.35, 0.55, 0.75)   # clip frames sent with the still for the full ID
# Set while Gemini refuses calls for lack of prepaid credit (HTTP 402); cleared by
# the next successful call. birdcam publishes it so HA can alert.
credits_out = False
CONF_RANK = {"high": 0, "medium": 1, "low": 2}

PROMPT = """These frames come from a motion-triggered camera mounted inside a backyard bird \
feeder in San Francisco, California, looking out over the seed tray and the perch bar just \
in front of the lens. They are from one visit, in time order. Colours may be a little off \
(older frames show foliage as pink).

Is there a real, live bird in any frame? Ignore people, hands, pets, insects, leaves, \
shadows, reflections and the feeder itself.

If there are birds, identify every species present, as specifically as the frames allow. \
Use the standard AOS English common name (e.g. "Dark-eyed Junco", "Anna's Hummingbird", \
"White-crowned Sparrow"). If you can only tell the group, give that instead ("sparrow", \
"hummingbird"). Consider species that are common at San Francisco feeders.

Reply as JSON only:
{"bird": true|false,
 "birds": [{"species": common name,
            "count": most individuals of this species visible at once in a single frame,
            "confidence": "high"|"medium"|"low"}],
 "note": at most 12 words on what they are doing or a telling field mark (sex/age if clear), or ""}"""


ID_PROMPT = """These frames come from one visit to a backyard bird feeder in San Francisco, \
California, in time order. The camera sits inside the feeder behind a window and looks out over \
the seed tray and a perch bar. The lens is very wide-angle and the bird is only 5-10 cm away, \
so it looks huge, is often cut off by the frame edge, distorted, motion-blurred, or seen only \
from behind. Motion blur smears a moving tail or wing into a long streak: never judge tail \
length or shape from a blurred tail, only from a sharp one. Use the perch to judge the bird's real size: the bar is 7 mm thick and 110 mm \
between its two posts (a 14 cm junco covers about a third of it; a 28 cm jay nearly all of it).

COLOUR WARNING: if the foliage looks pink, magenta or purple, the frame was taken by an \
infrared-sensitive (NoIR) camera and every colour in it is false: reds/browns look pink or \
grey, blues look dark or grey. In those frames don't rely on hue; identify from structure and \
pattern, which survive: light/dark contrast, overall size against the perch, bill \
shape and length, head shape and crest, tail length and shape, leg length, contrast pattern \
(dark hood vs pale belly, cap and cheek patches, wing bars, streaking, spots, white outer tail \
feathers). Natural-coloured frames (green foliage) can be read normally.

Work it out before answering:
1. Find every real, live bird. Ignore people, hands, pets, insects, leaves, shadows, \
reflections and the feeder itself. A blurred shape counts only if it is plainly a bird.
2. For each, list the field marks you can actually see, frame by frame. Don't infer marks you \
can't see.
3. Compare against the species that visit San Francisco backyard feeders, for example: \
Dark-eyed Junco, White-crowned, Golden-crowned, Song, Fox and House Sparrow, House Finch, \
Lesser and American Goldfinch, Pine Siskin, Chestnut-backed Chickadee, Bushtit, Oak Titmouse, \
Red-breasted Nuthatch, California and Spotted Towhee, California Scrub-Jay, Steller's Jay, \
Mourning Dove, Rock Pigeon, Eurasian Collared-Dove, Band-tailed Pigeon, Anna's Hummingbird, \
Yellow-rumped Warbler, Hermit Thrush, American Robin, Northern Mockingbird, European Starling, \
Brewer's Blackbird, American Crow, Common Raven. Say which marks rule out the close \
alternatives (e.g. junco vs towhee vs Golden-crowned Sparrow; scrub-jay vs Steller's Jay). \
Junco vs California Towhee: a junco's dark hood ends in a sharp line on the breast above a \
pale belly, and its bill is short, pale and pink; a towhee is evenly brown all over with no \
hood, a rusty patch under the tail, a longer dark-grey bill, and is half again as big (about \
half the perch). From behind, a dark head over a browner back and paler flanks is a junco.
4. Name the species only if the visible marks support it. If they don't, give the group \
("sparrow", "jay", "finch") or "bird". Use "high" only when diagnostic marks are clearly \
visible, "medium" when the species is likely but a close alternative isn't ruled out, and \
"low" for a best guess. A blurred bird seen from behind is never "high".

{recent}Reply as JSON only, reasoning first:
{"reasoning": your steps 2-3, under 80 words,
 "bird": true|false,
 "birds": [{"species": standard AOS English common name or group,
            "count": most individuals of this species visible at once in a single frame,
            "confidence": "high"|"medium"|"low"}],
 "note": at most 12 words on what they are doing or a telling field mark (sex/age if clear), or ""}"""


def common_name(s: str) -> str:
    """'dark-eyed junco' -> 'Dark-eyed Junco'. Only first letters are raised, so
    Gemini's own AOS casing ('California Scrub-Jay') survives."""
    return " ".join(w[:1].upper() + w[1:] for w in str(s).strip().split())


def parse(a: dict, model: str = "") -> dict:
    birds = []
    for b in a.get("birds") or []:
        if not isinstance(b, dict) or not str(b.get("species") or "").strip():
            continue
        conf = str(b.get("confidence") or "medium").lower()
        birds.append({"species": common_name(b["species"]),
                      "count": max(1, int(b.get("count") or 1)),
                      "confidence": conf if conf in CONF_RANK else "medium"})
    # Old single-species answers ({"species": "...", "count": n}) still parse.
    if not birds and str(a.get("species") or "").strip():
        birds = [{"species": common_name(a["species"]), "count": max(1, int(a.get("count") or 1)),
                  "confidence": "medium"}]
    merged: dict[str, dict] = {}
    for b in birds:
        m = merged.setdefault(b["species"], dict(b, count=0))
        m["count"] += b["count"]
        if CONF_RANK[b["confidence"]] < CONF_RANK[m["confidence"]]:
            m["confidence"] = b["confidence"]
    birds = sorted(merged.values(), key=lambda b: (CONF_RANK[b["confidence"]], -b["count"]))
    bird = bool(a.get("bird")) or bool(birds)
    return {"bird": bird,
            "species": ", ".join(b["species"] for b in birds) if bird else "",
            "count": sum(b["count"] for b in birds) if bird else 0,
            "birds": birds if bird else [],
            "note": str(a.get("note") or "").strip() if bird else "",
            "reasoning": str(a.get("reasoning") or "").strip(),
            "model": model}


def label(a: dict | None, default: str = "Bird") -> str:
    """Display name: 'Dark-eyed Junco ×2 & House Finch', '?' on low-confidence names."""
    if not a or not a.get("birds"):
        return (a or {}).get("species") or default
    parts = []
    for b in a["birds"]:
        s = b["species"] + ("?" if b.get("confidence") == "low" else "")
        parts.append(s + (f" ×{b['count']}" if b["count"] > 1 else ""))
    return " & ".join(parts) if len(parts) <= 2 else ", ".join(parts[:-1]) + " & " + parts[-1]


def _jpeg(im, width: int = FRAME_W) -> bytes:
    im = im.copy()
    im.thumbnail((width, width))
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=72, optimize=True)
    return buf.getvalue()


def still_frame(still: Path | None, width: int = FRAME_W) -> bytes | None:
    from PIL import Image
    if not still:
        return None
    try:
        with Image.open(still) as im:
            im.draft("RGB", (width, width))   # JPEG DCT scaling: much faster on a Zero
            return _jpeg(im, width)
    except Exception as e:  # noqa: BLE001 - empty/truncated still (power cut)
        log.info("still %s unreadable: %s", still.name, e)
        return None


def clip_frames(clip: Path | None, fracs=(1 / 3, 2 / 3), width: int = FRAME_W) -> list[bytes]:
    """Frames at these fractions of the clip. The still is ~1 s in; a bird that
    lands later, or a second species, shows up here."""
    if not clip or not clip.exists() or clip.stat().st_size == 0:
        return []
    try:
        import av
    except ImportError:
        return []
    out = []
    try:
        with av.open(str(clip)) as c:
            st = c.streams.video[0]
            for f in fracs:
                if st.duration:
                    c.seek(int(st.duration * f), stream=st)
                for frame in c.decode(st):
                    out.append(_jpeg(frame.to_image(), width))
                    break
    except Exception as e:  # noqa: BLE001 - truncated .mp4 from a crash
        log.info("clip %s unreadable: %s", clip.name, e)
    return out


def ask(frames: list[bytes], key: str, model: str, timeout: float = 20, tries: int = 2,
        prompt: str = PROMPT, thinking: str = "", need_reasoning: bool = False) -> dict | None:
    global credits_out
    if not frames or not key:
        return None
    parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(f).decode()}}
             for f in frames]
    body = {"contents": [{"parts": parts + [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
    if thinking:
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking}
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                parts = json.load(r)["candidates"][0]["content"]["parts"]
            a = json.loads(next(p["text"] for p in parts if "text" in p and not p.get("thought")))
            credits_out = False
            if isinstance(a, list):   # occasionally wrapped in a list
                a = a[0] if a else {}
            r = parse(a, model)
            # The full ID asks for reasoning first. An answer that names a bird
            # without it skipped the work and is unreliable (2026-12-08 06:04: a
            # junco called "Mourning Dove, high" with no reasoning; 5 reruns all
            # said junco), so ask again.
            if need_reasoning and r["birds"] and not r["reasoning"] and attempt + 1 < tries:
                log.warning("gemini %s gave no reasoning, retrying", model)
                continue
            return r
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) == 402:   # credits depleted: retrying won't help
                if not credits_out:
                    log.warning("gemini: prepaid credits depleted (HTTP 402)")
                credits_out = True
                return None
            log.warning("gemini %s failed (%s)%s", model, e, ", retrying" if attempt + 1 < tries else "")
    return None


def check(still: Path, key: str) -> dict | None:
    """Fast arrival check: the still alone, light model."""
    return ask([f for f in [still_frame(still)] if f], key, CHECK_MODEL, timeout=15)


def screen(still: Path | None, clip: Path | None, key: str) -> dict | None:
    """Cheap bird/no-bird pass over the whole visit: the light model on the still
    plus two small clip frames (~1/10 the tokens of identify)."""
    frames = [f for f in [still_frame(still)] if f] + clip_frames(clip, (0.3, 0.7))
    return ask(frames, key, CHECK_MODEL, timeout=20) if frames else None


RECENT_NOTE = """Earlier visits in the last {mins} minutes were identified as: {names}. \
Birds at a feeder come back again and again, so this is very likely one of the same birds. \
Prefer that species unless a mark you can clearly see in these frames rules it out; don't \
switch species on structure you can't see well (a blurred bird, one seen only from behind). \
If you still name a different species, your reasoning must say which visible mark rules out \
the earlier one.

"""


def id_prompt(recent: list[str] | None = None, mins: int = 0) -> str:
    """ID_PROMPT, with the species recently seen at the feeder as a prior."""
    note = RECENT_NOTE.format(mins=mins, names=", ".join(recent)) if recent else ""
    return ID_PROMPT.replace("{recent}", note)


def identify(still: Path | None, clip: Path | None, key: str, screened: bool = False,
             recent: list[str] | None = None, recent_mins: int = 0) -> dict | None:
    """Full identification at the end of a visit: still + four clip frames at 1536 px,
    stronger model with thinking. Unless screened=True, a cheap screen() runs first
    and its "no bird" answer is returned as is: most motion events are wind or
    people, and the full pass costs ~10x more. None if nothing readable/no answer."""
    if not screened:
        s = screen(still, clip, key)
        if s is not None and not s["bird"]:
            return s
    frames = [f for f in [still_frame(still, ID_FRAME_W)] if f] + clip_frames(clip, ID_FRACS, ID_FRAME_W)
    if not frames:
        return None
    prompt = id_prompt(recent, recent_mins)
    return (ask(frames, key, ID_MODEL, timeout=120, prompt=prompt, thinking=ID_THINKING,
                need_reasoning=True)
            or ask(frames, key, ID_FALLBACK_MODEL, timeout=60, prompt=prompt, need_reasoning=True))
