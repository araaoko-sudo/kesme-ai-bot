import os
import json
import threading
from flask import Flask, send_file
import telebot
from telebot.types import ReplyKeyboardMarkup, KeyboardButton, WebAppInfo

TOKEN = "9297510607:AAHd5MWb9GBIWGWLmOlmXLA3WmASgLIDfFc"
WEB_APP_URL = "https://kesme-ai-bot.onrender.com"

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

@bot.message_handler(commands=['start'])
def send_welcome(message):
    markup = ReplyKeyboardMarkup(resize_keyboard=True)
    web_app = WebAppInfo(url=WEB_APP_URL)
    btn = KeyboardButton(text="🎬 Kesme AI ачуу", web_app=web_app)
    markup.add(btn)
    
    bot.send_message(
        message.chat.id,
        "Салам! Видео монтаждоо үчүн төмөнкү **Kesme AI ачуу** баскычын басыңыз 👇",
        reply_markup=markup,
        parse_mode="Markdown"
    )

@bot.message_handler(content_types=['web_app_data'])
def handle_web_app_data(message):
    data = json.loads(message.web_app_data.data)
    format_type = data.get('format', 'Белгисиз')
    files_count = data.get('files', 0)
    prompt_text = data.get('prompt', '')

    reply_text = (
        f"✅ **Заказ кабыл алынды!**\n\n"
        f"📐 **Формат:** {format_type}\n"
        f"📁 **Файлдар саны:** {files_count}\n"
        f"🤖 **AI буйрук:** {prompt_text}\n\n"
        f"⏳ *Видео иштелип жатат, даяр болгондо ушул чатка жиберем!*"
    )
    bot.send_message(message.chat.id, reply_text, parse_mode="Markdown")

@app.route('/')
def home():
    return send_file('index.html')

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web).start()
    bot.infinity_polling()
    
