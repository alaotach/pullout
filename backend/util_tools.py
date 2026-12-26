"""General utility tools: QR generator and universal batch file renamer."""

from __future__ import annotations

import io
import zipfile
from typing import Annotated

import qrcode
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from backend.security import sanitize_filename

router = APIRouter(prefix="/api/util", tags=["utilities"])


@router.post("/qr")
async def generate_qr(
    text: str = Form(...),
    box_size: int = Form(10),
    border: int = Form(4),
    fill_color: str = Form("#000000"),
    back_color: str = Form("#ffffff"),
) -> Response:
    content = (text or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="Please enter text or a URL for the QR code.")
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=max(4, min(30, box_size)),
        border=max(1, min(10, border)),
    )
    qr.add_data(content)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill_color or "#000000", back_color=back_color or "#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={"Content-Disposition": 'attachment; filename="qrcode.png"'},
    )


@router.post("/batch-rename")
async def batch_rename_files(
    files: Annotated[list[UploadFile], File(...)],
    prefix: str = Form("file"),
    suffix: str = Form(""),
    find_text: str = Form(""),
    replace_text: str = Form(""),
    start_index: int = Form(1),
    case_mode: str = Form("keep"),  # keep | lower | upper
) -> Response:
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one file.")

    def transform_name(orig: str, idx: int) -> str:
        dot = orig.rfind(".")
        stem = orig[:dot] if dot > 0 else orig
        ext = orig[dot:] if dot > 0 else ""
        if find_text:
            stem = stem.replace(find_text, replace_text)
        base = f"{prefix}_{idx:03d}" if prefix.strip() else stem
        if suffix.strip():
            base = f"{base}_{suffix}"
        base = sanitize_filename(base, f"file_{idx:03d}")
        if case_mode == "lower":
            base = base.lower()
            ext = ext.lower()
        elif case_mode == "upper":
            base = base.upper()
        return f"{base}{ext}"

    if len(files) == 1:
        f = files[0]
        raw = await f.read()
        new_name = transform_name(f.filename or "file", start_index)
        return Response(
            content=raw,
            media_type=f.content_type or "application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{new_name}"'},
        )

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        for idx, f in enumerate(files, start=start_index):
            raw = await f.read()
            new_name = transform_name(f.filename or f"file_{idx}", idx)
            zf.writestr(new_name, raw)

    return Response(
        content=zbuf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="renamed_files.zip"'},
    )
