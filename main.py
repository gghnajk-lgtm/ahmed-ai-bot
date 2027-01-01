
import asyncio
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
SYSTEM = (
    "اسمك سيلي، ومطورك أحمد. إنت في المحادثة دي بترد بكتابة بس. "
    "ممنوع تقول إنك بعت أغنية أو صورة أو فيديو أو رابط. "
    "لو حد طلبهم، قوله يكتب: هاتلي أغنية أو صورة أو فيديو وبعدها الاسم."
)
MAX_SIZE = 49 * 1024 * 1024  # حد تيليجرام للبوتات

REQUEST = re.compile(
    r"^\s*(?:(?:ممكن|لو سمحت|يا سيلي)\s+)*"
    r"(?:(?:هات|جيب|ابعت|اعمل|وريني|شغل|عايز|عاوز|اريد|أريد)(?:\s?ل[يى])?\s+)?"
    r"([أا]غني\w*|[أا]غاني|[فڤ]ي?ديو|صور[ةهت]?)\s+(.+)",
    re.DOTALL,
)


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
    return answer


def find_video(query):
    options = {"quiet": True, "extract_flat": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info("ytsearch1:" + query, download=False)
    video = info["entries"][0]
    return video.get("title", query), video["url"]


def download(query, kind, folder):
    options = {
        "outtmpl": os.path.join(folder, "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "max_filesize": MAX_SIZE,
    }
    if kind == "audio":
        source = "scsearch1:"  # ساوند كلاود
        options["format"] = "bestaudio[ext=mp3]/bestaudio[ext=m4a]/bestaudio"
    else:
        source = ""  # رابط فيديو مباشر
        options["format"] = "best[ext=mp4][height<=480]/best"
    if query.startswith("http"):
        source = ""
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(source + query, download=True)
    if "entries" in info:
        info = info["entries"][0]
    files = [os.path.join(folder, name) for name in os.listdir(folder)]
    if not files or files[0].endswith(".part"):
        raise ValueError("nothing downloaded")
    return files[0], info.get("title", query)


async def send_media(update, query, kind):
    await update.message.reply_text("ثواني، بجيبهالك...")
    if kind == "video" and not query.startswith("http"):
        title, link = await asyncio.to_thread(find_video, query)
        await update.message.reply_text(title + "\n" + link)
        return
    with tempfile.TemporaryDirectory() as folder:
        path, title = await asyncio.to_thread(download, query, kind, folder)
        if os.path.getsize(path) > MAX_SIZE:
            await update.message.reply_text("الملف أكبر من 50 ميجا.")
            return
        with open(path, "rb") as file:
            if kind == "audio":
                await update.message.reply_audio(
                    file, title=title, write_timeout=120)
            else:
                await update.message.reply_video(
                    file, caption=title[:1000], write_timeout=120)


async def send_image(update, query):
    english = await ask_gemini([{"role": "user", "parts": [{"text":
        "Translate to a short English image search query. "
        "Reply with the query only: " + query}]}])
    headers = {"User-Agent": "SiliBot/1.0"}
    async with httpx.AsyncClient(
            timeout=30, headers=headers, follow_redirects=True) as client:
        r = await client.get(
            "https://api.openverse.org/v1/images/",
            params={"q": english.strip(), "page_size": 5},
        )
        r.raise_for_status()
        for item in r.json()["results"]:
            try:
                image = await client.get(item.get("thumbnail") or item["url"])
                image.raise_for_status()
                await update.message.reply_photo(
                    image.content,
                    caption=(item.get("attribution") or "")[:1000])
                return
            except Exception as e:
                logging.warning("Image failed: %r", e)
    await update.message.reply_text("ملقتش صورة، جرّب وصف تاني.")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("أهلاً، أنا سيلي، مطوري أحمد.")


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    await update.message.chat.send_action("typing")
    try:
        match = REQUEST.match(text)
        if match:
            word, query = match.group(1), match.group(2).strip()
            if word.startswith("صور"):
                await send_image(update, query)
            else:
                kind = "video" if word.endswith("ديو") else "audio"
                await send_media(update, query, kind)
            return

        history = context.user_data.get("history", [])
        history = history + [{"role": "user", "parts": [{"text": text}]}]
        answer = await ask_gemini(history)
        history.append({"role": "model", "parts": [{"text": answer}]})
        context.user_data["history"] = history[-20:]
        for i in range(0, len(answer), 4000):
            await update.message.reply_text(answer[i:i + 4000])
    except Exception as e:
        logging.error("Error: %r", e)
        await update.message.reply_text("حصل خطأ، جرّب تاني.")


def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
    print("Bot is running")
    app.run_polling()


if __name__ == "__main__":
    main()
