import asyncio
import html
import logging
import os
import plistlib
import re
import secrets
import shutil
import tempfile
import zipfile
import urllib.request
from urllib.parse import quote

from aiohttp import web

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    PicklePersistence,
    filters,
)
from telethon import TelegramClient
from telethon.sessions import MemorySession

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_ID = os.getenv("API_ID", "").strip()
API_HASH = os.getenv("API_HASH", "").strip()
DATA_DIR = os.getenv("DATA_DIR", "/data" if os.path.isdir("/data") else ".")
MAX_BYTES = 2000 * 1024 * 1024  # Telegram bot limit over MTProto
DOMAIN = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
PORT = int(os.getenv("PORT", "8080"))
PUBLIC_DIR = os.path.join(tempfile.gettempdir(), "public")
LINK_TTL = 3600  # seconds
REQUIRED_CHANNELS = ["@zarkov_exe3", "@Zarkov_exe"]

MOBILEPROV, P12, PASSWORD, IPA = range(4)

# Used only to transfer large files; updates are handled by python-telegram-bot
mt: TelegramClient


PAGE = """<!doctype html>
<html lang="ku" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Zarkov • __TITLE__</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:24px;
font-family:-apple-system,system-ui,sans-serif;color:#fff;
background:radial-gradient(circle at 15% 15%,#7c3aed 0,transparent 45%),
radial-gradient(circle at 85% 85%,#0ea5e9 0,transparent 45%),#0b0b1a}
.card{width:100%;max-width:380px;text-align:center;padding:36px 26px;border-radius:28px;
background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.18);
-webkit-backdrop-filter:blur(20px);backdrop-filter:blur(20px);box-shadow:0 24px 60px rgba(0,0,0,.45)}
.icon{width:96px;height:96px;margin:0 auto 18px;border-radius:24px;display:flex;align-items:center;
justify-content:center;font-size:48px;font-weight:800;background:linear-gradient(135deg,#8b5cf6,#06b6d4)}
h1{font-size:24px;overflow-wrap:anywhere}
p{opacity:.7;margin:8px 0 26px}
a{display:block;padding:15px;margin-top:12px;border-radius:16px;text-decoration:none;color:#fff;font-size:18px;font-weight:700}
.install{background:linear-gradient(90deg,#8b5cf6,#06b6d4)}
.channel{background:rgba(255,255,255,.12)}
small{display:block;margin-top:20px;opacity:.55;line-height:1.7}
</style>
</head>
<body>
<main class="card">
<div class="icon">Z</div>
<h1>__TITLE__</h1>
<p>وەشان __VERSION__</p>
<a class="install" href="__LINK__">📲 دامەزراندن</a>
<a class="channel" href="https://t.me/zarkov_exe3">📢 چەنالێ مە @zarkov_exe3</a>
<small>لاپەڕێ د Safari دا ڤەکە. ئەڤ لینکە بۆ 1 دەمژمێر کار دکەت.</small>
</main>
</body>
</html>"""


def app_info(ipa):
    with zipfile.ZipFile(ipa) as z:
        entry = next(n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n))
        info = plistlib.loads(z.read(entry))
    return {
        "bundle-identifier": info["CFBundleIdentifier"],
        "bundle-version": str(info.get("CFBundleShortVersionString", "1.0")),
        "kind": "software",
        "title": info.get("CFBundleDisplayName") or info.get("CFBundleName") or "App",
    }


def publish(ipa):
    """Move the signed IPA to the web folder and return the install page URL."""
    meta = app_info(ipa)
    token = secrets.token_urlsafe(16)
    folder = os.path.join(PUBLIC_DIR, token)
    os.makedirs(folder)
    shutil.move(ipa, os.path.join(folder, "app.ipa"))
    base = f"https://{DOMAIN}/f/{token}"
    manifest = {"items": [{
        "assets": [{"kind": "software-package", "url": f"{base}/app.ipa"}],
        "metadata": meta,
    }]}
    with open(os.path.join(folder, "manifest.plist"), "wb") as f:
        plistlib.dump(manifest, f)
    link = "itms-services://?action=download-manifest&url=" + quote(f"{base}/manifest.plist", safe="")
    page = (PAGE.replace("__TITLE__", html.escape(str(meta["title"])))
            .replace("__VERSION__", html.escape(meta["bundle-version"]))
            .replace("__LINK__", link))
    with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    asyncio.get_running_loop().call_later(LINK_TTL, shutil.rmtree, folder, True)
    return f"{base}/index.html"


