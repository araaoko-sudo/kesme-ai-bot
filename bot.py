import os, shutil, subprocess, threading, asyncio, textwrap, json
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg
import edge_tts
from google import genai

TOKEN = os.environ.get("BOT_TOKEN", "")
GEMINI_KEY = os.environ.get("GEMINI_KEY", "")


bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
ai_client = genai.Client(api_key=GEMINI_KEY)
orders = {}
os.makedirs("tmp", exist_ok=True)

def reset(cid):
    p = f"tmp/{cid}"
    if os.path.exists(p): shutil.rmtree(p)
    os.makedirs(p, exist_ok=True)
    orders[cid] = {"plat": "Instagram Reels (9:16)", "dur": 15, "voice": "ru-RU-DmitryNeural", "files": []}

def generate_ai_script(topic, sec):
    prompt = (
        f"Сен кесипкөй Reels/TikTok сценаристсиң. Тема: '{topic}'. "
        f"Видеонун узактыгы: {sec} секунд. Текстти тема кайсы тилде болсо ошол тилде (кыргызча же орусча), "
        f"кыска, эмоциялуу, 3 бөлүккө бөлүп жаз (1-бөлүк: Кызыктыруучу башталыш, 2-бөлүк: Негизги мааниси, 3-бөлүк: Жыйынтык/Чакырык). "
        f"Жоопту ТАЗА JSON форматында гана бер: {{\"parts\": [\"1-сүйлөм\", \"2-сүйлөм\", \"3-сүйлөм\"]}}. Башка эч нерсе жазба."
    )
    try:
        resp = ai_client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        raw = resp.text.strip().replace("```json", "").replace("```", "").strip()
        data = json.loads(raw)
        return data.get("parts", [topic])
    except Exception:
        return [topic]

def generate_voiceover(full_text, voice_name, out_mp3):
    async def _tts():
        communicate = edge_tts.Communicate(full_text, voice_name)
        await communicate.save(out_mp3)
    asyncio.run(_tts())

def make_sub_png(text, w, h, out_png):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fs = int(w * 0.055)
    font = ImageFont.load_default()
    for fp in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
        if os.path.exists(fp):
            font = ImageFont.truetype(fp, fs)
            break
    lines = textwrap.wrap(text, width=22)[:3]
    lh = fs + 12
    sy = int(h * 0.72) - (len(lines) * lh) // 2
    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        tw = bb[2] - bb[0]
        x, y = (w - tw) // 2, sy + i * lh
        draw.rounded_rectangle([x - 16, y - 8, x + tw + 16, y + fs + 8], radius=14, fill=(0, 0, 0, 195))
        draw.text((x, y), ln, font=font, fill=(255, 220, 0, 255))
    img.save(out_png, "PNG")

