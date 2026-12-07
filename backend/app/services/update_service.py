import hashlib
import json
import logging
import os
import py_compile
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import httpx

from app.core.config import BASE_PROJECT_DIR, settings
from app.services.backup_service import create_database_backup

logger = logging.getLogger(__name__)

_ALLOWED_UPDATE_HOSTS = {"github.com", "api.github.com"}
MAX_UPDATE_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
MAX_UNCOMPRESSED_UPDATE_BYTES = 300 * 1024 * 1024  # 300 MB Zip Bomb guard
UPDATE_CHECK_CACHE_SECONDS = 6 * 3600  # 6 hours
ROLLBACK_RETENTION_COUNT = 3
_ARCHIVE_ASSET_NAMES = ("update.zip", "LocalLogistic_Update.zip")
_CHECKSUM_ASSET_NAMES = ("SHA256SUMS.txt", "sha256sums.txt")

_UPDATE_LOCK = threading.Lock()
_CHECK_CACHE: Dict[str, Any] = {"timestamp": 0.0, "data": None}
_SCHEDULE_SYNC_CALLBACK = None


def register_schedule_sync_callback(cb) -> None:
    global _SCHEDULE_SYNC_CALLBACK
    _SCHEDULE_SYNC_CALLBACK = cb

_UPDATE_STATE: Dict[str, Any] = {
    "status": "idle",  # idle | running | restarting | success | error
    "step": "",
    "progress": 0,
    "message": "",
    "target_version": None,
    "started_at": None,
    "finished_at": None,
    "error": None,
}


def _default_root_dir() -> str:
    return str(BASE_PROJECT_DIR)


def _state_file_path(root_dir: Optional[str] = None) -> str:
    base = root_dir or _default_root_dir()
    return os.path.join(base, "backend", "data", "update_state.json")


def _rollbacks_dir_path(root_dir: Optional[str] = None) -> str:
    base = root_dir or _default_root_dir()
    return os.path.join(base, "backend", "data", "updates", "rollbacks")


