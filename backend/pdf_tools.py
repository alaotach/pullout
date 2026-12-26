"""PDF manipulation, conversion, compression, protection, editing, and extraction API."""

from __future__ import annotations

import io
import zipfile
from typing import Annotated

import fitz  # PyMuPDF
from docx import Document
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from backend.security import sanitize_filename

router = APIRouter(prefix="/api/pdf", tags=["pdf-tools"])


def _stem(upload: UploadFile, fallback: str = "document") -> str:
    name = upload.filename or fallback
    dot = name.rfind(".")
    return sanitize_filename(name[:dot] if dot > 0 else name, fallback)


def _parse_page_indices(spec: str, total_pages: int) -> list[int]:
    """Parse 1-based page specification like '1-3, 5, 7-9' into 0-based indices."""
    text = (spec or "").strip()
    if not text:
        return list(range(total_pages))
    indices: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                start = int(bounds[0].strip())
                end = int(bounds[1].strip())
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid page range: '{part}'") from exc
            if start <= end:
                rng = range(start, end + 1)
            else:
                rng = range(start, end - 1, -1)
            for p in rng:
                if 1 <= p <= total_pages:
                    indices.append(p - 1)
        else:
            try:
                p = int(part)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid page number: '{part}'") from exc
            if 1 <= p <= total_pages:
                indices.append(p - 1)
    if not indices:
        raise HTTPException(status_code=400, detail=f"No valid pages selected (document has {total_pages} pages).")
    return indices


def _pdf_response(data: bytes, filename: str, original_size: int = 0) -> Response:
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Original-Size": str(original_size),
            "X-Output-Size": str(len(data)),
            "Access-Control-Expose-Headers": "X-Original-Size, X-Output-Size, Content-Disposition",
        },
    )


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    c = (hex_color or "#333333").lstrip("#")
    if len(c) == 6:
        return int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0
    return 0.2, 0.2, 0.2


