# Facebook Video Downloader Bot

Telegram bot that downloads Facebook videos and extracts MP3 audio.

## Features
- Download Facebook videos & reels
- Extract MP3 audio
- Force channel join
- Admin panel with broadcast

## Setup (Termux)
```bash
pkg install python ffmpeg git -y
pip install -r requirements.txt
export BOT_TOKEN=YOUR_BOT_TOKEN
python bot.py
