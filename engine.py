#!/usr/bin/env python3
"""GTA-Bundeswehr Video-Engine (Kaggle).

Stufen pro Lauf (RUN.json):  voices -> tts -> images -> render -> assemble
Alles liegt im Git-Zweig `gta-engine` von dk512dd-wq/clip-studio:
  jobs/<id>.json      Drehbuch
  refs/               Stil- und Figurenreferenzen (Bilder)
  state/voices.json   Stimmen-Register (wird hier ergaenzt)
  out/<id>/           Ergebnisse (stills, audio, clips, <id>.mp4)
"""
import argparse, json, math, os, re, shutil, subprocess, sys, time, traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT_SUB = HERE / "fonts" / "VT323-Regular.ttf"
FONT_END = HERE / "fonts" / "PressStart2P-Regular.ttf"
W, H, FPS = 1080, 1920, 30
STYLE = ("in-game cutscene screenshot from the video game GTA San Andreas (PlayStation 2, 2004), "
         "low-poly 3D game characters with realistic adult proportions, small realistic eyes, angular simplified faces, "
         "low-resolution muddy textures, flat simple lighting with soft shadows, slightly desaturated colors, "
         "not Pixar, not cartoon, not anime, no big eyes, no HUD, no minimap, no text, no letters, no watermark, vertical 9:16 frame")
BUNDESWEHR = ("German Bundeswehr soldier in Flecktarn camouflage uniform (green, brown and black spots), "
              "small German flag patch on the upper arm, rank insignia on both shoulder straps")
NEG = "text, letters, watermark, logo, modern photorealistic, blurry face, extra fingers"
ELEVEN = "https://api.elevenlabs.io"


def log(*a):
    print("[engine]", *a, flush=True)


def sh(cmd, check=True, capture=False, env=None, cwd=None):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=capture, text=True, env=env, cwd=cwd)
    if check and r.returncode != 0:
        raise RuntimeError(f"Fehler ({r.returncode}): {cmd if isinstance(cmd, str) else ' '.join(map(str, cmd))[:300]}\n"
                           + ((r.stderr or "")[-2000:] if capture else ""))
    return r


def ff(*args):
    sh(["ffmpeg", "-y", "-v", "error", *map(str, args)], capture=True)


def dur(path):
    r = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture=True)
    return float(r.stdout.strip())


def clean_line(text):
    """Text fuer Untertitel: Audio-Tags [..] entfernen."""
    t = re.sub(r"\[[^\]]*\]", "", text)
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------ Stimmen
class Eleven:
    def __init__(self, key):
        import requests
        self.r = requests
        self.h = {"xi-api-key": key}

    def get(self, path, **kw):
        x = self.r.get(ELEVEN + path, headers=self.h, timeout=120, **kw)
        x.raise_for_status(); return x.json()

    def post(self, path, js, raw=False, params=None):
        for attempt in range(4):
            x = self.r.post(ELEVEN + path, headers=self.h, json=js, params=params, timeout=300)
            if x.status_code == 429 or x.status_code >= 500:
                time.sleep(10 * (attempt + 1)); continue
            if x.status_code >= 400:
                raise RuntimeError(f"ElevenLabs {path}: {x.status_code} {x.text[:500]}")
            return x.content if raw else x.json()
        raise RuntimeError(f"ElevenLabs {path}: zu viele Versuche")


