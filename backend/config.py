"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

# Download storage directory (override with DOWNLOAD_DIR on AWS / Docker volumes)
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR", str(BASE_DIR / "downloads"))).resolve()
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Operational limits
MAX_CONCURRENT_JOBS = int(os.getenv("MAX_CONCURRENT_JOBS", "4"))
MAX_FILESIZE_MB = int(os.getenv("MAX_FILESIZE_MB", "2048"))
JOB_TTL_SECONDS = int(os.getenv("JOB_TTL_SECONDS", "1800"))  # 30 minutes
EXTRACT_TIMEOUT_SECONDS = int(os.getenv("EXTRACT_TIMEOUT_SECONDS", "45"))
CLEANUP_INTERVAL_SECONDS = int(os.getenv("CLEANUP_INTERVAL_SECONDS", "120"))

# Optional server-level cookies file (Netscape format) for YouTube / IG / age-gated media
COOKIES_FILE = os.getenv("COOKIES_FILE", "").strip() or None

# Optional outbound proxy (useful on AWS EC2 if a platform rate-limits datacenter IPs)
YTDLP_PROXY = os.getenv("YTDLP_PROXY", "").strip() or None

# Security / CORS
ALLOW_PRIVATE_NETWORKS = os.getenv("ALLOW_PRIVATE_NETWORKS", "false").lower() == "true"
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
]

# Server bind settings
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

# Simple per-IP rate limit (requests per minute for /api/extract and /api/download)
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
