import os
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status

ALLOWED_MIME_TYPES: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
    "text/plain": ".txt",
    "text/csv": ".csv",
}


def _validate_content_signature(content_type: str, data: bytes) -> None:
    """Verify file magic bytes or UTF-8 text validity to block spoofed uploads."""
    if content_type == "image/png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PNG signature")
    if content_type == "image/jpeg" and not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JPEG signature")
    if content_type == "image/webp" and not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid WEBP signature")
    if content_type == "application/pdf" and not data.startswith(b"%PDF-"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PDF signature")
    if content_type in ("text/plain", "text/csv"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Text/CSV attachment must be valid UTF-8",
            ) from exc


async def save_attachment_file(
    upload: UploadFile,
    company_id: UUID,
    upload_dir: str,
    max_bytes: int,
) -> tuple[str, str, int]:
    """Validate and persist an uploaded attachment inside company-scoped storage."""
    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type '{content_type}'. Allowed: {', '.join(sorted(ALLOWED_MIME_TYPES))}",
        )

    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await upload.read(64 * 1024)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {max_bytes} bytes",
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    if total_size == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file is not allowed")

    _validate_content_signature(content_type, data)

    safe_ext = ALLOWED_MIME_TYPES[content_type]
    storage_key = f"{company_id}/{uuid4()}{safe_ext}"
    target_path = Path(upload_dir).resolve() / storage_key
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(data)

    original_name = os.path.basename(upload.filename or f"attachment{safe_ext}")[:255]
    return storage_key, original_name, total_size


def resolve_attachment_path(upload_dir: str, storage_key: str) -> Path:
    """Resolve an attachment path safely without allowing directory traversal."""
    base = Path(upload_dir).resolve()
    candidate = (base / storage_key).resolve()
    if base not in candidate.parents:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid attachment path")
    if not candidate.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file missing")
    return candidate
