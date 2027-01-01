
import os
import logging
import httpx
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
SYSTEM = "اسمك سيلي، ومطورك أحمد."


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("أهلاً، أنا سيلي، مطوري أحمد.")


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    history = context.user_data.get("history", [])
    history = history + [
        {"role": "user", "parts": [{"text": update.message.text}]}
    ]
    await update.message.chat.send_action("typing")
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(
                URL,
                headers={"x-goog-api-key": GEMINI_API_KEY},
                json={
                    "systemInstruction": {"parts": [{"text": SYSTEM}]},
                    "contents": history,
                },
            )
            r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        answer = "".join(p.get("text", "") for p in parts)
        if not answer:
            raise ValueError("empty answer")
    except Exception as e:
        logging.error("Gemini error: %r", e)
        await update.message.reply_text("حصل خطأ، جرّب تاني.")
        return

    history.append({"role": "model", "parts": [{"text": answer}]})
    context.user_data["history"] = history[-20:]
    for i in range(0, len(answer), 4000):
        await update.message.reply_text(answer[i:i + 4000])


def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
    print("Bot is running")
    app.run_polling()


if __name__ == "__main__":
    main()
