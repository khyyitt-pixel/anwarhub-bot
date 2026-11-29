import os
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer

import bot
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ConversationHandler, filters

PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").rstrip("/")
SECRET = os.getenv("WEBHOOK_SECRET") or None


def build_app():
    app = ApplicationBuilder().token(bot.TELEGRAM_TOKEN).build()
    reg = ConversationHandler(
        entry_points=[CommandHandler("register", bot.register_start)],
        states={
            bot.GET_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, bot.receive_name)],
            bot.GET_SUBJECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, bot.receive_subject)],
            bot.GET_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, bot.receive_time)],
        },
        fallbacks=[CommandHandler("cancel", bot.cancel)],
        allow_reentry=True,
    )
    app.add_handler(CommandHandler("start", bot.start))
    app.add_handler(reg)
    app.add_handler(CommandHandler("match", bot.match_handler))
    app.add_handler(CommandHandler("cancel", bot.cancel))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, bot.gemini_chat_handler))
    return app


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")


if __name__ == "__main__":
    if not WEBHOOK_URL:
        logging.info("WEBHOOK_URL not set: health server only, bot not started")
        HTTPServer(("0.0.0.0", PORT), Health).serve_forever()
    else:
        build_app().run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path="tg",
            webhook_url=WEBHOOK_URL + "/tg",
            secret_token=SECRET,
            drop_pending_updates=False,
        )
