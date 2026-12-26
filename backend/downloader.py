"""Asynchronous download & ffmpeg merge job manager."""

from __future__ import annotations

import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yt_dlp

from backend.config import (
    COOKIES_FILE,
    DOWNLOAD_DIR,
    JOB_TTL_SECONDS,
    MAX_CONCURRENT_JOBS,
    MAX_FILESIZE_MB,
    YTDLP_PROXY,
)
from backend.extractor import _friendly_error, _write_temp_cookies
from backend.security import sanitize_filename


@dataclass
class DownloadJob:
    job_id: str
    url: str
    format_id: str
    mode: str  # "merged" | "video_only" | "audio_only" | "combined"
    output_ext: str = "mp4"
    merge_audio: bool = True
    audio_format_id: str | None = None
    stream_url: str | None = None
    referer: str | None = None
    title: str = "video"
    status: str = "queued"  # queued | downloading | merging | converting | completed | error
    phase_label: str = "Queued..."
    progress: float = 0.0
    speed: str | None = None
    eta: str | None = None
    downloaded_bytes: int = 0
    total_bytes: int = 0
    stream_index: int = 0
    filepath: str | None = None
    filename: str | None = None
    filesize: int | None = None
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    job_dir: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "title": self.title,
            "mode": self.mode,
            "output_ext": self.output_ext,
            "format_id": self.format_id,
            "merge_audio": self.merge_audio,
            "status": self.status,
            "phase_label": self.phase_label,
            "progress": round(self.progress, 1),
            "speed": self.speed,
            "eta": self.eta,
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "filename": self.filename,
            "filesize": self.filesize,
            "download_url": f"/api/jobs/{self.job_id}/file" if self.status == "completed" else None,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _format_speed(bps: float | None) -> str | None:
    if not bps or bps <= 0:
        return None
    if bps >= 1024 * 1024:
        return f"{bps / (1024 * 1024):.1f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.0f} KB/s"
    return f"{int(bps)} B/s"