def stage_voices(ctx, jobs):
    reg_path = ctx.repo / "state" / "voices.json"
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    el = ctx.eleven
    needed = sorted({c["voice"] for j in jobs for c in j["cast"].values()})
    mine = el.get("/v2/voices?page_size=100")["voices"]
    by_name = {x["name"].lower(): x["voice_id"] for x in mine}
    def save():
        reg_path.write_text(json.dumps(reg, indent=1, ensure_ascii=False), encoding="utf-8")
    for key in needed:
        v = reg.get(key)
        if v is None:
            raise RuntimeError(f"Stimme {key} fehlt in state/voices.json")
        if v.get("voice_id"):
            continue
        if v.get("library_name"):
            hit = [vid for n, vid in by_name.items() if n.startswith(v["library_name"].lower())]
            if hit:
                v["voice_id"] = hit[0]; log("Stimme gefunden", key, v["voice_id"]); save(); continue
            log("WARNUNG: Stimme nicht gefunden", v["library_name"])
        elif ("gta " + key).lower() in by_name:
            v["voice_id"] = by_name[("gta " + key).lower()]; log("Stimme vorhanden", key); save(); continue
        else:
            try:
                d = el.post("/v1/text-to-voice/design", {
                    "voice_description": v["description"], "model_id": "eleven_ttv_v3",
                    "text": v.get("sample", "Na super, das ist ja wohl der beste Tag meines Lebens. Ich kann es gar nicht glauben, ehrlich jetzt, das ist doch verrueckt."),
                    "auto_generate_text": False})
                gid = d["previews"][0]["generated_voice_id"]
                c = el.post("/v1/text-to-voice", {"voice_name": "GTA " + key, "voice_description": v["description"],
                                                  "generated_voice_id": gid})
                v["voice_id"] = c["voice_id"]; log("Stimme erstellt", key, v["voice_id"]); save(); continue
            except Exception as e:
                log("WARNUNG: Stimme nicht erstellt", key, str(e)[:200])
        fb = v.get("fallback")
        if fb and reg.get(fb, {}).get("voice_id"):
            v["voice_id"] = reg[fb]["voice_id"]; log("Ersatzstimme", key, "->", fb); save()
    save()
    ctx.voices = reg


def pick_model(ctx):
    if getattr(ctx, "tts_model", None):
        return ctx.tts_model
    try:
        ids = [m["model_id"] for m in ctx.eleven.get("/v1/models")]
    except Exception:
        ids = []
    for m in ("eleven_v4", "eleven_v3", "eleven_multilingual_v2"):
        if m in ids:
            ctx.tts_model = m; break
    else:
        ctx.tts_model = "eleven_v3"
    log("TTS-Modell", ctx.tts_model)
    return ctx.tts_model


