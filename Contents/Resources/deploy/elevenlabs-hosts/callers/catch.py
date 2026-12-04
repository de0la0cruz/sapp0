#!/usr/bin/env python3
"""AG:NG Play - Catch the Sky: aphorism -> ChatGPT format -> read-aloud -> screen record
-> MP3 -> public-domain/CC art collage -> video -> APPROVAL GATE -> publish.

Python 3.9 stdlib, plus Pillow for the collage/caption steps (installed into ./.venv by the
launcher). Media steps need ElevenLabs Creator in Chrome, macOS (`afplay`, `screencapture`) and ffmpeg/ffprobe.

CLI:
  pipeline.py run   --text-file F [--name NAME] [--out-root DIR]   # stops at the approval gate
  pipeline.py state RUN_DIR
  pipeline.py approve RUN_DIR --by "Edgar" --text-sha SHA          # only Edgar's explicit approval
  pipeline.py publish RUN_DIR                                       # refuses without APPROVAL.json
"""
import argparse, datetime as dt, hashlib, html, json, math, os, random, re, shutil, socket
import subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
HOME = Path.home()
ICLOUD_APP = HOME / "Library/Mobile Documents/com~apple~CloudDocs/AGNG2/apps/AGNG_Play_Catch_the_Sky"
MINI_PUBLISH_DIR = HOME / "Desktop/grokbot_publish_20261109"
MINI_LOCK_SH = MINI_PUBLISH_DIR / "lock.sh"
MINI_LEDGER_DIR = HOME / "Desktop/AGNG2/AGNG ENGAGEMENT/drafts"

STEPS = [
    ("format",  "ChatGPT format"),
    ("tts",     "Read aloud (TTS audio)"),
    ("record",  "Screen-record the read-aloud"),
    ("mp3",     "Convert audio to MP3"),
    ("art",     "Pick public-domain / CC art"),
    ("collage", "Build dark B/W collage"),
    ("render",  "Combine into videos (1080x1920 + 1080x1080)"),
    ("gate",    "Approval gate"),
    ("publish", "Publish (X, Instagram Reel, Facebook, Threads)"),
]
NONFATAL = {"record"}          # a missing macOS permission must not stop the chain
FPS = 30
UA = "AGNG-Play-Catch-the-Sky/1.0 (personal, non-commercial; edgar)"
ALLOWED_LICENSE = re.compile(r"^(public domain|pd\b|pd-|cc0|cc by(-sa)? [0-9.]+|cc by(-sa)?$)", re.I)
FONT_CANDIDATES = ["/System/Library/Fonts/Supplemental/Georgia.ttf",
                   "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"]
PLATFORMS = [  # (key, label, account, which video)
    ("x",         "X",               "@pornotheologist",       "square"),
    ("instagram", "Instagram Reel",  "@pure_atheologist",      "vertical"),
    ("facebook",  "Facebook",        "edgar.delacruz.883432",  "square"),
    ("threads",   "Threads",         "@pure_atheologist",      "vertical"),
]


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sh(cmd, timeout=600, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{Path(cmd[0]).name} exit {r.returncode}: {(r.stderr or r.stdout)[-600:]}")
    return r.stdout


def duration(p):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip())


class StepFail(Exception):
    pass


class Run:
    def __init__(self, d):
        self.d = Path(d)
        self.lock = threading.Lock()
        self.sf = self.d / "state.json"
        if self.sf.exists():
            self.state = json.loads(self.sf.read_text())
        else:
            self.state = {"run": self.d.name, "created": now(), "host": socket.gethostname(),
                          "steps": {k: {"label": l, "status": "pending"} for k, l in STEPS},
                          "permalinks": [], "log": []}

    def save(self):
        with self.lock:
            tmp = self.sf.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, indent=1, ensure_ascii=False))
            tmp.replace(self.sf)

    def log(self, msg):
        self.state["log"].append(f"{now()} {msg}")
        self.save()

    def set(self, step, status, **kw):
        s = self.state["steps"][step]
        s["status"] = status
        s.update(kw)
        s["at"] = now()
        self.save()


