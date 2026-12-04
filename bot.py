import os, shutil, subprocess, threading, textwrap
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

TOKEN = "9297510607:AAHd5MWb9GBIWGWLmOlmXLA3WmASgLIDfFc"
bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
orders = {}
os.makedirs("tmp", exist_ok=True)

def reset(cid):
    p = f"tmp/{cid}"
    if os.path.exists(p): shutil.rmtree(p)
    os.makedirs(p, exist_ok=True)
    orders[cid] = {"plat": "Instagram Reels (9:16)", "dur": 15, "sty": "Тренд", "files": [], "aud": None}

def has_audio(path):
    res = subprocess.run([FFMPEG, "-i", path], capture_output=True, text=True)
    return "Audio:" in res.stderr

def make_png(text, sty, w, h, out):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fs = int(w * 0.06) if "Обложка" in sty else int(w * 0.05)
    font = ImageFont.load_default()
    for fp in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
        if os.path.exists(fp):
            font = ImageFont.truetype(fp, fs)
            break
    lines = textwrap.wrap(text, width=20)[:4]
    lh = fs + 12
    sy = (h - len(lines) * lh) // 2 if "Обложка" in sty else int(h * 0.72)
    bg = (220, 38, 38, 220) if "Обложка" in sty else ((0, 92, 85, 220) if "Жарнама" in sty else (0, 0, 0, 185))
    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        tw = bb[2] - bb[0]
        x, y = (w - tw) // 2, sy + i * lh
        draw.rounded_rectangle([x - 14, y - 6, x + tw + 14, y + fs + 6], radius=12, fill=bg)
        draw.text((x, y), ln, font=font, fill=(255, 255, 255, 255))
    img.save(out, "PNG")

