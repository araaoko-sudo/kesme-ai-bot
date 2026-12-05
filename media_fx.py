import os, time, shutil, subprocess, textwrap
from PIL import Image, ImageDraw, ImageFont, ImageOps
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from ai_engine import FFMPEG, clean_txt, aud_dur, gen_director_plan, gen_voice

STYLE_FILTERS = {
    "cinema": ",eq=contrast=1.12:saturation=0.92:brightness=-0.02",
    "vibrant": ",eq=contrast=1.10:saturation=1.28",
    "warm": ",eq=contrast=1.06:saturation=1.15,colorbalance=rs=0.05:bs=-0.05",
    "dramatic": ",eq=contrast=1.18:saturation=0.82:brightness=-0.04",
}

def get_font(sz):
    for fp in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
        if os.path.exists(fp): return ImageFont.truetype(fp, sz)
    try: return ImageFont.load_default(size=sz)
    except Exception: return ImageFont.load_default()

def make_sub(txt, w, h, out_png):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d, fs = ImageDraw.Draw(img), int(w * 0.055)
    f = get_font(fs)
    lns = textwrap.wrap(txt, width=22)[:3]
    lh = fs + 14
    sy = int(h * 0.72) - (len(lns) * lh) // 2
    for i, ln in enumerate(lns):
        bb = d.textbbox((0, 0), ln, font=f)
        x, y = (w - (bb[2] - bb[0])) // 2, sy + i * lh
        d.rounded_rectangle([x-18, y-8, x+(bb[2]-bb[0])+18, y+fs+10], radius=14, fill=(0, 0, 0, 195))
        d.text((x, y), ln, font=f, fill=(255, 220, 0, 255))
    img.save(out_png, "PNG")

