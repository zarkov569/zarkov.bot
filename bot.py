import os
import re
import shutil
import subprocess
import tempfile
import logging
import urllib.request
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

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BASE_URL = os.getenv("BOT_API_URL", "").strip()
BASE_FILE_URL = os.getenv("BOT_API_FILE_URL", "").strip()
MAX_SEND_BYTES = int(os.getenv("MAX_SEND_MB", "50")) * 1024 * 1024
TELEGRAM_MAX_DOWNLOAD = 20 * 1024 * 1024
REQUIRED_CHANNELS = ["@zarkov_exe3", "@Zarkov_exe"]

MOBILEPROV, P12, PASSWORD, IPA = range(4)


def is_valid_url(text: str) -> bool:
    return bool(re.match(r"^https?://\S+$", (text or "").strip()))


async def is_subscribed(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    for ch in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(chat_id=ch, user_id=user_id)
            if member.status in ("left", "kicked"):
                return False
        except Exception:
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
    if not doc or not doc.file_name.lower().endswith(".mobileprovision"):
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
    if not doc or not doc.file_name.lower().endswith(".p12"):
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
    await update.message.reply_text(
        "✅ هەنگاڤا 4/4: نوکە فایلێ **.ipa** فرێکە (تا 20MB)، یان بۆ فایلێن گران **لینکێ ڕاستەوخۆ** یێ `.ipa` بنڤیسە.",
        parse_mode="Markdown",
    )
    return IPA


def download_url_to_file(url: str, dest_path: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(dest_path, "wb") as out:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)


async def receive_ipa_and_sign(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    if not await is_subscribed(user.id, context):
        await update.message.reply_text(
            "دڤێت د هەردوو چەنالان دا مابیی:",
            reply_markup=join_keyboard(),
        )
        return ConversationHandler.END

    doc = update.message.document
    text_url = (update.message.text or "").strip()

    use_url = False
    out_name = "signed_app.ipa"

    if doc:
        if not doc.file_name.lower().endswith(".ipa"):
            await update.message.reply_text("❌ تکایە تەنێ فایلەکێ **.ipa** فرێکە.", parse_mode="Markdown")
            return IPA
        if doc.file_size and doc.file_size > TELEGRAM_MAX_DOWNLOAD and not BASE_FILE_URL:
            await update.message.reply_text(
                "⚠️ ئەڤ فایلە ژ **20 MB** مەزنترە و تیلیگرام ڕێکا داگرتنا وێ ب ڕێکا بوتی نادەت.\n"
                "تکایە **لینکێ ڕاستەوخۆ** یێ `.ipa` بنڤیسە.",
                parse_mode="Markdown",
            )
            return IPA
        out_name = f"signed_{doc.file_name}"
    elif is_valid_url(text_url):
        use_url = True
        clean_name = text_url.split("?")[0].split("/")[-1] or "app.ipa"
        if not clean_name.lower().endswith(".ipa"):
            clean_name = "app.ipa"
        out_name = f"signed_{clean_name}"
    else:
        await update.message.reply_text(
            "❌ فایلەکێ `.ipa` فرێکە یان لینکەکێ دروست یێ `https://...` بنڤیسە.",
            parse_mode="Markdown",
        )
        return IPA

    status_msg = await update.message.reply_text("⏳ فایل دهێتە داگرتن و ئیمزاکرن ب `zsign`...", parse_mode="Markdown")

    tmpdir = tempfile.mkdtemp(prefix="zsign_")
    try:
        prov_path = os.path.join(tmpdir, "cert.mobileprovision")
        p12_path = os.path.join(tmpdir, "cert.p12")
        ipa_in_path = os.path.join(tmpdir, "input.ipa")
        ipa_out_path = os.path.join(tmpdir, out_name)

        prov_file = await context.bot.get_file(context.user_data["mobileprov_id"])
        p12_file = await context.bot.get_file(context.user_data["p12_id"])
        await prov_file.download_to_drive(prov_path)
        await p12_file.download_to_drive(p12_path)

        if use_url:
            await status_msg.edit_text("⬇️ داگرتنا فایلێ گران ژ لینکێ...")
            download_url_to_file(text_url, ipa_in_path)
        else:
            ipa_file = await doc.get_file()
            await ipa_file.download_to_drive(ipa_in_path)

        await status_msg.edit_text("✍️ ئیمزاکرن ب `zsign`...", parse_mode="Markdown")
        password = context.user_data["password"]
        cmd = [
            "zsign",
            "-k", p12_path,
            "-p", password,
            "-m", prov_path,
            "-o", ipa_out_path,
            ipa_in_path,
        ]

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if os.path.exists(ipa_in_path):
            os.remove(ipa_in_path)

        if proc.returncode != 0 or not os.path.exists(ipa_out_path):
            err_tail = (proc.stderr or proc.stdout or "Unknown error")[-600:]
            await status_msg.edit_text(f"❌ Sign نەبوو:\n`{err_tail}`", parse_mode="Markdown")
            return ConversationHandler.END

        out_size = os.path.getsize(ipa_out_path)
        if out_size > MAX_SEND_BYTES and not BASE_URL:
            size_mb = out_size / (1024 * 1024)
            await status_msg.edit_text(
                f"✅ فایل ئیمزا بوو ({size_mb:.1f} MB)، بەلێ سنوورێ فرێکرنا بوتی {MAX_SEND_BYTES // (1024*1024)} MB یە.\n"
                "بۆ فرێکرنا یاریێن گرانتر دڤێت **Local Bot API Server** یان **Uploadـکرنا دەرەکی** چالاک بکەی."
            )
            return ConversationHandler.END

        await status_msg.edit_text("📤 دهێتە فرێکرن...")
        with open(ipa_out_path, "rb") as f:
            await update.message.reply_document(
                document=f,
                filename=out_name,
                caption="✅ ب سەرکەفتی ئیمزا بوو! بۆ دەستپێکرنا جارەکا دی `/start` بنێرە.",
            )
        await status_msg.delete()

    except Exception as e:
        await status_msg.edit_text(f"❌ هەڵە چێبوو: `{str(e)[:400]}`", parse_mode="Markdown")
    finally:
        context.user_data.clear()
        shutil.rmtree(tmpdir, ignore_errors=True)

    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("هاتە هەلوەشاندن. بۆ دەستپێکرنێ `/start` بنێرە.", parse_mode="Markdown")
    return ConversationHandler.END


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in environment variables.")

    builder = Application.builder().token(BOT_TOKEN)
    if BASE_URL:
        builder = builder.base_url(BASE_URL)
    if BASE_FILE_URL:
        builder = builder.base_file_url(BASE_FILE_URL)

    app = (
        builder.read_timeout(600)
        .write_timeout(600)
        .connect_timeout(120)
        .build()
    )

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            MOBILEPROV: [MessageHandler(filters.Document.ALL, receive_mobileprov)],
            P12: [MessageHandler(filters.Document.ALL, receive_p12)],
            PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_password)],
            IPA: [
                MessageHandler(
                    filters.Document.ALL | (filters.TEXT & ~filters.COMMAND),
                    receive_ipa_and_sign,
                )
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel), CommandHandler("start", start)],
    )

    app.add_handler(CallbackQueryHandler(check_join_callback, pattern="^check_join$"))
    app.add_handler(conv)

    logging.info("Bot is running...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
