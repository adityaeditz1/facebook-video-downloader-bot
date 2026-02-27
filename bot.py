import os
import re
import uuid
import yt_dlp
import subprocess
import asyncio
import asyncpg
import html

from dotenv import load_dotenv
load_dotenv()

from telegram.error import Forbidden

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

# ================= CONFIG =================

BOT_TOKEN = os.getenv("FB_BOT_TOKEN")

CREDIT_USERNAME = "@facebook_downloader_video_bot"

DOWNLOAD_DIR = "downloads"

os.makedirs(DOWNLOAD_DIR, exist_ok=True)

ADMIN_ID = 1721427995

# Force Subscribe Configuration
FORCE_CHANNEL_USERNAME = "@aditya_labs"
FORCE_CHANNEL_ID = -1003644491983

DATABASE_URL = os.getenv("DATABASE_URL")
db_pool = None
BOT_ID = 4


# ================= FORCE JOIN CHECK =================

async def check_membership(user_id: int, context: ContextTypes.DEFAULT_TYPE):
    try:
        member = await context.bot.get_chat_member(
            chat_id=FORCE_CHANNEL_ID,
            user_id=user_id
        )
        return member.status in ["member", "administrator", "creator"]
    except:
        # ❌ Error aaye to NOT JOINED maanenge
        return False

async def force_verify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if await check_membership(user.id, context):
        return True

    buttons = [
        [InlineKeyboardButton(
            "🔔 Join Channel",
            url="https://t.me/aditya_labs"
        )],
        [InlineKeyboardButton(
            "✅ I've Joined",
            callback_data="check_subscription"
        )]
    ]

    text = (
        "🔒 <b>Access Restricted</b>\n\n"
        "Please join our official channel to use this bot."
    )

    if update.message:
        await update.message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode="HTML"
        )
    elif update.callback_query:
        await update.callback_query.message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode="HTML"
        )

    return False

# ================= /start (VERIFY ONLY) =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    name = user.first_name
    await save_user(user)

    if not await force_verify(update, context):
        return
    
    keyboard = [
        [InlineKeyboardButton("➕ ADD TO GROUP", url="https://t.me/InstaProSaver_Bot?startgroup=true")],
        [InlineKeyboardButton("🔥 OFFICIAL CHANNEL", url="https://t.me/aditya_labs")]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    # ✅ WELCOME MESSAGE (yahin aayega)
    msg = f"""
<b>Hello {name} 👋</b>

<b>Welcome to Facebook Video Downloader Bot ⚡</b>

<b>You can download high-quality Facebook videos & reels and extract MP3 audio — fast, clean, and reliable ✅</b>

<b>How it works:</b><blockquote>
• <b>Send any Facebook video or reel link</b>
• <b>Get the video instantly</b>
• <b>Optionally download MP3 audio 🎵</b></blockquote>

<b>❤️ Glad to help you anytime!</b>

🔥 <b>For more updates, tools & features — join our official channel: @aditya_labs</b>
"""
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=reply_markup)

async def save_user(user):
    async with db_pool.acquire() as conn:

        # users table
        await conn.execute(
        """
        INSERT INTO users (user_id, username, first_name, blocked)
        VALUES ($1, $2, $3, FALSE)
        ON CONFLICT (user_id)
        DO UPDATE SET username = EXCLUDED.username, first_name = EXCLUDED.first_name, blocked = FALSE, last_active = now()
        """,
            user.id,
            user.username,
            user.first_name
        )

        # user_bot_map table
        await conn.execute(
        """
            INSERT INTO user_bot_map (user_id, bot_id)
            VALUES ($1, $2)
            ON CONFLICT DO NOTHING
            """,
            user.id,
            BOT_ID
        )


# ================= /admin PANEL =================

async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    buttons = [
        [
            InlineKeyboardButton("📊 Statistics", callback_data="stats"),
            InlineKeyboardButton("📣 Broadcast", callback_data="broadcast")
        ]
    ]

    await update.message.reply_text(
        "🛠️ **Admin Panel**",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode="Markdown"
    )


# ================= CALLBACK ROUTER =================