def build_multi_ai_video(cid, snap, topic):
    fld = f"tmp/{cid}"
    out_mp4 = f"{fld}/ai_studio_master.mp4"
    w, h = (1280, 720) if "YouTube" in snap["plat"] else (720, 1280)
    try:
        script_parts = generate_ai_script(topic, snap["dur"])
        full_voice_text = " ".join(script_parts)

        voice_mp3 = f"{fld}/voice.mp3"
        generate_voiceover(full_voice_text, snap["voice"], voice_mp3)

        num_parts = len(script_parts)
        sec_per_part = max(2.0, round(snap["dur"] / num_parts, 2))
        rendered_clips = []

        for idx, part_text in enumerate(script_parts):
            media = snap["files"][idx % len(snap["files"])]
            raw_clip = f"{fld}/raw_{idx}.mp4"
            sub_clip = f"{fld}/sub_{idx}.mp4"
            sub_png = f"{fld}/png_{idx}.png"

            if media["t"] == "p":
                fr = int(sec_per_part * 30)
                vf = f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},zoompan=z='min(zoom+0.0018,1.18)':d={fr}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30,eq=contrast=1.08:saturation=1.2,format=yuv420p"
                cmd = [FFMPEG, "-y", "-loop", "1", "-t", str(sec_per_part), "-i", media["p"], "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", raw_clip]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},eq=contrast=1.08:saturation=1.2,fps=30,format=yuv420p"
                cmd = [FFMPEG, "-y", "-t", str(sec_per_part), "-i", media["p"], "-vf", vf, "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", raw_clip]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

            make_sub_png(part_text, w, h, sub_png)
            subprocess.run([FFMPEG, "-y", "-i", raw_clip, "-i", sub_png, "-filter_complex", "[0:v][1:v]overlay=0:0", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", sub_clip], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            rendered_clips.append(sub_clip)

        lst = f"{fld}/list.txt"
        with open(lst, "w") as f:
            for c in rendered_clips: f.write(f"file '{os.path.abspath(c)}'\n")

        silent_vid = f"{fld}/silent.mp4"
        subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", silent_vid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        subprocess.run([FFMPEG, "-y", "-i", silent_vid, "-i", voice_mp3, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", out_mp4], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        with open(out_mp4, "rb") as vf:
            mk = InlineKeyboardMarkup().add(InlineKeyboardButton("🔄 Жаңы AI видео жасоо", callback_data="rst"))
            bot.send_video(cid, vf, caption=f"🤖 **Мульти-AI Монтаж даяр!**\n\n📝 **AI Сценарий:**\n_{full_voice_text}_", reply_markup=mk, parse_mode="Markdown")
    except Exception as e:
        bot.send_message(cid, f"⚠️ Ката кетти: {e}\nКайра /start басыңыз.")
    finally:
        reset(cid)

@bot.message_handler(commands=["start"])
def start_cmd(m):
    reset(m.chat.id)
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(InlineKeyboardButton("🎵 TikTok (9:16)", callback_data="pl_TikTok (9:16)"), InlineKeyboardButton("📸 Instagram (9:16)", callback_data="pl_Instagram Reels (9:16)"), InlineKeyboardButton("▶️ YouTube (16:9)", callback_data="pl_YouTube Влог (16:9)"))
    bot.send_message(m.chat.id, "🤖 **Kesme Multi-AI Studio!**\n\n1️⃣ **Платформаны тандаңыз:** 👇", reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("pl_"))
def cb_plat(c):
    cid = c.message.chat.id
    if cid not in orders: reset(cid)
    orders[cid]["plat"] = c.data[3:]
    mk = InlineKeyboardMarkup(row_width=1)
    mk.add(
        InlineKeyboardButton("👨 Эркек диктор үнү", callback_data="vc_ru-RU-DmitryNeural"),
        InlineKeyboardButton("👩 Аял диктор үнү", callback_data="vc_ru-RU-SvetlanaNeural")
    )
    bot.answer_callback_query(c.id)
    bot.edit_message_text("2️⃣ **AI диктордун үнүн тандаңыз:** 👇", cid, c.message.message_id, reply_markup=mk, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("vc_"))
def cb_voice(c):
    cid = c.message.chat.id
    orders[cid]["voice"] = c.data[3:]
    bot.answer_callback_query(c.id)
    bot.edit_message_text("3️⃣ Эми **сүрөт же видеолорду** (1ден 6га чейин) жөнөтүңүз! 👇", cid, c.message.message_id, parse_mode="Markdown")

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
    bot.reply_to(m, f"📥 **{len(orders[cid]['files'])}-файл кабыл алынды!** Дагы кошуңуз же **видеонун темасын** жазыңыз (мисалы: *«Тоодогу эс алуу»* же *«Жаңы кроссовкалар жарнамасы»*):", parse_mode="Markdown")

@bot.message_handler(func=lambda m: True)
def on_txt(m):
    cid = m.chat.id
    o = orders.get(cid)
    if not o or not o["files"]:
        bot.send_message(cid, "⚠️ Адегенде **/start** басып, сүрөт же видео жөнөтүңүз!", parse_mode="Markdown")
        return
    snap = {"plat": o["plat"], "dur": o["dur"], "voice": o["voice"], "files": list(o["files"])}
    bot.send_message(cid, "🧠 **1-AI:** Сценарий жазып жатат...\n🎙 **2-AI:** Диктор үн кошуп жатат...\n🎬 **3-AI:** Видео монтаждалып жатат...\n\n⏳ *20–30 секунд күтө туруңуз...*", parse_mode="Markdown")
    threading.Thread(target=build_multi_ai_video, args=(cid, snap, m.text)).start()

@bot.callback_query_handler(func=lambda c: c.data == "rst")
def cb_rst(c):
    bot.answer_callback_query(c.id)
    start_cmd(c.message)

@app.route("/")
def index():
    return "Kesme Multi-AI Studio Live!"

def run_srv():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))

threading.Thread(target=run_srv).start()
bot.infinity_polling()
                
