"""Universal media metadata extractor powered by yt-dlp."""

from __future__ import annotations

import concurrent.futures
import html as html_lib
import os
import re
import tempfile
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import httpx
import yt_dlp

from backend.config import COOKIES_FILE, EXTRACT_TIMEOUT_SECONDS, YTDLP_PROXY
from backend.security import validate_url

_SKIP_EXTS = {"mhtml", "jpg", "jpeg", "png", "webp", "vtt", "srv1", "srv2", "srv3", "ttml"}


def _human_size(num_bytes: float | int | None) -> str | None:
    if not num_bytes or num_bytes <= 0:
        return None
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return None


def _human_duration(seconds: float | int | None) -> str | None:
    if seconds is None or seconds < 0:
        return None
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _clean_codec(codec: str | None) -> str:
    if not codec or codec == "none":
        return ""
    # Simplify verbose codec strings like avc1.640028 -> H.264, vp09.00.41 -> VP9, av01 -> AV1
    low = codec.lower()
    if low.startswith(("avc1", "h264")):
        return "H.264"
    if low.startswith(("hev1", "hvc1", "h265")):
        return "H.265"
    if low.startswith(("vp09", "vp9")):
        return "VP9"
    if low.startswith("vp8"):
        return "VP8"
    if low.startswith("av01"):
        return "AV1"
    if low.startswith("mp4a"):
        return "AAC"
    if low.startswith("opus"):
        return "Opus"
    if low.startswith("vorbis"):
        return "Vorbis"
    if low.startswith("mp3"):
        return "MP3"
    if low.startswith("flac"):
        return "FLAC"
    return codec.split(".")[0].upper()


def _estimate_bytes(fmt: dict[str, Any], duration: float | int | None) -> int | None:
    fs = fmt.get("filesize") or fmt.get("filesize_approx")
    if fs and fs > 0:
        return int(fs)
    tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
    if tbr and duration and duration > 0:
        return int((float(tbr) * 1000.0 / 8.0) * float(duration))
    return None


def _probe_content_length(url: str, referer: str | None = None, timeout: float = 2.5) -> int | None:
    """Quick HEAD probe (with Range fallback) to retrieve exact Content-Length for direct media URLs."""
    headers = dict(_BROWSER_HEADERS)
    if referer:
        headers["Referer"] = referer
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, verify=False, headers=headers) as client:
            r = client.head(url)
            cl = r.headers.get("content-length")
            if cl and cl.isdigit() and int(cl) > 0:
                return int(cl)
            # Some CDNs omit Content-Length on HEAD; try 1-byte Range GET
            r2 = client.get(url, headers={**headers, "Range": "bytes=0-0"})
            cr = r2.headers.get("content-range")  # bytes 0-0/542643096
            if cr and "/" in cr:
                total_str = cr.rsplit("/", 1)[-1].strip()
                if total_str.isdigit() and int(total_str) > 0:
                    return int(total_str)
            cl2 = r2.headers.get("content-length")
            if cl2 and cl2.isdigit() and int(cl2) > 1:
                return int(cl2)
    except Exception:
        return None
    return None


def _resolution_label(fmt: dict[str, Any]) -> str:
    height = fmt.get("height")
    width = fmt.get("width")
    if height and height > 0:
        # Use shortest side when both dimensions exist so vertical 1080x1920 shows 1080p (not 2K) and 720x1280 shows 720p (not 1080p)
        short = min(width, height) if (width and width > 0) else height
        if short >= 2160:
            tag = "4K"
        elif short >= 1440:
            tag = "2K"
        elif short >= 1080:
            tag = "1080p"
        elif short >= 720:
            tag = "720p"
        elif short >= 480:
            tag = "480p"
        elif short >= 360:
            tag = "360p"
        elif short >= 240:
            tag = "240p"
        else:
            tag = f"{short}p"
        fps = fmt.get("fps")
        if fps and fps >= 50:
            return f"{tag} {int(round(fps))}fps"
        return tag
    if fmt.get("resolution") and fmt["resolution"] != "audio only":
        return str(fmt["resolution"])
    if width and height:
        return f"{width}x{height}"
    return fmt.get("format_note") or "Source"