async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    data = query.data

    # ================= VERIFY BUTTON =================
    if data == "check_subscription":
        user_joined = await check_membership(user_id, context)

        # ---------- NOT JOINED ----------
        if not user_joined:
            await query.answer("❌ You haven't joined yet!", show_alert=True)

            failed_msg = await query.message.reply_text(
                "❌ <b>Verification Failed!</b>\n\n"
                "Please join the channel and try again.",
                parse_mode="HTML"
            )

            # store ALL failed message ids
            failed_ids = context.user_data.get("failed_verify_msg_ids", [])
            failed_ids.append(failed_msg.message_id)
            context.user_data["failed_verify_msg_ids"] = failed_ids
            return

        # ---------- JOINED ----------
        await query.answer("✅ Verified!")

        # delete verify button message
        try:
            await query.message.delete()
        except:
            pass

        # delete ALL failed verification messages
        failed_ids = context.user_data.get("failed_verify_msg_ids", [])
        for mid in failed_ids:
            try:
                await context.bot.delete_message(
                    chat_id=query.message.chat_id,
                    message_id=mid
                )
            except:
                pass

        context.user_data.pop("failed_verify_msg_ids", None)

        await query.message.reply_text(
            "✅ **Verified!**\nNow you can use the bot.",
            parse_mode="Markdown"
        )
        return

    await query.answer()

    # ================= ADMIN ONLY =================
    if (data.startswith("broadcast") or data == "stats") and user_id != ADMIN_ID:
        return

    # ================= STATISTICS =================
    if data == "stats":
        async with db_pool.acquire() as conn:

            total = await conn.fetchval(
                "SELECT COUNT(*) FROM user_bot_map WHERE bot_id = $1",
                BOT_ID
            )

            active = await conn.fetchval(
                """
                SELECT COUNT(*) FROM users u
                JOIN user_bot_map m ON u.user_id = m.user_id
                WHERE m.bot_id = $1 AND u.blocked = FALSE
                """,
                BOT_ID
            )


        await query.message.reply_text(
            f"📊 **Statistics**\n\n"
            f"👥 Total Users: {total}\n"
            f"✅ Active Users: {active}",
            parse_mode="Markdown"
        )
        return

    # ================= BROADCAST START =================
    if data == "broadcast":
        context.user_data["awaiting_broadcast"] = True
        await query.message.reply_text(
            "✍️ Send the broadcast message.\n"
            "You will be asked to confirm before sending."
        )
        return

    # ================= BROADCAST CONFIRM =================
    if data == "broadcast_confirm":
        try:
            await query.message.delete()
        except:
            pass

        sent = failed = 0

        async with db_pool.acquire() as conn:

            rows = await conn.fetch(
                """
                SELECT u.user_id 
                FROM users u 
                JOIN user_bot_map m ON u.user_id = m.user_id 
                WHERE m.bot_id = $1 AND u.blocked = FALSE
                """,
                BOT_ID
            )

            total_users = len(rows)

            progress_msg = await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=(
                    f"<b>📡 Sending Broadcast...</b>\n\n"
                    f"📤 Sent: 0 / {total_users}\n"
                    f"❌ Failed: 0"
                ),
                parse_mode="HTML"
            )

            for index, r in enumerate(rows, start=1):
                uid = r["user_id"]

                try:
                    # Forward if message was forwarded
                    if context.user_data.get("is_forward"):
                        await context.bot.forward_message(
                            chat_id=uid,
                            from_chat_id=context.user_data["broadcast_chat_id"],
                            message_id=context.user_data["broadcast_message_id"]
                        )
                    else:
                        await context.bot.copy_message(
                            chat_id=uid,
                            from_chat_id=context.user_data["broadcast_chat_id"],
                            message_id=context.user_data["broadcast_message_id"]
                        )

                    sent += 1
                    await asyncio.sleep(0.07)

                except Forbidden:
                    failed += 1
                    await conn.execute(
                        "UPDATE users SET blocked = TRUE WHERE user_id = $1",
                        uid
                    )

                except:
                    failed += 1

                # 🔥 Proper progress update
                if index % 5 == 0 or index == total_users:
                    try:
                        await progress_msg.edit_text(
                            f"<b>📡 Sending Broadcast...</b>\n\n"
                            f"📤 Sent: {sent} / {total_users}\n"
                            f"❌ Failed: {failed}",
                            parse_mode="HTML"
                        )
                    except:
                        pass

        try:
            await progress_msg.delete()
        except:
            pass

        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=(
                f"✅ **Broadcast Completed**\n\n"
                f"📤 Sent: {sent}\n"
                f"❌ Failed: {failed}"
            ),
            parse_mode="Markdown"
        )

        context.user_data.clear()
        return

    # ================= BROADCAST CANCEL =================
    if data == "broadcast_cancel":
        # delete confirm message
        try:
            await query.message.delete()
        except:
            pass

        context.user_data.clear()
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="❌ Broadcast cancelled."
        )
        return
    
