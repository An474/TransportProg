import ipaddress
import os
from typing import List
from urllib.parse import urlparse
from pydantic import BaseModel, field_validator
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.models.models import User
from app.services.backup_service import (
    MAX_RESTORE_UPLOAD_BYTES,
    create_database_backup,
    list_backups,
    get_backup_settings,
    save_backup_settings,
    upload_backup_to_google_drive,
    restore_database_from_local,
    restore_database_from_bytes,
)
from app.api.deps import record_audit, require_roles
from app.core.config import settings
from app.core.database import SessionLocal, get_db

router = APIRouter(prefix="/backup", tags=["Резервное копирование"])


class BackupSettingsUpdate(BaseModel):
    google_drive_webhook_url: str = ""
    google_drive_enabled: bool = False

    @field_validator("google_drive_webhook_url")
    @classmethod
    def validate_webhook_url(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            return ""
        parsed = urlparse(cleaned)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("Webhook URL должен использовать HTTPS")
        host = (parsed.hostname or "").lower()
        if not host or host in {"localhost", "127.0.0.1", "::1"} or host.startswith("127."):
            raise ValueError("Недопустимый адрес Webhook URL")
        try:
            ip_obj = ipaddress.ip_address(host)
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
                raise ValueError("Недопустимый локальный IP-адрес Webhook URL")
        except ValueError as exc:
            if "Webhook URL" in str(exc):
                raise
        return cleaned


@router.get("", response_model=List[dict])
def get_backups(current_user: User = Depends(require_roles(["admin"]))):
    return list_backups()


@router.post("/create")
def make_backup(current_user: User = Depends(require_roles(["admin"]))):
    res = create_database_backup(upload_to_gdrive=True)
    if res.get("status") != "ok":
        raise HTTPException(status_code=500, detail=res.get("message", "Ошибка при создании резервной копии"))
    return res


@router.get("/download/{filename}")
def download_backup(filename: str, current_user: User = Depends(require_roles(["admin"]))):
    """Downloads a local backup archive safely."""
    safe_name = os.path.basename(filename)
    if safe_name != filename or not (safe_name.endswith(".zip") or safe_name.endswith(".db")):
        raise HTTPException(status_code=400, detail="Некорректное имя файла резервной копии")

    backup_dir_real = os.path.realpath(settings.BACKUP_DIR)
    file_real = os.path.realpath(os.path.join(backup_dir_real, safe_name))
    if os.path.commonpath([backup_dir_real, file_real]) != backup_dir_real or not os.path.isfile(file_real):
        raise HTTPException(status_code=404, detail="Файл резервной копии не найден")

    return FileResponse(file_real, filename=safe_name, media_type="application/octet-stream")


@router.get("/settings")
def read_settings(current_user: User = Depends(require_roles(["admin"]))):
    return get_backup_settings()


@router.post("/settings")
def update_settings(payload: BackupSettingsUpdate, current_user: User = Depends(require_roles(["admin"]))):
    updated = save_backup_settings(payload.model_dump())
    return {"status": "ok", "settings": updated}


@router.post("/test-google-drive")
def test_google_drive(current_user: User = Depends(require_roles(["admin"]))):
    # 1. Create a quick backup
    res = create_database_backup(upload_to_gdrive=False)
    if res.get("status") != "ok":
        raise HTTPException(status_code=500, detail="Не удалось создать резервную копию для теста")

    # 2. Upload to Google Drive
    upload_res = upload_backup_to_google_drive(res["path"])
    if upload_res.get("status") != "ok":
        raise HTTPException(status_code=400, detail=upload_res.get("message", "Ошибка загрузки на Google Диск"))

    return {
        "status": "ok",
        "message": "Тестовый бэкап успешно отправлен на ваш Google Диск!",
        "details": upload_res
    }


@router.post("/restore/{filename}")
def restore_from_local_backup(
    filename: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"])),
):
    """Restores all data from a local backup archive in the Backups folder."""
    actor_id = current_user.id
    actor_username = current_user.username
    db.close()

    try:
        res = restore_database_from_local(filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Ошибка восстановления базы данных: {exc}")

    fresh_db = SessionLocal()
    try:
        actor = fresh_db.query(User).filter(User.id == actor_id).first()
        audit_user = actor or User(id=None, username=actor_username, full_name=actor_username, hashed_password="", role="admin")
        record_audit(
            fresh_db,
            audit_user,
            "BACKUP",
            None,
            "RESTORE",
            {
                "source": filename,
                "pre_restore_backup": res.get("pre_restore_backup"),
                "counts": res.get("counts"),
                "restored_uploads": res.get("restored_uploads"),
            },
        )
    finally:
        fresh_db.close()

    return res


@router.post("/restore-upload")
async def restore_from_uploaded_backup(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"])),
):
    """Restores all data from an uploaded .zip or .db backup file."""
    content = await file.read()
    if len(content) > MAX_RESTORE_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Размер файла резервной копии превышает 200 МБ")

    actor_id = current_user.id
    actor_username = current_user.username
    db.close()

    try:
        res = restore_database_from_bytes(content, file.filename or "backup.zip")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Ошибка восстановления базы данных: {exc}")

    fresh_db = SessionLocal()
    try:
        actor = fresh_db.query(User).filter(User.id == actor_id).first()
        audit_user = actor or User(id=None, username=actor_username, full_name=actor_username, hashed_password="", role="admin")
        record_audit(
            fresh_db,
            audit_user,
            "BACKUP",
            None,
            "RESTORE",
            {
                "source": file.filename or "uploaded_file",
                "pre_restore_backup": res.get("pre_restore_backup"),
                "counts": res.get("counts"),
                "restored_uploads": res.get("restored_uploads"),
            },
        )
    finally:
        fresh_db.close()

    return res
