import asyncio
import base64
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
from telegram.error import TelegramError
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
PUBLIC_DIR = os.getenv("PUBLIC_DIR", os.path.join(DATA_DIR, "public"))
REQUIRED_CHANNELS = ["@zarkov_exe3", "@Zarkov_exe"]

ADMIN_IDS = {
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}

MOBILEPROV, P12, PASSWORD, IPA = range(4)

# Used only to transfer large files; updates are handled by python-telegram-bot
mt: TelegramClient


PAGE = """<!doctype html>
<html lang="ku" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Zarkov • __TITLE__</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Rubik:wght@400;600;800&family=Noto+Kufi+Arabic:wght@400;600;800&display=swap" rel="stylesheet">
<style>
:root{color-scheme:dark}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:28px;
font-family:'Noto Kufi Arabic','Rubik',-apple-system,system-ui,sans-serif;color:#fff;
padding-top:calc(28px + env(safe-area-inset-top,0px));
padding-bottom:calc(28px + env(safe-area-inset-bottom,0px));
background:
  radial-gradient(circle at 12% 10%,#7c3aed 0,transparent 42%),
  radial-gradient(circle at 90% 15%,#06b6d4 0,transparent 40%),
  radial-gradient(circle at 50% 100%,#1e1b4b 0,transparent 55%),
  #07060f}
.card{width:100%;max-width:400px;text-align:center;padding:38px 28px 32px;border-radius:30px;
background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.16);
-webkit-backdrop-filter:blur(24px);backdrop-filter:blur(24px);
box-shadow:0 30px 70px rgba(0,0,0,.5), inset 0 1px 0 rgba(255,255,255,.08)}
.icon{width:112px;height:112px;margin:0 auto 20px;border-radius:28px;overflow:hidden;
display:flex;align-items:center;justify-content:center;font-size:52px;font-weight:800;
background:linear-gradient(135deg,#8b5cf6,#06b6d4);
box-shadow:0 14px 34px rgba(124,58,237,.45)}
.icon img{width:100%;height:100%;object-fit:cover;display:block}
h1{font-size:25px;font-weight:800;overflow-wrap:anywhere}
.ver{opacity:.6;margin:6px 0 2px;font-size:14px}
.badge{display:inline-block;margin:14px 0 26px;padding:6px 16px;border-radius:999px;font-size:12px;
letter-spacing:.06em;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.14);color:#b9f5c9}
a{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;
padding:20px 18px;margin-top:14px;border-radius:20px;text-decoration:none;color:#fff}
.install{background:linear-gradient(90deg,#8b5cf6,#6366f1,#06b6d4);
box-shadow:0 16px 36px rgba(99,102,241,.45);font-size:21px;font-weight:800}
.install .sub{font-size:13px;font-weight:400;opacity:.85}
.channel{background:rgba(255,255,255,.1);font-size:16px;font-weight:600;flex-direction:row;gap:8px}
small{display:block;margin-top:22px;opacity:.55;line-height:1.8;font-size:13px}
small b{color:#c4b5fd}
</style>
</head>
<body>
<main class="card">
<div class="icon">__ICON__</div>
<h1>__TITLE__</h1>
<div class="ver">Version __VERSION__ • وەشان __VERSION__</div>
<span class="badge">✅ Signed &amp; Ready • ئیمزاکری و ئامادەیە</span>
<a class="install" href="__LINK__">
  <span>📲 Install Now</span>
  <span class="sub">دامەزراندنا ئەپی</span>
</a>
<a class="channel" href="https://t.me/zarkov_exe3">📢 Channel • چەنالێ مە @zarkov_exe3</a>
<small>Open this page in <b>Safari</b> and tap Install.<br>ئەڤ لاپەڕە د Safari دا ڤەکە و Install لێبدە. • لینکێ هەتاهەتایی.</small>
</main>
</body>
</html>"""


