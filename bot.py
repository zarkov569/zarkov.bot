import os
import shutil
import asyncio
import logging
import tempfile
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
ZSIGN_BIN = shutil.which("zsign") or "/usr/local/bin/zsign"

CHANNELS = [
    {"username": "@zarkov_exe3", "url": "https://t.me/zarkov_exe3", "name": "چەنالێ 1 (Zarkov Exe 3)"},
    {"username": "@Zarkov_exe", "url": "https://t.me/Zarkov_exe", "name": "چەنالێ 2 (Zarkov Exe)"},
]

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)


async def is_subscribed(bot, user_id: int) -> bool:
    for ch in CHANNELS:
        try:
            member = await bot.get_chat_member(chat_id=ch["username"], user_id=user_id)
            if member.status in ["left", "kicked"]:
                return False
        except Exception as e:
            logging.error(f"Error checking {ch['username']}: {e}")
            return False
    return True


def get_join_keyboard():
    buttons = [[InlineKeyboardButton(f"📢 {ch['name']}", url=ch["url"])] for ch in CHANNELS]
    buttons.append([InlineKeyboardButton("✅ پشتراستكرن (من جۆین كر)", callback_data="check_sub")])
    return InlineKeyboardMarkup(buttons)


def get_main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ دەستپێكرنا Sign كرنا IPA", callback_data="start_sign")],
        [InlineKeyboardButton("🗑 پاككرنا داتایێن نوكە", callback_data="reset_job")],
    ])


def get_job_status_text(job: dict) -> str:
    ipa = "✅" if job.get("ipa") else "⬜"
    p12 = "✅" if job.get("p12") else "⬜"
    prov = "✅" if job.get("prov") else "⬜"
    pwd = "✅" if job.get("password") is not None else "⬜"
    return (
        "📦 **رەوشا فایلێن Sign كرنێ:**\n"
        f"{ipa} فایلێ `.ipa`\n"
        f"{p12} فایلێ `.p12`\n"
        f"{prov} فایلێ `.mobileprovision`\n"
        f"{pwd} پاسۆردێ سێرتیفكەیتی\n\n"
        "هەر گاڤەكێ هەر چوار تەمام بوون، بوت ب خۆ دەست ب Sign كرنێ دكەت."
    )


