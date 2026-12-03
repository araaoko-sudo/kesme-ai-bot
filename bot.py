import os
import shutil
import threading
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from moviepy.editor import VideoFileClip, ImageClip, concatenate_videoclips

TOKEN = "9297510607:AAHd5MWb9GBIWGWLmOlmXLA3WmASgLIDfFc"

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

# Колдонуучулардын файлдарын жана заказдарын сактоо:
user_orders = {}
TEMP_DIR = "temp_media"
os.makedirs(TEMP_DIR, exist_ok=True)

def get_user_folder(chat_id):
    folder = os.path.join(TEMP_DIR, str(chat_id))
    os.makedirs(folder, exist_ok=True)
    return folder

def clear_user_data(chat_id):
    folder = os.path.join(TEMP_DIR, str(chat_id))
    if os.path.exists(folder):
        shutil.rmtree(folder)
    user_orders[chat_id] = {"format": "Reels Тренд (9:16)", "files": []}

# Форматка жараша өлчөмдү тууралоо (9:16, 1:1, 16:9):
def fit_to_format(clip, fmt):
    if "9:16" in fmt:
        target_w, target_h = 720, 1280
    elif "1:1" in fmt:
        target_w, target_h = 720, 720
    else:
        target_w, target_h = 1280, 720

    # Экранга толтуруп кесүү (Crop):
    clip_ratio = clip.w / clip.h
    target_ratio = target_w / target_h

    if clip_ratio > target_ratio:
        clip = clip.resize(height=target_h)
    else:
        clip = clip.resize(width=target_w)

    clip = clip.crop(
        x_center=clip.w / 2,
        y_center=clip.h / 2,
        width=target_w,
        height=target_h
    )
    return clip

# Видеону монтаждап жөнөтүүчү негизги функция:
def process_video_task(chat_id, fmt, file_list, prompt_text):
    output_path = os.path.join(get_user_folder(chat_id), "kesme_ai_result.mp4")
    clips = []
    try:
        for item in file_list:
            if item["type"] == "photo":
                # Ар бир сүрөт 2.5 секунд көрүнөт:
                clip = ImageClip(item["path"]).set_duration(2.5)
                clip = fit_to_format(clip, fmt)
                clips.append(clip)
            elif item["type"] == "video":
                clip = VideoFileClip(item["path"])
                # Видео 5 секунддан узун болсо, эң кызыктуу 5 секундун кесип алат:
                if clip.duration > 5:
                    clip = clip.subclip(0, 5)
                clip = fit_to_format(clip, fmt)
                clips.append(clip)

        if not clips:
            bot.send_message(chat_id, "❌ Монтаж үчүн файл табылган жок.")
            return

        final_video = concatenate_videoclips(clips, method="compose")
        final_video.write_videofile(
            output_path,
            fps=24,
            codec="libx264",
            audio_codec="aac",
            preset="ultrafast",
            logger=None
        )

        # Колдонуучуга даяр видеону жөнөтүү:
        with open(output_path, "rb") as video_file:
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton("🔄 Жаңы монтаж баштоо", callback_data="restart"))
            bot.send_video(
                chat_id,
                video_file,
                caption=f"✨ **Сиздин видеоңуз даяр!**\n📐 Формат: {fmt}\n🤖 Буйрук: {prompt_text}",
                reply_markup=markup,
                parse_mode="Markdown"
            )

        # Эс тутумду бошотуу үчүн клиптерди жабуу:
        final_video.close()
        for c in clips:
            c.close()

    except Exception as e:
        bot.send_message(chat_id, f"⚠️ Монтаж учурунда ката кетти: {str(e)}")
    finally:
        clear_user_data(chat_id)