def _write_temp_cookies(cookies_text: str | None) -> str | None:
    if not cookies_text or not cookies_text.strip():
        return None
    fd, path = tempfile.mkstemp(prefix="ytdlp_cookies_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cookies_text)
        return path
    except Exception:
        if os.path.exists(path):
            os.unlink(path)
        raise


def _base_ydl_opts(cookie_path: str | None) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "socket_timeout": min(EXTRACT_TIMEOUT_SECONDS, 30),
        "retries": 2,
        "nocheckcertificate": True,
        "geo_bypass": True,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    effective_cookies = cookie_path or COOKIES_FILE
    if effective_cookies and os.path.isfile(effective_cookies):
        opts["cookiefile"] = effective_cookies
    if YTDLP_PROXY:
        opts["proxy"] = YTDLP_PROXY
    return opts


def _friendly_error(msg: str) -> str:
    low = msg.lower()
    if "sign in to confirm" in low or "login required" in low or "cookies" in low:
        return (
            "This site requires login or verification cookies. "
            "Open 'Advanced options' and paste a Netscape cookies.txt for this site, then try again."
        )
    if "age" in low and ("confirm" in low or "restrict" in low):
        return (
            "This video is age-restricted. Provide browser cookies in 'Advanced options' to extract it."
        )
    if "geo" in low or "not available in your country" in low:
        return "This video is geo-restricted in the server's region."
    if "private video" in low or "this video is private" in low:
        return "This video is private and cannot be downloaded without authorized cookies."
    if "unsupported url" in low:
        return "No extractor matched this URL. Make sure it points directly to a video page or a direct media file (.mp4, .m3u8, .webm)."
    if "video unavailable" in low or "has been removed" in low:
        return "This video is unavailable or has been removed."
    return msg.replace("ERROR:", "").strip() or "Failed to extract video information."


def extract_media_info(url: str, cookies_text: str | None = None) -> dict[str, Any]:
    """Extract normalized video/audio format metadata from any yt-dlp-supported site."""
    cookie_path = _write_temp_cookies(cookies_text)
    try:
        opts = _base_ydl_opts(cookie_path)
        opts["extract_flat"] = "in_playlist"
        opts["noplaylist"] = False

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)

        if not info:
            raise RuntimeError("No media information returned for this URL.")

        # Handle playlist / multi-video page
        if info.get("_type") == "playlist" and info.get("entries"):
            entries_raw = [e for e in info["entries"] if e][:25]
            entries = []
            for idx, entry in enumerate(entries_raw, start=1):
                entry_url = entry.get("url") or entry.get("webpage_url") or ""
                if entry_url and not entry_url.startswith(("http://", "https://")):
                    # Relative or ID-only YouTube entry
                    if info.get("extractor_key", "").lower().startswith("youtube"):
                        entry_url = f"https://www.youtube.com/watch?v={entry_url}"
                thumb = entry.get("thumbnail")
                if not thumb and entry.get("thumbnails"):
                    thumb = entry["thumbnails"][-1].get("url")
                entries.append(
                    {
                        "index": idx,
                        "id": str(entry.get("id") or idx),
                        "title": entry.get("title") or f"Video {idx}",
                        "url": entry_url,
                        "duration": entry.get("duration"),
                        "duration_label": _human_duration(entry.get("duration")),
                        "thumbnail": f"/api/thumbnail?url={quote(thumb, safe='')}" if thumb else None,
                    }
                )
            return {
                "type": "playlist",
                "title": info.get("title") or "Playlist",
                "uploader": info.get("uploader") or info.get("channel") or "",
                "extractor": info.get("extractor_key") or info.get("extractor") or "Generic",
                "webpage_url": info.get("webpage_url") or url,
                "count": len(entries),
                "entries": entries,
            }

        return _normalize_single_video(info, url)
    except yt_dlp.utils.DownloadError as exc:
        err_str = str(exc)
        low = err_str.lower()
        # Try smart HTML fallback for sites where yt-dlp's generic extractor misses embedded/KVS/MP4/HLS streams
        if any(
            marker in low
            for marker in (
                "no video formats found",
                "unsupported url",
                "unable to extract",
                "failed to extract",
            )
        ):
            fallback = _extract_html_fallback(url, cookies_text)
            if fallback:
                return fallback
        raise RuntimeError(_friendly_error(err_str)) from exc
    finally:
        if cookie_path and os.path.exists(cookie_path):
            try:
                os.unlink(cookie_path)
            except OSError:
                pass