# ---------------------------------------------------------------- 1. format (ChatGPT)
FORMAT_PROMPT = """You are a copy editor. Do not run any commands or touch any files; reply with text only.
Reformat the aphorism below so it is clean, punchy, and ready to be spoken aloud in a short video (about 15-25 seconds).
Rules:
- Keep its meaning, its images and its order; keep any question it asks as the ending.
- Keep every proper name, series name and stylised token exactly as written (for example "• AntiGod_:_NotGod •" and "1001-series").
- No hashtags, no emojis, no added claims.
- Put each spoken beat on its own line (4-7 short lines).
Output ONLY the formatted text, nothing else.

Aphorism:
"""
PROTECTED = re.compile(r"•[^•]+•|\b\d+-series\b")


def step_format(run):
    src = (run.d / "source.txt").read_text().strip()
    codex = shutil.which("codex") or str(HOME / ".local/bin/codex")
    if not Path(codex).exists():
        raise StepFail("no ChatGPT route: Codex CLI (ChatGPT login) not found on this host")
    (run.d / "format_prompt.txt").write_text(FORMAT_PROMPT + src + "\n")
    out = run.d / "formatted_chatgpt_raw.txt"
    with open(run.d / "format_prompt.txt") as fi, open(run.d / "codex_format.log", "w") as lo:
        r = subprocess.run([codex, "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only",
                            "-o", str(out), "-"], stdin=fi, stdout=lo, stderr=subprocess.STDOUT,
                           cwd=str(run.d), timeout=300)
    logtxt = (run.d / "codex_format.log").read_text(errors="replace")
    if r.returncode != 0 or not out.exists() or not out.read_text().strip():
        hint = "not logged in to ChatGPT (run `codex login`)" if "login" in logtxt.lower() else logtxt[-300:]
        raise StepFail(f"ChatGPT format failed (codex exit {r.returncode}): {hint}")
    txt = out.read_text().strip().strip("`").strip()
    txt = "\n".join(l.rstrip() for l in txt.splitlines() if l.strip())
    for tok in PROTECTED.findall(src):
        if tok not in txt:
            raise StepFail(f"ChatGPT output dropped or altered the protected token {tok!r}; refusing")
    m = re.search(r"^model:\s*(\S+)", logtxt, re.M)
    (run.d / "formatted.txt").write_text(txt + "\n")
    meta = {"route": "ChatGPT via Codex CLI (`codex exec`, signed in with ChatGPT)",
            "model": m.group(1) if m else "unknown", "from_chatgpt": True, "at": now(),
            "sha256": sha256(run.d / "formatted.txt")}
    (run.d / "format_source.json").write_text(json.dumps(meta, indent=1))
    return {"detail": f"ChatGPT ({meta['model']})", "text": txt}


# ---------------------------------------------------------------- 2. tts
SPOKEN = [(re.compile(r"•\s*AntiGod_:_NotGod\s*•"), "Anti-God, Not-God")]


def spoken_form(line):
    for rx, rep in SPOKEN:
        line = rx.sub(rep, line)
    return line.replace("•", "").replace("_", " ")


def step_tts(run):
    # sapp0-elevenlabs-host-hook-v1
    import os, sys
    from pathlib import Path
    portable = Path.home()/'Library/Application Support/Sapp0/Narration Runtime/current'
    desktop = Path.home()/'Desktop/Sapp0.app/Contents/Resources'
    resources = Path(os.environ.get('SAPP0_RESOURCES', desktop if (desktop/'deploy/elevenlabs-hosts/host_voice.py').exists() else portable))
    sys.path.insert(0, str(resources/'deploy/elevenlabs-hosts'))
    from catch_speech import render
    return render(run, spoken_form)


# ---------------------------------------------------------------- 3. screen record
READ_HTML = """<!doctype html><meta charset=utf-8><title>Catch the Sky - read aloud</title>
<style>body{margin:0;background:#000;color:#eee;font:48px Georgia,serif;display:flex;
align-items:center;justify-content:center;height:100vh;text-align:center;line-height:1.35}</style>
<div>%s</div>"""