def make_cover(media, title, w, h, jdir):
    out = f"{jdir}/cover.jpg"
    if media["t"] == "p":
        base = Image.open(media["p"]).convert("RGB")
    else:
        fp = f"{jdir}/fr.jpg"
        subprocess.run([FFMPEG, "-y", "-ss", "0.5", "-i", media["p"], "-vframes", "1", fp], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(fp):
            subprocess.run([FFMPEG, "-y", "-i", media["p"], "-vframes", "1", fp], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        base = Image.open(fp).convert("RGB")
    rs = getattr(Image, "Resampling", Image).LANCZOS
    base = ImageOps.fit(base, (w, h), method=rs).convert("RGBA")
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd, sy0 = ImageDraw.Draw(grad), int(h * 0.3)
    for y in range(sy0, h):
        gd.line([(0, y), (w, y)], fill=(0, 0, 0, int(225 * (y - sy0) / max(1, h - sy0))))
    img = Image.alpha_composite(base, grad)
    d, fs = ImageDraw.Draw(img), int(w * 0.082)
    f = get_font(fs)
    lns = textwrap.wrap(clean_txt(title).upper(), width=15)[:3]
    lh, sy = fs + 18, int(h * 0.65) - (len(lns) * (fs + 18)) // 2
    bw = int(w * 0.25)
    d.rounded_rectangle([(w-bw)//2, sy-28, (w+bw)//2, sy-18], radius=5, fill=(255, 210, 0, 255))
    for i, ln in enumerate(lns):
        bb = d.textbbox((0, 0), ln, font=f)
        x, y = (w - (bb[2]-bb[0])) // 2, sy + i * lh
        d.text((x+4, y+4), ln, font=f, fill=(0, 0, 0, 230))
        d.text((x, y), ln, font=f, fill=(255, 220, 0, 255) if i == 0 else (255, 255, 255, 255))
    img.convert("RGB").save(out, "JPEG", quality=95)
    return out

def motion_filter(mv, w, h, fr):
    if mv == "zoom_out":
        return f"zoompan=z='if(lte(zoom,1.0),1.18,max(1.001,zoom-0.0018))':d={fr}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30"
    if mv == "pan_left":
        return f"zoompan=z='1.15':d={fr}:x='(iw-iw/zoom)*(on/{fr})':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30"
    if mv == "pan_right":
        return f"zoompan=z='1.15':d={fr}:x='(iw-iw/zoom)*(1-on/{fr})':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30"
    return f"zoompan=z='min(zoom+0.0018,1.18)':d={fr}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30"

def build_video(bot, cid, snap, topic):
    jdir = f"tmp/j_{cid}_{int(time.time())}"
    os.makedirs(jdir, exist_ok=True)
    opts = snap["opts"]
    w, h = (1280, 720) if "YouTube" in snap["plat"] else (720, 1280)
    try:
        plan = gen_director_plan(topic, snap["dur"], snap["ai"]) if (opts["voice"] or opts["sub"] or opts["montage"]) else {"parts": [clean_txt(topic)], "style": "vibrant", "moves": ["zoom_in"], "engine": "Авто"}
        pts, ft = plan["parts"], " ".join(plan["parts"])

        if not snap["files"] and opts["voice"] and not opts["montage"] and not opts["cover"]:
            mp3 = f"{jdir}/v.mp3"
            gen_voice(ft, snap["voice_mode"], mp3)
            with open(mp3, "rb") as af: bot.send_audio(cid, af, caption=f"🎙 AI Диктор ({plan['engine']})!\n\n{ft}")
            return

        if opts["cover"] and snap["files"]:
            cp = make_cover(snap["files"][0], topic, w, h, jdir)
            with open(cp, "rb") as cf: bot.send_photo(cid, cf, caption=f"🖼 Обложка даяр: {topic}")
            if not opts["montage"] and not opts["voice"] and not opts["sub"]:
                bot.send_message(cid, "✅ Даяр!", reply_markup=InlineKeyboardMarkup().add(InlineKeyboardButton("🔄 Жаңы долбоор", callback_data="rst")))
                return

        ap, tdur = None, float(snap["dur"])
        if opts["voice"]:
            ap = snap["custom_voice"] if (snap["voice_mode"] == "custom" and snap["custom_voice"]) else f"{jdir}/v.mp3"
            if ap.endswith("v.mp3"): gen_voice(ft, snap["voice_mode"], ap)
            tdur = max(6.0, round(aud_dur(ap) + 0.5, 2))

        nc = max(1, len(pts) if opts["sub"] else len(snap["files"]))
        sp = max(2.0, round(tdur / nc, 2))
        cfx = STYLE_FILTERS.get(plan["style"], STYLE_FILTERS["vibrant"]) if opts["montage"] else ""
        clips = []
        for idx in range(nc):
            m = snap["files"][idx % len(snap["files"])]
            rc, fc = f"{jdir}/r_{idx}.mp4", f"{jdir}/c_{idx}.mp4"
            fst = max(0.2, round(sp - 0.35, 2))
            fade = f",fade=t=in:st=0:d=0.35,fade=t=out:st={fst}:d=0.35" if opts["montage"] else ""
            mv = plan["moves"][idx % len(plan["moves"])] if opts["montage"] else "zoom_in"
            if m["t"] == "p":
                vf = f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},{motion_filter(mv, w, h, int(sp*30)+10)}{cfx}{fade},setsar=1,format=yuv420p" if opts["montage"] else f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=30,setsar=1,format=yuv420p"
                cmd = [FFMPEG, "-y", "-loop", "1", "-t", str(sp), "-i", m["p"], "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", rc]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}{cfx}{fade},fps=30,setsar=1,format=yuv420p"
                cmd = [FFMPEG, "-y", "-stream_loop", "-1", "-i", m["p"], "-t", str(sp), "-vf", vf, "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", rc]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            if opts["sub"]:
                spng = f"{jdir}/p_{idx}.png"
                make_sub(pts[idx % len(pts)], w, h, spng)
                subprocess.run([FFMPEG, "-y", "-i", rc, "-i", spng, "-filter_complex", "[0:v][1:v]overlay=0:0", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", fc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            else:
                fc = rc
            clips.append(fc)

        lst = f"{jdir}/list.txt"
        with open(lst, "w") as f:
            for c in clips: f.write(f"file '{os.path.abspath(c)}'\n")
        sv, out = f"{jdir}/s.mp4", f"{jdir}/out.mp4"
        subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", sv], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        if ap:
            subprocess.run([FFMPEG, "-y", "-i", sv, "-i", ap, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        else:
            out = sv

        tags = [lbl for k, lbl in [("montage", "🎬 Монтаж"), ("voice", "🎙 Үн"), ("sub", "📝 Субтитр"), ("cover", "🖼 Обложка")] if opts[k]]
        cap = f"🤖 Видео даяр! ({', '.join(tags)})\n🧠 Режиссёр: {plan['engine']} | Стиль: {plan['style']}" + (f"\n\n📝 {ft}" if (opts["voice"] or opts["sub"]) else "")
        with open(out, "rb") as vf:
            bot.send_video(cid, vf, caption=cap[:1000], reply_markup=InlineKeyboardMarkup().add(InlineKeyboardButton("🔄 Жаңы долбоор", callback_data="rst")))
    except Exception as e:
        bot.send_message(cid, f"⚠️ Ката: {e}\nКайра /start басыңыз.")
    finally:
        shutil.rmtree(jdir, ignore_errors=True)
        for fi in snap.get("files", []):
            if os.path.exists(fi["p"]):
                try: os.remove(fi["p"])
                except Exception: pass
        if snap.get("custom_voice") and os.path.exists(snap["custom_voice"]):
            try: os.remove(snap["custom_voice"])
            except Exception: pass
# --- АЯГЫ media_fx.py ---