_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def _infer_height_from_url(stream_url: str, hint: str = "") -> int:
    combined = f"{hint} {stream_url}".lower()
    for val in (2160, 1440, 1080, 720, 480, 360, 240, 144):
        if re.search(rf"(?:^|[^0-9]){val}p?(?:[^0-9]|$)", combined):
            return val
    if "4k" in combined:
        return 2160
    if "2k" in combined:
        return 1440
    if "hd" in combined:
        return 720
    return 0


def _clean_candidate_url(raw: str, base_url: str) -> str | None:
    if not raw:
        return None
    u = html_lib.unescape(raw.strip()).replace(r"\/", "/")
    if u.startswith(("javascript:", "data:", "blob:")):
        return None
    if u.startswith("//"):
        u = "https:" + u
    elif not u.startswith(("http://", "https://")):
        u = urljoin(base_url, u)
    # Strip trailing quotes/backslashes/brackets that regex can catch
    u = u.rstrip("'\");,}]\\")
    if not u.startswith(("http://", "https://")):
        return None
    return u


def _scan_html_for_streams(page_html: str, base_url: str) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}

    def add(raw_url: str, hint: str = "") -> None:
        u = _clean_candidate_url(raw_url, base_url)
        if not u:
            return
        low = u.lower().split("?", 1)[0]
        if any(bad in low for bad in ("_preview", "/preview/", "sprite", "thumb", "poster", "intro.mp4", "trailer")):
            return
        if not any(low.endswith(ext) or f"{ext}?" in u.lower() for ext in (".mp4", ".m3u8", ".webm", ".mpd")):
            if "/get_stream/" not in low and "/get_file/" not in low:
                return
        if u in found:
            return
        ext = "m3u8" if ".m3u8" in u.lower() else "webm" if ".webm" in low else "mpd" if ".mpd" in low else "mp4"
        height = _infer_height_from_url(u, hint)
        found[u] = {
            "url": u,
            "ext": ext,
            "height": height,
            "hint": hint,
            "is_hls": ext == "m3u8",
        }

    # 1. KVS / FluidPlayer / Tube CMS video_url variables
    for m in re.finditer(r'(video_(?:alt_)?url\d*)\s*[:=]\s*["\']([^"\']+)["\']', page_html, re.I):
        key, val = m.group(1), m.group(2)
        if val.startswith("function/"):
            continue
        text_m = re.search(rf'{re.escape(key)}_text\s*[:=]\s*["\']([^"\']+)["\']', page_html, re.I)
        hint = text_m.group(1) if text_m else ""
        add(val, hint)

    # 2. <video> and <source> tags
    for m in re.finditer(r'<(?:video|source)[^>]+src=["\']([^"\']+)["\']([^>]*)>', page_html, re.I):
        attrs = m.group(2) or ""
        label_m = re.search(r'(?:label|title|data-res|res)=["\']([^"\']+)["\']', attrs, re.I)
        add(m.group(1), label_m.group(1) if label_m else "")

    # 3. JSON-LD contentUrl
    for m in re.finditer(r'"contentUrl"\s*:\s*"([^"]+)"', page_html, re.I):
        add(m.group(1))

    # 4. Meta tags (og:video, twitter:player:stream)
    for m in re.finditer(
        r'<(?:meta)[^>]+(?:property|name)=["\'](?:og:video(?::secure_url|:url)?|twitter:player:stream)["\'][^>]+content=["\']([^"\']+)["\']',
        page_html,
        re.I,
    ):
        add(m.group(1))

    # 5. Direct regex scan for absolute MP4 / M3U8 / WebM / MPD URLs in inline scripts
    for m in re.finditer(r'https?:\\?/\\?/[^"\'\s<>\\]+?\.(?:m3u8|mp4|webm|mpd)(?:\?[^"\'\s<>\\]*)?', page_html, re.I):
        add(m.group(0))

    items = list(found.values())
    items.sort(key=lambda x: (x["height"], x["ext"] == "mp4", not x["is_hls"]), reverse=True)
    return items