def step_record(run):
    dur = json.loads((run.d / "timings.json").read_text())["duration"]
    page = run.d / "readaloud.html"
    page.write_text(READ_HTML % "<br>".join(html.escape(l) for l in (run.d / "formatted.txt").read_text().splitlines()))
    probe = run.d / "record_probe.png"
    subprocess.run(["screencapture", "-x", str(probe)], capture_output=True)
    if not probe.exists():
        raise StepFail("macOS Screen Recording permission is not granted to the process running Play "
                       "(System Settings > Privacy & Security > Screen & System Audio Recording). "
                       "Continuing from the TTS audio file.")
    probe.unlink()
    subprocess.run(["open", str(page)])
    time.sleep(2.5)
    mov = run.d / "readaloud_screen.mov"
    rec = subprocess.Popen(["screencapture", "-v", "-x", "-V", str(math.ceil(dur) + 1), str(mov)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    time.sleep(0.6)
    subprocess.run(["afplay", str(run.d / "speech.wav")])
    try:
        rec.wait(timeout=dur + 20)
    except subprocess.TimeoutExpired:
        rec.terminate()
    if not mov.exists() or mov.stat().st_size < 10000:
        raise StepFail("screencapture produced no video (permission or display asleep); continuing from TTS audio")
    return {"detail": f"{mov.name} {mov.stat().st_size // 1024} KB"}


# ---------------------------------------------------------------- 4. mp3
def step_mp3(run):
    sh(["ffmpeg", "-y", "-v", "error", "-i", str(run.d / "speech.wav"), "-c:a", "libmp3lame", "-b:a", "192k",
        "-ar", "44100", str(run.d / "audio.mp3")])
    return {"detail": f"audio.mp3 192k, {duration(run.d / 'audio.mp3'):.1f}s"}


# ---------------------------------------------------------------- 5. art
def strip_tags(s):
    t = html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split("\n")[0]
    return re.sub(r"\s+", " ", re.sub(r"\s*date QS:\S+", "", t)).strip()


def fetch(url, timeout=60, tries=5):
    """GET with a proper User-Agent and polite backoff on 429/5xx (Wikimedia rate limits)."""
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout).read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 3 * (2 ** i)
            time.sleep(min(wait, 60))


def commons_info(title):
    q = urllib.parse.urlencode({"action": "query", "format": "json", "prop": "imageinfo", "redirects": 1,
                                "iiprop": "url|size|extmetadata", "iiurlwidth": 1920, "titles": title})
    page = next(iter(json.loads(fetch("https://commons.wikimedia.org/w/api.php?" + q))["query"]["pages"].values()))
    ii = (page.get("imageinfo") or [None])[0]
    if not ii:
        return None
    m = ii["extmetadata"]
    g = lambda k: (m.get(k) or {}).get("value", "")
    return {"title": page["title"], "object": strip_tags(g("ObjectName")) or page["title"][5:],
            "artist": strip_tags(g("Artist")) or "Unknown", "date": strip_tags(g("DateTimeOriginal")),
            "license": strip_tags(g("LicenseShortName")), "license_url": g("LicenseUrl"),
            "usage_terms": strip_tags(g("UsageTerms")), "source_page": ii["descriptionurl"],
            "download_url": ii.get("thumburl") or ii["url"]}


def step_art(run, k=3):
    seed = int(time.time() * 1000) % 10**9
    rng = random.Random(seed)
    cands = json.loads((APP_DIR / "art_candidates.json").read_text())
    rng.shuffle(cands)
    picked, themes, adir = [], set(), run.d / "art"
    adir.mkdir(exist_ok=True)
    for c in cands:
        if len(picked) == k:
            break
        if c["theme"] in themes:
            continue
        info = commons_info(c["file"])
        if not info or not ALLOWED_LICENSE.search(info["license"]):
            run.log(f"art skip {c['file']}: license {info and info['license']!r} not verifiable PD/CC")
            continue
        ext = Path(urllib.parse.urlparse(info["download_url"]).path).suffix.lower() or ".jpg"
        dst = adir / f"art{len(picked) + 1}{ext}"
        dst.write_bytes(fetch(info["download_url"]))
        time.sleep(1.5)
        info.update({"local": dst.name, "sha256": sha256(dst), "theme": c["theme"]})
        picked.append(info); themes.add(c["theme"])
    if len(picked) < 2:
        raise StepFail("could not verify at least 2 PD/CC images from Wikimedia Commons")
    credits = {"seed": seed, "picked_at": now(), "source": "Wikimedia Commons (license read from the file page metadata)",
               "images": picked}
    (run.d / "art_credits.json").write_text(json.dumps(credits, indent=1, ensure_ascii=False))
    md = ["# Art credits", "", f"Random pick (seed {seed}) from `art_candidates.json`; licenses read live from Wikimedia Commons.", ""]
    for i, p in enumerate(picked, 1):
        md += [f"{i}. **{p['object']}** - {p['artist']}{(' (' + p['date'] + ')') if p['date'] else ''}",
               f"   - Source: {p['source_page']}", f"   - License: {p['license']} {p['license_url']}".rstrip(), ""]
    md += ["Modified: converted to black-and-white, cropped, darkened and composited into a collage."]
    (run.d / "ART_CREDITS.md").write_text("\n".join(md) + "\n")
    return {"detail": "; ".join(f"{p['object']} ({p['artist']}, {p['license']})" for p in picked)}


# ---------------------------------------------------------------- 6. collage
def _pil():
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps  # noqa
        return Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
    except ImportError:
        raise StepFail("Pillow is missing: launch via 'Play Catch the Sky.command' (it builds .venv) "
                       "or run: python3 -m pip install pillow")


def make_collage(paths, W, H, out, seed):
    Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps = _pil()
    rng = random.Random(seed)
    ims = [ImageOps.autocontrast(ImageOps.grayscale(Image.open(p)), cutoff=1) for p in paths]
    cover = lambda im, w, h: ImageOps.fit(im, (w, h), Image.LANCZOS, centering=(0.5, rng.uniform(0.35, 0.6)))
    bg = cover(ims[0], W, H).point(lambda v: int(v * 0.42))
    if len(ims) > 2:  # a "sky" band from the third image, screen-blended into the top
        sky = cover(ims[2], W, int(H * 0.5)).point(lambda v: int(v * 0.8))
        grad = Image.linear_gradient("L").rotate(180).resize((W, int(H * 0.5))).point(lambda v: int(v * 0.85))
        top = bg.crop((0, 0, W, int(H * 0.5)))
        bg.paste(Image.composite(ImageChops.screen(top, sky), top, grad), (0, 0))
    # the door: a gothic pointed arch holding the second image
    aw = int(W * 0.56); ah = int(min(H * 0.50, aw * 1.65)); ax = (W - aw) // 2; ay = int(H * (0.12 if H > W else 0.10))
    if H <= W:
        ah = int(H * 0.62); aw = int(ah / 1.55); ax = (W - aw) // 2
    mask = Image.new("L", (W, H), 0); d = ImageDraw.Draw(mask)
    r = aw  # pointed arch: two circles of radius aw centred on the opposite jambs
    spring = ay + int(aw * 0.866)
    d.rectangle((ax, spring, ax + aw, ay + ah), fill=255)
    arch = Image.new("L", (W, H), 0); a1 = ImageDraw.Draw(arch)
    a1.ellipse((ax + aw - r, spring - r, ax + aw + r, spring + r), fill=255)
    arch2 = Image.new("L", (W, H), 0); ImageDraw.Draw(arch2).ellipse((ax - r, spring - r, ax + r, spring + r), fill=255)
    band = Image.new("L", (W, H), 0); ImageDraw.Draw(band).rectangle((ax, ay, ax + aw, spring), fill=255)
    top_arch = ImageChops.multiply(ImageChops.multiply(arch, arch2), band)
    mask = ImageChops.lighter(mask, top_arch)
    door = cover(ims[1], aw, ah).point(lambda v: int(min(255, v * 1.05)))
    layer = Image.new("L", (W, H), 0); layer.paste(door, (ax, ay))
    bg = Image.composite(layer, bg, mask.filter(ImageFilter.GaussianBlur(1.2)))
    edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(9)), mask).point(lambda v: 200 if v > 40 else 0)
    bg = ImageChops.lighter(bg, edge.filter(ImageFilter.GaussianBlur(1)))
    glow = mask.filter(ImageFilter.GaussianBlur(40)).point(lambda v: int(v * 0.25))
    bg = ImageChops.add(bg, glow)
    # vignette + lower darkening for captions + grain
    vig = Image.radial_gradient("L").resize((W, H)).point(lambda v: 255 - int(v * 0.9))
    bg = ImageChops.multiply(bg, vig.filter(ImageFilter.GaussianBlur(60)))
    low = Image.linear_gradient("L").resize((W, H)).point(lambda v: 255 - int(max(0, v - 120) * 1.1))
    bg = ImageChops.multiply(bg, low)
    grain = Image.effect_noise((W, H), 28)
    bg = Image.blend(bg, grain, 0.06)
    bg.convert("RGB").save(out, quality=94)


