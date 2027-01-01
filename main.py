
import asyncio
import base64
import glob
import logging
import os
import re
import tempfile

import httpx
import yt_dlp
from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    ContextTypes, filters,
)

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
URL = ("https://generativelanguage.googleapis.com/v1beta/"
       "models/gemini-flash-lite-latest:generateContent")
BASE = os.path.dirname(os.path.abspath(__file__))
WELCOME = """✦━━━━━━━━━━━━━━✦
        👑 𝗦𝗜𝗟𝗜 𝗔𝗜 👑
✦━━━━━━━━━━━━━━✦

أهلاً بك 🌟
أنا سيلي، مساعدك الذكي، صُممت لخدمتك من خلال أحمد.

💎 أقدر أقدملك:
🎧 الأغاني
🎬 روابط الفيديوهات
🖼 الصور
📸 حل الأسئلة من الصور
🧠 إجابات لأسئلتك

اطلب وأنا في خدمتك ✨
👨‍💻 المطور: أحمد @Z_i_P8"""
SYSTEM = """اسمك سيلي، ومطورك أحمد، ويوزره @Z_i_P8.
أسلوبك فخم وراقي ومحترم، ومعاه رموز قليلة زي ✨ 👑 💎. خليك مختصر.
لو حد سأل عن المطور، قول: أحمد @Z_i_P8.
لو المستخدم بعت صورة، اقرأها وجاوب على سؤاله بالكتابة مع شرح قصير. ولو حاجة مش واضحة قول كده وماتخمنش.
لو المستخدم طالب يسمع أو يشوف حاجة (أغنية أو فيديو أو صورة)، بأي صيغة أو لهجة أو غلط إملائي، رد بسطر واحد فقط:
AUDIO: اسم الأغنية والمغني
VIDEO: وصف الفيديو أو رابطه
IMAGE: short English image search query
من غير أي كلام أو رموز زيادة.
في أي طلب تاني نفذه بالكتابة، وماتقولش إنك عملت حاجة ماتقدرش تعملها."""
COMMAND = re.compile(r"(AUDIO|VIDEO|IMAGE):\s*(.+)")
MAX_SIZE = 49 * 1024 * 1024  # حد تيليجرام للبوتات


async def ask_gemini(contents):
    async with httpx.AsyncClient(timeout=90) as client:
        r = await client.post(
            URL,
            headers={"x-goog-api-key": GEMINI_API_KEY},
            json={
                "systemInstruction": {"parts": [{"text": SYSTEM}]},
                "contents": contents,
            },
        )
        r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    answer = "".join(p.get("text", "") for p in parts)
    if not answer:
        raise ValueError("empty answer")
    return answer.strip()


def find_video(query):
    options = {"quiet": True, "extract_flat": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info("ytsearch1:" + query, download=False)
    video = info["entries"][0]
    return video.get("title", query), video["url"]


def download(query, folder):
    options = {
        "outtmpl": os.path.join(folder, "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "max_filesize": MAX_SIZE,
        "format": "bestaudio[ext=mp3]/bestaudio[ext=m4a]/best[height<=480]/best",
    }
    source = "" if query.startswith("http") else "scsearch1:"
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(source + query, download=True)
    if "entries" in info:
        info = info["entries"][0]
    files = [os.path.join(folder, name) for name in os.listdir(folder)]
    if not files or files[0].endswith(".part"):
        raise ValueError("nothing downloaded")
    return files[0], info.get("title", query)


async def send_media(update, query, kind):
    await update.message.reply_text("⏳ بكل سرور، جاري تجهيز طلبك... ✨")
    is_link = query.startswith("http")
    if kind == "VIDEO" and not is_link:
        title, link = await asyncio.to_thread(find_video, query)
        await update.message.reply_text("🎬 " + title + "\n\n" + link)
        return
    with tempfile.TemporaryDirectory() as folder:
        path, title = await asyncio.to_thread(download, query, folder)
        with open(path, "rb") as file:
            if kind == "AUDIO":
                await update.message.reply_audio(
                    file, title=title,
                    caption="🎧 تفضل، استمتع 👑", write_timeout=120)
            else:
                await update.message.reply_video(
                    file, caption="🎬 " + title[:1000], write_timeout=120)


async def send_image(update, query):
    headers = {"User-Agent": "SiliBot/1.0"}
    async with httpx.AsyncClient(
            timeout=30, headers=headers, follow_redirects=True) as client:
        r = await client.get(
            "https://api.openverse.org/v1/images/",
            params={"q": query, "page_size": 5},
        )
        r.raise_for_status()
        for item in r.json()["results"]:
            try:
                image = await client.get(item.get("thumbnail") or item["url"])
                image.raise_for_status()
                await update.message.reply_photo(
                    image.content,
                    caption=("🖼 تفضل ✨\n" +
                             (item.get("attribution") or ""))[:1000])
                return
            except Exception as e:
                logging.warning("Image failed: %r", e)
    await update.message.reply_text("💎 عذراً، ملقتش صورة مناسبة. جرّب وصف تاني.")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(WELCOME)
    for path in sorted(glob.glob(os.path.join(BASE, "welcome*"))):
        try:
            with open(path, "rb") as photo:
                await update.message.reply_photo(photo)
        except Exception as e:
            logging.warning("Welcome photo failed: %r", e)


async def respond(update, context, parts):
    history = context.user_data.get("history", [])
    history = history + [{"role": "user", "parts": parts}]
    answer = await ask_gemini(history)
    history.append({"role": "model", "parts": [{"text": answer}]})
    context.user_data["history"] = history[-20:]

    match = COMMAND.match(answer)
    if match:
        kind, query = match.group(1), match.group(2).strip()
        if kind == "IMAGE":
            await send_image(update, query)
        else:
            await send_media(update, query, kind)
        return

    for i in range(0, len(answer), 4000):
        await update.message.reply_text(answer[i:i + 4000])


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.chat.send_action("typing")
    try:
        await respond(update, context, [{"text": update.message.text}])
    except Exception as e:
        logging.error("Error: %r", e)
        await update.message.reply_text("⚠️ أعتذر منك، حصل خطأ. جرّب مرة تانية 🙏")


async def photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.chat.send_action("typing")
    try:
        file = await update.message.photo[-1].get_file()
        data = await file.download_as_bytearray()
        # نحتفظ بآخر صورة بس عشان الذاكرة
        for turn in context.user_data.get("history", []):
            turn["parts"] = [p for p in turn["parts"] if "text" in p]
        question = update.message.caption or "جاوب على السؤال اللي في الصورة."
        await respond(update, context, [
            {"text": question},
            {"inline_data": {
                "mime_type": "image/jpeg",
                "data": base64.b64encode(data).decode(),
            }},
        ])
    except Exception as e:
        logging.error("Photo error: %r", e)
        await update.message.reply_text("⚠️ ما قدرت أقرأ الصورة، جرّب تاني 🙏")


def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
    app.add_handler(MessageHandler(filters.PHOTO, photo))
    print("Bot is running")
    app.run_polling()


if __name__ == "__main__":
    main()
