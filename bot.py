import os
import shutil
import subprocess
import threading
import textwrap
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

TOKEN = "9297510607:AAHd5MWb9GBIWGWLmOlmXLA3WmASgLIDfFc"

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()

user_orders = {}
TEMP_DIR = "temp_media"
os.makedirs(TEMP_DIR, exist_ok=True)

def get_user_folder(chat_id):
    folder = os.path.join(TEMP_DIR, str(chat_id))
    os.makedirs(folder, exist_ok=True)
    return folder

def reset_order(chat_id):
    folder = os.path.join(TEMP_DIR, str(chat_id))
    if os.path.exists(folder):
        shutil.rmtree(folder)
    user_orders[chat_id] = {
        "platform": "Instagram Reels (9:16)",
        "duration": 15,
        "style": "Тренд / Динамикалуу",
        "files": [],
        "audio": None
    }

# Субтитр жана Обложка дизайнын жасоо:
def create_overlay(text, style, width, height, output_png):
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_size = int(width * 0.062) if "Обложка" in style else int(width * 0.052)
    font = None
    for font_path in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
    ]:
        if os.path.exists(font_path):
            font = ImageFont.truetype(font_path, font_size)
            break
    if font is None:
        font = ImageFont.load_default()

    wrapped_lines = textwrap.wrap(text, width=20)[:4]
    line_height = font_size + 14
    total_h = len(wrapped_lines) * line_height

    if "Обложка" in style:
        start_y = (height - total_h) // 2
        bg_color = (220, 38, 38, 220)  # Кызыл-тренд обложка
    elif "Жарнама" in style:
        start_y = int(height * 0.70) - (total_h // 2)
        bg_color = (0, 92, 85, 220)    # Жашыл-бизнес фону
    else:
        start_y = int(height * 0.74) - (total_h // 2)
        bg_color = (0, 0, 0, 185)      # Кара-классикалык фон

    for i, line in enumerate(wrapped_lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        text_w = bbox[2] - bbox[0]
        x = (width - text_w) // 2
        y = start_y + i * line_height

        pad = 16
        draw.rounded_rectangle(
            [x - pad, y - 8, x + text_w + pad, y + font_size + 8],
            radius=14,
            fill=bg_color
        )
        draw.text((x, y), line, font=font, fill=(255, 255, 255, 255))

    img.save(output_png, "PNG")

# Профессионалдык монтаж кыймылдаткычы (Zoom-in, Музыка, Түс коррекция, Субтитр):
def process_video_task(chat_id, order_snapshot, user_text):
    folder = get_user_folder(chat_id)
    output_path = os.path.join(folder, "kesme_pro_final.mp4")

    platform = order_snapshot["platform"]
    total_sec = order_snapshot["duration"]
    style = order_snapshot["style"]
    file_list = order_snapshot["files"]
    audio_path = order_snapshot["audio"]

    if "YouTube" in platform:
        w, h = 1280, 720
    else:
        w, h = 720, 1280

    num_files = len(file_list)
    per_clip_sec = round(total_sec / num_files, 2)
    if per_clip_sec < 1.2:
        per_clip_sec = 1.2

    # Стилге жараша түс коррекциясы:
    color_effect = ""
    if "Тренд" in style:
        color_effect = ",eq=contrast=1.08:saturation=1.25"
    elif "Кино" in style:
        color_effect = ",eq=contrast=1.12:saturation=0.90:brightness=-0.03"
    elif "Жарнама" in style:
        color_effect = ",eq=contrast=1.06:saturation=1.15:brightness=0.02"

    processed_parts = []

    try:
        for idx, item in enumerate(file_list):
            part_mp4 = os.path.join(folder, f"part_{idx}.mp4")

            if item["type"] == "photo":
                # Сүрөттөргө жандуу Zoom-in (жакындатуу) кыймылын кошуу:
                frames = int(per_clip_sec * 30)
                vf_filter = (
                    f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,"
                    f"crop={w*2}:{h*2},"
                    f"zoompan=z='min(zoom+0.0015,1.15)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30"
                    f"{color_effect},format=yuv420p"
                )
                cmd = [
                    FFMPEG_EXE, "-y", "-loop", "1", "-t", str(per_clip_sec),
                    "-i", item["path"],
                    "-f", "lavfi", "-t", str(per_clip_sec), "-i", "anullsrc=r=44100:cl=stereo",
                    "-vf", vf_filter,
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25",
                    "-c:a", "aac", "-shortest", part_mp4
                ]
            else:
                vf_filter = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}{color_effect},fps=30,format=yuv420p"
                cmd = [
                    FFMPEG_EXE, "-y", "-t", str(per_clip_sec),
                    "-i", item["path"],
                    "-f", "lavfi", "-t", str(per_clip_sec), "-i", "anullsrc=r=44100:cl=stereo",
                    "-vf", vf_filter,
                    "-map", "0:v:0", "-map", "0:a?:0", "-map", "1:a:0",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25",
                    "-c:a", "aac", "-shortest", part_mp4
                ]

            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            processed_parts.append(part_mp4)

        concat_txt = os.path.join(folder, "concat_list.txt")
        with open(concat_txt, "w") as f:
            for p in processed_parts:
                f.write(f"file '{os.path.abspath(p)}'\n")

        merged_mp4 = os.path.join(folder, "merged.mp4")
        subprocess.run([
            FFMPEG_EXE, "-y", "-f", "concat", "-safe", "0",
            "-i", concat_txt, "-c", "copy", merged_mp4
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        # Эгер кардар музыка жөнөткөн болсо, аны кошуу:
        current_video = merged_mp4
        if audio_path and os.path.exists(audio_path):
            with_music_mp4 = os.path.join(folder, "with_music.mp4")
            subprocess.run([
                FFMPEG_EXE, "-y", "-i", current_video, "-i", audio_path,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-shortest", with_music_mp4
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            current_video = with_music_mp4

        # Текст же Обложка кошуу:
        clean_text = user_text.strip()
        if clean_text and clean_text != "-":
            sub_png = os.path.join(folder, "overlay.png")
            create_overlay(clean_text, style, w, h, sub_png)
            if "Обложка" in style:
                overlay_filter = "[0:v][1:v]overlay=0:0:enable='between(t,0,3)'"
            else:
                overlay_filter = "[0:v][1:v]overlay=0:0"

            subprocess.run([
                FFMPEG_EXE, "-y", "-i", current_video, "-i", sub_png,
                "-filter_complex", overlay_filter,
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24",
                "-c:a", "copy", output_path
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        else:
            output_path = current_video

        music_status = "✅ Кошулду" if audio_path else "Түп нуска"
        with open(output_path, "rb") as video_file:
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton("🔄 Жаңы видео жасоо", callback_data="restart"))
            bot.send_video(
                chat_id,
                video_file,
                caption=(
                    f"🎬 **Kesme AI Pro Studio — Видео даяр!**\n\n"
                    f"📲 **Платформа:** {platform}\n"
                    f"⏱ **Узактыгы:** {total_sec} секунд\n"
                    f"🎨 **Стиль:** {style}\n"
                    f"🎵 **Музыка:** {music_status}\n"
                    f"💬 **Текст:** {clean_text}"
                ),
                reply_markup=markup,
                parse_mode="Markdown"
            )

    except Exception as e:
        bot.send_message(chat_id, f"⚠️ Ката кетти: {str(e)}\nКайра /start басып көрүңүз.")
    finally:
        reset_order(chat_id)

# 1-КАДАМ: Платформаны тандоо
@bot.message_handler(commands=['start'])
def send_welcome(message):
    reset_order(message.chat.id)
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("🎵 TikTok (9:16)", callback_data="plat_TikTok (9:16)"),
        InlineKeyboardButton("📸 Instagram Reels (9:16)", callback_data="plat_Instagram Reels (9:16)"),
        InlineKeyboardButton("▶️ YouTube Влог (16:9)", callback_data="plat_YouTube Влог (16:9)"),
        InlineKeyboardButton("📱 Статус / Shorts (9:16)", callback_data="plat_Статус / Shorts (9:16)")
    )

    bot.send_message(
        message.chat.id,
        "👋 **Салам! Kesme AI Pro Studio ботуна кош келиңиз!**\n\n"
        "1️⃣ **Видео кайсы социалдык тармак үчүн даярдалат?** Тандаңыз 👇",
        reply_markup=markup,
        parse_mode="Markdown"
    )

# 2-КАДАМ: Узактыгын тандоо
@bot.callback_query_handler(func=lambda call: call.data.startswith("plat_"))
def choose_platform(call):
    chat_id = call.message.chat.id
    if chat_id not in user_orders:
        reset_order(chat_id)

    chosen_plat = call.data.replace("plat_", "")
    user_orders[chat_id]["platform"] = chosen_plat

    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("⚡ 10 секунд (Кыска)", callback_data="dur_10"),
        InlineKeyboardButton("🔥 15 секунд (Тренд)", callback_data="dur_15"),
        InlineKeyboardButton("🎬 30 секунд (Орточо)", callback_data="dur_30"),
        InlineKeyboardButton("🎞 60 секунд (Толук)", callback_data="dur_60")
    )

    bot.answer_callback_query(call.id)
    bot.edit_message_text(
        chat_id=chat_id,
    