def _format_eta(seconds: float | int | None) -> str | None:
    if seconds is None or seconds < 0:
        return None
    s = int(seconds)
    m, sec = divmod(s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {sec:02d}s"
    return f"{sec}s"


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, DownloadJob] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_JOBS)

    def create_job(
        self,
        *,
        url: str,
        format_id: str,
        mode: str = "merged",
        output_ext: str = "mp4",
        merge_audio: bool = True,
        audio_format_id: str | None = None,
        stream_url: str | None = None,
        referer: str | None = None,
        title: str = "video",
        cookies_text: str | None = None,
    ) -> DownloadJob:
        job_id = uuid.uuid4().hex[:12]
        job_dir = DOWNLOAD_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)

        safe_ext = (output_ext or "mp4").lower().lstrip(".")
        if safe_ext not in {"mp4", "mkv", "webm", "mp3", "m4a", "opus", "flac", "wav"}:
            safe_ext = "mp4"

        job = DownloadJob(
            job_id=job_id,
            url=url,
            format_id=format_id,
            mode=mode,
            output_ext=safe_ext,
            merge_audio=merge_audio,
            audio_format_id=audio_format_id,
            stream_url=stream_url,
            referer=referer,
            title=title or "video",
            job_dir=str(job_dir),
        )
        with self._lock:
            self._jobs[job_id] = job

        self._executor.submit(self._run_job, job, cookies_text)
        return job

    def get_job(self, job_id: str) -> DownloadJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            items = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
            return [j.to_dict() for j in items[:30]]

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.pop(job_id, None)
        if not job:
            return False
        if job.job_dir and os.path.isdir(job.job_dir):
            shutil.rmtree(job.job_dir, ignore_errors=True)
        return True

    def cleanup_expired(self) -> int:
        now = time.time()
        removed = 0
        to_remove: list[DownloadJob] = []
        with self._lock:
            for jid, job in list(self._jobs.items()):
                if job.status in {"completed", "error"} and (now - job.updated_at) > JOB_TTL_SECONDS:
                    to_remove.append(self._jobs.pop(jid))
        for job in to_remove:
            if job.job_dir and os.path.isdir(job.job_dir):
                shutil.rmtree(job.job_dir, ignore_errors=True)
            removed += 1
        return removed

    def _update(self, job: DownloadJob, **kwargs: Any) -> None:
        with self._lock:
            for k, v in kwargs.items():
                setattr(job, k, v)
            job.updated_at = time.time()

    def _build_format_selector(self, job: DownloadJob) -> str:
        fid = job.format_id.strip() if job.format_id else "best"
        if job.mode == "audio_only":
            if fid in {"best", "bestaudio", "bestaudio/best"}:
                return "bestaudio/best"
            return f"{fid}/bestaudio/best"

        if job.mode == "video_only" or not job.merge_audio:
            return fid

        if job.mode == "combined":
            return f"{fid}/best"

        # mode == "merged" with merge_audio=True
        if job.audio_format_id and job.audio_format_id.strip():
            audio_sel = job.audio_format_id.strip()
        elif job.output_ext == "mp4":
            # Prefer AAC/m4a when muxing into MP4 so the file plays natively on iOS/macOS/Windows
            audio_sel = "bestaudio[ext=m4a]/bestaudio"
        else:
            audio_sel = "bestaudio"
        if fid == "best_merged" or fid == "best":
            return f"bestvideo+{audio_sel}/bestvideo+bestaudio/best"
        return f"{fid}+{audio_sel}/{fid}+bestaudio[ext=m4a]/{fid}+bestaudio/{fid}/bestvideo+bestaudio/best"

    def _run_job(self, job: DownloadJob, cookies_text: str | None) -> None:
        cookie_path = None
        try:
            cookie_path = _write_temp_cookies(cookies_text)
            self._update(job, status="downloading", phase_label="Connecting to source...", progress=1.0)

            outtmpl = os.path.join(job.job_dir, "%(title).110s.%(ext)s")
            effective_url = job.stream_url.strip() if job.stream_url and job.stream_url.strip() else job.url

            # Fast, reliable direct HTTP streaming for extracted .mp4/.webm files (skips yt-dlp generic errors)
            if job.stream_url and job.mode != "audio_only" and ".m3u8" not in effective_url.lower() and ".mpd" not in effective_url.lower():
                self._download_direct_http(job, effective_url)
                return

            if job.stream_url and job.stream_url.strip():
                safe_stem = sanitize_filename(job.title or "video")
                outtmpl = os.path.join(job.job_dir, f"{safe_stem}.%(ext)s")
            format_selector = "bestaudio/best" if (job.stream_url and job.mode == "audio_only") else ("best" if job.stream_url else self._build_format_selector(job))

            def progress_hook(d: dict[str, Any]) -> None:
                status = d.get("status")
                if status == "downloading":
                    downloaded = int(d.get("downloaded_bytes") or 0)
                    total = int(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
                    pct = (downloaded / total * 100.0) if total > 0 else job.progress
                    label = "Downloading stream..."
                    if job.mode == "merged" and job.merge_audio:
                        label = "Downloading video..." if job.stream_index == 0 else "Downloading audio..."
                    elif job.mode == "audio_only":
                        label = "Downloading audio..."
                    self._update(
                        job,
                        status="downloading",
                        phase_label=label,
                        progress=min(pct, 99.0),
                        speed=_format_speed(d.get("speed")),
                        eta=_format_eta(d.get("eta")),
                        downloaded_bytes=downloaded,
                        total_bytes=total,
                    )
                elif status == "finished":
                    with self._lock:
                        job.stream_index += 1
                        job.updated_at = time.time()
                    if job.mode == "audio_only":
                        self._update(job, status="converting", phase_label="Converting audio with ffmpeg...", progress=96.0, speed=None, eta=None)
                    elif job.mode == "merged" and job.merge_audio:
                        self._update(job, status="merging", phase_label="Merging video & audio with ffmpeg...", progress=96.0, speed=None, eta=None)

            def postprocessor_hook(d: dict[str, Any]) -> None:
                status = d.get("status")
                if status in {"started", "processing"}:
                    pp = d.get("postprocessor", "")
                    if "ExtractAudio" in pp or "FFmpegExtractAudio" in pp:
                        self._update(job, status="converting", phase_label=f"Converting to {job.output_ext.upper()}...", progress=97.0)
                    elif "Merger" in pp or "VideoConvertor" in pp or "VideoRemuxer" in pp:
                        self._update(job, status="merging", phase_label="Merging video & audio with ffmpeg...", progress=97.5)

            opts: dict[str, Any] = {
                "format": format_selector,
                "outtmpl": outtmpl,
                "noplaylist": True,
                "quiet": True,
                "no_warnings": True,
                "nocheckcertificate": True,
                "geo_bypass": True,
                "retries": 5,
                "fragment_retries": 5,
                "concurrent_fragment_downloads": 4,
                "max_filesize": MAX_FILESIZE_MB * 1024 * 1024,
                "progress_hooks": [progress_hook],
                "postprocessor_hooks": [postprocessor_hook],
                "http_headers": {
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/131.0.0.0 Safari/537.36"
                    ),
                    "Accept-Language": "en-US,en;q=0.9",
                    **({"Referer": job.referer} if job.referer else {}),
                },
            }

            if job.mode == "audio_only":
                if job.output_ext == "mp3":
                    opts["postprocessors"] = [
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": "mp3",
                            "preferredquality": "320",
                        }
                    ]
                elif job.output_ext in {"m4a", "opus", "flac", "wav"}:
                    opts["postprocessors"] = [
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": job.output_ext,
                            "preferredquality": "0",
                        }
                    ]
            elif job.mode in {"merged", "combined"}:
                merge_ext = job.output_ext if job.output_ext in {"mp4", "mkv", "webm"} else "mp4"
                opts["merge_output_format"] = merge_ext
                if merge_ext == "mp4":
                    # Prefer H.264/AAC or lossless remux into mp4 container
                    opts["postprocessors"] = [
                        {"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"},
                    ]

            effective_cookies = cookie_path or COOKIES_FILE
            if effective_cookies and os.path.isfile(effective_cookies):
                opts["cookiefile"] = effective_cookies
            if YTDLP_PROXY:
                opts["proxy"] = YTDLP_PROXY

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(effective_url, download=True)
                if info and info.get("title") and not job.stream_url:
                    self._update(job, title=info["title"])

            # Locate the final output file in job_dir
            final_file = _find_final_file(Path(job.job_dir))
            if not final_file:
                raise RuntimeError("Download finished but no output file was produced.")

            safe_stem = sanitize_filename(job.title or final_file.stem)
            ext = final_file.suffix or f".{job.output_ext}"
            download_name = f"{safe_stem}{ext}"
            filesize = final_file.stat().st_size

            self._update(
                job,
                status="completed",
                phase_label="Ready to save",
                progress=100.0,
                speed=None,
                eta=None,
                filepath=str(final_file),
                filename=download_name,
                filesize=filesize,
            )
        except Exception as exc:
            err_msg = _friendly_error(str(exc))
            self._update(
                job,
                status="error",
                phase_label="Download failed",
                error=err_msg,
                speed=None,
                eta=None,
            )
        finally:
            if cookie_path and os.path.exists(cookie_path):
                try:
                    os.unlink(cookie_path)
                except OSError:
                    pass


    def _download_direct_http(self, job: DownloadJob, stream_url: str) -> None:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if job.referer:
            headers["Referer"] = job.referer

        safe_stem = sanitize_filename(job.title or "video")
        ext = job.output_ext if job.output_ext in {"mp4", "webm", "mkv"} else "mp4"
        out_path = Path(job.job_dir) / f"{safe_stem}.{ext}"
        max_bytes = MAX_FILESIZE_MB * 1024 * 1024

        self._update(job, status="downloading", phase_label="Downloading video...", progress=1.0)
        start_time = time.monotonic()
        downloaded = 0

        with httpx.stream(
            "GET",
            stream_url,
            headers=headers,
            follow_redirects=True,
            verify=False,
            timeout=httpx.Timeout(connect=20.0, read=60.0, write=60.0, pool=20.0),
        ) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(f"Source CDN returned HTTP {resp.status_code} while downloading stream.")
            total = int(resp.headers.get("content-length") or 0)
            if total > max_bytes:
                raise RuntimeError(f"File exceeds maximum allowed size ({MAX_FILESIZE_MB} MB).")

            with open(out_path, "wb") as f:
                last_report = 0.0
                for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                    if not chunk:
                        continue
                    f.write(chunk)
                    downloaded += len(chunk)
                    if downloaded > max_bytes:
                        raise RuntimeError(f"File exceeds maximum allowed size ({MAX_FILESIZE_MB} MB).")
                    now = time.monotonic()
                    if now - last_report >= 0.25:
                        elapsed = max(0.001, now - start_time)
                        bps = downloaded / elapsed
                        pct = (downloaded / total * 100.0) if total > 0 else 50.0
                        eta = ((total - downloaded) / bps) if (total > 0 and bps > 0) else None
                        self._update(
                            job,
                            status="downloading",
                            phase_label="Downloading video...",
                            progress=min(pct, 99.0),
                            speed=_format_speed(bps),
                            eta=_format_eta(eta),
                            downloaded_bytes=downloaded,
                            total_bytes=total,
                        )
                        last_report = now

        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError("Downloaded file was empty.")

        self._update(
            job,
            status="completed",
            phase_label="Ready to save",
            progress=100.0,
            speed=None,
            eta=None,
            filepath=str(out_path),
            filename=f"{safe_stem}.{ext}",
            filesize=out_path.stat().st_size,
        )


def _find_final_file(job_dir: Path) -> Path | None:
    if not job_dir.is_dir():
        return None
    candidates = [
        p
        for p in job_dir.iterdir()
        if p.is_file()
        and not p.name.endswith((".part", ".ytdl", ".temp"))
    ]
    if not candidates:
        return None
    # Return the largest file (final merged output)
    candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    return candidates[0]


job_manager = JobManager()