def max_volume(path):
    r = subprocess.run(["ffmpeg", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    m = re.findall(r"max_volume: (-?[0-9.]+) dB", r)
    return float(m[-1]) if m else -99.0


def stage_tts(ctx, job):
    od = ctx.out / job["id"] / "audio"; od.mkdir(parents=True, exist_ok=True)
    model = pick_model(ctx)
    for s in job["shots"]:
        if s["kind"] != "talk":
            continue
        dst = od / f"{s['id']}.mp3"
        if dst.exists():
            continue
        vkey = job["cast"][s["who"]]["voice"]
        v = ctx.voices[vkey]
        text = s["line"] if model in ("eleven_v3", "eleven_v4") else clean_line(s["line"])
        body = {"text": text, "model_id": model,
                "voice_settings": {"stability": v.get("stability", 0.5), "similarity_boost": 0.75,
                                   "style": v.get("style", 0.0), "use_speaker_boost": True}}
        if model != "eleven_multilingual_v2":
            body["language_code"] = "de"
        raw = od / f"{s['id']}_raw.mp3"
        for attempt in range(4):   # fast stumme Aufnahmen neu holen
            try:
                audio = ctx.eleven.post(f"/v1/text-to-speech/{v['voice_id']}", body, raw=True,
                                        params={"output_format": "mp3_44100_128"})
            except RuntimeError as e:
                if "language_code" in str(e):
                    body.pop("language_code"); audio = ctx.eleven.post(f"/v1/text-to-speech/{v['voice_id']}", body, raw=True,
                                                                         params={"output_format": "mp3_44100_128"})
                else:
                    raise
            raw.write_bytes(audio)
            peak = max_volume(raw)
            if peak > -30:
                break
            log("WARNUNG: TTS fast stumm, neuer Versuch", job["id"], s["id"], f"{peak:.1f} dB")
        # Stille vorne/hinten kuerzen, Lautheit angleichen
        ff("-i", raw, "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
           "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.12,areverse,"
           "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "192k", dst)
        raw.unlink()
        log("TTS", job["id"], s["id"], f"{dur(dst):.2f}s")


# ------------------------------------------------------------------ Bilder (FLUX.2 klein 4B)
IMG_SCRIPT = r'''
import json, sys, torch, time
from pathlib import Path
from PIL import Image
from diffusers import Flux2KleinPipeline
tasks = json.loads(Path(sys.argv[1]).read_text())
import io
from PIL import ImageEnhance
def ps2(im, f=0.36, c=80):
    im = im.convert("RGB"); w, h = im.size
    small = im.resize((int(w*f), int(h*f)), Image.BILINEAR)
    small = small.quantize(colors=c, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    im2 = small.resize((w, h), Image.BILINEAR)
    im2 = ImageEnhance.Color(im2).enhance(0.88); im2 = ImageEnhance.Contrast(im2).enhance(1.06)
    b = io.BytesIO(); im2.save(b, "JPEG", quality=50); return Image.open(b).convert("RGB")
dtype = torch.float16 if sys.argv[2] == "fp16" else torch.bfloat16
pipe = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", torch_dtype=dtype)
pipe.enable_model_cpu_offload()
for t in tasks:
    dst = Path(t["dst"])
    if dst.exists(): continue
    refs = [Image.open(p).convert("RGB") for p in t.get("refs", [])]
    t0 = time.time()
    kw = dict(prompt=t["prompt"], height=t.get("h", 1024), width=t.get("w", 576), guidance_scale=1.0,
              num_inference_steps=t.get("steps", 4), generator=torch.Generator("cpu").manual_seed(t.get("seed", 7)))
    if refs: kw["image"] = refs if len(refs) > 1 else refs[0]
    img = pipe(**kw).images[0]
    import numpy as np
    a = np.asarray(img)
    if a.mean() < 3:
        print("SCHWARZBILD", dst.name, flush=True); sys.exit(3)
    dst.parent.mkdir(parents=True, exist_ok=True)
    img = ps2(img)
    img.save(dst)
    print("BILD", dst.name, f"{time.time()-t0:.1f}s", flush=True)
'''


def ref_path(ctx, job, token):
    """'@figur' -> Portrait der Figur, 'ref:datei' -> refs/datei, sonst Still-Key."""
    if token.startswith("ref:"):
        return ctx.repo / "refs" / token[4:]
    if token.startswith("@"):
        c = job["cast"][token[1:]]
        if c.get("ref"):
            return ctx.repo / "refs" / c["ref"]
        return ctx.out / job["id"] / "stills" / f"cast_{token[1:]}.png"
    return ctx.out / job["id"] / "stills" / f"{token}.png"


def stage_images(ctx, jobs):
    tasks_a, tasks_b = [], []
    for job in jobs:
        sd = ctx.out / job["id"] / "stills"
        if all((sd / f"{k}.png").exists() for k in job["stills"]):
            log("Bilder vorhanden (ChatGPT)", job["id"]); continue
        for name, c in job["cast"].items():
            if c.get("ref"):
                continue
            look = c["look"] + (", " + BUNDESWEHR if c.get("soldier") else "")
            tasks_a.append({"dst": str(sd / f"cast_{name}.png"), "seed": 11,
                            "prompt": f"Character portrait, waist-up, facing camera, neutral background. {look}. {STYLE}",
                            "refs": [str(ctx.repo / "refs" / "style_totale.png")]})
        for key, st in job["stills"].items():
            refs = [str(ref_path(ctx, job, r)) for r in st.get("refs", [])]
            prompt = st["prompt"]
            if st.get("soldier", True) and "Flecktarn" not in prompt and any(job["cast"].get(r[1:], {}).get("soldier") for r in st.get("refs", []) if r.startswith("@")):
                prompt += ". Soldiers wear " + BUNDESWEHR
            tasks_b.append({"dst": str(sd / f"{key}.png"), "seed": st.get("seed", 21),
                            "prompt": f"{prompt}. {STYLE}", "refs": refs[:4]})
    for tasks in (tasks_a, tasks_b):
        todo = [t for t in tasks if not Path(t["dst"]).exists()]
        if not todo:
            continue
        tf = ctx.work / "img_tasks.json"; tf.write_text(json.dumps(todo))
        sp = ctx.work / "img_run.py"; sp.write_text(IMG_SCRIPT)
        env = dict(os.environ, CUDA_VISIBLE_DEVICES=ctx.img_gpu)
        r = subprocess.run([sys.executable, str(sp), str(tf), "fp16"], env=env)
        if r.returncode == 3 or r.returncode != 0:
            log("Bilder: fp16 fehlgeschlagen, neuer Versuch mit bf16")
            subprocess.run([sys.executable, str(sp), str(tf), "bf16"], env=env, check=True)
    for job in jobs:
        contact_sheet(ctx, job)


def contact_sheet(ctx, job):
    from PIL import Image, ImageDraw, ImageFont
    sd = ctx.out / job["id"] / "stills"
    files = sorted(sd.glob("*.png"))
    if not files:
        return
    tw, th = 216, 384
    cols = 6; rows = math.ceil(len(files) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * (th + 28)), (20, 20, 20))
    f = ImageFont.truetype(str(FONT_SUB), 24)
    d = ImageDraw.Draw(sheet)
    for i, p in enumerate(files):
        im = Image.open(p).convert("RGB").resize((tw, th))
        x, y = (i % cols) * tw, (i // cols) * (th + 28)
        sheet.paste(im, (x, y)); d.text((x + 4, y + th + 2), p.stem[:22], font=f, fill=(255, 255, 255))
    sheet.save(ctx.out / job["id"] / "stills_overview.jpg", quality=80)


# ------------------------------------------------------------------ Rendern (WanGP)
def stage_render(ctx, job):
    jd = ctx.out / job["id"]; cd = jd / "clips"; cd.mkdir(parents=True, exist_ok=True)
    data = ctx.work / job["id"]; data.mkdir(parents=True, exist_ok=True)
    shots = []
    for s in job["shots"]:
        if s["kind"] not in ("talk", "motion"):
            continue
        img = jd / "stills" / f"{s['still']}.png"
        shutil.copy(img, data / f"{s['id']}.png")
        e = {"id": s["id"], "image": f"{s['id']}.png", "prompt": s.get("prompt") or job["stills"][s["still"]]["prompt"]}
        if s["kind"] == "talk":
            shutil.copy(jd / "audio" / f"{s['id']}.mp3", data / f"{s['id']}.mp3")
            e["audio"] = f"{s['id']}.mp3"
            e["prompt"] = (e["prompt"] + ". The person speaks expressively with clear lip movement, "
                           + s.get("acting", "natural head movement and gestures") + ". GTA San Andreas PS2 cutscene style")
        else:
            e["type"] = "motion"; e["seconds"] = float(s.get("sec", 4))
            e["prompt"] += ". GTA San Andreas PS2 cutscene style, low-poly characters"
        shots.append(e)
    (data / "shots.json").write_text(json.dumps(shots, ensure_ascii=False, indent=1))
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True")
    for mode in ("talk", "motion"):
        if not any((e.get("type") == "motion") == (mode == "motion") for e in shots):
            continue
        cmd = [ctx.wan_py, ctx.runner, "--root", ctx.wan_root, "--shots", str(data / "shots.json"), "--data", str(data),
               "--out", str(cd), "--work", str(ctx.work / "wgp"), "--mode", mode, "--res", "480x832",
               "--fallback-res", "384x672", "--final-size", "480x832", "--steps", "4", "--profile", "4",
               "--perc-reserved", "0.4", "--attention", "sdpa", "--gpu", "cuda:0"]
        if mode == "motion":
            cmd += ["--motion-model", "i2v"]
        subprocess.run(cmd, env=env)


# ------------------------------------------------------------------ Schnitt
def text_png(text, size, dst, font=FONT_SUB, max_w=900, stroke=4, color=(255, 255, 255), line_gap=1.08):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(str(font), size)
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if f.getlength(t) > max_w and cur:
            lines.append(cur); cur = w_
        else:
            cur = t
    if cur: lines.append(cur)
    lh = int(size * line_gap)
    img = Image.new("RGBA", (W, lh * len(lines) + stroke * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        x = (W - f.getlength(ln)) / 2
        d.text((x, i * lh + stroke), ln, font=f, fill=color + (255,), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    img.save(dst)
    return img.size[1]


def chunks(text, max_chars=34):
    words, out, cur = text.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if len(t) > max_chars and cur:
            out.append(cur); cur = w_
        else:
            cur = t
    if cur: out.append(cur)
    # je 2 Zeilen zu einem Untertitel zusammenfassen
    return [" ".join(out[i:i + 2]) for i in range(0, len(out), 2)]


VBASE = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},format=yuv420p"


def seg_video(src, dst, seconds=None, audio=None):
    args = ["-i", src]
    if audio:
        args += ["-i", audio]
    else:
        args += ["-f", "lavfi", "-t", str(seconds or 60), "-i", "anullsrc=r=44100:cl=stereo"]
    args += ["-map", "0:v:0", "-map", "1:a:0", "-vf", VBASE, "-af", "aresample=44100,aformat=channel_layouts=stereo"]
    if seconds:
        args += ["-t", f"{seconds:.3f}"]
    else:
        args += ["-shortest"]
    ff(*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "192k", dst)


def seg_still(img, dst, seconds, zoom="slow", darken=0.0):
    n = max(1, int(round(seconds * FPS)))
    if zoom == "crash":   # kurz stehen, dann schneller Zoom auf das Gesicht
        z = "if(lt(on,4),1,min(1.45,1+(on-4)*0.09))"
    elif zoom == "in":
        z = f"1+0.12*on/{n}"
    elif zoom == "out":
        z = f"1.12-0.12*on/{n}"
    else:
        z = "1"
    fy = "ih/2.6-(ih/zoom/2)" if zoom == "crash" else "ih/2-(ih/zoom/2)"
    vf = (f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
          f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='{fy}':d={n}:s={W}x{H}:fps={FPS},setsar=1,format=yuv420p")
    if darken:
        vf += f",eq=brightness=-{darken}"
    ff("-loop", "1", "-i", img, "-f", "lavfi", "-t", f"{seconds:.3f}", "-i", "anullsrc=r=44100:cl=stereo",
       "-vf", vf, "-frames:v", n, "-map", "0:v", "-map", "1:a", "-t", f"{seconds:.3f}",
       "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "192k", dst)


def vdur(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return dur(path)


def loudness(path):
    """Integrierte Lautheit (LUFS) einer Sprachzeile."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    vals = re.findall(r"I:\s*(-?[0-9.]+) LUFS", r)
    try:
        return float(vals[-1])
    except (IndexError, ValueError):
        return SPEECH_LUFS


SPEECH_LUFS = -16.0   # alle Stimmen gleich laut


def stage_assemble(ctx, job):
    jd = ctx.out / job["id"]; tmp = ctx.work / f"asm_{job['id']}"
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    segs, subs, speech, t = [], [], [], 0.0
    for s in job["shots"]:
        k, sid = s["kind"], s["id"]
        dst = tmp / f"{sid}.mp4"
        still = jd / "stills" / f"{s.get('still')}.png"
        clip = jd / "clips" / f"{sid}.mp4"
        if k == "talk":
            a = jd / "audio" / f"{sid}.mp3"
            sec = dur(a) + 0.12
            if clip.exists():
                seg_video(clip, dst, audio=a)
            else:   # Notfall: Standbild mit leichtem Zoom
                log("WARNUNG: Clip fehlt, nutze Standbild", sid)
                seg_still(still, tmp / "s.mp4", sec, "in"); seg_video(tmp / "s.mp4", dst, audio=a)
            sec = vdur(dst)
            speech.append((t, a))
            text = clean_line(s["line"])
            parts = chunks(text)
            total = sum(len(p) for p in parts)
            u = t
            for p in parts:
                d_ = sec * len(p) / total
                subs.append((u, u + d_, p)); u += d_
        elif k == "motion":
            sec = float(s.get("use", s.get("sec", 4)))
            if clip.exists():
                seg_video(clip, dst, seconds=min(sec, dur(clip)))
            else:
                log("WARNUNG: Motion-Clip fehlt, nutze Standbild", sid)
                seg_still(still, dst, sec, "in")
            sec = vdur(dst)
            if s.get("sub"):
                subs.append((t, t + sec, s["sub"]))
        else:   # still / react / insert
            sec = float(s.get("sec", 1.2))
            seg_still(still, dst, sec, s.get("zoom", "crash" if k == "react" else "in"))
            if s.get("sub"):
                subs.append((t, t + sec, s["sub"]))
        segs.append(dst); t += vdur(dst)
    story_end = t
    # Endcard + Abspann
    ec = job.get("endcard", {})
    ec_still = jd / "stills" / f"{ec.get('still', job['shots'][-1].get('still'))}.png"
    seg_still(ec_still, tmp / "end1.mp4", 3.0, "in"); segs.append(tmp / "end1.mp4")
    seg_still(ec_still, tmp / "end2.mp4", 4.0, "none", darken=0.35); segs.append(tmp / "end2.mp4")
    # zusammenfuegen
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in segs))
    ff("-f", "concat", "-safe", "0", "-i", lst, "-an", "-c", "copy", tmp / "story.mp4")
    total = vdur(tmp / "story.mp4")
    # Text-Overlays
    ovs = []
    for i, (a, b, txt) in enumerate(subs):
        p = tmp / f"sub{i}.png"; text_png(txt, 66, p, max_w=880)
        ovs.append((p, a, b, int(H * 0.74)))
    if job.get("hook"):
        p = tmp / "hook.png"; text_png(job["hook"], 74, p, max_w=900)
        ovs.append((p, 0, float(job.get("hook_sec", 3.5)), int(H * 0.15)))
    for i, (lines, a, b, y) in enumerate([
            (ec.get("lines", ["FOLG FÜR", "TEIL 2"]), story_end + 0.3, story_end + 3.0, int(H * 0.30)),
            (ec.get("outro", ["STUBENBUDDY"]), story_end + 3.0, total, int(H * 0.45))]):
        p = tmp / f"end{i}.png"
        text_png("  ".join(lines) if False else lines[0], 64, p, font=FONT_END, max_w=1000, stroke=6)
        ovs.append((p, a, b, y))
        if len(lines) > 1:
            p2 = tmp / f"end{i}b.png"; text_png(lines[1], 64, p2, font=FONT_END, max_w=1000, stroke=6, color=(245, 185, 46))
            ovs.append((p2, a, b, y + 110))
    inputs, fc, last = [], [], "[0:v]"
    for i, (p, a, b, y) in enumerate(ovs):
        inputs += ["-i", p]
        fc.append(f"{last}[{i+1}:v]overlay=0:{y}:enable='between(t,{a:.3f},{b:.3f})'[v{i}]")
        last = f"[v{i}]"
    # Sprache: jede Zeile exakt an die Startzeit ihres Bildes legen (kein Drift durch Segment-Ton)
    si = len(ovs) + 1
    for k, (st, a) in enumerate(speech):
        inputs += ["-i", a]
        ms = int(round(st * 1000))
        gain = max(-12.0, min(24.0, SPEECH_LUFS - loudness(a)))
        fc.append(f"[{si+k}:a]aresample=44100,aformat=channel_layouts=stereo,volume={gain:.1f}dB,"
                  f"adelay={ms}|{ms}[s{k}]")
    fc.append("".join(f"[s{k}]" for k in range(len(speech))) +
              f"amix=inputs={len(speech)}:duration=longest:normalize=0,apad,atrim=0:{total:.3f}[sp]")
    music = ctx.repo / "music" / "ps2.mp3"
    mi = si + len(speech)
    fc.append(f"[{mi}:a]volume={job.get('music_volume', 0.25)},"
              f"afade=t=out:st={max(0,total-1.5):.2f}:d=1.5[mu];[sp][mu]amix=inputs=2:duration=first:normalize=0,"
              f"alimiter=limit=0.95[a]")
    final = jd / f"{job['id']}.mp4"
    ff("-i", tmp / "story.mp4", *inputs, "-stream_loop", "-1", "-i", music,
       "-filter_complex", ";".join(fc), "-map", last if ovs else "0:v", "-map", "[a]", "-t", f"{total:.3f}",
       "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final)
    log("VIDEO FERTIG", final.name, f"{total:.1f}s")


# ------------------------------------------------------------------ Git
def push(ctx, msg):
    if not ctx.token:
        log("kein GITHUB_TOKEN, ueberspringe push"); return
    g = ["git", "-C", str(ctx.repo)]
    sh(g + ["add", "-A"])
    if sh(g + ["diff", "--cached", "--quiet"], check=False).returncode == 0:
        return
    sh(g + ["-c", "user.name=kaggle-engine", "-c", "user.email=engine@users.noreply.github.com", "commit", "-q", "-m", msg])
    for i in range(5):
        sh(g + ["pull", "-q", "--rebase", "-X", "theirs", "origin", ctx.branch], check=False)
        if sh(g + ["push", "-q", "origin", f"HEAD:{ctx.branch}"], check=False).returncode == 0:
            log("gepusht:", msg); return
        time.sleep(5)
    log("WARNUNG: push fehlgeschlagen")


class Ctx:
    pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--branch", default="gta-engine")
    ap.add_argument("--wan-py", default="")
    ap.add_argument("--wan-root", default="")
    ap.add_argument("--runner", default="")
    ap.add_argument("--img-gpu", default="0")
    a = ap.parse_args()
    ctx = Ctx()
    ctx.repo = Path(a.repo); ctx.out = ctx.repo / "out"; ctx.work = Path(a.work); ctx.work.mkdir(parents=True, exist_ok=True)
    ctx.branch, ctx.wan_py, ctx.wan_root, ctx.runner, ctx.img_gpu = a.branch, a.wan_py, a.wan_root, a.runner, a.img_gpu
    ctx.token = os.environ.get("GITHUB_TOKEN", "")
    key = os.environ.get("ELEVENLABS_API_KEY", "")
    ctx.eleven = Eleven(key) if key else None
    run = json.loads((ctx.repo / "RUN.json").read_text())
    jobs = [json.loads((ctx.repo / "jobs" / f"{j}.json").read_text(encoding="utf-8")) for j in run["jobs"]]
    stages = run.get("stages", ["voices", "tts", "images", "render", "assemble"])
    t0 = time.time()
    if "voices" in stages or "tts" in stages:
        stage_voices(ctx, jobs); push(ctx, "Stimmen")
    for j in jobs:
        if (ctx.out / j["id"] / f"{j['id']}.mp4").exists() and not run.get("redo"):
            log("schon fertig", j["id"]); continue
        if run.get("wait_stills"):
            sd = ctx.out / j["id"] / "stills"
            t1 = time.time()
            while not all((sd / f"{k}.png").exists() for k in j["stills"]):
                if time.time() - t1 > float(run.get("wait_minutes", 120)) * 60:
                    break
                log("warte auf ChatGPT-Bilder", j["id"])
                time.sleep(120)
                sh(["git", "-C", str(ctx.repo), "pull", "-q", "--rebase", "-X", "theirs", "origin", ctx.branch], check=False)
        try:
            if "tts" in stages:
                stage_tts(ctx, j)
            if "images" in stages:
                stage_images(ctx, [j]); push(ctx, f"Standbilder {j['id']}")
            if "render" in stages:
                stage_render(ctx, j)
            if "assemble" in stages:
                stage_assemble(ctx, j)
        except Exception:
            traceback.print_exc()
        push(ctx, f"Video {j['id']}")
        log(f"Zeit bisher {(time.time()-t0)/60:.0f} min")
        if time.time() - t0 > float(run.get("max_hours", 10)) * 3600:
            log("Zeitlimit erreicht, Rest im naechsten Lauf"); break
    log("ALLES FERTIG")


if __name__ == "__main__":
    main()