def _github_headers(accept: str = "application/vnd.github+json") -> Dict[str, str]:
    headers = {
        "Accept": accept,
        "User-Agent": "TransportApp-Updater",
    }
    token = (settings.GITHUB_TOKEN or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _set_update_state(
    status: str,
    step: str = "",
    progress: int = 0,
    message: str = "",
    target_version: Optional[str] = None,
    error: Optional[str] = None,
    started_at: Optional[str] = None,
    finished_at: Optional[str] = None,
) -> None:
    _UPDATE_STATE["status"] = status
    _UPDATE_STATE["step"] = step
    _UPDATE_STATE["progress"] = progress
    _UPDATE_STATE["message"] = message
    if target_version is not None or status == "idle":
        _UPDATE_STATE["target_version"] = target_version
    _UPDATE_STATE["error"] = error
    if started_at is not None:
        _UPDATE_STATE["started_at"] = started_at
    if finished_at is not None or status == "running":
        _UPDATE_STATE["finished_at"] = finished_at


def _load_persisted_state(root_dir: Optional[str] = None) -> Dict[str, Any]:
    path = _state_file_path(root_dir)
    default_state: Dict[str, Any] = {
        "auto_update_enabled": False,
        "auto_update_hour": 3,
        "last_checked_at": None,
        "cached_check": None,
        "history": [],
    }
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                default_state.update(saved)
        except Exception:
            pass
    if not isinstance(default_state.get("history"), list):
        default_state["history"] = []
    return default_state


def _save_persisted_state(state: Dict[str, Any], root_dir: Optional[str] = None) -> Dict[str, Any]:
    path = _state_file_path(root_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)
    return state


def can_auto_restart() -> bool:
    """Returns True only when running under systemd or Docker container (or explicit env override)."""
    if not settings.AUTO_RESTART_ON_UPDATE:
        return False
    return bool(
        os.getenv("INVOCATION_ID")
        or os.path.exists("/.dockerenv")
        or os.getenv("FORCE_AUTO_RESTART") == "1"
    )


def schedule_process_restart(delay_seconds: float = 1.2) -> None:
    """Sends SIGTERM after delay so HTTP response finishes before systemd restarts uvicorn."""
    def _trigger() -> None:
        try:
            logger.info("Sending SIGTERM for scheduled post-update service restart")
            os.kill(os.getpid(), signal.SIGTERM)
        except Exception as exc:
            logger.error("Failed to send SIGTERM for restart: %s", exc)

    timer = threading.Timer(delay_seconds, _trigger)
    timer.daemon = True
    timer.start()


def get_update_status() -> Dict[str, Any]:
    return {
        **_UPDATE_STATE,
        "current_version": settings.APP_VERSION,
        "can_auto_restart": can_auto_restart(),
    }


def get_update_settings() -> Dict[str, Any]:
    state = _load_persisted_state()
    return {
        "auto_update_enabled": bool(state.get("auto_update_enabled", False)),
        "auto_update_hour": int(state.get("auto_update_hour", 3)),
        "last_checked_at": state.get("last_checked_at"),
        "can_auto_restart": can_auto_restart(),
        "github_repo": settings.GITHUB_REPO,
        "github_token_configured": bool((settings.GITHUB_TOKEN or "").strip()),
    }


def save_update_settings(auto_update_enabled: bool, auto_update_hour: int) -> Dict[str, Any]:
    hour = int(auto_update_hour)
    if hour < 0 or hour > 23:
        raise ValueError("Час автообновления должен быть от 0 до 23")
    state = _load_persisted_state()
    state["auto_update_enabled"] = bool(auto_update_enabled)
    state["auto_update_hour"] = hour
    _save_persisted_state(state)
    if _SCHEDULE_SYNC_CALLBACK is not None:
        try:
            _SCHEDULE_SYNC_CALLBACK()
        except Exception as exc:
            logger.warning("Failed to sync auto-update schedule: %s", exc)
    return get_update_settings()


def get_update_history() -> List[Dict[str, Any]]:
    state = _load_persisted_state()
    return list(state.get("history", []))


def _record_history_entry(entry: Dict[str, Any], root_dir: Optional[str] = None) -> None:
    state = _load_persisted_state(root_dir)
    history = list(state.get("history", []))
    history.insert(0, entry)
    state["history"] = history[:20]
    _save_persisted_state(state, root_dir)


def _validate_update_url(url: str) -> Optional[str]:
    """Ensures update download URL only points to the configured GitHub repository over HTTPS."""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        return "URL обновления должен использовать HTTPS"
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_UPDATE_HOSTS:
        return f"Недопустимый источник обновления: {host}"
    repo_lower = settings.GITHUB_REPO.lower().strip("/")
    path_lower = parsed.path.lower()
    allowed_prefixes = (f"/{repo_lower}/", f"/repos/{repo_lower}/")
    if not path_lower.startswith(allowed_prefixes):
        return "URL обновления не соответствует настроенному репозиторию GitHub"
    return None


def _compute_file_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def _extract_sha256_for_asset(sums_text: str, candidate_names: Tuple[str, ...]) -> Optional[str]:
    lowered = {name.lower() for name in candidate_names}
    for line in sums_text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([a-fA-F0-9]{64})\s+\*?(.+)$", line)
        if not m:
            continue
        digest, fname = m.group(1).lower(), os.path.basename(m.group(2).strip()).lower()
        if fname in lowered:
            return digest
    return None


def _safe_extract_zip(zip_path: str, extract_dir: str) -> None:
    """Extracts zip archive after verifying Zip Bomb limit and Zip Slip path safety."""
    extract_real = os.path.realpath(extract_dir)
    try:
        with zipfile.ZipFile(zip_path, "r") as zipf:
            members = zipf.infolist()
            total_uncompressed = sum(max(m.file_size, 0) for m in members)
            if total_uncompressed > MAX_UNCOMPRESSED_UPDATE_BYTES:
                raise ValueError("Распакованный размер архива обновления превышает лимит (300 МБ)")
            for member in members:
                norm_name = member.filename.replace("\\", "/")
                member_real = os.path.realpath(os.path.join(extract_real, norm_name))
                if os.path.commonpath([extract_real, member_real]) != extract_real:
                    raise ValueError(f"Небезопасный путь внутри архива обновления: {member.filename}")
                if member.is_dir():
                    os.makedirs(member_real, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(member_real), exist_ok=True)
                with zipf.open(member, "r") as src_f, open(member_real, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Файл обновления поврежден или не является ZIP-архивом: {exc}")


def parse_version(v_str: str) -> tuple:
    """Parses 'v1.2.3' or '1.2' into a comparable tuple of integers."""
    clean = re.sub(r"^[vV]", "", str(v_str).strip())
    parts = []
    for p in clean.split("."):
        digits = re.findall(r"\d+", p)
        if digits:
            parts.append(int(digits[0]))
        else:
            parts.append(0)
    return tuple(parts)


def check_for_updates(force: bool = False) -> Dict[str, Any]:
    """
    Checks GitHub Releases for a newer version of the application.
    Uses a 6-hour cache unless force=True. Supports private repos via GITHUB_TOKEN.
    """
    current_ver = settings.APP_VERSION
    token_configured = bool((settings.GITHUB_TOKEN or "").strip())
    repo = settings.GITHUB_REPO

    now_ts = time.time()
    if (
        not force
        and _CHECK_CACHE.get("data") is not None
        and (now_ts - float(_CHECK_CACHE.get("timestamp", 0.0))) < UPDATE_CHECK_CACHE_SECONDS
    ):
        cached = dict(_CHECK_CACHE["data"])
        cached["current_version"] = current_ver
        cached["has_update"] = (
            parse_version(cached.get("latest_version", current_ver)) > parse_version(current_ver)
            if not cached.get("error")
            else False
        )
        cached["can_auto_restart"] = can_auto_restart()
        cached["github_token_configured"] = token_configured
        return cached

    url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = _github_headers()
    checked_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _finalize(payload: Dict[str, Any], cache_it: bool = True) -> Dict[str, Any]:
        payload.setdefault("github_repo", repo)
        payload.setdefault("github_token_configured", token_configured)
        payload.setdefault("can_auto_restart", can_auto_restart())
        payload.setdefault("last_checked_at", checked_at)
        payload.setdefault("sha256_available", bool(payload.get("checksum_url")))
        if cache_it:
            _CHECK_CACHE["timestamp"] = now_ts
            _CHECK_CACHE["data"] = dict(payload)
            try:
                st = _load_persisted_state()
                st["last_checked_at"] = checked_at
                _save_persisted_state(st)
            except Exception:
                pass
        return payload

    try:
        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)

        if resp.status_code == 404:
            return _finalize({
                "has_update": False,
                "current_version": current_ver,
                "latest_version": current_ver,
                "release_name": "Актуальная версия",
                "release_notes": "На GitHub пока не опубликовано релизов или требуется GITHUB_TOKEN для приватного репозитория.",
                "published_at": None,
                "download_url": None,
                "checksum_url": None,
            })

        if resp.status_code in (401, 403):
            return _finalize({
                "has_update": False,
                "current_version": current_ver,
                "latest_version": current_ver,
                "error": f"Ошибка доступа GitHub API ({resp.status_code}). Проверьте GITHUB_TOKEN или лимит запросов.",
            }, cache_it=False)

        if resp.status_code != 200:
            return _finalize({
                "has_update": False,
                "current_version": current_ver,
                "latest_version": current_ver,
                "error": f"Ошибка GitHub API ({resp.status_code}): {resp.text[:150]}",
            }, cache_it=False)

        data = resp.json()
        tag_name = (data.get("tag_name") or "").lstrip("vV") or current_ver
        release_notes = data.get("body") or "Нет описания изменений."
        published_at = data.get("published_at")
        release_name = data.get("name") or f"Версия {tag_name}"

        download_url = None
        checksum_url = None
        for asset in data.get("assets", []):
            name = asset.get("name") or ""
            # For private repos with GITHUB_TOKEN, asset["url"] (API endpoint) accepts Bearer auth + application/octet-stream
            preferred_url = asset.get("url") if token_configured else (asset.get("browser_download_url") or asset.get("url"))
            if not download_url and name in _ARCHIVE_ASSET_NAMES:
                download_url = preferred_url
            elif not checksum_url and name in _CHECKSUM_ASSET_NAMES:
                checksum_url = preferred_url

        if not download_url:
            download_url = data.get("zipball_url")

        has_update = parse_version(tag_name) > parse_version(current_ver)

        return _finalize({
            "has_update": has_update,
            "current_version": current_ver,
            "latest_version": tag_name,
            "release_name": release_name,
            "release_notes": release_notes,
            "published_at": published_at,
            "download_url": download_url,
            "checksum_url": checksum_url,
        })

    except Exception as e:
        return _finalize({
            "has_update": False,
            "current_version": current_ver,
            "latest_version": current_ver,
            "error": f"Не удалось подключиться к GitHub: {str(e)}",
        }, cache_it=False)


def _detect_update_sources(extract_dir: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """
    Finds (source_app, source_dist, source_req, target_version) inside extracted archive.
    Handles both flat layout (backend/app, frontend/dist) and nested zipball root dirs.
    """
    source_app: Optional[str] = None
    source_dist: Optional[str] = None
    source_req: Optional[str] = None
    target_version: Optional[str] = None

    for root, dirs, files in os.walk(extract_dir):
        rel = os.path.relpath(root, extract_dir).replace("\\", "/")
        depth = 0 if rel == "." else len(rel.split("/"))
        if depth > 3:
            continue

        if "manifest.json" in files and not target_version:
            try:
                with open(os.path.join(root, "manifest.json"), "r", encoding="utf-8") as mf:
                    manifest = json.load(mf)
                if isinstance(manifest, dict) and manifest.get("version"):
                    target_version = str(manifest["version"]).lstrip("vV")
            except Exception:
                pass

        if "VERSION" in files and not target_version:
            try:
                ver_txt = open(os.path.join(root, "VERSION"), "r", encoding="utf-8").read().strip().lstrip("vV")
                if ver_txt:
                    target_version = ver_txt
            except Exception:
                pass

        if "app" in dirs and os.path.isfile(os.path.join(root, "app", "main.py")):
            cand = os.path.join(root, "app")
            if source_app is None or os.path.basename(root) == "backend":
                source_app = cand

        if "dist" in dirs and os.path.isfile(os.path.join(root, "dist", "index.html")):
            cand = os.path.join(root, "dist")
            if source_dist is None or os.path.basename(root) == "frontend":
                source_dist = cand

        if "requirements.txt" in files:
            cand_req = os.path.join(root, "requirements.txt")
            if source_req is None or os.path.basename(root) == "backend":
                source_req = cand_req

    if not target_version and source_app:
        cfg_file = os.path.join(source_app, "core", "config.py")
        if os.path.isfile(cfg_file):
            try:
                txt = open(cfg_file, "r", encoding="utf-8").read()
                m = re.search(r'APP_VERSION\s*:\s*str\s*=\s*["\']([^"\']+)["\']', txt)
                if m:
                    target_version = m.group(1).lstrip("vV")
            except Exception:
                pass

    return source_app, source_dist, source_req, target_version


def _validate_python_syntax(source_app: str) -> None:
    """Compiles every .py file in source_app into a temporary directory before applying update."""
    with tempfile.TemporaryDirectory(prefix="transport_pycheck_") as tmp_pyc_dir:
        for root, dirs, files in os.walk(source_app):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fname in files:
                if not fname.endswith(".py"):
                    continue
                src_py = os.path.join(root, fname)
                rel_py = os.path.relpath(src_py, source_app)
                cfile = os.path.join(tmp_pyc_dir, f"{rel_py}c")
                os.makedirs(os.path.dirname(cfile), exist_ok=True)
                try:
                    py_compile.compile(src_py, cfile=cfile, doraise=True)
                except py_compile.PyCompileError as exc:
                    raise ValueError(f"Ошибка синтаксиса Python в обновлении ({rel_py}): {exc.msg}")


def _sync_directory_clean(src_dir: str, dst_dir: str) -> None:
    """
    Replaces dst_dir cleanly with contents of src_dir without leaving stale files.
    Attempts atomic directory swap first; falls back to synced tree copy if Windows locks files.
    """
    parent_dir = os.path.dirname(os.path.abspath(dst_dir))
    os.makedirs(parent_dir, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="swap_stage_", dir=parent_dir) as stage_parent:
        staged_dir = os.path.join(stage_parent, "new_tree")
        shutil.copytree(src_dir, staged_dir)

        if not os.path.exists(dst_dir):
            shutil.move(staged_dir, dst_dir)
            return

        old_dir = os.path.join(parent_dir, f".{os.path.basename(dst_dir)}.old_{int(time.time())}")
        try:
            os.replace(dst_dir, old_dir)
            try:
                os.replace(staged_dir, dst_dir)
            except Exception:
                # Rollback old directory if replacing staged_dir fails
                if not os.path.exists(dst_dir) and os.path.exists(old_dir):
                    os.replace(old_dir, dst_dir)
                raise
            shutil.rmtree(old_dir, ignore_errors=True)
            return
        except PermissionError:
            # Windows open-handle fallback: restore old_dir if moved, then clean-sync contents
            if os.path.exists(old_dir) and not os.path.exists(dst_dir):
                os.replace(old_dir, dst_dir)
        except OSError:
            if os.path.exists(old_dir) and not os.path.exists(dst_dir):
                os.replace(old_dir, dst_dir)

        # Fallback clean sync (remove stale files not in src_dir, copy/overwrite files from src_dir)
        expected_rel_files = set()
        for r, dirs, files in os.walk(staged_dir):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in files:
                expected_rel_files.add(os.path.relpath(os.path.join(r, fn), staged_dir))

        shutil.copytree(staged_dir, dst_dir, dirs_exist_ok=True)
        for r, dirs, files in os.walk(dst_dir, topdown=False):
            if os.path.basename(r) == "__pycache__":
                continue
            for fn in files:
                full = os.path.join(r, fn)
                rel = os.path.relpath(full, dst_dir)
                if rel not in expected_rel_files:
                    try:
                        os.remove(full)
                    except OSError:
                        pass
            for dn in dirs:
                if dn == "__pycache__":
                    continue
                d_full = os.path.join(r, dn)
                try:
                    if not os.listdir(d_full):
                        os.rmdir(d_full)
                except OSError:
                    pass


def _create_rollback_snapshot(root_dir: str, current_ver: str) -> Optional[str]:
    target_app = os.path.join(root_dir, "backend", "app")
    target_dist = os.path.join(root_dir, "frontend", "dist")
    target_req = os.path.join(root_dir, "backend", "requirements.txt")
    if not os.path.isdir(target_app) and not os.path.isdir(target_dist):
        return None

    rollbacks_dir = _rollbacks_dir_path(root_dir)
    os.makedirs(rollbacks_dir, exist_ok=True)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", current_ver or "unknown")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    snap_name = f"rollback_v{safe_ver}_{timestamp}.zip"
    snap_path = os.path.join(rollbacks_dir, snap_name)

    excluded_dirs = {"__pycache__", ".pytest_cache", ".git"}
    excluded_exts = {".pyc", ".pyo", ".tmp", ".log"}

    with zipfile.ZipFile(snap_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("VERSION", str(current_ver))
        manifest = {
            "version": str(current_ver),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "snapshot_type": "rollback",
        }
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        for dir_path in (target_app, target_dist):
            if not os.path.isdir(dir_path):
                continue
            for root, dirs, files in os.walk(dir_path):
                dirs[:] = [d for d in dirs if d not in excluded_dirs]
                for fname in files:
                    if os.path.splitext(fname)[1].lower() in excluded_exts:
                        continue
                    fp = os.path.join(root, fname)
                    rel = os.path.relpath(fp, root_dir).replace("\\", "/")
                    zf.write(fp, arcname=rel)

        if os.path.isfile(target_req):
            zf.write(target_req, arcname="backend/requirements.txt")

    # Rotate rollback snapshots keeping newest ROLLBACK_RETENTION_COUNT
    existing = []
    for name in os.listdir(rollbacks_dir):
        if name.startswith("rollback_") and name.endswith(".zip"):
            fp = os.path.join(rollbacks_dir, name)
            if os.path.isfile(fp):
                existing.append((os.stat(fp).st_mtime, fp))
    existing.sort(key=lambda x: x[0], reverse=True)
    for _, old_fp in existing[ROLLBACK_RETENTION_COUNT:]:
        try:
            os.remove(old_fp)
        except OSError:
            pass

    return snap_name


def list_rollbacks(root_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    rollbacks_dir = _rollbacks_dir_path(root_dir)
    if not os.path.isdir(rollbacks_dir):
        return []
    items = []
    for name in sorted(os.listdir(rollbacks_dir), reverse=True):
        if not (name.startswith("rollback_") and name.endswith(".zip")):
            continue
        fp = os.path.join(rollbacks_dir, name)
        if not os.path.isfile(fp):
            continue
        st = os.stat(fp)
        m = re.match(r"^rollback_v(.+?)_(\d{8}_\d{6})\.zip$", name)
        version = m.group(1) if m else "unknown"
        items.append({
            "filename": name,
            "version": version,
            "size_kb": round(st.st_size / 1024, 1),
            "created_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        })
    return items


def _apply_update_archive(
    zip_path: str,
    root_dir: Optional[str] = None,
    expected_sha256: Optional[str] = None,
    create_db_backup: bool = True,
    create_rollback_snapshot: bool = True,
    install_dependencies: bool = True,
    trigger_restart: bool = True,
    action_label: str = "update",
    actor: str = "admin",
) -> Dict[str, Any]:
    target_root = root_dir or _default_root_dir()
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    is_default_root = os.path.abspath(target_root) == os.path.abspath(_default_root_dir())

    def _progress(step: str, pct: int, msg: str, target_ver: Optional[str] = None) -> None:
        if is_default_root:
            _set_update_state("running", step=step, progress=pct, message=msg, target_version=target_ver, started_at=started_at)

    try:
        # 1. Verify SHA-256 if available
        _progress("verify", 15, "Проверка целостности архива...")
        actual_sha256 = _compute_file_sha256(zip_path)
        if expected_sha256 and actual_sha256 != expected_sha256.lower():
            raise ValueError(
                f"Контрольная сумма SHA-256 не совпадает (ожидалось {expected_sha256[:12]}..., получено {actual_sha256[:12]}...)"
            )

        with tempfile.TemporaryDirectory(prefix="transport_upd_stage_") as extract_dir:
            _progress("extract", 30, "Распаковка и проверка безопасности путей...")
            _safe_extract_zip(zip_path, extract_dir)

            source_app, source_dist, source_req, target_version = _detect_update_sources(extract_dir)
            if not source_app and not source_dist:
                raise ValueError("В архиве не найдены файлы обновления (backend/app или frontend/dist)")

            # 2. Pre-flight Python syntax verification
            if source_app:
                _progress("validate", 45, "Проверка синтаксиса Python-модулей...", target_version)
                _validate_python_syntax(source_app)

            # 3. Pre-update DB backup
            backup_filename = None
            if create_db_backup:
                _progress("db_backup", 55, "Создание резервной копии базы данных...", target_version)
                backup_res = create_database_backup(
                    upload_to_gdrive=True,
                    filename_prefix="pre_update_transport_",
                )
                if backup_res.get("status") != "ok":
                    raise ValueError(backup_res.get("message") or "Не удалось создать резервную копию БД перед обновлением")
                backup_filename = backup_res.get("filename")

            # 4. Create code rollback snapshot before modifying live files
            rollback_filename = None
            if create_rollback_snapshot:
                _progress("rollback_snapshot", 65, "Сохранение снимка текущей версии для отката...", target_version)
                rollback_filename = _create_rollback_snapshot(target_root, settings.APP_VERSION)

            # 5. Update Python dependencies if requirements.txt changed
            target_app = os.path.join(target_root, "backend", "app")
            target_dist = os.path.join(target_root, "frontend", "dist")
            target_req = os.path.join(target_root, "backend", "requirements.txt")

            deps_updated = False
            if install_dependencies and source_req:
                current_req_hash = _compute_file_sha256(target_req) if os.path.isfile(target_req) else None
                new_req_hash = _compute_file_sha256(source_req)
                if current_req_hash != new_req_hash:
                    _progress("pip_install", 75, "Обновление Python-зависимостей (requirements.txt)...", target_version)
                    proc = subprocess.run(
                        [sys.executable, "-m", "pip", "install", "--no-cache-dir", "-r", source_req],
                        capture_output=True,
                        text=True,
                        timeout=300,
                    )
                    if proc.returncode != 0:
                        err_tail = (proc.stderr or proc.stdout or "")[-400:]
                        raise ValueError(f"Не удалось установить зависимости requirements.txt: {err_tail}")
                    deps_updated = True

            # 6. Cleanly replace backend/app, frontend/dist, and backend/requirements.txt
            _progress("apply", 90, "Применение файлов новой версии...", target_version)
            updated_components: List[str] = []
            if source_app:
                _sync_directory_clean(source_app, target_app)
                updated_components.append("Бэкенд (backend/app)")

            if source_dist:
                _sync_directory_clean(source_dist, target_dist)
                updated_components.append("Интерфейс (frontend/dist)")

            if source_req:
                os.makedirs(os.path.dirname(target_req), exist_ok=True)
                shutil.copy2(source_req, target_req)
                if deps_updated:
                    updated_components.append("Зависимости (requirements.txt)")

        finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        will_restart = bool(trigger_restart and can_auto_restart())

        _record_history_entry({
            "timestamp": finished_at,
            "action": action_label,
            "from_version": settings.APP_VERSION,
            "to_version": target_version or "unknown",
            "status": "ok",
            "actor": actor,
            "sha256_verified": bool(expected_sha256),
            "sha256": actual_sha256,
            "backup_created": backup_filename,
            "rollback_snapshot": rollback_filename,
            "restarting": will_restart,
        }, root_dir=target_root)

        if is_default_root:
            _CHECK_CACHE["timestamp"] = 0.0
            _CHECK_CACHE["data"] = None
            _set_update_state(
                "restarting" if will_restart else "success",
                step="restart" if will_restart else "done",
                progress=100,
                message=(
                    "Обновление установлено. Выполняется автоматический перезапуск сервера..."
                    if will_restart
                    else "Обновление установлено. Перезапустите программу для применения изменений бэкенда."
                ),
                target_version=target_version,
                finished_at=finished_at,
            )

        if will_restart:
            schedule_process_restart(1.2)

        return {
            "status": "ok",
            "message": (
                "Обновление установлено, сервер перезапускается!"
                if will_restart
                else "Обновление успешно установлено! Требуется перезапуск сервиса."
            ),
            "from_version": settings.APP_VERSION,
            "to_version": target_version,
            "updated_components": updated_components,
            "backup_created": backup_filename,
            "rollback_snapshot": rollback_filename,
            "sha256": actual_sha256,
            "sha256_verified": bool(expected_sha256),
            "dependencies_updated": deps_updated,
            "restart_required": not will_restart,
            "restarting": will_restart,
        }

    except Exception as exc:
        finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if is_default_root:
            _set_update_state(
                "error",
                step="error",
                progress=0,
                message=f"Ошибка обновления: {exc}",
                error=str(exc),
                finished_at=finished_at,
            )
        raise


def perform_update(
    download_url: Optional[str] = None,
    actor: str = "admin",
    action_label: str = "update",
    trigger_restart: bool = True,
) -> Dict[str, Any]:
    """
    Downloads the update package from GitHub Releases (supporting private repos via GITHUB_TOKEN),
    verifies SHA-256 checksum if published, backs up DB and previous code, and applies update atomically.
    """
    if not _UPDATE_LOCK.acquire(blocking=False):
        return {"status": "error", "message": "Операция обновления или отката уже выполняется"}

    try:
        started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _set_update_state("running", step="check", progress=5, message="Подготовка к загрузке обновления...", started_at=started_at)

        checksum_url: Optional[str] = None
        if not download_url:
            check = check_for_updates(force=True)
            if check.get("error"):
                _set_update_state("error", step="check", progress=0, message=check["error"], error=check["error"])
                return {"status": "error", "message": check["error"]}
            if not check.get("has_update"):
                _set_update_state("idle", message="Нет доступных обновлений на GitHub")
                return {"status": "error", "message": "Нет доступных обновлений на GitHub"}
            download_url = check.get("download_url")
            checksum_url = check.get("checksum_url")
        else:
            # Resolve matching checksum_url when update triggered from cached UI payload
            cached = _CHECK_CACHE.get("data") or {}
            if cached.get("download_url") == download_url:
                checksum_url = cached.get("checksum_url")

        if not download_url:
            _set_update_state("error", step="check", progress=0, message="Файл обновления update.zip не найден в релизе")
            return {"status": "error", "message": "Файл обновления update.zip не найден в релизе"}

        url_err = _validate_update_url(download_url)
        if url_err:
            _set_update_state("error", step="check", progress=0, message=url_err, error=url_err)
            return {"status": "error", "message": url_err}

        expected_sha256: Optional[str] = None
        if checksum_url and not _validate_update_url(checksum_url):
            try:
                is_api_asset = "/releases/assets/" in checksum_url
                sum_headers = _github_headers("application/octet-stream" if is_api_asset else "text/plain")
                with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                    sum_resp = client.get(checksum_url, headers=sum_headers)
                    if sum_resp.status_code == 200:
                        expected_sha256 = _extract_sha256_for_asset(sum_resp.text, _ARCHIVE_ASSET_NAMES)
            except Exception as exc:
                logger.warning("Failed to fetch SHA256SUMS.txt: %s", exc)

        _set_update_state("running", step="download", progress=10, message="Скачивание архива обновления с GitHub...")
        with tempfile.TemporaryDirectory(prefix="transport_dl_") as tmp_dl:
            temp_zip = os.path.join(tmp_dl, "incoming_update.zip")
            is_api_asset = "/releases/assets/" in download_url
            dl_headers = _github_headers("application/octet-stream" if is_api_asset else "application/vnd.github+json")
            with httpx.Client(timeout=180.0, follow_redirects=True) as client:
                with open(temp_zip, "wb") as f:
                    with client.stream("GET", download_url, headers=dl_headers) as resp:
                        if resp.status_code != 200:
                            msg = f"Ошибка скачивания архива с GitHub (HTTP {resp.status_code})"
                            _set_update_state("error", step="download", progress=0, message=msg, error=msg)
                            return {"status": "error", "message": msg}
                        total_bytes = 0
                        for chunk in resp.iter_bytes(chunk_size=65536):
                            total_bytes += len(chunk)
                            if total_bytes > MAX_UPDATE_UPLOAD_BYTES:
                                raise ValueError("Скачиваемый архив превышает лимит 200 МБ")
                            f.write(chunk)

            return _apply_update_archive(
                temp_zip,
                expected_sha256=expected_sha256,
                create_db_backup=True,
                create_rollback_snapshot=True,
                install_dependencies=True,
                trigger_restart=trigger_restart,
                action_label=action_label,
                actor=actor,
            )

    except Exception as e:
        err_msg = f"Сбой при установке обновления: {e}"
        _set_update_state("error", step="error", progress=0, message=err_msg, error=str(e))
        return {"status": "error", "message": err_msg}
    finally:
        _UPDATE_LOCK.release()


def apply_uploaded_update(
    file_bytes: bytes,
    filename: str,
    actor: str = "admin",
    trigger_restart: bool = True,
) -> Dict[str, Any]:
    """Applies an update from a manually uploaded .zip archive (offline server support)."""
    if not (filename or "").lower().endswith(".zip"):
        return {"status": "error", "message": "Поддерживаются только файлы обновлений в формате .zip"}
    if not file_bytes:
        return {"status": "error", "message": "Загружен пустой архив"}
    if len(file_bytes) > MAX_UPDATE_UPLOAD_BYTES:
        return {"status": "error", "message": "Размер файла обновления превышает 200 МБ"}

    if not _UPDATE_LOCK.acquire(blocking=False):
        return {"status": "error", "message": "Операция обновления или отката уже выполняется"}

    try:
        with tempfile.TemporaryDirectory(prefix="transport_upload_upd_") as tmp_dir:
            temp_zip = os.path.join(tmp_dir, "manual_update.zip")
            with open(temp_zip, "wb") as f:
                f.write(file_bytes)
            return _apply_update_archive(
                temp_zip,
                expected_sha256=None,
                create_db_backup=True,
                create_rollback_snapshot=True,
                install_dependencies=True,
                trigger_restart=trigger_restart,
                action_label="manual_upload_update",
                actor=actor,
            )
    except Exception as e:
        return {"status": "error", "message": str(e)}
    finally:
        _UPDATE_LOCK.release()


def rollback_to_snapshot(
    filename: str,
    actor: str = "admin",
    root_dir: Optional[str] = None,
    trigger_restart: bool = True,
    create_db_backup: bool = True,
) -> Dict[str, Any]:
    """Restores application code/dist from a saved rollback_*.zip snapshot."""
    safe_name = os.path.basename(filename or "")
    if safe_name != filename or not (safe_name.startswith("rollback_") and safe_name.endswith(".zip")):
        return {"status": "error", "message": "Некорректное имя снимка для отката"}

    rollbacks_real = os.path.realpath(_rollbacks_dir_path(root_dir))
    target_real = os.path.realpath(os.path.join(rollbacks_real, safe_name))
    if os.path.commonpath([rollbacks_real, target_real]) != rollbacks_real or not os.path.isfile(target_real):
        return {"status": "error", "message": "Снимок для отката не найден"}

    if not _UPDATE_LOCK.acquire(blocking=False):
        return {"status": "error", "message": "Операция обновления или отката уже выполняется"}

    try:
        return _apply_update_archive(
            target_real,
            root_dir=root_dir,
            expected_sha256=None,
            create_db_backup=create_db_backup,
            create_rollback_snapshot=False,
            install_dependencies=True,
            trigger_restart=trigger_restart,
            action_label="rollback",
            actor=actor,
        )
    except Exception as e:
        return {"status": "error", "message": f"Ошибка отката: {e}"}
    finally:
        _UPDATE_LOCK.release()


def run_scheduled_auto_update() -> None:
    """APScheduler job entrypoint for optional nightly auto-updates."""
    try:
        conf = get_update_settings()
        if not conf.get("auto_update_enabled"):
            return
        check = check_for_updates(force=True)
        if not check.get("has_update"):
            return
        logger.info("Scheduled auto-update found v%s, installing...", check.get("latest_version"))
        res = perform_update(actor="scheduler", action_label="auto_update", trigger_restart=True)
        if res.get("status") != "ok":
            logger.error("Scheduled auto-update failed: %s", res.get("message"))
    except Exception as exc:
        logger.error("Unhandled exception in scheduled auto-update: %s", exc)