def _extract_html_fallback(url: str, cookies_text: str | None = None) -> dict[str, Any] | None:
    headers = dict(_BROWSER_HEADERS)
    if cookies_text and "Cookie" not in headers:
        # Simple cookie header fallback is ignored if Netscape format; main path handles Netscape
        pass

    try:
        with httpx.Client(timeout=15.0, follow_redirects=True, verify=False, headers=headers) as client:
            resp = client.get(url)
            if resp.status_code >= 400 or not resp.text:
                return None
            page_html = resp.text
            final_url = str(resp.url)

            candidates = _scan_html_for_streams(page_html, final_url)

            # If none on main page, check up to 3 iframe embeds
            if not candidates:
                iframe_urls = re.findall(r'<iframe[^>]+src=["\']([^"\']+)["\']', page_html, re.I)
                seen_iframes: set[str] = set()
                for raw_iframe in iframe_urls:
                    iframe_url = _clean_candidate_url(raw_iframe, final_url)
                    if not iframe_url or iframe_url in seen_iframes:
                        continue
                    seen_iframes.add(iframe_url)
                    try:
                        validate_url(iframe_url)
                        ir = client.get(iframe_url, headers={**headers, "Referer": final_url})
                        if ir.status_code < 400 and ir.text:
                            candidates.extend(_scan_html_for_streams(ir.text, str(ir.url)))
                    except Exception:
                        continue
                    if len(seen_iframes) >= 3 or candidates:
                        break
    except Exception:
        return None

    if not candidates:
        return None

    # Deduplicate by URL while preserving order
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in candidates:
        if c["url"] not in seen:
            seen.add(c["url"])
            unique.append(c)
    unique.sort(key=lambda x: (x["height"], x["ext"] == "mp4", not x["is_hls"]), reverse=True)

    # Extract title / thumbnail from page meta
    title_m = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.I)
    if not title_m:
        title_m = re.search(r"<title[^>]*>([^<]+)</title>", page_html, re.I)
    title = html_lib.unescape(title_m.group(1).strip()) if title_m else "Extracted Video"

    thumb_m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.I)
    if not thumb_m:
        thumb_m = re.search(r'poster=["\']([^"\']+)["\']', page_html, re.I)
    thumb = _clean_candidate_url(thumb_m.group(1), final_url) if thumb_m else None

    domain = urlparse(final_url).netloc.replace("www.", "")
    # Probe exact Content-Length for direct MP4/WebM streams in parallel
    probed_sizes: dict[str, int | None] = {}
    probe_targets = [it["url"] for it in unique if not it["is_hls"] and it["ext"] != "mpd"][:8]
    if probe_targets:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(probe_targets))) as ex:
            future_map = {ex.submit(_probe_content_length, u, final_url, 3.0): u for u in probe_targets}
            for fut in concurrent.futures.as_completed(future_map):
                u = future_map[fut]
                try:
                    probed_sizes[u] = fut.result()
                except Exception:
                    probed_sizes[u] = None

    combined: list[dict[str, Any]] = []
    for idx, item in enumerate(unique, start=1):
        h = item["height"]
        res_label = (
            "4K" if h >= 2160
            else "2K" if h >= 1440
            else f"{h}p" if h > 0
            else (item["hint"] or "Source")
        )
        sz = probed_sizes.get(item["url"])
        combined.append(
            {
                "format_id": f"direct_{idx}",
                "stream_url": item["url"],
                "referer": final_url,
                "ext": "mp4" if item["ext"] == "m3u8" else item["ext"],
                "resolution": res_label,
                "width": None,
                "height": h,
                "fps": None,
                "vcodec": "HLS" if item["is_hls"] else item["ext"].upper(),
                "acodec": "AAC" if item["ext"] in {"mp4", "m3u8"} else "",
                "tbr": None,
                "abr": None,
                "vbr": None,
                "filesize": sz,
                "filesize_label": _human_size(sz),
                "format_note": item["hint"],
                "protocol": "m3u8" if item["is_hls"] else "https",
                "has_video": True,
                "has_audio": True,
                "needs_audio_merge": False,
                "is_hls": item["is_hls"],
                "is_dash": item["ext"] == "mpd",
                "hdr": False,
                "dynamic_range": "SDR",
            }
        )

    presets: list[dict[str, Any]] = []
    best = combined[0]
    presets.append(
        {
            "id": "best_direct",
            "label": f"Best Quality ({best['resolution']})",
            "sublabel": f"Direct {best['ext'].upper()} stream (with audio)",
            "mode": "combined",
            "format_id": best["format_id"],
            "stream_url": best["stream_url"],
            "referer": final_url,
            "output_ext": "mp4",
            "merge_audio": False,
            "filesize_label": best.get("filesize_label"),
        }
    )
    presets.append(
        {
            "id": "audio_mp3",
            "label": "Audio Only (MP3)",
            "sublabel": "Extract audio with ffmpeg (320 kbps)",
            "mode": "audio_only",
            "format_id": best["format_id"],
            "stream_url": best["stream_url"],
            "referer": final_url,
            "output_ext": "mp3",
            "merge_audio": False,
            "filesize_label": None,
        }
    )

    return {
        "type": "video",
        "id": "",
        "title": title,
        "uploader": domain,
        "extractor": "Smart HTML",
        "domain": domain,
        "webpage_url": final_url,
        "duration": None,
        "duration_label": None,
        "view_count": None,
        "upload_date": None,
        "is_live": False,
        "thumbnail": f"/api/thumbnail?url={quote(thumb, safe='')}" if thumb else None,
        "has_audio_options": False,
        "best_audio_format_id": None,
        "presets": presets,
        "formats": {
            "combined": combined,
            "video_only": [],
            "audio_only": [],
        },
        "subtitles": [],
        "counts": {
            "combined": len(combined),
            "video_only": 0,
            "audio_only": 0,
            "total": len(combined),
        },
    }


