import os
import re
import uuid
import yt_dlp
import subprocess
import asyncio

from dotenv import load_dotenv
load_dotenv()

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)
from telegram.error import BadRequest, Forbidden

# ================= CONFIG =================

BOT_TOKEN = os.getenv("FB_BOT_TOKEN")

ADMIN_ID = 1721427995
FORCE_CHANNEL = "@aditya_labs"
CREDIT_USERNAME = "@facebook_downloader_video_bot"

DOWNLOAD_DIR = "downloads"
USERS_FILE = "users.txt"

os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# =========================================

broadcast_cache = {}
pending_action = {}

# ================= UTILS =================

def extract_facebook_url(update: Update) -> str | None:
    text = update.message.text or update.message.caption or ""
    match = re.search(r"(https?://(?:www\.)?(facebook\.com|fb\.watch)[^\s]+)", text)
    return match.group(1) if match else None

def is_story_url(url: str) -> bool:
    return "/stories/" in url

def is_photo_post(url: str) -> bool:
    return any(x in url for x in ["/photo", "/photos", "/share/p", "pfbid"])

def save_user(user_id: int):
    if not os.path.exists(USERS_FILE):
        open(USERS_FILE, "w").close()

    with open(USERS_FILE, "r+") as f:
        users = f.read().splitlines()
        if str(user_id) not in users:
            f.write(f"{user_id}\n")

def get_all_users():
    if not os.path.exists(USERS_FILE):
        return []
    with open(USERS_FILE) as f:
        return f.read().splitlines()

async def is_joined(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        member = await context.bot.get_chat_member(FORCE_CHANNEL, user_id)
        return member.status in ("member", "administrator", "creator")
    except:
        return False

def join_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔔 Join Channel", url=f"https://t.me/{FORCE_CHANNEL[1:]}")],
        [InlineKeyboardButton("✅ Verify", callback_data="verify")]
    ])

async def send_join_message(update, context):
    await update.message.reply_text(
        "❌ Verification Failed!\n\n"
        "You are not a member of the channel.\n"
        "Please join the channel and verify again.",
        reply_markup=join_keyboard()
    )

# ================= WELCOME =================

async def send_welcome(user, context):
    name = user.first_name or "there"

    text = (
        f"<b>Hello {name} 👋🏻</b>\n\n"
        "<b>Welcome to Facebook Video Downloader Bot ⚡</b>\n\n"
        "<b>You can download high-quality Facebook videos & reels "
        "and extract MP3 audio — fast, clean, and reliable ✅</b>\n\n"
        "<b>How it works:</b>\n"
        "• Send any Facebook video or reel link\n"
        "• Get the video instantly\n"
        "• Optionally download MP3 audio 🎵\n\n"
        "<b>❤️ Glad to help you anytime!</b>\n\n"
        "<b>🔥 For more updates, tools & features — join our official channel:</b>\n"
        "<b>@aditya_labs</b>"
    )

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Add to Group", url=f"https://t.me/{CREDIT_USERNAME[1:]}?startgroup=true")],
        [InlineKeyboardButton("🔥 Official Channel", url="https://t.me/aditya_labs")]
    ])

    await context.bot.send_message(
        chat_id=user.id,
        text=text,
        reply_markup=keyboard,
        parse_mode="HTML"
    )

# ================= START =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    save_user(user_id)

    if update.message.chat.type == "private":
        if not await is_joined(user_id, context):
            pending_action[user_id] = {"type": "start"}
            await send_join_message(update, context)
            return

    await send_welcome(user, context)

# ================= VERIFY =================

async def verify_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if await is_joined(user_id, context):
        try:
            await query.message.delete()
        except:
            pass

        await context.bot.send_message(
            chat_id=user_id,
            text="✅ Verified!\nNow you can use the bot."
        )

        action = pending_action.pop(user_id, None)
        if action and action["type"] == "start":
            await send_welcome(query.from_user, context)
        elif action and action["type"] == "link":
            await handle_link(action["update"], context)

    else:
        try:
            await query.message.edit_text(
                "❌ Verification Failed!\n\n"
                "You are still not a member of the channel.\n"
                "Please join the channel and try again.",
                reply_markup=join_keyboard()
            )
        except BadRequest:
            pass

# ================= VIDEO =================

