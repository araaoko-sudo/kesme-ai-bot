import os, re, time, shutil, subprocess, threading, asyncio, textwrap, json
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from PIL import Image, ImageDraw, ImageFont, ImageOps
import imageio_ffmpeg
import edge_tts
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
    orders[cid] = {
        "plat": "Instagram Reels (9:16)",
        "dur": 15,
        "opts": {"voice": True, "sub": True, "montage": True, "cover": True},
        "voice_mode": "ru-RU-DmitryNeural",  # же "ru-RU-SvetlanaNeural", же "custom"
        "custom_voice": None,
        "files": [],
    }


def get_font(size):
    for fp in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ]:
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def clean_text_for_tts(text):
    text = re.sub(r"[*_`#<>&\[\]{}|\\~]", " ", text)
    text = re.sub(r"[^\w\s.,!?;:\-–—'\"«»()]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if text else "Видео даяр"


def get_audio_duration(audio_path):
    res = subprocess.run([FFMPEG, "-i", audio_path], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
    if m:
        h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
        return h * 3600 + mn * 60 + s
    return 15.0


def generate_ai_script(topic, sec):
    clean_topic = clean_text_for_tts(topic)
    if not ai_client:
        return [clean_topic]
    prompt = (
        f"Сен кесипкөй Reels/TikTok сценаристсиң. Тема: '{clean_topic}'. "
        f"Видеонун узактыгы: {sec} секунд. Текстти тема кайсы тилде болсо ошол тилде (кыргызча же орусча), "
        f"кыска, эмоциялуу, 3 бөлүккө бөлүп жаз. Эмодзи (смайлик) колдонбо, таза текст гана жаз. "
        f"Жоопту ТАЗА JSON форматында гана бер: {{\"parts\": [\"1-сүйлөм\", \"2-сүйлөм\", \"3-сүйлөм\"]}}."
    )
    try:
        resp = ai_client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        raw = resp.text.strip().replace("```json", "").replace("```", "").strip()
        data = json.loads(raw)
        parts = [clean_text_for_tts(p) for p in data.get("parts", []) if str(p).strip()]
        return parts if parts else [clean_topic]
    except Exception:
        return [clean_topic]


def generate_voiceover(full_text, voice_name, out_mp3):
    clean_text = clean_text_for_tts(full_text)
    voices_to_try = [voice_name]
    for fb in ["ru-RU-SvetlanaNeural", "ru-RU-DmitryNeural"]:
        if fb not in voices_to_try:
            voices_to_try.append(fb)

    last_err = None
    for v in voices_to_try:
        for _ in range(2):
            try:
                async def _tts(target_voice=v):
                    communicate = edge_tts.Communicate(clean_text, target_voice)
                    await communicate.save(out_mp3)
                asyncio.run(_tts())
                if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 0:
                    return
            except Exception as e:
                last_err = e
                time.sleep(1.5)

    try:
        from gtts import gTTS
        tts = gTTS(text=clean_text, lang="ru")
        tts.save(out_mp3)
        if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 0:
            return
    except Exception as g_err:
        raise RuntimeError(f"Үн кошууда ката кетти (Edge-TTS: {last_err}; gTTS: {g_err})")


def make_sub_png(text, w, h, out_png):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fs = int(w * 0.055)
    font = get_font(fs)
    lines = textwrap.wrap(text, width=22)[:3]
    lh = fs + 14
    sy = int(h * 0.72) - (len(lines) * lh) // 2
    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        tw = bb[2] - bb[0]
        x, y = (w - tw) // 2, sy + i * lh
        draw.rounded_rectangle([x - 18, y - 8, x + tw + 18, y + fs + 10], radius=14, fill=(0, 0, 0, 195))
        draw.text((x, y), ln, font=font, fill=(255, 220, 0, 255))
    img.save(out_png, "PNG")


def make_cover_jpg(media, title, w, h, job_dir):
    cover_out = f"{job_dir}/cover.jpg"
    if media["t"] == "p":
        base = Image.open(media["p"]).convert("RGB")
    else:
        frame_p = f"{job_dir}/frame.jpg"
        subprocess.run([FFMPEG, "-y", "-ss", "0.5", "-i", media["p"], "-vframes", "1", frame_p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(frame_p):
            subprocess.run([FFMPEG, "-y", "-i", media["p"], "-vframes", "1", frame_p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        base = Image.open(frame_p).convert("RGB")

    resample = getattr(Image, "Resampling", Image).LANCZOS
    base = ImageOps.fit(base, (w, h), method=resample).convert("RGBA")

    # Төмөнкү бөлүгүн караңгылатуу (градиент)
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    start_y = int(h * 0.30)
    for y in range(start_y, h):
        alpha = int(225 * ((y - start_y) / max(1, h - start_y)))
        gd.line([(0, y), (w, y)], fill=(0, 0, 0, alpha))
    img = Image.alpha_composite(base, grad)

    draw = ImageDraw.Draw(img)
    fs = int(w * 0.082)
    font = get_font(fs)
    clean_title = clean_text_for_tts(title).upper()
    lines = textwrap.wrap(clean_title, width=15)[:3]
    lh = fs + 18
    sy = int(h * 0.65) - (len(lines) * lh) // 2

    # Жогорку акцент сызыкчасы
    bar_w = int(w * 0.25)
    draw.rounded_rectangle([(w - bar_w) // 2, sy - 28, (w + bar_w) // 2, sy - 18], radius=5, fill=(255, 210, 0, 255))

    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        tw = bb[2] - bb[0]
        x, y = (w - tw) // 2, sy + i * lh
        draw.text((x + 4, y + 4), ln, font=font, fill=(0, 0, 0, 230))
        color = (255, 220, 0, 255) if i == 0 else (255, 255, 255, 255)
        draw.text((x, y), ln, font=font, fill=color)

    img.convert("RGB").save(cover_out, "JPEG", quality=95)
    return cover_out


def build_multi_ai_video(cid, snap, topic):
    job_dir = f"tmp/job_{cid}_{int(time.time())}"
    os.makedirs(job_dir, exist_ok=True)
    opts = snap["opts"]
    w, h = (1280, 720) if "YouTube" in snap["plat"] else (720, 1280)

    try:
        # 1. Эгер жалаң гана Үн (Диктор) тандалып, медиа жүктөлбөсө -> MP3 гана жөнөтүү
        if not snap["files"] and opts["voice"] and not opts["montage"] and not opts["cover"]:
            script_parts = generate_ai_script(topic, snap["dur"])
            full_text = " ".join(script_parts)
            voice_mp3 = f"{job_dir}/voice.mp3"
            generate_voiceover(full_text, snap["voice_mode"], voice_mp3)
            with open(voice_mp3, "rb") as af:
                bot.send_audio(cid, af, caption=f"🎙 AI Диктор даяр!\n\n📝 Текст:\n{full_text}")
            return

        # 2. Обложка жасоо (тандалган болсо)
        cover_path = None
        if opts["cover"] and snap["files"]:
            cover_path = make_cover_jpg(snap["files"][0], topic, w, h, job_dir)
            with open(cover_path, "rb") as cf:
                bot.send_photo(cid, cf, caption=f"🖼 Обложка даяр!\n📌 Аталышы: {topic}")
            # Эгер жалаң гана Обложка тандалса, ушул жерден бүтүрөбүз
            if not opts["montage"] and not opts["voice"] and not opts["sub"]:
                mk = InlineKeyboardMarkup().add(InlineKeyboardButton("🔄 Жаңы долбоор", callback_data="rst"))
                bot.send_message(cid, "✅ Тапшырма ийгиликтүү аткарылды!", reply_markup=mk)
                return

        # 3. Сценарий жана Үн даярдоо
        script_parts = generate_ai_script(topic, snap["dur"]) if (opts["voice"] or opts["sub"]) else [clean_text_for_tts(topic)]
        full_voice_text = " ".join(script_parts)

        audio_path = None
        total_dur = float(snap["dur"])

        if opts["voice"]:
            if snap["voice_mode"] == "custom" and snap["custom_voice"]:
                audio_path = snap["custom_voice"]
            else:
                audio_path = f"{job_dir}/voice.mp3"
                generate_voiceover(full_voice_text, snap["voice_mode"], audio_path)
            aud_dur = get_audio_duration(audio_path)
            total_dur = max(6.0, round(aud_dur + 0.5, 2))

        # 4. Видео монтаж
        num_clips = len(script_parts) if opts["sub"] else len(snap["files"])
        num_clips = max(1, num_clips)
        sec_per_part = max(2.0, round(total_dur / num_clips, 2))
        rendered_clips = []

        for idx in range(num_clips):
            media = snap["files"][idx % len(snap["files"])]
            raw_clip = f"{job_dir}/raw_{idx}.mp4"
            final_clip = f"{job_dir}/clip_{idx}.mp4"

            fade_st = max(0.2, round(sec_per_part - 0.35, 2))
            if opts["montage"]:
                fade_fx = f",fade=t=in:st=0:d=0.35,fade=t=out:st={fade_st}:d=0.35"
                color_fx = ",eq=contrast=1.08:saturation=1.2"
            else:
                fade_fx = ""
                color_fx = ""

            if media["t"] == "p":
                if opts["montage"]:
                    fr = int(sec_per_part * 30) + 10
                    vf = (
                        f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},"
                        f"zoompan=z='min(zoom+0.0018,1.16)':d={fr}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30"
                        f"{color_fx}{fade_fx},setsar=1,format=yuv420p"
                    )
                else:
                    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=30,setsar=1,format=yuv420p"
                cmd = [FFMPEG, "-y", "-loop", "1", "-t", str(sec_per_part), "-i", media["p"], "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", raw_clip]
            else:
                vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}{color_fx}{fade_fx},fps=30,setsar=1,format=yuv420p"
                cmd = [FFMPEG, "-y", "-stream_loop", "-1", "-i", media["p"], "-t", str(sec_per_part), "-vf", vf, "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", raw_clip]

            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

            if opts["sub"]:
                part_text = script_parts[idx % len(script_parts)]
                sub_png = f"{job_dir}/png_{idx}.png"
                make_sub_png(part_text, w, h, sub_png)
                subprocess.run(
                    [FFMPEG, "-y", "-i", raw_clip, "-i", sub_png, "-filter_complex", "[0:v][1:v]overlay=0:0", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", final_clip],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
                )
            else:
                final_clip = raw_clip

            rendered_clips.append(final_clip)

        lst = f"{job_dir}/list.txt"
        with open(lst, "w") as f:
            for c in rendered_clips:
                f.write(f"file '{os.path.abspath(c)}'\n")

        silent_vid = f"{job_dir}/silent.mp4"
        subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", silent_vid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        out_mp4 = f"{job_dir}/studio_master.mp4"
        if audio_path:
            subprocess.run(
                [FFMPEG, "-y", "-i", silent_vid, "-i", audio_path, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", out_mp4],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
            )
        else:
            out_mp4 = silent_vid

        # Тандалган кызматтардын тизмеси
        done_tags = []
        if opts["montage"]: done_tags.append("🎬 Про-Монтаж")
        if opts["voice"]: done_tags.append("🎙 Үн коштоо")
        if opts["sub"]: done_tags.append("📝 Субтитр")
        if opts["cover"]: done_tags.append("🖼 Обложка")

        cap = f"🤖 Видео даяр!\n🛠 Кызматтар: {', '.join(done_tags)}"
        if opts["voice"] or opts["sub"]:
            cap += f"\n\n📝 Текст:\n{full_voice_text}"

        with open(out_mp4, "rb") as vf:
            mk = InlineKeyboardMarkup().add(InlineKeyboardButton("🔄 Жаңы долбоор баштоо", callback_data="rst"))
            bot.send_video(cid, vf, caption=cap[:1000], reply_markup=mk)

    except Exception as e:
        bot.send_message(cid, f"⚠️ Ката кетти: {e}\nКайра /start басыңыз.")
    finally:
        # Убактылуу файлдарды тазалоо
        shutil.rmtree(job_dir, ignore_errors=True)
        for f_item in snap.get("files", []):
            if os.path.exists(f_item["p"]):
                try: os.remove(f_item["p"])
                except Exception: pass
        if snap.get("custom_voice") and os.path.exists(snap["custom_voice"]):
            try: os.remove(snap["custom_voice"])
            except Exception: pass


def build_options_kb(opts):
    def mark(k): return "✅" if opts[k] else "❌"
    mk = InlineKeyboardMarkup(row_width=1)
    mk.add(
        InlineKeyboardButton(f"{mark('voice')} 🎙 Үн коштоо (Диктор)", callback_data="tg_voice"),
        InlineKeyboardButton(f"{mark('sub')} 📝 Авто-Субтитр (Текст)", callback_data="tg_sub"),
        InlineKeyboardButton(f"{mark('montage')} 🎬 Про-Монтаж (Эффект + Өтүү)", callback_data="tg_montage"),
        InlineKeyboardButton(f"{mark('cover')} 🖼 Обложка (Cover жасоо)", callback_data="tg_cover"),
        InlineKeyboardButton("🔥 Төртөөнү тең тандоо", callback_data="tg_all"),
        InlineKeyboardButton("➡️ Улантуу (Даяр)", callback_data="tg_done"),
    )
    return mk


@bot.message_handler(commands=["start"])
def start_cmd(m):
    init_order(m.chat.id)
    mk = InlineKeyboardMarkup(row_width=2)
    mk.add(
        InlineKeyboardButton("🎵 TikTok (9:16)", callback_data="pl_TikTok (9:16)"),
        InlineKeyboardButton("📸 Instagram (9:16)", callback_data="pl_Instagram Reels (9:16)"),
        InlineKeyboardButton("▶️ YouTube (16:9)", callback_data="pl_YouTube Влог (16:9)"),
    )
    bot.send_message(m.chat.id, "🤖 **Kesme Multi-AI Studio!**\n\n1️⃣ **Платформаны тандаңыз:** 👇", reply_markup=mk, parse_mode="Markdown")


@bot.callback_query_handler(func=lambda c: c.data.startswith("pl_"))
def cb_plat(c):
    cid = c.message.chat.id
    if cid not in orders: init_order(cid)
    orders[cid]["plat"] = c.data[3:]
    bot.answer_callback_query(c.id)
    bot.edit_message_text(
        "2️⃣ **Кайсы кызматтар керек? Өзүңүз тандаңыз:**\n*(Каалаган 1, 2, 3 же 4өөнү тең жандырып-өчүрө аласыз)* 👇",
        cid, c.message.message_id, reply_markup=build_options_kb(orders[cid]["opts"]), parse_mode="Markdown"
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("tg_"))
def cb_toggle(c):
    cid = c.message.chat.id
    if cid not in orders: init_order(cid)
    opts = orders[cid]["opts"]
    act = c.data[3:]

    if act == "all":
        for k in opts: opts[k] = True
        bot.answer_callback_query(c.id, "Төртөө тең тандалды!")
        bot.edit_message_reply_markup(cid, c.message.message_id, reply_markup=build_options_kb(opts))
    elif act == "done":
        if not any(opts.values()):
            bot.answer_callback_query(c.id, "⚠️ Кеминде 1 кызматты тандаңыз!", show_alert=True)
            return
        bot.answer_callback_query(c.id)
        if opts["voice"]:
            mk = InlineKeyboardMarkup(row_width=1)
            mk.add(
                InlineKeyboardButton("👨 AI Эркек диктор", callback_data="vc_ru-RU-DmitryNeural"),
                InlineKeyboardButton("👩 AI Аял диктор", callback_data="vc_ru-RU-SvetlanaNeural"),
                InlineKeyboardButton("🎤 Өз үнүмдү кошом (Диктофон)", callback_data="vc_custom"),
            )
            bot.edit_message_text("3️⃣ **Үн коштоо түрүн тандаңыз:** 👇", cid, c.message.message_id, reply_markup=mk, parse_mode="Markdown")
        else:
            bot.edit_message_text("3️⃣ Эми **сүрөт же видеолорду** (1ден 8ге чейин) жөнөтүңүз! 👇", cid, c.message.message_id, parse_mode="Markdown")
    else:
        opts[act] = not opts[act]
        bot.answer_callback_query(c.id)
        bot.edit_message_reply_markup(cid, c.message.message_id, reply_markup=build_options_kb(opts))


@bot.callback_query_handler(func=lambda c: c.data.startswith("vc_"))
def cb_voice(c):
    cid = c.message.chat.id
    if cid not in orders: init_order(cid)
    mode = c.data[3:]
    orders[cid]["voice_mode"] = mode
    bot.answer_callback_query(c.id)
    if mode == "custom":
        bot.edit_message_text(
            "3️⃣ Адегенде **🎤 үн билдирүү (голосовое)** жөнөтүңүз, анан **сүрөт/видеолорду** (1–8 даана) жибериңиз! 👇",
            cid, c.message.message_id, parse_mode="Markdown"
        )
    else:
        bot.edit_message_text("3️⃣ Эми **сүрөт же видеолорду** (1ден 8ге чейин) жөнөтүңүз! 👇", cid, c.message.message_id, parse_mode="Markdown")


@bot.message_handler(content_types=["voice", "audio"])
def on_voice_msg(m):
    cid = m.chat.id
    if cid not in orders: init_order(cid)
    fobj = m.voice if m.content_type == "voice" else m.audio
    fi = bot.get_file(fobj.file_id)
    p = f"tmp/cv_{cid}_{int(time.time())}.ogg"
    with open(p, "wb") as f:
        f.write(bot.download_file(fi.file_path))
    orders[cid]["custom_voice"] = p
    orders[cid]["voice_mode"] = "custom"
    orders[cid]["opts"]["voice"] = True
    bot.reply_to(m, "🎤 **Сиздин үнүңүз кабыл алынды!** Эми сүрөт/видео жөнөтүңүз же даяр болсо **темасын (аталышын)** жазыңыз:", parse_mode="Markdown")


@bot.message_handler(content_types=["photo", "video"])
def on_media(m):
    cid = m.chat.id
    if cid not in orders: init_order(cid)
    if len(orders[cid]["files"]) >= 8:
        bot.reply_to(m, "⚠️ Эң көп дегенде 8 файл жүктөй аласыз. Эми **теманы (аталышын)** жазыңыз!")
        return
    idx = len(orders[cid]["files"]) + 1
    ts = int(time.time())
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
    bot.reply_to(m, f"📥 **{len(orders[cid]['files'])}-файл кабыл алынды!** Дагы кошуңуз же **темасын (аталышын)** жазыңыз (мисалы: *«Тоодогу эс алуу»*):", parse_mode="Markdown")


@bot.message_handler(func=lambda m: True)
def on_txt(m):
    cid = m.chat.id
    o = orders.get(cid)
    if not o:
        bot.send_message(cid, "⚠️ Адегенде **/start** басыңыз!", parse_mode="Markdown")
        return

    opts = o["opts"]
    if opts["voice"] and o["voice_mode"] == "custom" and not o["custom_voice"]:
        bot.send_message(cid, "🎤 Сиз «Өз үнүм» тандадыңыз — адегенде **үн билдирүү (голосовое)** жөнөтүңүз!", parse_mode="Markdown")
        return

    only_voice = opts["voice"] and not opts["montage"] and not opts["sub"] and not opts["cover"]
    if not o["files"] and not only_voice:
        bot.send_message(cid, "⚠️ Адегенде сүрөт же видео жөнөтүңүз (же **/start** басыңыз)!", parse_mode="Markdown")
        return

    snap = {
        "plat": o["plat"],
        "dur": o["dur"],
        "opts": dict(o["opts"]),
        "voice_mode": o["voice_mode"],
        "custom_voice": o["custom_voice"],
                 
