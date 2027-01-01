
import os, sys, time


def show_crash(kind, error, trace):
    message = str(error)
    for name in ("TELEGRAM_TOKEN", "GEMINI_API_KEY"):
        message = message.replace(os.environ.get(name) or "-", "***")
    print("CRASH:", kind.__name__, message, flush=True)
    time.sleep(60)


sys.excepthook = show_crash