def extract_icon(z, app_dir, info):
    """Best-effort extraction of the app's icon PNG bytes from the IPA, or None."""
    try:
        icons_dict = info.get("CFBundleIcons") or {}
        primary = (icons_dict.get("CFBundlePrimaryIcon") or {})
        names = primary.get("CFBundleIconFiles") or info.get("CFBundleIconFiles") or []
        names = list(names) + ["AppIcon60x60", "AppIcon", "Icon"]
        all_files = z.namelist()
        candidates = []
        for n in names:
            base = n.rsplit(".", 1)[0]
            candidates += [f for f in all_files if f.startswith(app_dir + base) and f.lower().endswith(".png")]
        if not candidates:
            candidates = [f for f in all_files if f.startswith(app_dir) and "icon" in f.lower() and f.lower().endswith(".png")]
        if not candidates:
            return None
        best = max(candidates, key=lambda f: z.getinfo(f).file_size)
        return z.read(best)
    except Exception:
        logging.warning("Icon extraction failed", exc_info=True)
        return None


def app_info(ipa):
    with zipfile.ZipFile(ipa) as z:
        entry = next(n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n))
        app_dir = entry.rsplit("/", 1)[0] + "/"
        info = plistlib.loads(z.read(entry))
        icon_bytes = extract_icon(z, app_dir, info)
    return {
        "bundle-identifier": info["CFBundleIdentifier"],
        "bundle-version": str(info.get("CFBundleShortVersionString", "1.0")),
        "kind": "software",
        "title": info.get("CFBundleDisplayName") or info.get("CFBundleName") or "App",
        "icon_bytes": icon_bytes,
    }


def publish(ipa):
    """Move the signed IPA to the persistent web folder and return the install page URL."""
    meta = app_info(ipa)
    token = secrets.token_urlsafe(16)
    folder = os.path.join(PUBLIC_DIR, token)
    os.makedirs(folder, exist_ok=True)
    shutil.move(ipa, os.path.join(folder, "app.ipa"))
    base = f"https://{DOMAIN}/f/{token}"
    manifest = {"items": [{
        "assets": [{"kind": "software-package", "url": f"{base}/app.ipa"}],
        "metadata": meta,
    }]}
    with open(os.path.join(folder, "manifest.plist"), "wb") as f:
        plistlib.dump(manifest, f)
    link = "itms-services://?action=download-manifest&url=" + quote(f"{base}/manifest.plist", safe="")
    title = str(meta["title"])
    if meta.get("icon_bytes"):
        b64 = base64.b64encode(meta["icon_bytes"]).decode()
        icon_html = f'<img src="data:image/png;base64,{b64}" alt="">'
    else:
        icon_html = html.escape(title[:1].upper() or "Z")
    page = (PAGE.replace("__TITLE__", html.escape(title))
            .replace("__VERSION__", html.escape(meta["bundle-version"]))
            .replace("__ICON__", icon_html)
            .replace("__LINK__", link))
    with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    return f"{base}/index.html"


def has_cert(context) -> bool:
    return all(k in context.user_data for k in ("prov_id", "p12_id", "password"))


def register_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat or chat.type != "private":
        return
    users = context.bot_data.setdefault("users", set())
    users.add(user.id)


def is_admin(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in ADMIN_IDS)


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


def menu_keyboard(user_id: int | None = None):
    rows = [
        [InlineKeyboardButton("✍️ ئیمزاکرنا فایلی", callback_data="do_sign")],
        [InlineKeyboardButton("🔄 گۆڕینا سێرتیفیکەتی", callback_data="newcert")],
        [InlineKeyboardButton("📢 چەنالێ مە", url=CHANNEL_URL)],
        [InlineKeyboardButton("🌐 سایتێ فایلان", url=SITE_URL)],
    ]
    if user_id is not None and user_id in ADMIN_IDS:
        rows.append([InlineKeyboardButton("📣 Broadcast", callback_data="admin_broadcast_help")])
    return InlineKeyboardMarkup(rows)


