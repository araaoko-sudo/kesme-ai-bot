import os, time, threading
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from media_fx import build_video

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
orders = {}
os.makedirs("tmp", exist_ok=True)

def init_order(cid):
    orders[cid] = {
        "plat": "Instagram Reels (9:16)", "dur": 15, "ai": "auto",
        "opts": {"voice": True, "sub": True, "montage": True, "cover": True},
        "voice_mode": "ru-RU-DmitryNeural", "custom_voice": None, "files": []
    }

def opts_kb(o):
    opts, ai = o["opts"], o["ai"]
    m = lambda k: "✅" if opts[k] else "❌"
    ai_lbl = {"auto": "🤖 Авто (Claude + Gemini 4)", "claude": "🟣 Claude 5.5", "gemini": "🔵 Gemini 4"}[ai]
    mk = InlineKeyboardMarkup(row_width=1)
    mk.add(
        InlineKeyboardButton(f"{m('voice')} 🎙 Үн коштоо", callback_data="tg_voice"),
        InlineKeyboardButton(f"{m('sub')} 📝 Субтитр", callback_data="tg_sub"),
        InlineKeyboardButton(f"{m('montage')} 🎬 Про-Монтаж (AI Режиссёр)", callback_data="tg_montage"),
        InlineKeyboardButton(f"{m('cover')} 🖼 Обложка", callback_data="tg_cover"),
        InlineKeyboardButton(f"🧠 AI: {ai_lbl}", callback_data="tg_ai"),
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
    bot.edit_message_text("2️⃣ **Кызматтарды жана AI мээсин тандаңыз:** 👇", cid, c.message.message_id, reply_markup=opts_kb(orders[cid]), parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data.startswith("tg_"))
def cb_toggle(c):
    cid = c.message.chat.id
    if cid not in orders: init_order(cid)
    o = orders[cid]
    opts, act = o["opts"], c.data[3:]
    if act == "ai":
        seq = ["auto", "claude", "gemini"]
        o["ai"] = seq[(seq.index(o["ai"]) + 1) % 3]
        bot.answer_callback_query(c.id)
        bot.edit_message_reply_markup(cid, c.message.message_id, reply_markup=opts_kb(o))
    elif act == "all":
        for k in opts: opts[k] = True
        bot.answer_callback_query(c.id, "Баары тандалды!")
        bot.edit_message_reply_markup(cid, c.message.message_id, reply_markup=opts_kb(o))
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
        bot.edit_message_reply_markup(cid, c.message.message_id, reply_markup=opts_kb(o))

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
    snap = {"plat": o["plat"], "dur": o["dur"], "ai": o["ai"], "opts": dict(opts), "voice_mode": o["voice_mode"], "custom_voice": o["custom_voice"], "files": list(o["files"])}
    init_order(cid)
    bot.send_message(cid, "⚙️ **AI Режиссёр ишти баштады!** ⏳ *15–35 сек күтүңүз...*", parse_mode="Markdown")
    threading.Thread(target=build_video, args=(bot, cid, snap, m.text)).start()

@bot.callback_query_handler(func=lambda c: c.data == "rst")
def cb_rst(c):
    bot.answer_callback_query(c.id)
    start_cmd(c.message)

@app.route("/")
def index():
    return "Kesme Multi-AI Studio Live!"

def run_srv():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))

print("Starting Flask & Bot...", flush=True)
threading.Thread(target=run_srv).start()
try:
    bot.remove_webhook()
except Exception:
    pass
while True:
    try:
        bot.infinity_polling(timeout=20, long_polling_timeout=20)
    except Exception as e:
        print("Polling error:", e, flush=True)
        time.sleep(5)
# --- АЯГЫ bot.py ---
