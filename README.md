# Pullout — Universal Video & Audio Downloader

A self-hostable web app built with **FastAPI**, **`yt-dlp`**, and **`ffmpeg`** that extracts all available video and audio streams from **1,800+ websites** and automatically merges silent HD/4K video streams with audio.

## Features
- **Universal extraction**: YouTube, YouTube Shorts, Instagram Reels, Facebook Reels, TikTok, Dailymotion, Vimeo, X/Twitter, Reddit, Twitch Clips, direct MP4/WebM/HLS (`.m3u8`)/DASH (`.mpd`), and any other `yt-dlp`-supported or HTML-embedded video site.
- **All streams exposed**: View combined streams, video-only HD/4K/60fps/HDR streams, audio-only streams, and playlists.
- **Automatic `ffmpeg` audio merging**: Select any silent video-only quality and Pullout automatically downloads the best (or user-selected) audio stream and merges them into MP4/MKV/WebM.
- **One-click presets**: Best Quality (auto-merged), 1080p Full HD, 720p HD, Audio Only MP3 (320 kbps), Audio Only M4A.
- **Live progress queue**: Real-time SSE updates showing download phase, speed, ETA, merging status, and file save button.
- **Cookies support**: Optional Netscape `cookies.txt` paste or upload for age-gated or login-required media.
- **AWS-ready security**: SSRF protection (blocks `169.254.169.254` IMDS and private ranges), per-IP rate limiting, sanitized filenames, automatic temp file cleanup, and Docker Compose + Nginx configs.

## Local Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000`.

## AWS Deployment
See [deploy/AWS_DEPLOY.md](deploy/AWS_DEPLOY.md) for EC2 Docker Compose + Nginx + HTTPS and ECS/Lightsail instructions.