def step_collage(run):
    cr = json.loads((run.d / "art_credits.json").read_text())
    paths = [run.d / "art" / p["local"] for p in cr["images"]]
    make_collage(paths, 1350, 2400, run.d / "collage_vertical.jpg", cr["seed"])
    make_collage(paths, 1350, 1350, run.d / "collage_square.jpg", cr["seed"] + 1)
    return {"detail": "collage_vertical.jpg 1350x2400, collage_square.jpg 1350x1350"}


# ---------------------------------------------------------------- 7. render
def caption_png(text, W, H, size, ycenter, out):
    Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps = _pil()
    font = next((ImageFont.truetype(f, size) for f in FONT_CANDIDATES if Path(f).exists()), None) or ImageFont.load_default()
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) > W * 0.84 and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    lh = int(size * 1.3); y0 = int(ycenter - lh * len(lines) / 2)
    sh_ = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ds = ImageDraw.Draw(sh_)
    for i, l in enumerate(lines):
        x = (W - d.textlength(l, font=font)) / 2
        ds.text((x, y0 + i * lh), l, font=font, fill=(0, 0, 0, 230))
        d.text((x, y0 + i * lh), l, font=font, fill=(240, 236, 228, 255))
    img = Image.alpha_composite(sh_.filter(ImageFilter.GaussianBlur(6)), img)
    img.save(out)