def has_cert(context) -> bool:
    return all(k in context.user_data for k in ("prov_id", "p12_id", "password"))


async def is_subscribed(user_id, context) -> bool:
    for ch in REQUIRED_CHANNELS:
        try:
            member = await context.bot.get_chat_member(ch, user_id)
            if member.status in ("left", "kicked"):
                return False
        except Exception:
            logging.exception("Membership check failed: %s", ch)
            return False
    return True


CHANNEL_URL = "https://t.me/zarkov_exe3"
SITE_URL = "https://zarkov569.github.io"


def join_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("جۆین @zarkov_exe3", url="https://t.me/zarkov_exe3")],
        [InlineKeyboardButton("جۆین @Zarkov_exe", url="https://t.me/Zarkov_exe")],
        [InlineKeyboardButton("پشکنین بکە ✅", callback_data="check_join")],
    ])


def menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ ئیمزاکرنا فایلی", callback_data="do_sign")],
        [InlineKeyboardButton("🔄 گۆڕینا سێرتیفیکەتی", callback_data="newcert")],
        [InlineKeyboardButton("📢 چەنالێ مە", url=CHANNEL_URL)],
        [InlineKeyboardButton("🌐 سایتێ فایلان", url=SITE_URL)],
    ])


async def send_menu(chat, context) -> int:
    if has_cert(context):
        await chat.send_message("✅ سێرتیفیکەتێ تە هەلگرتییە.", reply_markup=menu_keyboard())
        return IPA
    await chat.send_message(
        "👋 خێر بێی! هەنگاڤا 1/4: فایلێ .mobileprovision فرێکە.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📢 چەنالێ مە", url=CHANNEL_URL)],
            [InlineKeyboardButton("🌐 سایتێ فایلان", url=SITE_URL)],
        ]),
    )
    return MOBILEPROV


async def next_step(update, context) -> int:
    chat = update.effective_chat
    if not await is_subscribed(update.effective_user.id, context):
        await chat.send_message("دڤێت ئێکەمجار جۆینی هەردوو چەنالان ببی:", reply_markup=join_keyboard())
        return ConversationHandler.END
    return await send_menu(chat, context)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await next_step(update, context)


async def check_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    return await next_step(update, context)