def render_vid(cid, snap, txt):
    fld = f"tmp/{cid}"
    out_mp4 = f"{fld}/final.mp4"
    w, h = (1280, 720) if "YouTube" in snap["plat"] else (720, 1280)
    sec = max(1.2, round(snap["dur"] / len(snap["files"]), 2))
    eq = ",eq=contrast=1.08:saturation=1.25" if "Тренд" in snap["sty"] else (",eq=contrast=1.12:saturation=0.9" if "Кино" in snap["sty"] else "")
    parts = []
    try:
        for i, it in enumerate(snap["files"]):
            pmp4 = f"{fld}/p_{i}.mp4"
            if it["t"] == "p":
                fr = int(sec * 30)
                vf = f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},zoompan=z='min(zoom+0.0015,1.15)':d={fr}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30{eq},format=yuv420p"
                cmd = [FFMPEG, "-y", "-loop", "1", "-t", str(sec), "-i", it["p"], "-f", "lavfi", "-t", str(sec), "-i", "anullsrc=r=44100:cl=stereo", "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-shortest", pmp4]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}{eq},fps=30,format=yuv420p"
                if has_audio(it["p"]):
                    cmd = [FFMPEG, "-y", "-t", str(sec), "-i", it["p"], "-vf", vf, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25", "-c:a", "aac", "-ar", "44100", "-ac", "2", pmp4]
                else:
                    cmd = [FFMPEG, "-y", "-t", str(sec), "-i", it["p"], "-f", "lavfi", "-t", str(sec), "-i", "anullsrc=r=44100:cl=stereo", "-vf", vf, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-shortest", pmp4]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            parts.append(pmp4)
        lst = f"{fld}/list.txt"
        with open(lst, "w") as f:
            for p in parts: f.write(f"file '{os.path.abspath(p)}'\n")
        mrg = f"{fld}/mrg.mp4"
        subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", mrg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        cur = mrg
        if snap["aud"] and os.path.exists(snap["aud"]):
            wm = f"{fld}/wm.mp4"
            subprocess.run([FFMPEG, "-y", "-i", cur, "-i", snap["aud"], "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", wm], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            cur = wm
        c_txt = txt.strip()
        if c_txt and c_txt != "-":
            png = f"{fld}/ov.png"
            make_png(c_txt, snap["sty"], w, h, png)
            ovf = "[0:v][1:v]overlay=0:0:enable='between(t,0,3)'" if "Обложка" in snap["sty"] else "[0:v][1:v]overlay=0:0"
            subprocess.run([FFMPEG, "-y", "-i", cur, "-i", png, "-filter_complex", ovf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", "-c:a", "copy", out_mp4], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        else:
            out_mp4 = cur
        with open(out_mp4, "rb") as vf:
            mk = InlineKeyboardMarkup().add(InlineKeyboardButton("🔄 Жаңы видео жасоо", callback_data="rst"))
            bot.send_video(cid, vf, caption=f"🎬 **Kesme AI Pro — Даяр!**\n📲 {snap['plat']} | ⏱ {snap['dur']} сек | 🎨 {snap['sty']}", reply_markup=mk, parse_mode="Markdown")
    except Exception as e:
        bot.send_message(cid, f"⚠️ Ката: {e}\nКайра /start басыңыз.")
    finally:
        reset(cid)

@bot.message_handler(commands=["start"])
def start_cmd(m):
    reset(m.chat.id)
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(InlineKeyboardButton("🎵 TikTok (9:16)", callback_data="pl_TikTok (9:16)"), InlineKeyboardButton("📸 Instagram (9:16)", callback_data="pl_Instagram Reels (9:16)"), InlineKeyboardButton("▶️ YouTube (16:9)", callback_data="pl_YouTube Влог (16:9)"), InlineKeyboardButton("📱 Статус (9:16)", callback_data="pl_Статус (9:16)"))
    bot.send_message(m.chat.id, "👋 **Kesme AI Pro Studio!**\n\n1️⃣ **Платформаны тандаңыз:** 👇", reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("pl_"))
def cb_plat(c):
    cid = c.message.chat.id
    if cid not in orders: reset(cid)
    orders[cid]["plat"] = c.data[3:]
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(InlineKeyboardButton("⚡ 10 сек", callback_data="du_10"), InlineKeyboardButton("🔥 15 сек", callback_data="du_15"), InlineKeyboardButton("🎬 30 сек", callback_data="du_30"), InlineKeyboardButton("🎞 60 сек", callback_data="du_60"))
    bot.answer_callback_query(c.id)
    bot.edit_message_text(f"✅ Платформа: **{orders[cid]['plat']}**\n\n2️⃣ **Узактыгын тандаңыз:** 👇", cid, c.message.message_id, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("du_"))
def cb_dur(c):
    cid = c.message.chat.id
    orders[cid]["dur"] = int(c.data[3:])
    mk = InlineKeyboardMarkup(row_width=1)
    mk.add(InlineKeyboardButton("🔥 Тренд / Динамикалуу", callback_data="st_Тренд / Динамикалуу"), InlineKeyboardButton("🖼 Обложка + Тема (Башында жазуу)", callback_data="st_Обложка + Тема"), InlineKeyboardButton("🎬 Кино / Атмосфералык", callback_data="st_Кино / Атмосфералык"), InlineKeyboardButton("📢 Жарнама / Сатуу", callback_data="st_Жарнама / Сатуу"))
    bot.answer_callback_query(c.id)
    bot.edit_message_text(f"✅ Узактыгы: **{orders[cid]['dur']} сек**\n\n3️⃣ **Монтаж стилин тандаңыз:** 👇", cid, c.message.message_id, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("st_"))
def cb_sty(c):
    cid = c.message.chat.id
    orders[cid]["sty"] = c.data[3:]
    bot.answer_callback_query(c.id)
    bot.edit_message_text(f"📋 **Тандалды:** {orders[cid]['plat']} | {orders[cid]['dur']} сек | {orders[cid]['sty']}\n\n4️⃣ Эми **сүрөт же видеолорду** (жана кааласаңыз **музыка MP3**) жөнөтүңүз! 👇", cid, c.message.message_id, parse_mode="Markdown")

@bot.message_handler(content_types=["photo", "video"])
def on_media(m):
    cid = m.chat.id
    if cid not in orders: reset(cid)
    idx = len(orders[cid]["files"]) + 1
    if m.content_type == "photo":
        fi = bot.get_file(m.photo[-1].file_id)
        p = f"tmp/{cid}/i_{idx}.jpg"
        with open(p, "wb") as f: f.write(bot.download_file(fi.file_path))
        orders[cid]["files"].append({"t": "p", "p": p})
    else:
        fi = bot.get_file(m.video.file_id)
        p = f"tmp/{cid}/v_{idx}.mp4"
        with open(p, "wb") as f: f.write(bot.download_file(fi.file_path))
        orders[cid]["files"].append({"t": "v", "p": p})
    bot.reply_to(m, f"📥 **{len(orders[cid]['files'])}-файл кабыл алынды!** Дагы кошуңуз же видеого жазыла турган **текстти** жөнөтүңүз (текст керек эмес болсо `-` деп жазыңыз):", parse_mode="Markdown")

@bot.message_handler(content_types=["audio", "voice"])
def on_audio(m):
    cid = m.chat.id
    if cid not in orders: reset(cid)
    fid = m.audio.file_id if m.content_type == "audio" else m.voice.file_id
    p = f"tmp/{cid}/bg.mp3"
    with open(p, "wb") as f: f.write(bot.download_file(bot.get_file(fid).file_path))
    orders[cid]["aud"] = p
    bot.reply_to(m, "🎵 **Музыка кабыл алынды!** Эми видеого жазыла турган текстти жөнөтүңүз (же `-` деп жазыңыз):", parse_mode="Markdown")

@bot.message_handler(func=lambda m: True)
def on_txt(m):
    cid = m.chat.id
    o = orders.get(cid)
    if not o or not o["files"]:
        bot.send_message(cid, "⚠️ Адегенде **/start** басып, сүрөт же видео жөнөтүңүз!", parse_mode="Markdown")
        return
    snap = {"plat": o["plat"], "dur": o["dur"], "sty": o["sty"], "files": list(o["files"]), "aud": o["aud"]}
    bot.send_message(cid, f"🚀 **Монтаж башталды!** ({snap['dur']} сек, {snap['sty']})\n⏳ *15–25 секунд күтө туруңуз...*", parse_mode="Markdown")
    threading.Thread(target=render_vid, args=(cid, snap, m.text)).start()

@bot.callback_query_handler(func=lambda c: c.data == "rst")
def cb_rst(c):
    bot.answer_callback_query(c.id)
    start_cmd(c.message)

@app.route("/")
def index():
    return "Kesme AI Pro Studio Live!"

def run_srv():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))

threading.Thread(target=run_srv).start()
bot.infinity_polling()
