import asyncio
import os
import shutil
import tempfile
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
# httpx logs request URLs, which contain the bot token
logging.getLogger("httpx").setLevel(logging.WARNING)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
REQUIRED_CHANNELS = ["@zarkov_exe3", "@Zarkov_exe"]

MOBILEPROV, P12, PASSWORD, IPA = range(4)


async def is_subscribed(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    for ch in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(chat_id=ch, user_id=user_id)
            if member.status in ("left", "kicked"):
                return False
        except Exception:
            logging.exception("Membership check failed for %s", ch)
            return False
    return True


def join_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("جۆین @zarkov_exe3", url="https://t.me/zarkov_exe3")],
        [InlineKeyboardButton("جۆین @Zarkov_exe", url="https://t.me/Zarkov_exe")],
        [InlineKeyboardButton("پشکنین بکە ✅", callback_data="check_join")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    context.user_data.clear()

    if not await is_subscribed(user.id, context):
        await update.message.reply_text(
            "بۆ بکارئینانا بوتی، دڤێت ئێکەمجار جۆینی هەردوو چەنالان ببی:",
            reply_markup=join_keyboard(),
        )
        return ConversationHandler.END

    await update.message.reply_text(
        "هەنگاڤا 1/4: تکایە فایلێ **.mobileprovision** فرێکە.",
        parse_mode="Markdown",
    )
    return MOBILEPROV


async def check_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if not await is_subscribed(user_id, context):
        await query.edit_message_text(
            "هێشتا جۆینی هەردوو چەنالان نەبوویە! جۆین ببە و دووبارە پشکنینێ بکە:",
            reply_markup=join_keyboard(),
        )
        return ConversationHandler.END

    await query.edit_message_text(
        "سوپاس! هەنگاڤا 1/4: تکایە فایلێ **.mobileprovision** فرێکە.",
        parse_mode="Markdown",
    )
    return MOBILEPROV


async def receive_mobileprov(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".mobileprovision"):
        await update.message.reply_text("❌ تکایە تەنێ فایلەکێ **.mobileprovision** فرێکە.", parse_mode="Markdown")
        return MOBILEPROV

    context.user_data["mobileprov_id"] = doc.file_id
    await update.message.reply_text(
        "✅ هەنگاڤا 2/4: نوکە فایلێ **.p12** فرێکە.",
        parse_mode="Markdown",
    )
    return P12


async def receive_p12(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".p12"):
        await update.message.reply_text("❌ تکایە تەنێ فایلەکێ **.p12** فرێکە.", parse_mode="Markdown")
        return P12

    context.user_data["p12_id"] = doc.file_id
    await update.message.reply_text(
        "✅ هەنگاڤا 3/4: نوکە **پاسۆردێ** فایلێ `.p12` بنڤیسە.",
        parse_mode="Markdown",
    )
    return PASSWORD


async def receive_password(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    password = (update.message.text or "").strip()
    if not password:
        await update.message.reply_text("❌ پاسۆرد نەهاتە وەرگرتن، دووبارە بنڤیسە.")
        return PASSWORD

    context.user_data["password"] = password
    try:
        await update.message.delete()
    except Exception:
        logging.warning("Could not delete password message")

    await update.effective_chat.send_message(
        "✅ هەنگاڤا 4/4: نوکە فایلێ **.ipa** یێ کو دڤێت ئیمزا ببیت فرێکە.",
        parse_mode="Markdown",
    )
    return IPA


async def receive_ipa_and_sign(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    if not await is_subscribed(user.id, context):
        await update.message.reply_text(
            "دڤێت د هەردوو چەنالان دا مابیی:",
            reply_markup=join_keyboard(),
        )
        return ConversationHandler.END

    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".ipa"):
        await update.message.reply_text("❌ تکایە تەنێ فایلەکێ **.ipa** فرێکە.", parse_mode="Markdown")
        return IPA

    # Telegram Bot API: bots can download files up to 20 MB
    if doc.file_size and doc.file_size > 20 * 1024 * 1024:
        await update.message.reply_text("❌ فایل ژ 20MB مەزنترە، بوت نەشێت دابگریت.")
        return IPA

    status_msg = await update.message.reply_text("⏳ فایل دهێنە داگرتن و ئیمزاکرن...")

    tmpdir = tempfile.mkdtemp(prefix="zsign_")
    try:
        prov_path = os.path.join(tmpdir, "cert.mobileprovision")
        p12_path = os.path.join(tmpdir, "cert.p12")
        ipa_in = os.path.join(tmpdir, "input.ipa")
        ipa_out = os.path.join(tmpdir, "signed.ipa")

        for file_id, path in (
            (context.user_data["mobileprov_id"], prov_path),
            (context.user_data["p12_id"], p12_path),
            (doc.file_id, ipa_in),
        ):
            tg_file = await context.bot.get_file(file_id)
            await tg_file.download_to_drive(path)

        process = await asyncio.create_subprocess_exec(
            "zsign",
            "-k", p12_path,
            "-p", context.user_data["password"],
            "-m", prov_path,
            "-o", ipa_out,
            ipa_in,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout=300)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            await status_msg.edit_text("❌ ئیمزاکرن گەلەک درێژ بوو. /start بکە.")
            return ConversationHandler.END

        if process.returncode != 0 or not os.path.exists(ipa_out):
            logging.error("zsign failed: %s", output.decode(errors="replace"))
            await status_msg.edit_text("❌ ئیمزاکرن سەرنەکەفت. فایل و پاسۆردی پشکنە و /start بکە.")
            return ConversationHandler.END

        if os.path.getsize(ipa_out) > 50 * 1024 * 1024:
            await status_msg.edit_text("❌ فایلێ ئیمزاکری ژ 50MB مەزنترە، بوت نەشێت فرێکەت.")
            return ConversationHandler.END

        with open(ipa_out, "rb") as f:
            await update.message.reply_document(
                document=f,
                filename=f"signed_{doc.file_name}",
                caption="✅ ئیمزاکرن سەرکەفت.",
                read_timeout=120,
                write_timeout=120,
            )
        await status_msg.delete()
    except Exception:
        logging.exception("Signing error")
        await status_msg.edit_text("❌ هەڵەیەک چێبوو. /start بکە و دووبارە تاقی بکە.")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("هاتە هەلوەشاندن. /start بکە.")
    return ConversationHandler.END


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set")

    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            CallbackQueryHandler(check_join_callback, pattern="^check_join$"),
        ],
        states={
            MOBILEPROV: [MessageHandler(filters.Document.ALL, receive_mobileprov)],
            P12: [MessageHandler(filters.Document.ALL, receive_p12)],
            PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_password)],
            IPA: [MessageHandler(filters.Document.ALL, receive_ipa_and_sign)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    app.run_polling()


if __name__ == "__main__":
    main()
