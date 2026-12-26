"""Image editing, resizing, exact target-size compression, conversion, and batch rename API."""

from __future__ import annotations

import io
import zipfile
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from backend.security import sanitize_filename

router = APIRouter(prefix="/api/image", tags=["image-tools"])

_FORMAT_MAP = {
    "jpg": ("JPEG", "image/jpeg", "jpg"),
    "jpeg": ("JPEG", "image/jpeg", "jpg"),
    "png": ("PNG", "image/png", "png"),
    "webp": ("WEBP", "image/webp", "webp"),
    "bmp": ("BMP", "image/bmp", "bmp"),
    "gif": ("GIF", "image/gif", "gif"),
    "tiff": ("TIFF", "image/tiff", "tiff"),
    "ico": ("ICO", "image/x-icon", "ico"),
}


def _open_image(raw: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        return img
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid or unsupported image file: {exc}") from exc


def _save_bytes(img: Image.Image, fmt_key: str, quality: int = 88) -> tuple[bytes, str, str]:
    key = (fmt_key or "jpg").lower().lstrip(".")
    if key not in _FORMAT_MAP:
        key = "jpg"
    pil_fmt, mime, ext = _FORMAT_MAP[key]

    out = img
    if pil_fmt in {"JPEG", "BMP"} and out.mode in {"RGBA", "LA", "P"}:
        bg = Image.new("RGB", out.size, (255, 255, 255))
        if out.mode == "P":
            out = out.convert("RGBA")
        bg.paste(out, mask=out.split()[-1] if out.mode in {"RGBA", "LA"} else None)
        out = bg
    elif pil_fmt == "JPEG" and out.mode != "RGB":
        out = out.convert("RGB")
    elif pil_fmt == "ICO":
        out = out.convert("RGBA")
        out.thumbnail((256, 256), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    save_kwargs: dict = {}
    if pil_fmt == "JPEG":
        save_kwargs = {"quality": max(5, min(100, quality)), "optimize": True, "progressive": True}
    elif pil_fmt == "WEBP":
        save_kwargs = {"quality": max(5, min(100, quality)), "method": 4}
    elif pil_fmt == "PNG":
        save_kwargs = {"optimize": True, "compress_level": 9}
    out.save(buf, format=pil_fmt, **save_kwargs)
    return buf.getvalue(), mime, ext


def _image_response(data: bytes, mime: str, filename: str, original_size: int) -> Response:
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Original-Size": str(original_size),
            "X-Output-Size": str(len(data)),
            "Access-Control-Expose-Headers": "X-Original-Size, X-Output-Size, Content-Disposition",
        },
    )


def _stem(upload: UploadFile, fallback: str = "image") -> str:
    name = upload.filename or fallback
    dot = name.rfind(".")
    return sanitize_filename(name[:dot] if dot > 0 else name, fallback)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


