import os
import logging
import sqlite3
import requests
import asyncio

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    filters,
)

# =====================================
# 1. إعدادات المفاتيح
# =====================================

API_KEY = os.getenv("GEMINI_API_KEY")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")

if not API_KEY:
    raise RuntimeError("GEMINI_API_KEY غير موجود!")

if not TELEGRAM_TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN غير موجود!")

# =====================================
# 2. إعداد السجل
# =====================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)

# =====================================
# 3. مراحل التسجيل
# =====================================

GET_NAME, GET_SUBJECT, GET_TIME = range(3)

# =====================================
# 4. قاعدة البيانات
# =====================================

def init_db():
    conn = sqlite3.connect("anwarhub.db")
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            name TEXT,
            subject TEXT,
            study_time TEXT
        )
    """)

    conn.commit()
    conn.close()

init_db()
# =====================================
# 5. اكتشاف موديلات Gemini تلقائيًا
# =====================================

AVAILABLE_MODELS = None


def get_gemini_models(refresh=False):
    global AVAILABLE_MODELS

    if AVAILABLE_MODELS is not None and not refresh:
        return AVAILABLE_MODELS

    url = "https://generativelanguage.googleapis.com/v1beta/models"

    models = []
    page_token = None

    while True:
        params = {"pageSize": 100}

        if page_token:
            params["pageToken"] = page_token

        response = requests.get(
            url,
            headers={"x-goog-api-key": API_KEY},
            params=params,
            timeout=25
        )

        response.raise_for_status()

        data = response.json()

        for model in data.get("models", []):
            name = model.get("name", "")
            methods = model.get("supportedGenerationMethods", [])

            if "generateContent" not in methods:
                continue

            model_id = name.removeprefix("models/")

            if model_id:
                models.append(model_id)

        page_token = data.get("nextPageToken")

        if not page_token:
            break

    # إزالة التكرار
    models = list(dict.fromkeys(models))

    # الموديلات السريعة أولًا
    models.sort(
        key=lambda name: (
            0 if "flash" in name.lower() else
            1 if "pro" in name.lower() else 2
        )
    )

    if not models:
        raise RuntimeError(
            "لم يتم العثور على موديلات تدعم generateContent"
        )

    AVAILABLE_MODELS = models

    logger.info("تم اكتشاف %s موديلًا", len(models))

    for model in models:
        logger.info("موديل متاح: %s", model)

    return models


# =====================================
# 6. تشغيل الذكاء الاصطناعي والتبديل
# =====================================

def ask_gemini(prompt):

    try:
        models = get_gemini_models()
    except Exception as error:
        logger.exception("فشل اكتشاف الموديلات")
        return "تعذر جلب قائمة موديلات Gemini. تحقق من المفتاح والإنترنت."

    errors = []

    for model in models:

        url = (
            "https://generativelanguage.googleapis.com/"
            f"v1beta/models/{model}:generateContent"
        )

        try:
            logger.info("تجربة الموديل: %s", model)

            response = requests.post(
                url,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": API_KEY
                },
                json={
                    "contents": [
                        {
                            "parts": [
                                {"text": prompt}
                            ]
                        }
                    ]
                },
                timeout=60
            )

            # نجاح الطلب
            if response.status_code == 200:

                result = response.json()

                candidates = result.get("candidates", [])

                if candidates:

                    parts = candidates[0].get(
                        "content", {}
                    ).get("parts", [])

                    answer = "\n".join(
                        part["text"]
                        for part in parts
                        if "text" in part
                    )

                    if answer:
                        logger.info(
                            "نجاح باستخدام الموديل: %s",
                            model
                        )

                        return answer

                errors.append(f"{model}: لم يرجع نصًا")
                continue

            # المفتاح غير صالح أو لا يملك الصلاحية
            if response.status_code in (401, 403):

                logger.error(
                    "مشكلة في المفتاح أو الصلاحيات: %s",
                    response.status_code
                )

                return (
                    "⚠️ مفتاح Gemini غير صالح أو لا يملك "
                    "الصلاحيات المطلوبة. راجع Google AI Studio."
                )

            # بقية الأخطاء: جرب الموديل التالي
            logger.warning(
                "فشل %s برمز HTTP %s",
                model,
                response.status_code
            )

            errors.append(
                f"{model}: HTTP {response.status_code}"
            )

            continue

        except requests.Timeout:

            logger.warning("انتهت مهلة الموديل: %s", model)
            errors.append(f"{model}: Timeout")
            continue

        except requests.RequestException as error:

            logger.warning(
                "مشكلة اتصال مع %s: %s",
                model,
                error
            )

            errors.append(f"{model}: Connection error")
            continue

        except Exception:

            logger.exception("خطأ غير متوقع في %s", model)
            errors.append(f"{model}: Unexpected error")
            continue

    logger.error("فشلت جميع الموديلات: %s", errors)

    return (
        "⚠️ لم يستطع أي موديل متاح تقديم إجابة حاليًا.\n\n"
        "الأسباب المحتملة:\n"
        "• تجاوز حد الاستخدام.\n"
        "• مشكلة في الاتصال.\n"
        "• عدم توفر الخدمة.\n"
        "• عدم صلاحية بعض الموديلات.\n\n"
        "حاول مرة أخرى لاحقًا."
    )
# =====================================
# 6. أمر البداية
# =====================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_text = (
        "أهلاً بك يا بطل في منصة AnwarHub 🚀\n\n"
        "أنا بوت مطابقة شركاء الدراسة لمساعدتك "
        "في العثور على زميل يذاكر معك بنفس المادة والأوقات!\n\n"
        "📌 الأوامر المتاحة:\n"
        "/register - التسجيل في المنصة\n"
        "/match - البحث عن شركاء الدراسة\n"
        "/cancel - إلغاء العملية\n\n"
        "🤖 ويمكنك مراسلتي مباشرة للتحدث مع الذكاء الاصطناعي."
    )
    await update.message.reply_text(welcome_text)


# =====================================
# 7. نظام التسجيل
# =====================================

async def register_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("من فضلك ضع يوزرنيم التليجرام الخاص بك أو وسيلة تواصل مناسبة:")
    return GET_NAME

async def receive_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("ما هي المادة التي تريد مذاكرتها؟")
    return GET_SUBJECT

async def receive_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["subject"] = update.message.text.strip().lower()
    await update.message.reply_text("ما هو الوقت المناسب لك للمذاكرة؟ (مثلاً: 8 مساءً)")
    return GET_TIME

async def receive_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "لا يوجد معرف"
    name = context.user_data["name"]
    subject = context.user_data["subject"]
    study_time = update.message.text.strip().lower()

    conn = sqlite3.connect("anwarhub.db")
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR REPLACE INTO users
        (user_id, username, name, subject, study_time)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, username, name, subject, study_time))
    conn.commit()
    conn.close()

    await update.message.reply_text(
        "✅ تم تسجيل بياناتك بنجاح في منصة AnwarHub!\n\n"
        "يمكنك الآن إرسال /match للبحث عن شريك مذاكرة."
    )
    return ConversationHandler.END


# =====================================
# 8. نظام المطابقة وعرض البيانات بدقة
# =====================================

async def match_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    conn = sqlite3.connect("anwarhub.db")
    cursor = conn.cursor()
    cursor.execute("SELECT subject, study_time FROM users WHERE user_id = ?", (user_id,))
    user_data = cursor.fetchone()

    if not user_data:
        conn.close()
        await update.message.reply_text("⚠️ يجب عليك التسجيل أولاً باستخدام /register")
        return

    my_subject, my_time = user_data

    cursor.execute("""
        SELECT name, username, study_time
        FROM users
        WHERE subject = ? AND user_id != ?
    """, (my_subject, user_id))

    matches = cursor.fetchall()
    conn.close()

    if matches:
        response_msg = f"🎉 وجدت لك شركاء للدراسة في مادة ({my_subject}):\n\n"
        for match in matches:
            match_name, match_username, match_time = match
            response_msg += (
                f"👤 اسم الزميل: {match_name}\n"
                f"📚 المادة: {my_subject}\n"
                f"⏰ الوقت المناسب: {match_time}\n"
                f"🔗 يوزرنيم Telegram: @{match_username}\n"
                "-------------------\n"
            )
        await update.message.reply_text(response_msg)
    else:
        await update.message.reply_text(f"🔍 لا يوجد حاليًا شريك مسجل في مادة ({my_subject}). حاول لاحقًا!")


# =====================================
# 9. إلغاء التسجيل
# =====================================

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("تم إلغاء العملية بنجاح.")
    return ConversationHandler.END


# =====================================
# 10. شات الذكاء الاصطناعي
# =====================================

async def gemini_chat_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_message = update.message.text
    if not user_message:
        return

    try:
        bot_reply = await asyncio.to_thread(ask_gemini, user_message)
    except Exception:
        logger.exception("خطأ في شات Gemini")
        bot_reply = "⚠️ حدث خطأ أثناء الاتصال بالذكاء الاصطناعي."

    chunk_size = 4000
    for i in range(0, len(bot_reply), chunk_size):
        await update.message.reply_text(bot_reply[i:i + chunk_size])


# =====================================
# 11. تشغيل البوت
# =====================================

def main():
    token = TELEGRAM_TOKEN if TELEGRAM_TOKEN else None
    application = ApplicationBuilder().token(token).build()

    reg_handler = ConversationHandler(
        entry_points=[CommandHandler("register", register_start)],
        states={
            GET_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_name)],
            GET_SUBJECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_subject)],
            GET_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_time)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(reg_handler)
    application.add_handler(CommandHandler("match", match_handler))
    application.add_handler(CommandHandler("cancel", cancel))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, gemini_chat_handler))

    print("=" * 45)
    print("AnwarHub is running (Lightning Fast)! 🚀")
    print("Telegram + SQLite + Gemini Flash")
    print("=" * 45)

    application.run_polling()


if __name__ == "__main__":
    main()