# 1. /start буйругу:
@bot.message_handler(commands=['start'])
def send_welcome(message):
    clear_user_data(message.chat.id)
    markup = InlineKeyboardMarkup(row_width=2)
    btn1 = InlineKeyboardButton("📱 Reels Тренд (9:16)", callback_data="fmt_Reels Тренд (9:16)")
    btn2 = InlineKeyboardButton("📢 Жарнама (1:1)", callback_data="fmt_Жарнама (1:1)")
    btn3 = InlineKeyboardButton("▶️ YouTube Влог (16:9)", callback_data="fmt_YouTube Влог (16:9)")
    markup.add(btn1, btn2, btn3)

    bot.send_message(
        message.chat.id,
        "👋 **Салам! Kesme AI чыныгы видео монтаж ботуна кош келиңиз!**\n\n🎬 Монтаж түрүн тандаңыз:",
        reply_markup=markup,
        parse_mode="Markdown"
    )

# 2. Формат тандоо:
@bot.callback_query_handler(func=lambda call: call.data.startswith("fmt_"))
def handle_format_choice(call):
    chat_id = call.message.chat.id
    clear_user_data(chat_id)
    chosen_format = call.data.replace("fmt_", "")
    user_orders[chat_id]["format"] = chosen_format

    bot.answer_callback_query(call.id)
    bot.edit_message_text(
        chat_id=chat_id,
        message_id=call.message.message_id,
        text=f"✅ Тандалды: **{chosen_format}**\n\n📹 Эми монтаждала турган **сүрөт же видеолорду** (1ден 10го чейин) жөнөтүңүз. Баарын жөнөтүп бүткөндөн кийин **AIга буйрук** жазыңыз:",
        parse_mode="Markdown"
    )

# 3. Сүрөт же видеолорду кабыл алып, серверге жүктөө:
@bot.message_handler(content_types=['photo', 'video'])
def handle_media(message):
    chat_id = message.chat.id
    if chat_id not in user_orders:
        clear_user_data(chat_id)

    folder = get_user_folder(chat_id)
    idx = len(user_orders[chat_id]["files"]) + 1

    if message.content_type == 'photo':
        file_info = bot.get_file(message.photo[-1].file_id)
        downloaded = bot.download_file(file_info.file_path)
        file_path = os.path.join(folder, f"img_{idx}.jpg")
        with open(file_path, "wb") as f:
            f.write(downloaded)
        user_orders[chat_id]["files"].append({"type": "photo", "path": file_path})

    elif message.content_type == 'video':
        file_info = bot.get_file(message.video.file_id)
        downloaded = bot.download_file(file_info.file_path)
        file_path = os.path.join(folder, f"vid_{idx}.mp4")
        with open(file_path, "wb") as f:
            f.write(downloaded)
        user_orders[chat_id]["files"].append({"type": "video", "path": file_path})

    count = len(user_orders[chat_id]["files"])
    bot.reply_to(
        message,
        f"📥 **{count}-файл кабыл алынды!**\nДагы кошсоңуз болот, же бүтсөңүз **AIга буйрук** жазыңыз (мисалы: *«Динамикалуу Reels жаса»*):",
        parse_mode="Markdown"
    )

# 4. AIга буйрук жазылганда монтаж башталат:
@bot.message_handler(func=lambda message: True)
def handle_prompt(message):
    chat_id = message.chat.id
    order = user_orders.get(chat_id)

    if not order or not order["files"]:
        bot.send_message(chat_id, "⚠️ Адегенде монтаждала турган **сүрөт же видео** жөнөтүңүз! Же /start басыңыз.", parse_mode="Markdown")
        return

    fmt = order["format"]
    files_copy = list(order["files"])
    prompt_text = message.text

    bot.send_message(
        chat_id,
        f"⚙️ **Монтаж башталды!** ({len(files_copy)} файл бириктирилип жатат)\n⏳ *Болжол менен 15-30 секунд күтө туруңуз...*",
        parse_mode="Markdown"
    )

    # Монтажды өзүнчө агымда (фонунда) иштетүү:
    threading.Thread(target=process_video_task, args=(chat_id, fmt, files_copy, prompt_text)).start()

@bot.callback_query_handler(func=lambda call: call.data == "restart")
def restart_bot(call):
    bot.answer_callback_query(call.id)
    send_welcome(call.message)

@app.route('/')
def home():
    return "Kesme AI Video Engine иштеп жатат!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web).start()
    bot.infinity_polling()
                