def render(run, kind, W, H):
    tm = json.loads((run.d / "timings.json").read_text()); dur = tm["duration"]
    cdir = run.d / "captions"; cdir.mkdir(exist_ok=True)
    size, yc = (66, int(H * 0.74)) if H > W else (54, int(H * 0.80))
    inputs = ["-i", str(run.d / f"collage_{kind}.jpg"), "-i", str(run.d / "audio.mp3")]
    n = math.ceil(dur * FPS)
    f = [f"[0:v]scale=iw*2:ih*2,zoompan=z='1+0.12*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
         f":d={n}:s={W}x{H}:fps={FPS},format=yuva420p[v0]"]
    last = "v0"
    for i, ln in enumerate(tm["lines"]):
        png = cdir / f"{kind}_{i:02d}.png"
        caption_png(ln["text"], W, H, size, yc, png)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", str(png)]
        a = max(0, ln["start"] - 0.15)
        nxt = tm["lines"][i + 1]["start"] - 0.05 if i + 1 < len(tm["lines"]) else dur - 0.2
        b = max(ln["end"] + 0.1, nxt)
        idx = i + 2
        f.append(f"[{idx}:v]format=rgba,fade=t=in:st={a:.2f}:d=0.25:alpha=1,fade=t=out:st={b - 0.25:.2f}:d=0.25:alpha=1[c{i}]")
        f.append(f"[{last}][c{i}]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[v{i + 1}]")
        last = f"v{i + 1}"
    f.append(f"[{last}]fade=t=in:st=0:d=0.6,fade=t=out:st={dur - 0.6:.2f}:d=0.6,format=yuv420p[vout]")
    out = run.d / f"aphorism_{kind}_{W}x{H}.mp4"
    sh(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(f), "-map", "[vout]", "-map", "1:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-t", f"{dur:.3f}",
        "-movflags", "+faststart", str(out)], timeout=1800)
    return out


def step_render(run):
    v = render(run, "vertical", 1080, 1920)
    s = render(run, "square", 1080, 1080)
    return {"detail": f"{v.name} {duration(v):.1f}s; {s.name} {duration(s):.1f}s"}


# ---------------------------------------------------------------- 8. gate
def step_gate(run):
    files = {"formatted.txt": "formatted.txt", "vertical": "aphorism_vertical_1080x1920.mp4",
             "square": "aphorism_square_1080x1080.mp4", "mp3": "audio.mp3"}
    req = {"run": run.d.name, "requested": now(), "text": (run.d / "formatted.txt").read_text().strip(),
           "sha256": {k: sha256(run.d / v) for k, v in files.items()}, "files": files,
           "platforms": [{"key": k, "label": l, "account": a, "video": files[v]} for k, l, a, v in PLATFORMS],
           "note": "Publishing runs only after Edgar clicks Approve in the app (or `pipeline.py approve`)."}
    (run.d / "APPROVAL_REQUEST.json").write_text(json.dumps(req, indent=1, ensure_ascii=False))
    return {"status": "awaiting_approval", "detail": "Waiting for Edgar: review the text and video, then Approve."}