async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    save_user(user_id)

    # >>> ADDED (remember link before verify)
    if update.message.chat.type == "private":
        pending_action[user_id] = {"type": "link", "update": update}

    # verification sirf private chat mein
    if update.message.chat.type == "private":
        if not await is_joined(user_id, context):
            await send_join_message(update, context)
            return

    url = extract_facebook_url(update)
    if not url:
        return

    if is_story_url(url):
        await update.message.reply_text(
            "❌ Facebook Stories are not supported due to privacy restrictions."
        )
        return

    if is_photo_post(url):
        await update.message.reply_text(
            "❌ Some Facebook photo posts require login and cannot be downloaded."
        )
        return

    status = await update.message.reply_text("⏳ Downloading video...")

    uid = str(uuid.uuid4())
    video_path = f"{DOWNLOAD_DIR}/{uid}.mp4"

    ydl_opts = {
        "format": "b[ext=mp4]",
        "outtmpl": video_path,
        "quiet": True,
        "geo_bypass": True,
    }

    try:
        await asyncio.to_thread(download_video, ydl_opts, url)

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🎵 Download Song", callback_data=f"audio|{uid}")]
        ])

        caption = (
            "<b>Glad to help! ❤️</b>\n"
            f"<b>{CREDIT_USERNAME}</b>\n\n"
            "<b>For more tools & updates - @aditya_labs 🔥</b>"
        )

        await update.message.reply_document(
            document=open(video_path, "rb"),
            caption=caption,
            reply_markup=keyboard,
            parse_mode="HTML"
        )

        await status.delete()

    except Exception as e:
        await status.edit_text("❌ Failed to download video.")
        print("DOWNLOAD ERROR:", e)

def download_video(opts, url):
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])

# ================= AUDIO =================

async def audio_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    _, uid = query.data.split("|")
    video = f"{DOWNLOAD_DIR}/{uid}.mp4"
    audio = f"{DOWNLOAD_DIR}/{uid}.mp3"

    if not os.path.exists(video):
        await query.message.reply_text("❌ Video file not found.")
        return

    ext_status = await query.message.reply_text("🎧 Extracting audio...")

    try:
        process = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-i", video, "-vn", "-ab", "192k", "-ar", "44100", audio,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        await process.wait()

        if os.path.exists(audio):
            await query.message.reply_audio(
                audio=open(audio, "rb"),
                title="Downloaded Song"
            )
            await ext_status.delete()
        else:
            await ext_status.edit_text("❌ Audio extraction failed.")

    except Exception as e:
        print(e)
        await ext_status.edit_text("❌ Error processing audio.")

# ================= ADMIN PANEL =================

async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Statistics", callback_data="admin_stats")],
        [InlineKeyboardButton("📣 Broadcast", callback_data="admin_broadcast")]
    ])

    await update.message.reply_text("🛠️ Admin Panel", reply_markup=keyboard)

async def admin_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        return

    if query.data == "admin_stats":
        users = get_all_users()
        await query.message.reply_text(
            f"📊 Statistics\n\nTotal Users: {len(users)}\nActive Users: {len(users)}"
        )

    elif query.data == "admin_broadcast":
        broadcast_cache.pop(query.from_user.id, None)
        await query.message.reply_text("✍️ Send the broadcast message.")

async def broadcast_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    broadcast_cache[update.effective_user.id] = update.message.text

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Confirm", callback_data="confirm_broadcast")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel_broadcast")]
    ])

    await update.message.reply_text(
        f"⚠️ Confirm Broadcast\n\nPreview: {update.message.text[:50]}...",
        reply_markup=keyboard
    )

async def broadcast_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    admin_id = query.from_user.id
    message = broadcast_cache.pop(admin_id, None)

    try:
        await query.message.delete()
    except:
        pass

    if not message:
        return

    users = get_all_users()
    sent = failed = 0

    for uid in users:
        try:
            await context.bot.send_message(uid, message)
            sent += 1
        except:
            failed += 1

    await context.bot.send_message(
        admin_id,
        f"✅ Broadcast Sent\nDelivered: {sent}\nFailed: {failed}"
    )

async def broadcast_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    try:
        await query.message.delete()
    except:
        pass
    broadcast_cache.pop(query.from_user.id, None)
    await context.bot.send_message(
        query.from_user.id,
        "❌ Broadcast cancelled."
    )

# ================= MAIN =================

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))

    app.add_handler(CallbackQueryHandler(verify_callback, pattern="^verify$"))
    app.add_handler(CallbackQueryHandler(admin_buttons, pattern="^admin_"))
    app.add_handler(CallbackQueryHandler(audio_callback, pattern="^audio"))
    app.add_handler(CallbackQueryHandler(broadcast_confirm, pattern="^confirm_broadcast$"))
    app.add_handler(CallbackQueryHandler(broadcast_cancel, pattern="^cancel_broadcast$"))

    app.add_handler(MessageHandler(filters.Regex(r"(?i)(facebook\.com|fb\.watch)"), handle_link))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, broadcast_message))

    print("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()