@router.post("/resize")
async def resize_image(
    file: UploadFile = File(...),
    width: int = Form(0),
    height: int = Form(0),
    percent: float = Form(0),
    keep_aspect: bool = Form(True),
    output_format: str = Form("jpg"),
    quality: int = Form(90),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    img = _open_image(raw)
    ow, oh = img.size

    if percent and percent > 0:
        scale = max(1.0, min(500.0, percent)) / 100.0
        nw, nh = max(1, int(round(ow * scale))), max(1, int(round(oh * scale)))
    elif width > 0 and height > 0:
        if keep_aspect:
            ratio = min(width / ow, height / oh)
            nw, nh = max(1, int(round(ow * ratio))), max(1, int(round(oh * ratio)))
        else:
            nw, nh = max(1, min(8000, width)), max(1, min(8000, height))
    elif width > 0:
        ratio = width / ow
        nw, nh = max(1, min(8000, width)), max(1, int(round(oh * ratio)))
    elif height > 0:
        ratio = height / oh
        nw, nh = max(1, int(round(ow * ratio))), max(1, min(8000, height))
    else:
        nw, nh = ow, oh

    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    data, mime, ext = _save_bytes(resized, output_format, quality)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_{nw}x{nh}"
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/target-size")
async def compress_to_target_size(
    file: UploadFile = File(...),
    target_kb: int = Form(100),
    output_format: str = Form("jpg"),
    max_width: int = Form(0),
    max_height: int = Form(0),
    output_name: str = Form(""),
) -> Response:
    """Resize/compress an image so its final size is at or below target_kb."""
    raw = await file.read()
    img = _open_image(raw)
    target_bytes = max(5, min(20_000, target_kb)) * 1024

    # Format must support lossy quality tuning (JPEG or WebP)
    fmt = output_format.lower().lstrip(".")
    if fmt not in {"jpg", "jpeg", "webp"}:
        fmt = "jpg"

    if max_width > 0 or max_height > 0:
        tw = max_width if max_width > 0 else img.width
        th = max_height if max_height > 0 else img.height
        img.thumbnail((tw, th), Image.Resampling.LANCZOS)

    best_data: bytes | None = None
    best_mime = "image/jpeg"
    best_ext = "jpg"

    working = img.copy()
    for _scale_step in range(10):
        # Binary search JPEG/WebP quality between 10 and 95
        lo, hi = 10, 95
        candidate_data = None
        for _ in range(8):
            mid = (lo + hi) // 2
            d, m, e = _save_bytes(working, fmt, quality=mid)
            best_mime, best_ext = m, e
            if len(d) <= target_bytes:
                candidate_data = d
                lo = mid + 1
            else:
                hi = mid - 1
        if candidate_data is not None:
            best_data = candidate_data
            break
        # Still larger than target at quality 10 -> downscale dimensions 15% and retry
        nw = max(64, int(working.width * 0.85))
        nh = max(64, int(working.height * 0.85))
        if (nw, nh) == working.size:
            best_data, best_mime, best_ext = _save_bytes(working, fmt, quality=10)
            break
        working = working.resize((nw, nh), Image.Resampling.LANCZOS)

    if best_data is None:
        best_data, best_mime, best_ext = _save_bytes(working, fmt, quality=10)

    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_{target_kb}kb"
    return _image_response(best_data, best_mime, f"{stem}.{best_ext}", len(raw))


@router.post("/compress")
async def compress_image(
    file: UploadFile = File(...),
    quality: int = Form(75),
    output_format: str = Form("jpg"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    img = _open_image(raw)
    data, mime, ext = _save_bytes(img, output_format, quality)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_compressed"
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/convert")
async def convert_image(
    file: UploadFile = File(...),
    output_format: str = Form("webp"),
    quality: int = Form(90),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    img = _open_image(raw)
    data, mime, ext = _save_bytes(img, output_format, quality)
    stem = sanitize_filename(output_name) if output_name.strip() else _stem(file)
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/crop")
async def crop_image(
    file: UploadFile = File(...),
    aspect: str = Form("free"),
    x_pct: float = Form(0),
    y_pct: float = Form(0),
    w_pct: float = Form(100),
    h_pct: float = Form(100),
    output_format: str = Form("jpg"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    img = _open_image(raw)
    ow, oh = img.size

    ratios = {
        "1:1": 1.0,
        "4:3": 4 / 3,
        "3:2": 3 / 2,
        "16:9": 16 / 9,
        "9:16": 9 / 16,
        "passport": 35 / 45,
    }
    if aspect in ratios:
        target_ratio = ratios[aspect]
        cur_ratio = ow / oh
        if cur_ratio > target_ratio:
            nw = int(oh * target_ratio)
            left = (ow - nw) // 2
            box = (left, 0, left + nw, oh)
        else:
            nh = int(ow / target_ratio)
            top = (oh - nh) // 2
            box = (0, top, ow, top + nh)
    else:
        left = int(max(0, min(99, x_pct)) / 100 * ow)
        top = int(max(0, min(99, y_pct)) / 100 * oh)
        cw = int(max(1, min(100, w_pct)) / 100 * ow)
        ch = int(max(1, min(100, h_pct)) / 100 * oh)
        box = (left, top, min(ow, left + cw), min(oh, top + ch))

    cropped = img.crop(box)
    data, mime, ext = _save_bytes(cropped, output_format, quality=92)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_cropped"
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/rotate")
async def rotate_image(
    file: UploadFile = File(...),
    angle: float = Form(90),
    flip_h: bool = Form(False),
    flip_v: bool = Form(False),
    output_format: str = Form("jpg"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    img = _open_image(raw)
    if flip_h:
        img = ImageOps.mirror(img)
    if flip_v:
        img = ImageOps.flip(img)
    if angle % 360 != 0:
        img = img.rotate(-angle, expand=True)
    data, mime, ext = _save_bytes(img, output_format, quality=92)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_rotated"
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/watermark")
async def watermark_image(
    file: UploadFile = File(...),
    text: str = Form("WATERMARK"),
    opacity: int = Form(45),
    font_size: int = Form(42),
    position: str = Form("bottom-right"),
    color: str = Form("#ffffff"),
    output_format: str = Form("jpg"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    base = _open_image(raw).convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    alpha = int(max(5, min(100, opacity)) / 100 * 255)
    c = color.lstrip("#")
    if len(c) == 6:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    else:
        r, g, b = 255, 255, 255
    rgba = (r, g, b, alpha)
    font = _load_font(max(12, min(240, font_size)))
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad = max(16, min(base.width, base.height) // 25)

    if position == "tile":
        step_x = max(tw + 60, 120)
        step_y = max(th + 60, 100)
        for y in range(0, base.height, step_y):
            for x in range(0, base.width, step_x):
                draw.text((x, y), text, fill=rgba, font=font)
    elif position == "center":
        draw.text(((base.width - tw) // 2, (base.height - th) // 2), text, fill=rgba, font=font)
    elif position == "top-left":
        draw.text((pad, pad), text, fill=rgba, font=font)
    elif position == "top-right":
        draw.text((base.width - tw - pad, pad), text, fill=rgba, font=font)
    elif position == "bottom-left":
        draw.text((pad, base.height - th - pad), text, fill=rgba, font=font)
    else:
        draw.text((base.width - tw - pad, base.height - th - pad), text, fill=rgba, font=font)

    merged = Image.alpha_composite(base, overlay)
    data, mime, ext = _save_bytes(merged, output_format, quality=92)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_watermarked"
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/edit")
async def edit_image(
    file: UploadFile = File(...),
    brightness: float = Form(1.0),
    contrast: float = Form(1.0),
    saturation: float = Form(1.0),
    sharpness: float = Form(1.0),
    blur: float = Form(0.0),
    grayscale: bool = Form(False),
    invert: bool = Form(False),
    output_format: str = Form("jpg"),
    quality: int = Form(92),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    img = _open_image(raw).convert("RGB")
    if brightness != 1.0:
        img = ImageEnhance.Brightness(img).enhance(max(0.2, min(2.5, brightness)))
    if contrast != 1.0:
        img = ImageEnhance.Contrast(img).enhance(max(0.2, min(2.5, contrast)))
    if saturation != 1.0:
        img = ImageEnhance.Color(img).enhance(max(0.0, min(2.5, saturation)))
    if sharpness != 1.0:
        img = ImageEnhance.Sharpness(img).enhance(max(0.0, min(3.0, sharpness)))
    if blur > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=min(20.0, blur)))
    if grayscale:
        img = ImageOps.grayscale(img).convert("RGB")
    if invert:
        img = ImageOps.invert(img)

    data, mime, ext = _save_bytes(img, output_format, quality)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_edited"
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/strip-metadata")
async def strip_metadata(
    file: UploadFile = File(...),
    output_format: str = Form("jpg"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    img = _open_image(raw)
    clean = Image.new(img.mode, img.size)
    clean.putdata(list(img.getdata()))
    data, mime, ext = _save_bytes(clean, output_format, quality=94)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_clean"
    return _image_response(data, mime, f"{stem}.{ext}", len(raw))


@router.post("/rename")
async def rename_images(
    files: Annotated[list[UploadFile], File(...)],
    prefix: str = Form("image"),
    suffix: str = Form(""),
    start_index: int = Form(1),
    output_format: str = Form("keep"),
) -> Response:
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one image.")
    safe_prefix = sanitize_filename(prefix, "image")
    safe_suffix = sanitize_filename(suffix, "") if suffix.strip() else ""

    if len(files) == 1:
        f = files[0]
        raw = await f.read()
        if output_format == "keep":
            orig_name = f.filename or "image.jpg"
            ext = orig_name.rsplit(".", 1)[-1].lower() if "." in orig_name else "jpg"
            data, mime = raw, f.content_type or f"image/{ext}"
        else:
            img = _open_image(raw)
            data, mime, ext = _save_bytes(img, output_format, quality=92)
        new_name = f"{safe_prefix}{f'_{safe_suffix}' if safe_suffix else ''}.{ext}"
        return _image_response(data, mime, new_name, len(raw))

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        for idx, f in enumerate(files, start=start_index):
            raw = await f.read()
            if output_format == "keep":
                orig_name = f.filename or f"image_{idx}.jpg"
                ext = orig_name.rsplit(".", 1)[-1].lower() if "." in orig_name else "jpg"
                data = raw
            else:
                img = _open_image(raw)
                data, _mime, ext = _save_bytes(img, output_format, quality=92)
            new_name = f"{safe_prefix}_{idx:03d}{f'_{safe_suffix}' if safe_suffix else ''}.{ext}"
            zf.writestr(new_name, data)

    return Response(
        content=zbuf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_prefix}_renamed.zip"'},
    )