@router.post("/info")
async def pdf_info(file: UploadFile = File(...)) -> dict:
    raw = await file.read()
    try:
        reader = PdfReader(io.BytesIO(raw))
        return {
            "filename": file.filename,
            "pages": len(reader.pages) if not reader.is_encrypted else 0,
            "encrypted": reader.is_encrypted,
            "size_bytes": len(raw),
            "metadata": {k: str(v) for k, v in (reader.metadata or {}).items() if v} if not reader.is_encrypted else {},
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read PDF: {exc}") from exc


@router.post("/merge")
async def merge_pdfs(
    files: Annotated[list[UploadFile], File(...)],
    output_name: str = Form("merged"),
) -> Response:
    if len(files) < 2:
        raise HTTPException(status_code=400, detail="Please upload at least 2 PDF files to merge.")
    writer = PdfWriter()
    total_in = 0
    for f in files:
        raw = await f.read()
        total_in += len(raw)
        try:
            reader = PdfReader(io.BytesIO(raw))
            for page in reader.pages:
                writer.add_page(page)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed reading '{f.filename}': {exc}") from exc
    buf = io.BytesIO()
    writer.write(buf)
    stem = sanitize_filename(output_name, "merged")
    return _pdf_response(buf.getvalue(), f"{stem}.pdf", total_in)


@router.post("/split")
async def split_pdf(
    file: UploadFile = File(...),
    mode: str = Form("range"),  # range | burst
    pages: str = Form("1-2"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    try:
        reader = PdfReader(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid PDF: {exc}") from exc
    total = len(reader.pages)
    stem = sanitize_filename(output_name) if output_name.strip() else _stem(file)

    if mode == "burst":
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
            for i, page in enumerate(reader.pages, start=1):
                w = PdfWriter()
                w.add_page(page)
                pb = io.BytesIO()
                w.write(pb)
                zf.writestr(f"{stem}_page_{i:03d}.pdf", pb.getvalue())
        return Response(
            content=zbuf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{stem}_split.zip"'},
        )

    indices = _parse_page_indices(pages, total)
    writer = PdfWriter()
    for idx in indices:
        writer.add_page(reader.pages[idx])
    buf = io.BytesIO()
    writer.write(buf)
    return _pdf_response(buf.getvalue(), f"{stem}_extracted.pdf", len(raw))


@router.post("/compress")
async def compress_pdf(
    file: UploadFile = File(...),
    level: str = Form("medium"),  # low | medium | high
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    try:
        doc = fitz.open(stream=raw, filetype="pdf")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid PDF: {exc}") from exc

    # Optional image downsampling for medium/high compression
    if level in {"medium", "high"}:
        target_dpi = 120 if level == "medium" else 80
        quality = 72 if level == "medium" else 48
        seen_xrefs: set[int] = set()
        for page in doc:
            for img_info in page.get_images(full=True):
                xref = img_info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    extracted = doc.extract_image(xref)
                    if not extracted or not extracted.get("image"):
                        continue
                    im = Image.open(io.BytesIO(extracted["image"])).convert("RGB")
                    max_dim = target_dpi * 10
                    if max(im.size) > max_dim:
                        im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                    jb = io.BytesIO()
                    im.save(jb, format="JPEG", quality=quality, optimize=True)
                    new_bytes = jb.getvalue()
                    if len(new_bytes) < len(extracted["image"]):
                        page.replace_image(xref, stream=new_bytes)
                except Exception:
                    continue

    out_bytes = doc.tobytes(garbage=4, deflate=True, clean=True)
    doc.close()
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_compressed"
    return _pdf_response(out_bytes, f"{stem}.pdf", len(raw))


@router.post("/rotate")
async def rotate_pdf(
    file: UploadFile = File(...),
    angle: int = Form(90),
    pages: str = Form(""),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    reader = PdfReader(io.BytesIO(raw))
    targets = set(_parse_page_indices(pages, len(reader.pages))) if pages.strip() else set(range(len(reader.pages)))
    rot = int(angle) % 360
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        if i in targets and rot:
            page.rotate(rot)
        writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_rotated"
    return _pdf_response(buf.getvalue(), f"{stem}.pdf", len(raw))


@router.post("/organize")
async def organize_pdf(
    file: UploadFile = File(...),
    order: str = Form(...),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    reader = PdfReader(io.BytesIO(raw))
    indices = _parse_page_indices(order, len(reader.pages))
    writer = PdfWriter()
    for idx in indices:
        writer.add_page(reader.pages[idx])
    buf = io.BytesIO()
    writer.write(buf)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_organized"
    return _pdf_response(buf.getvalue(), f"{stem}.pdf", len(raw))


@router.post("/watermark")
async def watermark_pdf(
    file: UploadFile = File(...),
    text: str = Form("CONFIDENTIAL"),
    opacity: float = Form(0.25),
    font_size: int = Form(48),
    angle: int = Form(45),
    color: str = Form("#666666"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    doc = fitz.open(stream=raw, filetype="pdf")
    rgb = _hex_to_rgb01(color)
    for page in doc:
        rect = page.rect
        center = fitz.Point(rect.width / 2, rect.height / 2)
        tw = fitz.get_text_length(text, fontname="helv", fontsize=font_size)
        origin = fitz.Point(center.x - tw / 2, center.y)
        page.insert_text(
            origin,
            text,
            fontsize=max(10, min(140, font_size)),
            fontname="helv",
            color=rgb,
            fill_opacity=max(0.05, min(1.0, opacity)),
            morph=(center, fitz.Matrix(angle)),
        )
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_watermarked"
    return _pdf_response(out, f"{stem}.pdf", len(raw))


@router.post("/page-numbers")
async def add_page_numbers(
    file: UploadFile = File(...),
    position: str = Form("bottom-center"),
    fmt: str = Form("Page {n} of {total}"),
    font_size: int = Form(11),
    start_number: int = Form(1),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    doc = fitz.open(stream=raw, filetype="pdf")
    total = len(doc)
    for i, page in enumerate(doc):
        label = fmt.replace("{n}", str(i + start_number)).replace("{total}", str(total + start_number - 1))
        rect = page.rect
        tw = fitz.get_text_length(label, fontname="helv", fontsize=font_size)
        margin = 28
        if position == "bottom-right":
            x, y = rect.width - tw - margin, rect.height - margin
        elif position == "bottom-left":
            x, y = margin, rect.height - margin
        elif position == "top-right":
            x, y = rect.width - tw - margin, margin + font_size
        elif position == "top-center":
            x, y = (rect.width - tw) / 2, margin + font_size
        else:
            x, y = (rect.width - tw) / 2, rect.height - margin
        page.insert_text((x, y), label, fontsize=font_size, fontname="helv", color=(0.25, 0.25, 0.25))
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_numbered"
    return _pdf_response(out, f"{stem}.pdf", len(raw))


@router.post("/protect")
async def protect_pdf(
    file: UploadFile = File(...),
    password: str = Form(...),
    output_name: str = Form(""),
) -> Response:
    if not password:
        raise HTTPException(status_code=400, detail="Please enter a password.")
    raw = await file.read()
    reader = PdfReader(io.BytesIO(raw))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_protected"
    return _pdf_response(buf.getvalue(), f"{stem}.pdf", len(raw))


@router.post("/unlock")
async def unlock_pdf(
    file: UploadFile = File(...),
    password: str = Form(""),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        res = reader.decrypt(password)
        if res == 0:
            raise HTTPException(status_code=400, detail="Incorrect password for this PDF.")
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_unlocked"
    return _pdf_response(buf.getvalue(), f"{stem}.pdf", len(raw))


@router.post("/crop")
async def crop_pdf(
    file: UploadFile = File(...),
    top: float = Form(20),
    right: float = Form(20),
    bottom: float = Form(20),
    left: float = Form(20),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    doc = fitz.open(stream=raw, filetype="pdf")
    for page in doc:
        r = page.rect
        new_rect = fitz.Rect(
            r.x0 + max(0.0, left),
            r.y0 + max(0.0, top),
            max(r.x0 + left + 20, r.x1 - max(0.0, right)),
            max(r.y0 + top + 20, r.y1 - max(0.0, bottom)),
        )
        page.set_cropbox(new_rect)
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_cropped"
    return _pdf_response(out, f"{stem}.pdf", len(raw))


@router.post("/edit")
async def edit_pdf(
    file: UploadFile = File(...),
    page_number: int = Form(1),
    text: str = Form(...),
    x_pct: float = Form(10),
    y_pct: float = Form(15),
    font_size: int = Form(16),
    color: str = Form("#111111"),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    doc = fitz.open(stream=raw, filetype="pdf")
    idx = max(0, min(len(doc) - 1, page_number - 1))
    page = doc[idx]
    rect = page.rect
    x = rect.width * max(0.0, min(95.0, x_pct)) / 100.0
    y = rect.height * max(2.0, min(98.0, y_pct)) / 100.0
    page.insert_text((x, y), text, fontsize=max(8, min(96, font_size)), fontname="helv", color=_hex_to_rgb01(color))
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    stem = sanitize_filename(output_name) if output_name.strip() else f"{_stem(file)}_edited"
    return _pdf_response(out, f"{stem}.pdf", len(raw))


@router.post("/to-images")
async def pdf_to_images(
    file: UploadFile = File(...),
    image_format: str = Form("jpg"),
    dpi: int = Form(150),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    doc = fitz.open(stream=raw, filetype="pdf")
    stem = sanitize_filename(output_name) if output_name.strip() else _stem(file)
    scale = max(72, min(300, dpi)) / 72.0
    mat = fitz.Matrix(scale, scale)
    fmt = "png" if image_format.lower() == "png" else "jpeg"
    ext = "png" if fmt == "png" else "jpg"
    mime = "image/png" if fmt == "png" else "image/jpeg"

    if len(doc) == 1:
        pix = doc[0].get_pixmap(matrix=mat)
        data = pix.tobytes(fmt)
        doc.close()
        return Response(
            content=data,
            media_type=mime,
            headers={"Content-Disposition": f'attachment; filename="{stem}.{ext}"'},
        )

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=mat)
            zf.writestr(f"{stem}_page_{i:03d}.{ext}", pix.tobytes(fmt))
    doc.close()
    return Response(
        content=zbuf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{stem}_images.zip"'},
    )


@router.post("/from-images")
async def images_to_pdf(
    files: Annotated[list[UploadFile], File(...)],
    page_size: str = Form("fit"),  # fit | a4 | letter
    margin: int = Form(16),
    output_name: str = Form("images_to_pdf"),
) -> Response:
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one image.")
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    total_in = 0

    for f in files:
        raw = await f.read()
        total_in += len(raw)
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
        iw, ih = img.size

        if page_size == "a4":
            pw, ph = 595.27, 841.89
        elif page_size == "letter":
            pw, ph = 612.0, 792.0
        else:
            pw, ph = float(iw), float(ih)

        c.setPageSize((pw, ph))
        m = 0 if page_size == "fit" else max(0, min(100, margin))
        avail_w, avail_h = max(1, pw - 2 * m), max(1, ph - 2 * m)
        ratio = min(avail_w / iw, avail_h / ih)
        dw, dh = iw * ratio, ih * ratio
        dx, dy = (pw - dw) / 2, (ph - dh) / 2
        c.drawImage(ImageReader(img), dx, dy, width=dw, height=dh)
        c.showPage()

    c.save()
    stem = sanitize_filename(output_name, "images_to_pdf")
    return _pdf_response(buf.getvalue(), f"{stem}.pdf", total_in)


@router.post("/to-text")
async def pdf_to_text(
    file: UploadFile = File(...),
    as_markdown: bool = Form(False),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    doc = fitz.open(stream=raw, filetype="pdf")
    chunks: list[str] = []
    for i, page in enumerate(doc, start=1):
        txt = page.get_text("text").strip()
        if as_markdown:
            chunks.append(f"## Page {i}\n\n{txt}")
        else:
            chunks.append(f"--- Page {i} ---\n{txt}")
    doc.close()
    content = "\n\n".join(chunks).encode("utf-8")
    ext = "md" if as_markdown else "txt"
    mime = "text/markdown; charset=utf-8" if as_markdown else "text/plain; charset=utf-8"
    stem = sanitize_filename(output_name) if output_name.strip() else _stem(file)
    return Response(
        content=content,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{stem}.{ext}"'},
    )


@router.post("/to-word")
async def pdf_to_word(
    file: UploadFile = File(...),
    output_name: str = Form(""),
) -> Response:
    raw = await file.read()
    doc = fitz.open(stream=raw, filetype="pdf")
    wdoc = Document()
    for i, page in enumerate(doc, start=1):
        txt = page.get_text("text").strip()
        if i > 1:
            wdoc.add_page_break()
        for para in txt.split("\n\n"):
            cleaned = " ".join(para.splitlines()).strip()
            if cleaned:
                wdoc.add_paragraph(cleaned)
    doc.close()
    buf = io.BytesIO()
    wdoc.save(buf)
    stem = sanitize_filename(output_name) if output_name.strip() else _stem(file)
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{stem}.docx"'},
    )