def _normalize_single_video(info: dict[str, Any], original_url: str) -> dict[str, Any]:
    duration = info.get("duration")
    raw_formats = info.get("formats") or []

    # Fallback when extractor puts direct URL at top-level
    if not raw_formats and info.get("url"):
        raw_formats = [
            {
                "format_id": info.get("format_id") or "direct",
                "url": info["url"],
                "ext": info.get("ext") or "mp4",
                "width": info.get("width"),
                "height": info.get("height"),
                "fps": info.get("fps"),
                "vcodec": info.get("vcodec") or "unknown",
                "acodec": info.get("acodec") or "unknown",
                "tbr": info.get("tbr"),
                "filesize": info.get("filesize"),
            }
        ]

    combined: list[dict[str, Any]] = []
    video_only: list[dict[str, Any]] = []
    audio_only: list[dict[str, Any]] = []

    for fmt in raw_formats:
        fmt_id = str(fmt.get("format_id") or "").strip()
        if not fmt_id:
            continue
        ext = (fmt.get("ext") or "mp4").lower()
        if ext in _SKIP_EXTS:
            continue
        protocol = (fmt.get("protocol") or "").lower()
        if protocol == "mhtml":
            continue

        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        has_video = bool(vcodec and vcodec != "none")
        has_audio = bool(acodec and acodec != "none")

        # Some generic / HLS / direct formats omit vcodec/acodec; treat as combined video
        if not has_video and not has_audio:
            if fmt.get("height") or ext in {"mp4", "webm", "mkv", "mov", "flv", "ts"}:
                has_video = True
                has_audio = True
            else:
                continue

        est_bytes = _estimate_bytes(fmt, duration)
        entry = {
            "format_id": fmt_id,
            "ext": ext,
            "resolution": _resolution_label(fmt) if has_video else "Audio only",
            "width": fmt.get("width"),
            "height": fmt.get("height") or 0,
            "fps": round(float(fmt["fps"]), 1) if fmt.get("fps") else None,
            "vcodec": _clean_codec(vcodec) if has_video else None,
            "acodec": _clean_codec(acodec) if has_audio else None,
            "tbr": round(float(fmt["tbr"]), 1) if fmt.get("tbr") else None,
            "abr": round(float(fmt["abr"]), 1) if fmt.get("abr") else None,
            "vbr": round(float(fmt["vbr"]), 1) if fmt.get("vbr") else None,
            "filesize": est_bytes,
            "filesize_label": _human_size(est_bytes),
            "format_note": fmt.get("format_note") or "",
            "protocol": protocol,
            "has_video": has_video,
            "has_audio": has_audio,
            "needs_audio_merge": has_video and not has_audio,
            "is_hls": "m3u8" in protocol,
            "is_dash": "dash" in protocol,
            "hdr": bool(fmt.get("dynamic_range") and str(fmt.get("dynamic_range")).upper() != "SDR"),
            "dynamic_range": fmt.get("dynamic_range") or "SDR",
            "_probe_url": fmt.get("url") if (not est_bytes and protocol in {"https", "http", ""}) else None,
        }

        if has_video and has_audio:
            combined.append(entry)
        elif has_video and not has_audio:
            video_only.append(entry)
        elif has_audio and not has_video:
            audio_only.append(entry)

    # Sort descending by quality
    combined.sort(key=lambda x: (x["height"], x["fps"] or 0, x["tbr"] or 0, x["ext"] == "mp4"), reverse=True)
    video_only.sort(key=lambda x: (x["height"], x["fps"] or 0, x["tbr"] or 0, x["ext"] == "mp4"), reverse=True)
    audio_only.sort(key=lambda x: (x["abr"] or x["tbr"] or 0, x["ext"] == "m4a"), reverse=True)

    # Probe exact Content-Length for up to 10 yt-dlp streams missing filesize (e.g. Instagram Reels, TikTok, direct HTTP)
    probe_list = [it for it in (combined + video_only + audio_only) if it.get("_probe_url")][:10]
    if probe_list:
        referer = info.get("webpage_url") or original_url
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(probe_list))) as ex:
            fmap = {ex.submit(_probe_content_length, it["_probe_url"], referer, 2.5): it for it in probe_list}
            for fut in concurrent.futures.as_completed(fmap):
                it = fmap[fut]
                try:
                    sz = fut.result()
                    if sz:
                        it["filesize"] = sz
                        it["filesize_label"] = _human_size(sz)
                except Exception:
                    pass
    for it in combined + video_only + audio_only:
        it.pop("_probe_url", None)

    # Attach best audio estimate to video-only streams so users see accurate merged sizes
    best_audio = audio_only[0] if audio_only else None
    best_audio_bytes = best_audio["filesize"] if best_audio and best_audio["filesize"] else 0
    for v in video_only:
        if v["filesize"] and best_audio_bytes:
            merged_bytes = v["filesize"] + best_audio_bytes
            v["merged_filesize_label"] = _human_size(merged_bytes)
        else:
            v["merged_filesize_label"] = v["filesize_label"]

    # Build quick presets
    presets = _build_presets(combined, video_only, audio_only)

    # Subtitles summary (manual + auto-generated)
    subtitles = []
    for lang, items in (info.get("subtitles") or {}).items():
        if items:
            subtitles.append({"lang": lang, "auto": False})
    for lang, items in (info.get("automatic_captions") or {}).items():
        if items and lang in {"en", "en-orig", "hi", "es", "fr", "de", "ja", "ko", "pt", "ar", "ru"}:
            subtitles.append({"lang": lang, "auto": True})
    subtitles = subtitles[:15]

    thumb = info.get("thumbnail")
    if not thumb and info.get("thumbnails"):
        thumb = info["thumbnails"][-1].get("url")

    webpage_url = info.get("webpage_url") or original_url
    domain = urlparse(webpage_url).netloc.replace("www.", "")

    return {
        "type": "video",
        "id": str(info.get("id") or ""),
        "title": info.get("title") or "Untitled video",
        "uploader": info.get("uploader") or info.get("channel") or info.get("creator") or domain,
        "extractor": info.get("extractor_key") or info.get("extractor") or domain,
        "domain": domain,
        "webpage_url": webpage_url,
        "duration": duration,
        "duration_label": _human_duration(duration),
        "view_count": info.get("view_count"),
        "upload_date": info.get("upload_date"),
        "is_live": bool(info.get("is_live")),
        "thumbnail": f"/api/thumbnail?url={quote(thumb, safe='')}" if thumb else None,
        "has_audio_options": bool(audio_only),
        "best_audio_format_id": best_audio["format_id"] if best_audio else None,
        "presets": presets,
        "formats": {
            "combined": combined,
            "video_only": video_only,
            "audio_only": audio_only,
        },
        "subtitles": subtitles,
        "counts": {
            "combined": len(combined),
            "video_only": len(video_only),
            "audio_only": len(audio_only),
            "total": len(combined) + len(video_only) + len(audio_only),
        },
    }