async def broadcast_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    if not context.user_data.get("awaiting_broadcast"):
        return

    # Store full message object info
    context.user_data["broadcast_message_id"] = update.message.message_id
    context.user_data["broadcast_chat_id"] = update.message.chat_id
    context.user_data["is_forward"] =bool(update.message.forward_date)

    buttons = [
        [
            InlineKeyboardButton("✅ Confirm", callback_data="broadcast_confirm"),
            InlineKeyboardButton("❌ Cancel", callback_data="broadcast_cancel")
        ]
    ]

    await update.message.reply_text(
        "⚠️ <b>Confirm Broadcast</b>\n\nThis message will be sent as it is.",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode="HTML"
    )

    context.user_data["awaiting_broadcast"] = False
    
# ================= REGISTER (PLUG & PLAY) =================

def register_core_panel(app):
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(
        CallbackQueryHandler(
            callback_router,
            pattern="^(check_subscription|stats|broadcast|broadcast_confirm|broadcast_cancel)"
        )
    )

# =========================================
async def auto_delete_file(path):
    await asyncio.sleep(300)  # 5 minutes
    if os.path.exists(path):
        os.remove(path)

# ================= UTILS =================

def extract_facebook_url(update: Update) -> str | None:
    text = update.message.text or update.message.caption or ""
    match = re.search(r"(https?://(?:www\.)?(facebook\.com|fb\.watch)[^\s]+)", text)
    return match.group(1) if match else None

def is_story_url(url: str) -> bool:
    return "/stories/" in url

def is_photo_post(url: str) -> bool:
    return any(x in url for x in ["/photo", "/photos", "/share/p", "pfbid"])


# ================= VIDEO =================

async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await force_verify(update, context):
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

        with open(video_path, "rb") as v:
            await update.message.reply_document(
                document=v,
                caption=caption,
                reply_markup=keyboard,
                parse_mode="HTML"
            )
        asyncio.create_task(auto_delete_file(video_path))

        await status.delete()

    except Exception as e:
        await status.edit_text("❌ Failed to download video.")
        print("DOWNLOAD ERROR:", e)

def download_video(opts, url):
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])

# ================= AUDIO =================

async def audio_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await force_verify(update, context):
        return
    query = update.callback_query

    _, uid = query.data.split("|")
    video = f"{DOWNLOAD_DIR}/{uid}.mp4"
    audio = f"{DOWNLOAD_DIR}/{uid}.mp3"
    
    # 5 minute expiry check
    if not os.path.exists(video):
        # Already extracted case
        if context.user_data.get(f"extracted_{uid}"):
            await query.answer(
                "⚠️ Audio already extracted.\nPlease download the video again to extract it once more.",
                show_alert=True
            )
            return
        # Expired case
        await query.answer(
            "⏳ Song extraction is available only for 5 minutes after download.",
            show_alert=True
        )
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
            with open(audio, "rb") as a:
                await query.message.reply_audio(
                    audio=a,
                    title="Downloaded Song"
                )
            await ext_status.delete()
            context.user_data[f"extracted_{uid}"] = True
            if os.path.exists(audio):
                os.remove(audio)
            if os.path.exists(video):
                os.remove(video)
        else:
            await ext_status.edit_text("❌ Audio extraction failed.")

    except Exception as e:
        print(e)
        await ext_status.edit_text("❌ Error processing audio.")

# ================= MAIN =================

def main():
    global db_pool

    loop = asyncio.get_event_loop()
    db_pool = loop.run_until_complete(
        asyncpg.create_pool(
            DATABASE_URL,
            min_size=1,
            max_size=5
        )
    )

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    register_core_panel(app)

    app.add_handler(
    MessageHandler(
        ~filters.COMMAND & filters.User(ADMIN_ID),
        broadcast_message
    ))
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(audio_callback, pattern="^audio"))

    app.add_handler(MessageHandler(filters.Regex(r"(?i)(facebook\.com|fb\.watch)"), handle_link))

    print("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()
