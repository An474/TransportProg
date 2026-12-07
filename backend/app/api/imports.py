import json
import os
from typing import Dict, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.models import User
from app.services.excel_import_service import (
    ENTITY_CONFIGS,
    MAX_IMPORT_BYTES,
    commit_excel_import,
    generate_template_workbook,
    get_entity_meta,
    inspect_excel_import,
)

router = APIRouter(prefix="/import", tags=["Импорт Excel"])

ALLOWED_EXTENSIONS = {".xlsx", ".xlsm"}


def _validate_entity(entity: str) -> None:
    if entity not in ENTITY_CONFIGS:
        raise HTTPException(status_code=404, detail=f"Раздел импорта '{entity}' не найден")


def _parse_mapping_json(mapping_json: Optional[str]) -> Optional[Dict[str, Optional[int]]]:
    if not mapping_json or not mapping_json.strip():
        return None
    try:
        raw = json.loads(mapping_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Некорректный JSON сопоставления колонок: {exc}")
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="mapping_json должен быть объектом")
    parsed: Dict[str, Optional[int]] = {}
    for k, v in raw.items():
        if v is None or v == "":
            parsed[str(k)] = None
        else:
            try:
                parsed[str(k)] = int(v)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail=f"Неверный индекс колонки для поля {k}")
    return parsed


async def _read_excel_upload(file: UploadFile) -> bytes:
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Поддерживаются только файлы Excel (.xlsx, .xlsm)",
        )
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Загружен пустой файл")
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=400, detail="Размер файла превышает 20 МБ")
    return content


@router.get("/{entity}/meta")
def get_import_meta(
    entity: str,
    current_user: User = Depends(get_current_user),
):
    _validate_entity(entity)
    return get_entity_meta(entity)


@router.get("/{entity}/template")
def download_import_template(
    entity: str,
    current_user: User = Depends(get_current_user),
):
    _validate_entity(entity)
    data = generate_template_workbook(entity)
    filename = f"Template_{entity}.xlsx"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{entity}/inspect")
async def inspect_import_file(
    entity: str,
    file: UploadFile = File(...),
    sheet_name: Optional[str] = Form(None),
    header_row: Optional[int] = Form(None),
    mapping_json: Optional[str] = Form(None),
    mode: str = Form("upsert"),
    default_period_month: Optional[str] = Form(None),
    create_missing_drivers: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"])),
):
    _validate_entity(entity)
    if mode not in ("upsert", "create_only"):
        raise HTTPException(status_code=400, detail="Недопустимый режим импорта (upsert / create_only)")
    file_bytes = await _read_excel_upload(file)
    mapping_override = _parse_mapping_json(mapping_json)
    try:
        return inspect_excel_import(
            db=db,
            entity=entity,
            file_bytes=file_bytes,
            sheet_name=sheet_name or None,
            header_row=header_row if header_row and header_row >= 1 else None,
            mapping_override=mapping_override,
            mode=mode,
            default_period_month=default_period_month or None,
            create_missing_drivers=create_missing_drivers,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось прочитать Excel-файл: {exc}")


@router.post("/{entity}/commit")
async def commit_import_file(
    entity: str,
    file: UploadFile = File(...),
    sheet_name: Optional[str] = Form(None),
    header_row: Optional[int] = Form(None),
    mapping_json: Optional[str] = Form(None),
    mode: str = Form("upsert"),
    default_period_month: Optional[str] = Form(None),
    create_missing_drivers: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"])),
):
    _validate_entity(entity)
    if mode not in ("upsert", "create_only"):
        raise HTTPException(status_code=400, detail="Недопустимый режим импорта (upsert / create_only)")
    file_bytes = await _read_excel_upload(file)
    mapping_override = _parse_mapping_json(mapping_json)
    try:
        return commit_excel_import(
            db=db,
            current_user=current_user,
            entity=entity,
            file_bytes=file_bytes,
            sheet_name=sheet_name or None,
            header_row=header_row if header_row and header_row >= 1 else None,
            mapping_override=mapping_override,
            mode=mode,
            default_period_month=default_period_month or None,
            create_missing_drivers=create_missing_drivers,
            source_filename=file.filename,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Ошибка при импорте Excel: {exc}")
