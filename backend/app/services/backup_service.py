import os
import json
import base64
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from datetime import datetime
from typing import List, Dict, Any, Optional
import httpx

from app.core.config import settings
from app.core.database import engine, ensure_schema_migrations, ensure_indexes

MAX_RESTORE_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
MAX_UNCOMPRESSED_ZIP_BYTES = 500 * 1024 * 1024  # 500 MB Zip Bomb limit
_BACKUP_RESTORE_LOCK = threading.RLock()
_REQUIRED_TABLES = {
    "users",
    "vehicles",
    "drivers",
    "waybills",
    "fines",
    "maintenance_records",
    "fuel_logs",
}

def get_backup_settings() -> Dict[str, Any]:
    """Retrieves backup and cloud integration settings."""
    default_settings = {
        "google_drive_webhook_url": os.getenv("GOOGLE_DRIVE_WEBHOOK_URL", ""),
        "google_drive_enabled": False,
        "last_google_drive_backup": None,
        "last_google_drive_status": None,
        "last_google_drive_file_id": None,
    }
    if os.path.exists(settings.SETTINGS_FILE):
        try:
            with open(settings.SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    saved.pop("backup_dir", None)
                    default_settings.update(saved)
        except Exception:
            pass
    default_settings["backup_dir"] = os.path.abspath(settings.BACKUP_DIR)
    return default_settings

def save_backup_settings(new_settings: Dict[str, Any]) -> Dict[str, Any]:
    """Saves updated backup and cloud integration settings."""
    current = get_backup_settings()
    current.pop("backup_dir", None)
    clean_incoming = {k: v for k, v in new_settings.items() if k != "backup_dir"}
    current.update(clean_incoming)
    os.makedirs(os.path.dirname(settings.SETTINGS_FILE), exist_ok=True)
    with open(settings.SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, ensure_ascii=False, indent=2)
    current["backup_dir"] = os.path.abspath(settings.BACKUP_DIR)
    return current

def upload_backup_to_google_drive(backup_path: str) -> Dict[str, Any]:
    """
    Sends the zip backup file to the Google Apps Script Webhook.
    Returns status and response details.
    """
    conf = get_backup_settings()
    webhook_url = conf.get("google_drive_webhook_url", "").strip()
    if not webhook_url:
        return {"status": "skipped", "message": "Google Drive Webhook URL не указан"}

    if not os.path.exists(backup_path):
        return {"status": "error", "message": f"Файл бэкапа не найден: {backup_path}"}

    filename = os.path.basename(backup_path)
    try:
        with open(backup_path, "rb") as f:
            encoded_content = base64.b64encode(f.read()).decode("utf-8")

        payload = {
            "filename": filename,
            "content": encoded_content
        }

        # Follow redirects because Google Apps Script 302s to script.googleusercontent.com
        with httpx.Client(timeout=90.0, follow_redirects=True) as client:
            resp = client.post(webhook_url, json=payload)

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if resp.status_code == 200:
            try:
                res_data = resp.json()
            except Exception:
                res_data = {"status": "ok", "raw": resp.text}

            if res_data.get("status") == "ok":
                status_msg = f"Успешно выгружено на Google Диск ({filename})"
                save_backup_settings({
                    "last_google_drive_backup": now_str,
                    "last_google_drive_status": status_msg,
                    "last_google_drive_file_id": res_data.get("fileId")
                })
                return {
                    "status": "ok",
                    "message": status_msg,
                    "file_id": res_data.get("fileId"),
                    "file_url": res_data.get("url")
                }
            else:
                err_msg = res_data.get("message", "Неизвестная ошибка скрипта Google Apps Script")
                save_backup_settings({
                    "last_google_drive_backup": now_str,
                    "last_google_drive_status": f"Ошибка: {err_msg}"
                })
                return {"status": "error", "message": err_msg}
        else:
            err_msg = f"HTTP {resp.status_code}: {resp.text[:200]}"
            save_backup_settings({
                "last_google_drive_backup": now_str,
                "last_google_drive_status": f"Ошибка {err_msg}"
            })
            return {"status": "error", "message": err_msg}

    except Exception as e:
        err_msg = f"Исключение при отправке на Google Диск: {str(e)}"
        save_backup_settings({
            "last_google_drive_backup": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_google_drive_status": f"Ошибка: {str(e)}"
        })
        return {"status": "error", "message": err_msg}

def _cleanup_old_backups() -> None:
    """Keeps newest regular backups (up to retention) and up to 10 pre-restore safety backups."""
    retention = max(int(settings.BACKUP_RETENTION_COUNT), 1)
    if not os.path.isdir(settings.BACKUP_DIR):
        return
    regular_zips = []
    pre_restore_zips = []
    for name in os.listdir(settings.BACKUP_DIR):
        if name.endswith(".zip"):
            fp = os.path.join(settings.BACKUP_DIR, name)
            if os.path.isfile(fp):
                item = (os.stat(fp).st_mtime, fp)
                if name.startswith("pre_restore_"):
                    pre_restore_zips.append(item)
                else:
                    regular_zips.append(item)
    regular_zips.sort(key=lambda x: x[0], reverse=True)
    for _, old_path in regular_zips[retention:]:
        try:
            os.remove(old_path)
        except OSError:
            pass
    pre_restore_zips.sort(key=lambda x: x[0], reverse=True)
    for _, old_path in pre_restore_zips[10:]:
        try:
            os.remove(old_path)
        except OSError:
            pass


def create_database_backup(
    upload_to_gdrive: bool = True,
    filename_prefix: str = "backup_transport_",
) -> Dict[str, Any]:
    """
    Creates a consistent timestamped backup copy of the database using SQLite online
    backup API (safe under WAL mode) and bundles uploaded scans if present.
    """
    with _BACKUP_RESTORE_LOCK:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        os.makedirs(settings.BACKUP_DIR, exist_ok=True)

        # Resolve SQLite file path
        if not settings.DATABASE_URL.startswith("sqlite:///"):
            return {"status": "error", "message": "Автоматический zip-бэкап поддерживается только для SQLite; для PostgreSQL используйте pg_dump"}

        db_file = settings.DATABASE_URL.replace("sqlite:///", "", 1)
        backup_filename = f"{filename_prefix}{timestamp}.zip"
        backup_path = os.path.join(settings.BACKUP_DIR, backup_filename)

        if not os.path.exists(db_file):
            return {"status": "error", "message": f"Файл базы данных не найден: {db_file}"}

        # Use SQLite online backup API so WAL transactions are cleanly checkpointed into snapshot
        fd, snapshot_path = tempfile.mkstemp(prefix="transport_snap_", suffix=".db", dir=settings.BACKUP_DIR)
        os.close(fd)
        try:
            src_conn = sqlite3.connect(db_file, timeout=15)
            dst_conn = sqlite3.connect(snapshot_path)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                zipf.write(snapshot_path, arcname="transport.db")
                if os.path.isdir(settings.UPLOAD_DIR):
                    for fname in sorted(os.listdir(settings.UPLOAD_DIR)):
                        fpath = os.path.join(settings.UPLOAD_DIR, fname)
                        if os.path.isfile(fpath):
                            zipf.write(fpath, arcname=f"uploads/{fname}")
        finally:
            if os.path.exists(snapshot_path):
                try:
                    os.remove(snapshot_path)
                except OSError:
                    pass

        _cleanup_old_backups()

        result = {
            "status": "ok",
            "filename": backup_filename,
            "path": backup_path,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Upload to Google Drive if enabled
        conf = get_backup_settings()
        if upload_to_gdrive and conf.get("google_drive_enabled") and conf.get("google_drive_webhook_url"):
            gdrive_res = upload_backup_to_google_drive(backup_path)
            result["google_drive"] = gdrive_res
        else:
            result["google_drive"] = {"status": "skipped", "message": "Выгрузка в облако отключена в настройках"}

        return result

def list_backups() -> List[dict]:
    """Lists available local backups."""
    os.makedirs(settings.BACKUP_DIR, exist_ok=True)
    files = []
    for f in os.listdir(settings.BACKUP_DIR):
        if f.endswith(".zip") or f.endswith(".db"):
            fp = os.path.join(settings.BACKUP_DIR, f)
            stat = os.stat(fp)
            files.append({
                "filename": f,
                "size_kb": round(stat.st_size / 1024, 2),
                "created_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            })
    files.sort(key=lambda x: x["created_at"], reverse=True)
    return files


def _validate_sqlite_snapshot(db_path: str) -> Dict[str, int]:
    """Validates SQLite integrity and required schema tables before restoring."""
    if not os.path.isfile(db_path) or os.path.getsize(db_path) == 0:
        raise ValueError("Файл базы данных внутри бэкапа пуст или поврежден")

    conn = sqlite3.connect(db_path, timeout=15)
    try:
        integrity_row = conn.execute("PRAGMA integrity_check").fetchone()
        if not integrity_row or str(integrity_row[0]).lower() != "ok":
            raise ValueError("Проверка целостности базы данных не пройдена (integrity_check)")

        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        missing = sorted(_REQUIRED_TABLES - tables)
        if missing:
            raise ValueError(f"Бэкап не соответствует структуре программы (нет таблиц: {', '.join(missing)})")

        return {
            "vehicles": conn.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0],
            "drivers": conn.execute("SELECT COUNT(*) FROM drivers").fetchone()[0],
            "waybills": conn.execute("SELECT COUNT(*) FROM waybills").fetchone()[0],
            "fines": conn.execute("SELECT COUNT(*) FROM fines").fetchone()[0],
            "maintenance": conn.execute("SELECT COUNT(*) FROM maintenance_records").fetchone()[0],
            "fuel": conn.execute("SELECT COUNT(*) FROM fuel_logs").fetchone()[0],
        }
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Файл не является корректной базой данных SQLite: {exc}")
    finally:
        conn.close()


def restore_database_from_file(backup_file_path: str, source_label: str) -> Dict[str, Any]:
    """
    Validates a .zip or .db backup, takes a pre-restore safety backup,
    restores SQLite via SQLite online backup API (safe on Windows WAL),
    restores bundled uploads/ files, and ensures schema migrations/indexes.
    """
    with _BACKUP_RESTORE_LOCK:
        return _restore_database_from_file_locked(backup_file_path, source_label)


def _restore_database_from_file_locked(backup_file_path: str, source_label: str) -> Dict[str, Any]:
    if not settings.DATABASE_URL.startswith("sqlite:///"):
        raise ValueError("Восстановление через интерфейс поддерживается только для SQLite")

    if not os.path.isfile(backup_file_path):
        raise FileNotFoundError(f"Файл резервной копии не найден: {source_label}")

    db_file = settings.DATABASE_URL.replace("sqlite:///", "", 1)
    lower_name = backup_file_path.lower()
    if not (lower_name.endswith(".zip") or lower_name.endswith(".db")):
        raise ValueError("Поддерживаются только файлы резервных копий .zip или .db")

    with tempfile.TemporaryDirectory(prefix="transport_restore_") as tmp_dir:
        tmp_real = os.path.realpath(tmp_dir)
        candidate_db = os.path.join(tmp_real, "transport.db")
        extracted_uploads: List[str] = []

        if lower_name.endswith(".zip"):
            try:
                with zipfile.ZipFile(backup_file_path, "r") as zf:
                    members = zf.infolist()
                    total_uncompressed = sum(max(m.file_size, 0) for m in members)
                    if total_uncompressed > MAX_UNCOMPRESSED_ZIP_BYTES:
                        raise ValueError("Распакованный размер архива превышает допустимый лимит (500 МБ)")
                    db_member = None
                    db_candidates = []
                    for m in members:
                        if m.is_dir():
                            continue
                        norm_m = m.filename.replace("\\", "/")
                        member_real = os.path.realpath(os.path.join(tmp_real, norm_m))
                        if os.path.commonpath([tmp_real, member_real]) != tmp_real:
                            raise ValueError(f"Небезопасный путь внутри архива: {m.filename}")
                        if os.path.basename(norm_m).lower() == "transport.db":
                            db_member = m
                        elif norm_m.lower().endswith(".db") and "/" not in norm_m.strip("/"):
                            db_candidates.append(m)

                    if db_member is None:
                        if len(db_candidates) == 1:
                            db_member = db_candidates[0]
                        else:
                            raise ValueError("В архиве не найден файл базы данных transport.db")

                    with zf.open(db_member, "r") as src_f, open(candidate_db, "wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)

                    # Prepare bundled uploads/ files with single-segment filename safety check
                    uploads_tmp = os.path.join(tmp_real, "uploads")
                    os.makedirs(uploads_tmp, exist_ok=True)
                    for m in members:
                        if m.is_dir():
                            continue
                        norm_m = m.filename.replace("\\", "/").lstrip("./")
                        if norm_m.startswith("uploads/"):
                            rel_name = norm_m[len("uploads/"):]
                            if rel_name and "/" not in rel_name and "\\" not in rel_name and rel_name not in (".", ".."):
                                target_tmp_up = os.path.join(uploads_tmp, rel_name)
                                with zf.open(m, "r") as src_u, open(target_tmp_up, "wb") as dst_u:
                                    shutil.copyfileobj(src_u, dst_u)
                                extracted_uploads.append(rel_name)
            except zipfile.BadZipFile:
                raise ValueError("Файл архива поврежден или не является ZIP-архивом")
        else:
            shutil.copy2(backup_file_path, candidate_db)

        # 1. Validate backup BEFORE touching live database
        counts = _validate_sqlite_snapshot(candidate_db)

        # 2. Take an automatic pre-restore safety backup of current database
        pre_backup = create_database_backup(
            upload_to_gdrive=False,
            filename_prefix="pre_restore_transport_",
        )
        if pre_backup.get("status") != "ok":
            raise ValueError(pre_backup.get("message") or "Не удалось создать страховочную копию перед восстановлением")

        # 3. Dispose SQLAlchemy pool and overwrite live SQLite using sqlite3.backup
        engine.dispose()
        src_conn = sqlite3.connect(candidate_db, timeout=15)
        dst_conn = sqlite3.connect(db_file, timeout=15)
        try:
            src_conn.backup(dst_conn)
            dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            dst_conn.close()
            src_conn.close()
        engine.dispose()

        # 4. Restore uploads/ files if bundled
        restored_uploads = 0
        if extracted_uploads:
            os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
            uploads_tmp = os.path.join(tmp_real, "uploads")
            for rel_name in extracted_uploads:
                shutil.copy2(
                    os.path.join(uploads_tmp, rel_name),
                    os.path.join(settings.UPLOAD_DIR, rel_name),
                )
                restored_uploads += 1

        # 5. Apply any missing schema migrations & indexes (supports older backups)
        ensure_schema_migrations()
        ensure_indexes()

    return {
        "status": "ok",
        "message": f"Данные успешно восстановлены из {source_label}",
        "restored_from": source_label,
        "pre_restore_backup": pre_backup.get("filename"),
        "counts": counts,
        "restored_uploads": restored_uploads,
    }


def restore_database_from_local(filename: str) -> Dict[str, Any]:
    """Safely resolves a backup filename inside BACKUP_DIR and restores it."""
    safe_name = os.path.basename(filename)
    if safe_name != filename or not (safe_name.endswith(".zip") or safe_name.endswith(".db")):
        raise ValueError("Некорректное имя файла резервной копии")

    backup_dir_real = os.path.realpath(settings.BACKUP_DIR)
    file_real = os.path.realpath(os.path.join(backup_dir_real, safe_name))
    if os.path.commonpath([backup_dir_real, file_real]) != backup_dir_real or not os.path.isfile(file_real):
        raise FileNotFoundError("Файл резервной копии не найден")

    return restore_database_from_file(file_real, safe_name)


def restore_database_from_bytes(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    """Validates an uploaded .zip/.db backup buffer and restores it."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in {".zip", ".db"}:
        raise ValueError("Поддерживаются только файлы резервных копий (.zip, .db)")
    if not file_bytes:
        raise ValueError("Загружен пустой файл")
    if len(file_bytes) > MAX_RESTORE_UPLOAD_BYTES:
        raise ValueError("Размер файла резервной копии превышает 200 МБ")

    with tempfile.TemporaryDirectory(prefix="transport_upload_restore_") as tmp_dir:
        temp_path = os.path.join(tmp_dir, f"upload{ext}")
        with open(temp_path, "wb") as f:
            f.write(file_bytes)
        return restore_database_from_file(temp_path, filename or f"upload{ext}")
