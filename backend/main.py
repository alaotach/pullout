"""FastAPI server for the universal video downloader."""

from __future__ import annotations

import asyncio
import json
import mimetypes
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import yt_dlp
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from backend.config import (
    ALLOWED_ORIGINS,
    CLEANUP_INTERVAL_SECONDS,
    DOWNLOAD_DIR,
    FRONTEND_DIR,
    JOB_TTL_SECONDS,
    MAX_CONCURRENT_JOBS,
    MAX_FILESIZE_MB,
)
from backend.downloader import job_manager
from backend.extractor import extract_media_info
from backend.image_tools import router as image_router
from backend.pdf_tools import router as pdf_router
from backend.security import rate_limiter, validate_url
from backend.util_tools import router as util_router


async def _cleanup_loop() -> None:
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        try:
            job_manager.cleanup_expired()
        except Exception:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_cleanup_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Universal Media Puller",
    description="Extract and download video/audio streams from 1,800+ websites with automatic ffmpeg audio merging.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(image_router)
app.include_router(pdf_router)
app.include_router(util_router)


class ExtractRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    cookies: str | None = Field(default=None, max_length=200_000)


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    format_id: str = Field(default="best_merged", max_length=128)
    mode: str = Field(default="merged", pattern="^(merged|combined|video_only|audio_only)$")
    output_ext: str = Field(default="mp4", max_length=10)
    merge_audio: bool = Field(default=True)
    audio_format_id: str | None = Field(default=None, max_length=128)
    stream_url: str | None = Field(default=None, max_length=4096)
    referer: str | None = Field(default=None, max_length=2048)
    title: str = Field(default="video", max_length=300)
    cookies: str | None = Field(default=None, max_length=200_000)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate(request: Request) -> None:
    if not rate_limiter.allow(_client_ip(request)):
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a moment and try again.",
        )


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    ffmpeg_path = shutil.which("ffmpeg")
    disk = shutil.disk_usage(DOWNLOAD_DIR)
    return {
        "status": "ok",
        "yt_dlp_version": yt_dlp.version.__version__,
        "ffmpeg_available": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path,
        "max_concurrent_jobs": MAX_CONCURRENT_JOBS,
        "max_filesize_mb": MAX_FILESIZE_MB,
        "job_ttl_seconds": JOB_TTL_SECONDS,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
    }


@app.get("/api/sites")
async def supported_sites() -> dict[str, Any]:
    return {
        "total_extractors": "1,800+",
        "categories": [
            {
                "name": "Video & Shorts",
                "sites": ["YouTube", "YouTube Shorts", "Dailymotion", "Vimeo", "Rumble", "Bilibili"],
            },
            {
                "name": "Social & Reels",
                "sites": ["Instagram Reels", "Facebook Reels", "TikTok", "X / Twitter", "Reddit", "Threads", "Pinterest"],
            },
            {
                "name": "Live & Clips",
                "sites": ["Twitch Clips", "Kick", "Streamable", "SoundCloud", "Bandcamp"],
            },
            {
                "name": "Direct & Custom Sites",
                "sites": ["MP4", "WebM", "MKV", "HLS (.m3u8)", "DASH (.mpd)", "Smart HTML fallback"],
            },
        ],
    }


@app.post("/api/extract")
async def extract(payload: ExtractRequest, request: Request) -> dict[str, Any]:
    _check_rate(request)
    try:
        safe_url = validate_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        info = await asyncio.to_thread(extract_media_info, safe_url, payload.cookies)
        return info
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Extraction failed: {exc}") from exc


@app.post("/api/download")
async def start_download(payload: DownloadRequest, request: Request) -> dict[str, Any]:
    _check_rate(request)
    try:
        safe_url = validate_url(payload.url)
        safe_stream_url = validate_url(payload.stream_url) if payload.stream_url else None
        safe_referer = validate_url(payload.referer) if payload.referer else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    job = job_manager.create_job(
        url=safe_url,
        format_id=payload.format_id,
        mode=payload.mode,
        output_ext=payload.output_ext,
        merge_audio=payload.merge_audio,
        audio_format_id=payload.audio_format_id,
        stream_url=safe_stream_url,
        referer=safe_referer,
        title=payload.title,
        cookies_text=payload.cookies,
    )
    return job.to_dict()


@app.get("/api/jobs")
async def list_jobs() -> dict[str, Any]:
    return {"jobs": job_manager.list_jobs()}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict[str, Any]:
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    return job.to_dict()


@app.get("/api/jobs/{job_id}/events")
async def stream_job_events(job_id: str) -> StreamingResponse:
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or expired.")

    async def event_generator():
        last_payload = ""
        while True:
            current = job_manager.get_job(job_id)
            if not current:
                yield f"event: deleted\ndata: {json.dumps({'job_id': job_id})}\n\n"
                break
            data = current.to_dict()
            encoded = json.dumps(data)
            if encoded != last_payload:
                last_payload = encoded
                yield f"data: {encoded}\n\n"
            if current.status in {"completed", "error"}:
                break
            await asyncio.sleep(0.4)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/jobs/{job_id}/file")
async def download_job_file(job_id: str, request: Request) -> FileResponse:
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    if job.status != "completed" or not job.filepath:
        raise HTTPException(status_code=409, detail="File is not ready yet.")

    path = Path(job.filepath)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File is no longer available on disk.")

    download_name = job.filename or path.name
    media_type, _ = mimetypes.guess_type(download_name)
    ascii_fallback = download_name.encode("ascii", "ignore").decode("ascii") or f"download{path.suffix}"
    encoded_name = quote(download_name, safe="")

    # Delete the temp file from the server right after a full (non-Range) download finishes
    is_range_request = bool(request.headers.get("range"))
    cleanup_task = None if is_range_request else BackgroundTask(job_manager.delete_job, job_id)

    return FileResponse(
        path=str(path),
        media_type=media_type or "application/octet-stream",
        background=cleanup_task,
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded_name}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str) -> JSONResponse:
    deleted = job_manager.delete_job(job_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JSONResponse({"deleted": True, "job_id": job_id})


@app.get("/api/thumbnail")
async def proxy_thumbnail(url: str = Query(..., min_length=8, max_length=2048)) -> Response:
    try:
        safe_url = validate_url(url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=True,
            verify=False,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            },
        ) as client:
            resp = await client.get(safe_url)
            if resp.status_code != 200:
                raise HTTPException(status_code=502, detail="Could not load thumbnail.")
            ctype = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip().lower()
            if not ctype.startswith("image/"):
                raise HTTPException(status_code=415, detail="Remote URL is not an image.")
            if len(resp.content) > 8 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Thumbnail too large.")
            return Response(
                content=resp.content,
                media_type=ctype,
                headers={"Cache-Control": "public, max-age=3600"},
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Thumbnail fetch failed.") from exc


if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
