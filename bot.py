import os, re, time, shutil, subprocess, threading, asyncio, textwrap, json
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from PIL import Image, ImageDraw, ImageFont, ImageOps
import imageio_ffmpeg, edge_tts
from google import genai

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_KEY", "").strip()
bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
ai_client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None
orders = {}
os.makedirs("tmp", exist_ok=True)

def init_order(cid):
    orders[cid] = {"plat": "Instagram Reels (9:16)", "dur": 15, "opts": {"voice": True, "sub": True, "montage": True, "cover": True}, "voice_mode": "ru-RU-DmitryNeural", "custom_voice": None, "files": []}

def get_font(sz):
    for fp in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
        if os.path.exists(fp): return ImageFont.truetype(fp, sz)
    try: return ImageFont.load_default(size=sz)
    except Exception: return ImageFont.load_default()

def clean_txt(t):
    t = re.sub(r"[*_`#<>&\[\]{}|\\~]", " ", str(t))
    t = re.sub(r"[^\w\s.,!?;:\-–—'\"«»()]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if t else "Видео даяр"

def aud_dur(p):
    r = subprocess.run([FFMPEG, "-i", p], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
    return int(m.group(1))*3600 + int(m.group(2))*60 + float(m.group(3)) if m else 15.0

def gen_script(topic, sec):
    ct = clean_txt(topic)
    if not ai_client: return [ct]
    pr = f"Сен кесипкөй Reels/TikTok сценаристсиң. Тема: '{ct}'. Узактыгы: {sec} сек. Тема тилинде (кыргызча же орусча) кыска, эмоциялуу 3 бөлүккө бөлүп жаз. Эмодзи колдонбо. ТАЗА JSON гана: {{\"parts\": [\"1\", \"2\", \"3\"]}}."
    try:
        resp = ai_client.models.generate_content(model="gemini-2.5-flash", contents=pr)
        raw = resp.text.strip().replace("```json", "").replace("```", "").strip()
        pts = [clean_txt(p) for p in json.loads(raw).get("parts", []) if str(p).strip()]
        return pts if pts else [ct]
    except Exception:
        return [ct]

def gen_voice(txt, vname, out_mp3):
    ct = clean_txt(txt)
    vs = [vname] + [x for x in ["ru-RU-SvetlanaNeural", "ru-RU-DmitryNeural"] if x != vname]
    err = None
    for v in vs:
        for _ in range(2):
            try:
                async def _tts(tv=v):
                    await edge_tts.Communicate(ct, tv).save(out_mp3)
                asyncio.run(_tts())
                if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 0: return
            except Exception as e:
                err = e
                time.sleep(1.2)
    try:
        from gtts import gTTS
        gTTS(text=ct, lang="ru").save(out_mp3)
        if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 0: return
    except Exception as ge:
        raise RuntimeError(f"Үн катасы: {err} / {ge}")

def make_sub(txt, w, h, out_png):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fs = int(w * 0.055)
    f = get_font(fs)
    lns = textwrap.wrap(txt, width=22)[:3]
    lh = fs + 14
    sy = int(h * 0.72) - (len(lns) * lh) // 2
    for i, ln in enumerate(lns):
        bb = d.textbbox((0, 0), ln, font=f)
        tw = bb[2] - bb[0]
        x, y = (w - tw) // 2, sy + i * lh
        d.rounded_rectangle([x-18, y-8, x+tw+18, y+fs+10], radius=14, fill=(0, 0, 0, 195))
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
    gd = ImageDraw.Draw(grad)
    sy0 = int(h * 0.3)
    for y in range(sy0, h):
        gd.line([(0, y), (w, y)], fill=(0, 0, 0, int(225 * (y - sy0) / max(1, h - sy0))))
    img = Image.alpha_composite(base, grad)
    d = ImageDraw.Draw(img)
    fs = int(w * 0.082)
    f = get_font(fs)
    lns = textwrap.wrap(clean_txt(title).upper(), width=15)[:3]
    lh = fs + 18
    sy = int(h * 0.65) - (len(lns) * lh) // 2
    bw = int(w * 0.25)
    d.rounded_rectangle([(w-bw)//2, sy-28, (w+bw)//2, sy-18], radius=5, fill=(255, 210, 0, 255))
    for i, ln in enumerate(lns):
        bb = d.textbbox((0, 0), ln, font=f)
        x, y = (w - (bb[2]-bb[0])) // 2, sy + i * lh
        d.text((x+4, y+4), ln, font=f, fill=(0, 0, 0, 230))
        d.text((x, y), ln, font=f, fill=(255, 220, 0, 255) if i == 0 else (255, 255, 255, 255))
    img.convert("RGB").save(out, "JPEG", quality=95)
    return out

def build_video(cid, snap, topic):
    jdir = f"tmp/j_{cid}_{int(time.time())}"
    os.makedirs(jdir, exist_ok=True)
    opts = snap["opts"]
    w, h = (1280, 720) if "YouTube" in snap["plat"] else (720, 1280)
    try:
        if not snap["files"] and opts["voice"] and not opts["montage"] and not opts["cover"]:
            pts = gen_script(topic, snap["dur"])
            ft = " ".join(pts)
            mp3 = f"{jdir}/v.mp3"
            gen_voice(ft, snap["voice_mode"], mp3)
            with open(mp3, "rb") as af: bot.send_audio(cid, af, caption=f"🎙 AI Диктор даяр!\n\n{ft}")
            return

        if opts["cover"] and snap["files"]:
            cp = make_cover(snap["files"][0], topic, w, h, jdir)
            with open(cp, "rb") as cf: bot.send_photo(cid, cf, caption=f"🖼 Обложка даяр: {topic}")
            if not opts["montage"] and not opts["voice"] and not opts["sub"]:
                bot.send_message(cid, "✅ Даяр!", reply_markup=InlineKeyboardMarkup().add(InlineKeyboardButton("🔄 Жаңы долбоор", callback_data="rst")))
                return

        pts = gen_script(topic, snap["dur"]) if (opts["voice"] or opts["sub"]) else [clean_txt(topic)]
        ft = " ".join(pts)
        ap, tdur = None, float(snap["dur"])
        if opts["voice"]:
            ap = snap["custom_voice"] if (snap["voice_mode"] == "custom" and snap["custom_voice"]) else f"{jdir}/v.mp3"
            if ap.endswith("v.mp3"): gen_voice(ft, snap["voice_mode"], ap)
            tdur = max(6.0, round(aud_dur(ap) + 0.5, 2))

        nc = max(1, len(pts) if opts["sub"] else len(snap["files"]))
        sp = max(2.0, round(tdur / nc, 2))
        clips = []
        for idx in range(nc):
            m = snap["files"][idx % len(snap["files"])]
            rc, fc = f"{jdir}/r_{idx}.mp4", f"{jdir}/c_{idx}.mp4"
            fst = max(0.2, round(sp - 0.35, 2))
            fx = f",eq=contrast=1.08:saturation=1.2,fade=t=in:st=0:d=0.35,fade=t=out:st={fst}:d=0.35" if opts["montage"] else ""
            if m["t"] == "p":
                if opts["montage"]:
                    vf = f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},zoompan=z='min(zoom+0.0018,1.16)':d={int(sp*30)+10}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30{fx},setsar=1,format=yuv420p"
                else:
                    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=30,setsar=1,format=yuv420p"
                cmd = [FFMPEG, "-y", "-loop", "1", "-t", str(sp), "-i", m["p"], "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", rc]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}{fx},fps=30,setsar=1,format=yuv420p"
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
        sv = f"{jdir}/s.mp4"
        subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", sv], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        out = f"{jdir}/out.mp4"
        if ap:
            subprocess.run([FFMPEG, "-y", "-i", sv, "-i", ap, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        else:
            out = sv

        tags = [lbl for k, lbl in [("montage", "🎬 Монтаж"), ("voice", "🎙 Үн"), ("sub", "📝 Субтитр"), ("cover", "🖼 Обложка")] if opts[k]]
        cap = f"🤖 Видео даяр! ({', '.join(tags)})" + (f"\n\n📝 {ft}" if (opts["voice"] or opts["sub"]) else "")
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

def opts_kb(opts):
    m = lambda k: "✅" if opts[k] else "❌"
    mk = InlineKeyboardMarkup(row_width=1)
    mk.add(
        InlineKeyboardButton(f"{m('voice')} 🎙 Үн коштоо", callback_data="tg_voice"),
        InlineKeyboardButton(f"{m('sub')} 📝 Субтитр", callback_data="tg_sub"),
        InlineKeyboardButton(f"{m('montage')} 🎬 Про-Монтаж", callback_data="tg_montage"),
        InlineKeyboardButton(f"{m('cover')} 🖼 Обложка", callback_data="tg_cover"),
        InlineKeyboardButton("🔥 Төртөөнү тең тандоо", callback_data="tg_all"),
        InlineKeyboardButton("➡️ Улантуу", callback_data="tg_done")
    )
    return mk

@bot.message_handler(commands=["start"])
def start_cmd(m):
    init_order(m.chat.id)
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(InlineKeyboardButton("🎵 TikTok (9:16)", callback_data="pl_TikTok (9:16)"), InlineKeyboardButton("📸 Instagram (9:16)", callback_data="pl_Instagram Reels (9:16)"), InlineKeyboardButton("▶️ YouTube (16:9)", callback_data="pl_YouTube Влог (16:9)"))
    bot.send_message(m.chat.id, "🤖 **Kesme Multi-AI Studio!**\n\n1️⃣ **Платформаны тандаңыз:** 👇", reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("pl_"))
def cb_plat(c):
    cid = c.message.chat.id
    if cid not in orders: init_order(cid)
    orders[cid]["plat"] = c.data[3:]
    bot.answer_callback_query(c.id)
    bot.edit_message_text("2️⃣ **Керектүү кызматтарды тандаңыз (1, 2, 3 же 4өөнү тең):** 👇", cid, c.message.message_id, reply_markup=opts_kb(orders[cid]["opts"]), parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("tg_"))
def cb_toggle(c):
    cid = c.message.chat.id
    if cid not in orders: init_order(cid)
    opts, act = orders[cid]["opts"], c.data[3:]
    if act == "all":
        for k in opts: opts[k] = True
        bot.answer_callback_query(c.id, "Баары тандалды!")
        bot.edit_message_reply_markup(cid, c.message.message_id, reply_markup=opts_kb(opts))
    elif act == "done":
        if not any(opts.values()):
            bot.answer_callback_query(c.id, "⚠️ Кеминде 1 кызмат тандаңыз!", show_alert=True)
            return
        bot.answer_callback_query(c.id)
        if opts["voice"]:
            mk = InlineKeyboardMarkup(row_width=1)
            mk.add(InlineKeyboardButton("👨 AI Эркек", callback_data="vc_ru-RU-DmitryNeural"), InlineKeyboardButton("👩 AI Аял", callback_data="vc_ru-RU-SvetlanaNeural"), InlineKeyboardButton("🎤 Өз үнүм (Диктофон)", callback_data="vc_custom"))
            bot.edit_message_text("3️⃣ **Үн түрүн тандаңыз:** 👇", cid, c.message.message_id, reply_markup=mk, parse_mode="Markdown")
        else:
            bot.edit_message_text("3️⃣ **Сүрөт же видео** (1–8 даана) жөнөтүңүз! 👇", cid, c.message.message_id, parse_mode="Markdown")
    else:
        opts[act] = not opts[act]
        bot.answer_callback_query(c.id)
        bot.edit_message_reply_markup(cid, c.message.message_id, reply_markup=opts_kb(opts))

@bot.callback_query_handler(func=lambda c: c.data.startswith("vc_"))
def cb_voice(c):
    cid = c.message.chat.id
    if cid not in orders: init_order(cid)
    orders[cid]["voice_mode"] = c.data[3:]
    bot.answer_callback_query(c.id)
    msg = "3️⃣ Адегенде **🎤 үн билдирүү**, анан **сүрөт/видео** (1–8) жөнөтүңүз! 👇" if c.data[3:] == "custom" else "3️⃣ **Сүрөт же видео** (1–8 даана) жөнөтүңүз! 👇"
    bot.edit_message_text(msg, cid, c.message.message_id, parse_mode="Markdown")

@bot.message_handler(content_types=["voice", "audio"])
def on_voice(m):
    cid = m.chat.id
    if cid not in orders: init_order(cid)
    fi = bot.get_file((m.voice if m.content_type == "voice" else m.audio).file_id)
    p = f"tmp/cv_{cid}_{int(time.time())}.ogg"
    with open(p, "wb") as f: f.write(bot.download_file(fi.file_path))
    orders[cid]["custom_voice"] = p
    orders[cid]["voice_mode"] = "custom"
    orders[cid]["opts"]["voice"] = True
    bot.reply_to(m, "🎤 Үн кабыл алынды! Эми сүрөт/видео же **теманы** жазыңыз.")

@bot.message_handler(content_types=["photo", "video"])
def on_media(m):
    cid = m.chat.id
    if cid not in orders: init_order(cid)
    if len(orders[cid]["files"]) >= 8:
        bot.reply_to(m, "⚠️ Эми **теманы (аталышын)** жазыңыз!")
        return
    idx, ts = len(orders[cid]["files"]) + 1, int(time.time())
    if m.content_type == "photo":
        fi = bot.get_file(m.photo[-1].file_id)
        p = f"tmp/m_{cid}_{ts}_{idx}.jpg"
        with open(p, "wb") as f: f.write(bot.download_file(fi.file_path))
        orders[cid]["files"].append({"t": "p", "p": p})
    else:
        fi = bot.get_file(m.video.file_id)
        p = f"tmp/m_{cid}_{ts}_{idx}.mp4"
        with open(p, "wb") as f: f.write(bot.download_file(fi.file_path))
        orders[cid]["files"].append({"t": "v", "p": p})
    bot.reply_to(m, f"📥 {len(orders[cid]['files'])}-файл алынды! Дагы кошуңуз же **теманы** жазыңыз.")

@bot.message_handler(func=lambda m: True)
def on_txt(m):
    cid = m.chat.id
    o = orders.get(cid)
    if not o:
        bot.send_message(cid, "⚠️ /start басыңыз!")
        return
    opts = o["opts"]
    if opts["voice"] and o["voice_mode"] == "custom" and not o["custom_voice"]:
        bot.send_message(cid, "🎤 Адегенде үн билдирүү жөнөтүңүз!")
        return
    if not o["files"] and not (opts["voice"] and not opts["montage"] and not opts["sub"] and not opts["cover"]):
        bot.send_message(cid, "⚠️ Сүрөт же видео жөнөтүңүз (же /start басыңыз)!")
        return
    snap = {"plat": o["plat"], "dur": o["dur"], "opts": dict(opts), "voice_mode": o["voice_mode"], "custom_voice": o["custom_voice"], "files": list(o["files"])}
    init_order(cid)
    bot.send_message(cid, "⚙️ **Иш башталды!** ⏳ *15–35 сек күтүңүз...*", parse_mode="Markdown")
    threading.Thread(target=build_video, args=(cid, snap, m.text)).start()

@bot.callback_query_handler(func=lambda c: c.data == "rst")
def cb_rst(c):
    bot.answer_callback_query(c.id)
    start_cmd(c.message)

@app.route("/")
def index(): return "Kesme Multi-AI Studio Live!"

threading.Thread(target=lambda: app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080))), daemon=True).start()
try: bot.remove_webhook()
except Exception: pass
bot.infinity_polling(timeout=60, long_polling_timeout=30)