async def send_menu(chat, context) -> int:
    if has_cert(context):
        await chat.send_message("✅ سێرتیفیکەتێ تە هەلگرتییە.", reply_markup=menu_keyboard(chat.id))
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
    register_user(update, context)
    chat = update.effective_chat
    if not await is_subscribed(update.effective_user.id, context):
        await chat.send_message("دڤێت ئێکەمجار جۆینی هەردوو چەنالان ببی:", reply_markup=join_keyboard())
        return ConversationHandler.END
    return await send_menu(chat, context)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await next_step(update, context)


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update, context)
    if not is_admin(update):
        await update.message.reply_text("⛔ ئەڤ فەرمانە بتنێ بۆ ئەدمینی یە.")
        return
    users = context.bot_data.get("users", set())
    await update.message.reply_text(f"📊 کۆی بەکارهێنەرێن تۆمارکری: <b>{len(users)}</b>", parse_mode="HTML")


async def admin_broadcast_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    if not is_admin(update):
        await q.edit_message_text("⛔ بتنێ بۆ ئەدمینی یە.")
        return
    users_count = len(context.bot_data.get("users", set()))
    await q.message.reply_text(
        f"📣 بەکارهێنەر: <b>{users_count}</b>\n"
        "بۆ ناردنێ:\n"
        "• <code>/broadcast نامەیا تە</code>\n"
        "• یان Reply ل سەر وێنە/فایل و <code>/broadcast</code>",
        parse_mode="HTML",
    )


async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    register_user(update, context)
    msg = update.message
    if not is_admin(update):
        await msg.reply_text("⛔ ئەڤ فەرمانە بتنێ بۆ ئەدمینی یە.")
        return

    users = list(context.bot_data.get("users", set()))
    if not users:
        await msg.reply_text("📭 هیچ بەکارهێنەرەک د لیستەیێ دا نینە.")
        return

    reply = msg.reply_to_message
    text = " ".join(context.args).strip() if context.args else ""

    if not reply and not text:
        await msg.reply_text(
            "⚠️ شێوازێ بکارئینانێ:\n"
            "• <code>/broadcast نامەیا تە</code>\n"
            "• یان Reply ل سەر وێنە/فایل/نامەیەکێ بکە و بنڤیسە <code>/broadcast</code>",
            parse_mode="HTML",
        )
        return

    status = await msg.reply_text(f"📣 دەستپێکر بۆ {len(users)} بەکارهێنەران...")
    sent, failed = 0, 0

    for uid in users:
        try:
            if reply:
                await reply.copy(chat_id=uid, caption=text or reply.caption)
            else:
                await context.bot.send_message(chat_id=uid, text=text)
            sent += 1
            await asyncio.sleep(0.05)
        except TelegramError:
            failed += 1

    await status.edit_text(
        f"✅ Broadcast تەمام بوو:\n"
        f"• گەهشت: <b>{sent}</b>\n"
        f"• نەگەهشت (Block/Inactive): <b>{failed}</b>",
        parse_mode="HTML",
    )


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
    register_user(update, context)
    doc = update.message.document
    if not (doc.file_name or "").lower().endswith(".mobileprovision"):
        await update.message.reply_text("❌ تەنێ فایلێ .mobileprovision فرێکە.")
        return MOBILEPROV
    context.user_data["prov_id"] = doc.file_id
    await update.message.reply_text("هەنگاڤا 2/4: فایلێ .p12 فرێکە.")
    return P12


async def receive_p12(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    register_user(update, context)
    doc = update.message.document
    if not (doc.file_name or "").lower().endswith(".p12"):
        await update.message.reply_text("❌ تەنێ فایلێ .p12 فرێکە.")
        return P12
    context.user_data["p12_id"] = doc.file_id
    await update.message.reply_text("هەنگاڤا 3/4: پاسۆردێ .p12 بنڤیسە.")
    return PASSWORD


async def receive_password(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    register_user(update, context)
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
    register_user(update, context)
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
            "✅ ئیمزا بوو. دوگمەیێ داگرە و ل Safari ڤەکە (لینکێ هەتاهەتایی).",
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
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CallbackQueryHandler(admin_broadcast_help, pattern="^admin_broadcast_help$"))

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