def _build_presets(
    combined: list[dict[str, Any]],
    video_only: list[dict[str, Any]],
    audio_only: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    presets: list[dict[str, Any]] = []
    all_video = video_only + combined
    best_video = max(all_video, key=lambda x: (x["height"], x["fps"] or 0, x["tbr"] or 0), default=None)
    if best_video:
        presets.append(
            {
                "id": "best_merged",
                "label": f"Best Quality ({best_video['resolution']})",
                "sublabel": "Auto-merges video + best audio into MP4" if best_video["needs_audio_merge"] else f"Direct {best_video['ext'].upper()} with audio",
                "mode": "merged",
                "format_id": best_video["format_id"],
                "output_ext": "mp4",
                "merge_audio": best_video["needs_audio_merge"],
                "filesize_label": best_video.get("merged_filesize_label") or best_video.get("filesize_label"),
            }
        )

    # 1080p preset
    p1080 = next((v for v in all_video if 900 <= v["height"] <= 1150), None)
    if p1080 and (not best_video or p1080["format_id"] != best_video["format_id"]):
        presets.append(
            {
                "id": "hd_1080",
                "label": f"Full HD ({p1080['resolution']})",
                "sublabel": "Merged video + audio (MP4)" if p1080["needs_audio_merge"] else f"{p1080['ext'].upper()} with audio",
                "mode": "merged",
                "format_id": p1080["format_id"],
                "output_ext": "mp4",
                "merge_audio": p1080["needs_audio_merge"],
                "filesize_label": p1080.get("merged_filesize_label") or p1080.get("filesize_label"),
            }
        )

    # 720p preset
    p720 = next((v for v in all_video if 600 <= v["height"] <= 800), None)
    if p720 and (not best_video or p720["format_id"] != best_video["format_id"]):
        presets.append(
            {
                "id": "hd_720",
                "label": f"HD ({p720['resolution']})",
                "sublabel": "Merged video + audio (MP4)" if p720["needs_audio_merge"] else f"{p720['ext'].upper()} with audio",
                "mode": "merged",
                "format_id": p720["format_id"],
                "output_ext": "mp4",
                "merge_audio": p720["needs_audio_merge"],
                "filesize_label": p720.get("merged_filesize_label") or p720.get("filesize_label"),
            }
        )

    if audio_only or all_video:
        presets.append(
            {
                "id": "audio_mp3",
                "label": "Audio Only (MP3)",
                "sublabel": "Extracted best audio, 320 kbps",
                "mode": "audio_only",
                "format_id": audio_only[0]["format_id"] if audio_only else "bestaudio/best",
                "output_ext": "mp3",
                "merge_audio": False,
                "filesize_label": audio_only[0].get("filesize_label") if audio_only else None,
            }
        )
        if audio_only:
            presets.append(
                {
                    "id": "audio_m4a",
                    "label": "Audio Only (M4A)",
                    "sublabel": "Original stream, lossless remux",
                    "mode": "audio_only",
                    "format_id": next((a["format_id"] for a in audio_only if a["ext"] == "m4a"), audio_only[0]["format_id"]),
                    "output_ext": "m4a",
                    "merge_audio": False,
                    "filesize_label": audio_only[0].get("filesize_label"),
                }
            )

    return presets