def ensure_user_dir(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> dict:
    jobs = context.bot_data.setdefault("jobs", {})
    if user_id not in jobs:
        work_dir = tempfile.mkdtemp(prefix=f"sign_{user_id}_")
        jobs[user_id] = {
            "dir": work_dir,
            "ipa": None,
            "p12": None,
            "prov": None,
            "password": None,
            "waiting_password": False,
        }
    return jobs[user_id]


def cleanup_user_job(user_id: int, context: ContextTypes.DEFAULT_TYPE):
    jobs = context.bot_data.get("jobs", {})
    job = jobs.pop(user_id, None)
    if job and job.get("dir") and os.path.exists(job["dir"]):
        shutil.rmtree(job["dir"], ignore_errors=True)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await is_subscribed(context.bot, user_id):
        await update.message.reply_text(
            "⚠️ **بۆ بكارئینانا بوتی، پێدڤییە ل دەستپێكێ هەردوو چەنالێن مە جۆین بكەی:**",
            reply_markup=get_join_keyboard(),
            parse_mode="Markdown",
        )
        return

    await update.message.reply_text(
        "👋 بخێرهاتی بۆ بوتێ **ZARKOV EXE** یێ Sign كرنا فایلێن iOS.",
        reply_markup=get_main_menu(),
        parse_mode="Markdown",
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if query.data == "check_sub":
        if await is_subscribed(context.bot, user_id):
            await query.edit_message_text(
                "✅ هەردوو چەنال هاتنە پشتراستكرن. نوكە دشێی دەست پێ بكەی:",
                reply_markup=get_main_menu(),
            )
        else:
            await query.message.reply_text(
                "❌ هێشتا هەردوو چەنال نەهاتینە جۆینكرن.",
                reply_markup=get_join_keyboard(),
            )
    elif query.data == "start_sign":
        job = ensure_user_dir(user_id, context)
        job["waiting_password"] = True
        await query.edit_message_text(
            "📥 فایلێن `.ipa`، `.p12` و `.mobileprovision` فرێبكە، و د نامەیەكێ دا **پاسۆردێ p12** بنڤیسە.\n\n"
            + get_job_status_text(job),
            reply_markup=get_main_menu(),
            parse_mode="Markdown",
        )
    elif query.data == "reset_job":
        cleanup_user_job(user_id, context)
        await query.edit_message_text(
            "🗑 داتایێن بەری هاتنە ژێبرن.",
            reply_markup=get_main_menu(),
        )


async def run_zsign(ipa_path: str, p12_path: str, prov_path: str, password: str, out_path: str) -> tuple[bool, str]:
    if not os.path.exists(ZSIGN_BIN):
        return False, "zsign ل سەر سێرڤەری نەهاتییە دابەزاندن (Dockerfile بكاربینە)."

    cmd = [
        ZSIGN_BIN,
        "-k", p12_path,
        "-m", prov_path,
        "-p", password,
        "-o", out_path,
        "-z", "5",
        ipa_path,
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    stdout, _ = await proc.communicate()
    output = stdout.decode("utf-8", errors="ignore")
    return proc.returncode == 0, output[-1500:]


async def maybe_sign(update: Update, context: ContextTypes.DEFAULT_TYPE, job: dict):
    if not (job.get("ipa") and job.get("p12") and job.get("prov") and job.get("password") is not None):
        return

    user_id = update.effective_user.id
    status_msg = await update.message.reply_text("⏳ دەست ب Sign كرنا فایلێ IPA كر... هیڤییە چاڤەڕێ بە.")

    ipa_name = Path(job["ipa"]).stem
    out_path = os.path.join(job["dir"], f"{ipa_name}-signed.ipa")

    ok, logs = await run_zsign(
        ipa_path=job["ipa"],
        p12_path=job["p12"],
        prov_path=job["prov"],
        password=job["password"],
        out_path=out_path,
    )

    if ok and os.path.exists(out_path):
        with open(out_path, "rb") as f:
            await update.message.reply_document(
                document=f,
                filename=f"{ipa_name}-signed.ipa",
                caption="✅ فایل ب سەركەفتی Sign بوو.",
            )
        await status_msg.edit_text("🎉 تەمام بوو.")
    else:
        await status_msg.edit_text(f"❌ Sign كرن سەرنەكەفت:\n`{logs}`", parse_mode="Markdown")

    cleanup_user_job(user_id, context)


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await is_subscribed(context.bot, user_id):
        await update.message.reply_text("⚠️ ل دەستپێكێ هەردوو چەنالان جۆین بكە:", reply_markup=get_join_keyboard())
        return

    doc = update.message.document
    fname = (doc.file_name or "").lower()
    job = ensure_user_dir(user_id, context)

    tg_file = await doc.get_file()
    dest_path = os.path.join(job["dir"], doc.file_name)
    await tg_file.download_to_drive(custom_path=dest_path)

    if fname.endswith(".ipa"):
        job["ipa"] = dest_path
    elif fname.endswith(".p12"):
        job["p12"] = dest_path
    elif fname.endswith(".mobileprovision"):
        job["prov"] = dest_path
    else:
        await update.message.reply_text("⚠️ بتنێ `.ipa`, `.p12`, یان `.mobileprovision` فرێبكە.")
        return

    await update.message.reply_text(get_job_status_text(job), parse_mode="Markdown")
    await maybe_sign(update, context, job)


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await is_subscribed(context.bot, user_id):
        return

    job = ensure_user_dir(user_id, context)
    if job.get("waiting_password"):
        job["password"] = update.message.text.strip()
        job["waiting_password"] = False
        await update.message.reply_text("🔑 پاسۆرد هاتە وەرگرتن.\n" + get_job_status_text(job), parse_mode="Markdown")
        await maybe_sign(update, context, job)


def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