def approve(run, by, text_sha, video_shas=None):
    req = json.loads((run.d / "APPROVAL_REQUEST.json").read_text())
    if text_sha != req["sha256"]["formatted.txt"] or sha256(run.d / "formatted.txt") != text_sha:
        raise StepFail("approval refused: the text changed since the gate was opened")
    for k in ("vertical", "square"):
        if sha256(run.d / req["files"][k]) != req["sha256"][k] or (video_shas and video_shas.get(k) != req["sha256"][k]):
            raise StepFail(f"approval refused: the {k} video changed since the gate was opened")
    ap = {"approved_by": by, "approved_at": now(), "host": socket.gethostname(), "sha256": req["sha256"],
          "text": req["text"]}
    (run.d / "APPROVAL.json").write_text(json.dumps(ap, indent=1, ensure_ascii=False))
    run.set("gate", "done", detail=f"Approved by {by} at {ap['approved_at']}")
    return ap


# ---------------------------------------------------------------- 9. publish
def step_publish(run):
    if not (run.d / "APPROVAL.json").exists():
        raise StepFail("no APPROVAL.json - nothing is published without Edgar's Approve click")
    sys.path.insert(0, str(APP_DIR))
    import publish
    return publish.publish_run(run)


STEP_FN = {"format": step_format, "tts": step_tts, "record": step_record, "mp3": step_mp3, "art": step_art,
           "collage": step_collage, "render": step_render, "gate": step_gate, "publish": step_publish}


def run_chain(run, upto="gate", start="format"):
    keys = [k for k, _ in STEPS]
    for k in keys[keys.index(start):]:
        if run.state["steps"][k]["status"] in ("pending", "failed", "skipped"):
            run.state["steps"][k].update(status="pending", reason=None, detail=None)
    run.save()
    for k in keys[keys.index(start): keys.index(upto) + 1]:
        run.set(k, "running", started=now(), reason=None)
        try:
            res = STEP_FN[k](run) or {}
            st = res.pop("status", "done")
            run.set(k, st, ended=now(), **res)
        except Exception as e:  # noqa
            reason = str(e) if isinstance(e, StepFail) else f"{type(e).__name__}: {e}"
            run.set(k, "skipped" if k in NONFATAL else "failed", ended=now(), reason=reason)
            run.log(f"{k}: {reason}")
            if k not in NONFATAL:
                for r in keys[keys.index(k) + 1:]:
                    if run.state["steps"][r]["status"] == "pending":
                        run.set(r, "pending", reason=f"blocked: {k} failed")
                return False
    return True


def new_run(text, out_root, name=None):
    out_root = Path(out_root)
    name = name or dt.datetime.now().strftime("%Y%m%d_%H%M%S_") + (re.sub(r"[^a-z0-9]+", "-", text.lower())[:24].strip("-") or "aphorism")
    d = out_root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "source.txt").write_text(text.strip() + "\n")
    r = Run(d); r.save(); return r


def default_out_root():
    p = HOME / "Desktop/agng2/aphorism_videos"
    return p if p.exists() else APP_DIR / "runs"


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("run"); a.add_argument("--text-file", required=True); a.add_argument("--name"); a.add_argument("--out-root")
    b = sp.add_parser("state"); b.add_argument("run_dir")
    c = sp.add_parser("approve"); c.add_argument("run_dir"); c.add_argument("--by", required=True); c.add_argument("--text-sha", required=True)
    e = sp.add_parser("publish"); e.add_argument("run_dir")
    f = sp.add_parser("resume"); f.add_argument("run_dir"); f.add_argument("--from", dest="frm", required=True)
    x = ap.parse_args()
    if x.cmd == "run":
        r = new_run(Path(x.text_file).read_text(), x.out_root or default_out_root(), x.name)
        ok = run_chain(r)
        print(json.dumps({k: (v["status"], v.get("detail") or v.get("reason")) for k, v in r.state["steps"].items()}, indent=1))
        print("RUN_DIR", r.d); sys.exit(0 if ok else 1)
    r = Run(x.run_dir)
    if x.cmd == "state":
        print(json.dumps(r.state, indent=1, ensure_ascii=False))
    elif x.cmd == "approve":
        print(json.dumps(approve(r, x.by, x.text_sha), indent=1, ensure_ascii=False))
    elif x.cmd == "resume":
        ok = run_chain(r, start=x.frm)
        print(json.dumps({k: (v["status"], v.get("detail") or v.get("reason")) for k, v in r.state["steps"].items()}, indent=1))
        sys.exit(0 if ok else 1)
    elif x.cmd == "publish":
        run_chain(r, upto="publish", start="publish"); print(json.dumps(r.state["steps"]["publish"], indent=1))


if __name__ == "__main__":
    main()
