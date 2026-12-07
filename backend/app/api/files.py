import os
import re
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.models import User
from app.api.deps import get_current_user, require_roles, record_audit

router = APIRouter(prefix="/files", tags=["Файлы и Сканы"])

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".doc", ".docx"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
_FILENAME_RE = re.compile(r"^[a-f0-9]{32}\.[a-z0-9]{2,5}$")


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"])),
):
    original_name = file.filename or "document"
    ext = os.path.splitext(original_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Неподдерживаемый формат файла. Разрешены: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex}{ext}"
    dest_path = os.path.join(settings.UPLOAD_DIR, safe_name)

    total_bytes = 0
    try:
        with open(dest_path, "wb") as out_f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Размер файла превышает максимально допустимые 15 МБ",
                    )
                out_f.write(chunk)
    except HTTPException:
        if os.path.exists(dest_path):
            os.remove(dest_path)
        raise
    finally:
        await file.close()

    record_audit(
        db,
        current_user,
        "FILE",
        None,
        "UPLOAD",
        {"filename": safe_name, "original_name": original_name, "size_bytes": total_bytes},
    )
    return {
        "url": f"/api/v1/files/{safe_name}",
        "filename": safe_name,
        "original_name": original_name,
    }


@router.get("/{filename}")
def get_uploaded_document(
    filename: str,
    current_user: User = Depends(get_current_user),
):
    if not _FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Некорректное имя файла")

    upload_root = os.path.realpath(settings.UPLOAD_DIR)
    candidate = os.path.realpath(os.path.join(upload_root, filename))
    try:
        within_root = os.path.commonpath([upload_root, candidate]) == upload_root
    except ValueError:
        within_root = False

    if not within_root or not os.path.isfile(candidate):
        raise HTTPException(status_code=404, detail="Файл не найден")

    return FileResponse(candidate)
