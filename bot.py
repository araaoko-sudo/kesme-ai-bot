import os, re, time, json, random, asyncio, subprocess
import imageio_ffmpeg, edge_tts
from google import genai

try:
    import anthropic
except ImportError:
    anthropic = None

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
GEMINI_KEY = os.environ.get("GEMINI_KEY", "").strip()
CLAUDE_KEY = (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_KEY") or "").strip()

gemini_client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None
claude_client = anthropic.Anthropic(api_key=CLAUDE_KEY) if (anthropic and CLAUDE_KEY) else None

STYLES = ["cinema", "vibrant", "warm", "dramatic"]
MOVES = ["zoom_in", "zoom_out", "pan_left", "pan_right"]

def has_claude():
    return claude_client is not None

def clean_txt(t):
    t = re.sub(r"[*_`#<>&\[\]{}|\\~]", " ", str(t))
    t = re.sub(r"[^\w\s.,!?;:\-–—'\"«»()]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if t else "Видео даяр"

def aud_dur(p):
    r = subprocess.run([FFMPEG, "-i", p], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
    return int(m.group(1))*3600 + int(m.group(2))*60 + float(m.group(3)) if m else 15.0

def _parse_plan(raw, fallback_topic):
    raw = raw.strip().replace("```json", "").replace("```", "").strip()
    m = re.search(r"\{.*\}", raw, re.S)
    data = json.loads(m.group(0) if m else raw)
    parts = [clean_txt(p) for p in data.get("parts", []) if str(p).strip()]
    style = data.get("style", random.choice(STYLES))
    if style not in STYLES: style = random.choice(STYLES)
    moves = [mv for mv in data.get("moves", []) if mv in MOVES]
    while len(moves) < 3:
        moves.append(random.choice(MOVES))
    return {"parts": parts or [fallback_topic], "style": style, "moves": moves}

def _ask_claude(prompt):
    if not claude_client: return None
    for model_id in ["claude-sonnet-5-5", "claude-haiku-5-5"]:
        try:
            msg = claude_client.messages.create(
                model=model_id,
                max_tokens=1024,
                messages=[{"role": "user", "content": prompt}]
            )
            return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        except Exception:
            continue
    return None

def _ask_gemini(prompt):
    if not gemini_client: return None
    for model_id in ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"]:
        try:
            resp = gemini_client.models.generate_content(model=model_id, contents=prompt)
            return resp.text
        except Exception:
            continue
    return None

def gen_director_plan(topic, sec, ai_choice="auto"):
    ct = clean_txt(topic)
    prompt = (
        f"Сен кесипкөй Reels/TikTok режиссёру жана сценаристисиң. Тема: '{ct}'. Узактыгы: {sec} сек. "
        f"Тема тилинде (кыргызча же орусча) 1-сүйлөмү көрүүчүнү тарткан (hook), кыска, курч 3 бөлүктүү текст жаз (эмодзисиз). "
        f"Ошондой эле видеонун түс стилин ({', '.join(STYLES)}) жана 3 кадр үчүн камера кыймылдарын ({', '.join(MOVES)}) танда. "
        f"Жоопту ТАЗА JSON гана бер: {{\"parts\": [\"1\", \"2\", \"3\"], \"style\": \"vibrant\", \"moves\": [\"zoom_in\", \"pan_left\", \"zoom_out\"]}}."
    )
    order = ["claude", "gemini"] if ai_choice in ("auto", "claude") else ["gemini", "claude"]
    for eng in order:
        raw = _ask_claude(prompt) if eng == "claude" else _ask_gemini(prompt)
        if raw:
            try:
                plan = _parse_plan(raw, ct)
                plan["engine"] = "Claude 5.5" if eng == "claude" else "Gemini 4"
                return plan
            except Exception:
                continue
    return {"parts": [ct], "style": random.choice(STYLES), "moves": random.sample(MOVES, 3), "engine": "Авто"}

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