async def new_cert(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.clear()
    return await next_step(update, context)


async def do_sign_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    if not has_cert(context):
        return await next_step(update, context)
    await query.edit_message_text("📎 فایلێ .ipa یان لینکێ وی فرێکە.")
    return IPA


async def receive_prov(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    doc = update.message.document
    if not (doc.file_name or "").lower().endswith(".mobileprovision"):
        await update.message.reply_text("❌ تەنێ فایلێ .mobileprovision فرێکە.")
        return MOBILEPROV
    context.user_data["prov_id"] = doc.file_id
    await update.message.reply_text("هەنگاڤا 2/4: فایلێ .p12 فرێکە.")
    return P12


async def receive_p12(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    doc = update.message.document
    if not (doc.file_name or "").lower().endswith(".p12"):
        await update.message.reply_text("❌ تەنێ فایلێ .p12 فرێکە.")
        return P12
    context.user_data["p12_id"] = doc.file_id
    await update.message.reply_text("هەنگاڤا 3/4: پاسۆردێ .p12 بنڤیسە.")
    return PASSWORD


async def receive_password(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["password"] = update.message.text.strip()
    try:
        await update.message.delete()
    except Exception:
        logging.warning("Could not delete password message")
    await context.application.update_persistence()
    await update.effective_chat.send_message("✅ سێرتیفیکەت هاتە هەلگرتن. نوکە .ipa یان لینکێ وی فرێکە.")
    return IPA


def download_url(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(path, "wb") as out:
        total = 0
        while chunk := resp.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_BYTES:
                raise ValueError("فایل ژ 2GB مەزنترە")
            out.write(chunk)


async def sign_ipa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    msg = update.message
    if not await is_subscribed(update.effective_user.id, context):
        await msg.reply_text("دڤێت د هەردوو چەنالان دا مابی:", reply_markup=join_keyboard())
        return ConversationHandler.END
    if not has_cert(context):
        return await next_step(update, context)

    doc = msg.document
    url = (msg.text or "").strip()
    if doc:
        name = os.path.basename(doc.file_name or "")
        if not name.lower().endswith(".ipa"):
            await msg.reply_text("❌ تەنێ فایلێ .ipa فرێکە.")
            return IPA
        if doc.file_size and doc.file_size > MAX_BYTES:
            await msg.reply_text("❌ فایل ژ 2GB مەزنترە.")
            return IPA
    elif re.match(r"^https?://\S+$", url):
        name = "app.ipa"
    else:
        await msg.reply_text("❌ فایلێ .ipa یان لینکێ https فرێکە.")
        return IPA

    status = await msg.reply_text("⬇️ داگرتن...")
    tmp = tempfile.mkdtemp(prefix="zsign_")
    try:
        prov = os.path.join(tmp, "cert.mobileprovision")
        p12 = os.path.join(tmp, "cert.p12")
        ipa_in = os.path.join(tmp, "input.ipa")
        ipa_out = os.path.join(tmp, f"signed_{name}")

        for file_id, path in ((context.user_data["prov_id"], prov), (context.user_data["p12_id"], p12)):
            f = await context.bot.get_file(file_id)
            await f.download_to_drive(path)

        if doc:
            source = await mt.get_messages(None, ids=msg.message_id)
            await mt.download_media(source, file=ipa_in)
        else:
            await asyncio.to_thread(download_url, url, ipa_in)

        await status.edit_text("✍️ ئیمزاکرن...")
        proc = await asyncio.create_subprocess_exec(
            "zsign", "-k", p12, "-p", context.user_data["password"], "-m", prov,
            "-o", ipa_out, ipa_in,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output, _ = await asyncio.wait_for(proc.communicate(), timeout=1800)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

        if proc.returncode != 0 or not os.path.exists(ipa_out):
            tail = output.decode(errors="replace")[-600:]
            await status.edit_text(f"❌ ئیمزا نەبوو:\n{tail}\n\nبۆ گوهۆڕینا سێرتیفیکەتی: /newcert")
            return IPA

        os.remove(ipa_in)
        if os.path.getsize(ipa_out) > MAX_BYTES:
            await status.edit_text("❌ فایلێ ئیمزاکری ژ 2GB مەزنترە.")
            return IPA

        page_url = publish(ipa_out)
        await status.edit_text(
            "✅ ئیمزا بوو. دوگمەیێ داگرە و ل Safari ڤەکە (بۆ 1 دەمژمێر کار دکەت).",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📲 Install", url=page_url)],
                [InlineKeyboardButton("✍️ ئیمزاکرنا فایلەکێ دی", callback_data="do_sign")],
                [InlineKeyboardButton("📢 چەنالێ مە", url=CHANNEL_URL)],
            ]),
        )
    except Exception as e:
        logging.exception("Signing failed")
        await status.edit_text(f"❌ هەڵە: {str(e)[:300]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return IPA


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("هاتە هەلوەشاندن. /start")
    return ConversationHandler.END


async def post_init(app: Application):
    global mt
    mt = TelegramClient(MemorySession(), int(API_ID), API_HASH, receive_updates=False)
    await mt.start(bot_token=BOT_TOKEN)

    os.makedirs(PUBLIC_DIR, exist_ok=True)
    server = web.Application()
    server.router.add_static("/f/", PUBLIC_DIR)
    runner = web.AppRunner(server, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()


async def post_shutdown(app: Application):
    await mt.disconnect()


def main():
    if not (BOT_TOKEN and API_ID and API_HASH and DOMAIN):
        raise RuntimeError("Set BOT_TOKEN, API_ID, API_HASH and generate a Railway domain")

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .persistence(PicklePersistence(os.path.join(DATA_DIR, "bot_data.pickle")))
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    text = filters.TEXT & ~filters.COMMAND
    link = filters.Regex(r"^https?://\S+$")
    app.add_handler(ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            CommandHandler("newcert", new_cert),
            CallbackQueryHandler(check_join, pattern="^check_join$"),
            CallbackQueryHandler(new_cert, pattern="^newcert$"),
            CallbackQueryHandler(do_sign_button, pattern="^do_sign$"),
            MessageHandler(filters.Document.FileExtension("ipa") | link, sign_ipa, block=False),
        ],
        states={
            MOBILEPROV: [MessageHandler(filters.Document.ALL, receive_prov)],
            P12: [MessageHandler(filters.Document.ALL, receive_p12)],
            PASSWORD: [MessageHandler(text, receive_password)],
            IPA: [MessageHandler(filters.Document.ALL | text, sign_ipa, block=False)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    ))
    app.run_polling()


if __name__ == "__main__":
    main()
