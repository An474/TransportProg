import json
from typing import Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_roles
from app.models.models import AuditLog, User
from app.services.update_service import (
    apply_uploaded_update,
    check_for_updates,
    get_update_history,
    get_update_settings,
    get_update_status,
    list_rollbacks,
    perform_update,
    rollback_to_snapshot,
    save_update_settings,
)

router = APIRouter(prefix="/system", tags=["Система и обновления"])


class UpdateRequest(BaseModel):
    download_url: Optional[str] = None


class UpdateSettingsRequest(BaseModel):
    auto_update_enabled: bool = False
    auto_update_hour: int = 3


@router.get("/updates")
def get_updates_info(
    force: bool = Query(False, description="Игнорировать 6-часовой кэш и проверить GitHub принудительно"),
    current_user: User = Depends(require_roles(["admin"])),
):
    """Checks GitHub for application updates."""
    return check_for_updates(force=force)


@router.get("/update-status")
def read_update_status(current_user: User = Depends(require_roles(["admin"]))):
    """Returns current live status/progress of an update or rollback operation."""
    return get_update_status()


@router.post("/update")
def execute_update(
    payload: UpdateRequest = UpdateRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"])),
):
    """Downloads, validates, backs up, and applies the latest update."""
    res = perform_update(download_url=payload.download_url, actor=current_user.username)
    if res.get("status") != "ok":
        raise HTTPException(status_code=400, detail=res.get("message", "Ошибка обновления"))

    db.add(
        AuditLog(
            user_id=current_user.id,
            username=current_user.username,
            entity_name="SYSTEM",
            entity_id=0,
            action="UPDATE",
            changes_json=json.dumps({
                "from_version": res.get("from_version"),
                "to_version": res.get("to_version"),
                "components": res.get("updated_components"),
            }, ensure_ascii=False),
        )
    )
    db.commit()
    return res


@router.post("/update-upload")
async def upload_and_apply_update(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"])),
):
    """Installs an update from a manually uploaded .zip package (offline support)."""
    raw = await file.read()
    res = apply_uploaded_update(raw, file.filename or "update.zip", actor=current_user.username)
    if res.get("status") != "ok":
        raise HTTPException(status_code=400, detail=res.get("message", "Ошибка установки загруженного обновления"))

    db.add(
        AuditLog(
            user_id=current_user.id,
            username=current_user.username,
            entity_name="SYSTEM",
            entity_id=0,
            action="UPDATE_UPLOAD",
            changes_json=json.dumps({
                "from_version": res.get("from_version"),
                "to_version": res.get("to_version"),
                "filename": file.filename,
            }, ensure_ascii=False),
        )
    )
    db.commit()
    return res


@router.get("/rollbacks")
def get_available_rollbacks(current_user: User = Depends(require_roles(["admin"]))):
    """Lists available rollback snapshots and update history."""
    return {
        "rollbacks": list_rollbacks(),
        "history": get_update_history(),
    }


@router.post("/rollback/{filename}")
def execute_rollback(
    filename: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"])),
):
    """Rolls back application code and frontend build to a previously saved snapshot."""
    res = rollback_to_snapshot(filename, actor=current_user.username)
    if res.get("status") != "ok":
        raise HTTPException(status_code=400, detail=res.get("message", "Ошибка отката версии"))

    db.add(
        AuditLog(
            user_id=current_user.id,
            username=current_user.username,
            entity_name="SYSTEM",
            entity_id=0,
            action="ROLLBACK",
            changes_json=json.dumps({
                "from_version": res.get("from_version"),
                "to_version": res.get("to_version"),
                "snapshot": filename,
            }, ensure_ascii=False),
        )
    )
    db.commit()
    return res


@router.get("/update-settings")
def read_update_settings(current_user: User = Depends(require_roles(["admin"]))):
    """Returns auto-update configuration and update history."""
    return {
        **get_update_settings(),
        "history": get_update_history(),
    }


@router.post("/update-settings")
def write_update_settings(
    payload: UpdateSettingsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"])),
):
    """Updates nightly auto-update schedule settings."""
    try:
        updated = save_update_settings(payload.auto_update_enabled, payload.auto_update_hour)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db.add(
        AuditLog(
            user_id=current_user.id,
            username=current_user.username,
            entity_name="SYSTEM",
            entity_id=0,
            action="UPDATE_SETTINGS",
            changes_json=json.dumps({
                "auto_update_enabled": updated["auto_update_enabled"],
                "auto_update_hour": updated["auto_update_hour"],
            }, ensure_ascii=False),
        )
    )
    db.commit()
    return updated
