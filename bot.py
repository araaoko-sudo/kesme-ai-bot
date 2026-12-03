import os
import threading
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

TOKEN = "9297510607:AAHd5MWb9GBIWGWLmOlmXLA3WmASgLIDfFc"

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

# Колдонуучулардын тандаган маалыматтарын убактылуу сактоо:
user_orders = {}

# 1. /start басылганда чаттын ичинде баскычтар чыгат:
@bot.message_handler(commands=['start'])
def send_welcome(message):
    markup = InlineKeyboardMarkup(row_width=2)
    btn1 = InlineKeyboardButton("📱 Reels Тренд (9:16)", callback_data="fmt_Reels Тренд (9:16)")
    btn2 = InlineKeyboardButton("📢 Жарнама (1:1)", callback_data="fmt_Жарнама (1:1)")
    btn3 = InlineKeyboardButton("▶️ YouTube Влог (16:9)", callback_data="fmt_YouTube Влог (16:9)")
    markup.add(btn1, btn2, btn3)

    bot.send_message(
        message.chat.id,
        "👋 **Салам! Kesme AI ботуна кош келиңиз!**\n\n🎬 Монтаж түрүн тандаңыз:",
        reply_markup=markup,
        parse_mode="Markdown"
    )

# 2. Баскыч басылганда эмне болот:
@bot.callback_query_handler(func=lambda call: call.data.startswith("fmt_"))
def handle_format_choice(call):
    chosen_format = call.data.replace("fmt_", "")
    user_orders[call.message.chat.id] = {"format": chosen_format}

    bot.answer_callback_query(call.id)
    bot.edit_message_text(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        text=f"✅ Тандалды: **{chosen_format}**\n\n📹 Эми монтаждала турган **видео же сүрөттү** ушул чатка жөнөтүңүз:",
        parse_mode="Markdown"
    )

# 3. Колдонуучу видео же сүрөт жөнөткөндө:
@bot.message_handler(content_types=['video', 'photo'])
def handle_media(message):
    chat_id = message.chat.id
    if chat_id not in user_orders:
        user_orders[chat_id] = {"format": "Reels Тренд (9:16)"}

    user_orders[chat_id]["media_received"] = True
    bot.send_message(
        chat_id,
        "👍 **Видео кабыл алынды!**\n\n✍️ Эми **AIга буйрук** жазыңыз (мисалы: *«Битке туура кес, кыргызча субтитр кош»*):",
        parse_mode="Markdown"
    )

# 4. Колдонуучу AIга буйрук (текст) жазганда:
@bot.message_handler(func=lambda message: True)
def handle_prompt(message):
    chat_id = message.chat.id
    order = user_orders.get(chat_id, {"format": "Reels Тренд (9:16)"})

    reply_text = (
        f"🚀 **Заказ ишке кирди!**\n\n"
        f"📐 **Формат:** {order['format']}\n"
        f"🤖 **AI буйрук:** {message.text}\n\n"
        f"⏳ *Видео иштелип жатат, даяр болгондо ушул чатка жиберем!*"
    )
    
    # Жаңы заказ үчүн баскыч кошуу:
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔄 Жаңы монтаж баштоо", callback_data="restart"))
    
    bot.send_message(chat_id, reply_text, reply_markup=markup, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda call: call.data == "restart")
def restart_bot(call):
    bot.answer_callback_query(call.id)
    send_welcome(call.message)

@app.route('/')
def home():
    return "Kesme AI бот иштеп жатат!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web).start()
    bot.infinity_polling()
    
