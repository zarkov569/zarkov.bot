import os
import shutil
import subprocess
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
    context.user_data["mobileprov_name"] = doc.file_name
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
    context.user_data["p12_name"] = doc.file_name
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
    if not doc or not doc.file_name.lower().endswith(".ipa"):
        await update.message.reply_text("❌ تکایە تەنێ فایلەکێ **.ipa** فرێکە.", parse_mode="Markdown")
        return IPA

    status_msg = await update.message.reply_text("⏳ فایل دهێنە داگرتن و ئیمزاکرن ب `zsign`...", parse_mode="Markdown")

    tmpdir = tempfile.mkdtemp(prefix="zsign_")
    try:
        prov_path = os.path.join(tmpdir, "cert.mobileprovision")
        p12_path = os.path.join(tmpdir, "cert.p12")
        ipa_in
